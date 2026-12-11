"""Saved decks: the owner's editable decks, each with an immutable version history.

Layout under the decks folder: ``index.json`` (id, name, source, creation time, and the next id counter) and one
folder per deck holding ``v0001.json``, ``v0002.json``, ... A version file is written once: it is linked into place
with no overwrite, so two writers that both base their save on the same version cannot both succeed. The index is
replaced atomically under an exclusive lock. A damaged version file is named and skipped by listings.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

from cedh_brain import config
from cedh_brain.commanders import commander_label
from cedh_brain.deck import Deck
from cedh_brain.store.changes import DeckChange, change_between
from cedh_brain.store.codec import deck_from_dict, deck_to_dict

SCHEMA = 1
BUILT_HERE = "built here"
PASTED_TEXT = "pasted text"
NO_COMMANDER = "no commander"
NO_READABLE_VERSION = "n/a (no readable version)"
INDEX = "index.json"
LOCK = ".lock"
_VERSION_FILE = re.compile(r"^v(\d{4,})\.json$")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")


class DeckStoreError(Exception):
    """A saved deck could not be read or written; the message says where and why."""


class UnknownDeck(DeckStoreError):
    def __init__(self, deck_id: str):
        super().__init__(f"no saved deck with id {deck_id!r}")
        self.deck_id = deck_id


class UnknownVersion(DeckStoreError):
    def __init__(self, deck_id: str, version: int):
        super().__init__(f"deck {deck_id} has no version {version}")
        self.deck_id = deck_id
        self.version = version


class DamagedVersion(DeckStoreError):
    def __init__(self, file: str, reason: str):
        super().__init__(f"version file {file} is damaged and was skipped: {reason}")
        self.file = file


class StaleBaseVersion(DeckStoreError):
    def __init__(self, deck_id: str, base_version: int):
        super().__init__(
            f"deck {deck_id} has changed since version {base_version}; the save was refused, "
            "so reload the deck and apply the change again"
        )
        self.deck_id = deck_id
        self.base_version = base_version


class DeleteNotConfirmed(DeckStoreError):
    def __init__(self, deck_id: str):
        super().__init__(f"deleting {deck_id} removes its history; type its id again to confirm")
        self.deck_id = deck_id


@dataclass(frozen=True)
class DeckVersion:
    deck_id: str
    number: int
    created_at: str
    note: str
    change: DeckChange
    deck: Deck
    legal: bool | None = None

    def summary(self) -> dict[str, Any]:
        return {"number": self.number, "created_at": self.created_at, "note": self.note, "legal": self.legal, "change": self.change.to_dict()}

    def to_dict(self) -> dict[str, Any]:
        return {**self.summary(), "deck_id": self.deck_id, "deck": deck_to_dict(self.deck)}


@dataclass(frozen=True)
class DeckInfo:
    id: str
    name: str
    source: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "source": self.source, "created_at": self.created_at}


@dataclass(frozen=True)
class DeckListing:
    id: str
    name: str
    commanders: str
    latest_version: int | None
    updated_at: str | None
    damaged: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "commanders": self.commanders,
            "latest_version": self.latest_version,
            "updated_at": self.updated_at,
            "damaged": list(self.damaged),
        }


@dataclass(frozen=True)
class DeckHistory:
    versions: tuple[DeckVersion, ...]
    damaged: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"versions": [version.summary() for version in self.versions], "damaged": list(self.damaged)}


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _clean(text: str, message: str) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        raise ValueError(message)
    return cleaned


def _slug(name: str) -> str:
    ascii_name = name.encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:40].strip("-") or "deck"


def _commander_label(deck: Deck) -> str:
    return commander_label(entry.name for entry in deck.commanders) if deck.commanders else NO_COMMANDER


def _entry_problem(entry: Any) -> str | None:
    if not isinstance(entry, dict):
        return "entry is not an object"
    for key in ("name", "source", "created_at"):
        if not isinstance(entry.get(key), str):
            return f"{key} is missing or not text"
    return None


def _version_file(number: int) -> str:
    return f"v{number:04d}.json"


def _legal(value: Any) -> bool | None:
    if value is not None and not isinstance(value, bool):
        raise ValueError("legal must be true, false or unknown")
    return value


def version_from_dict(data: Mapping[str, Any]) -> DeckVersion:
    if data["schema"] != SCHEMA:
        raise ValueError(f"unsupported schema {data['schema']!r}")
    return DeckVersion(
        deck_id=data["deck_id"],
        number=data["number"],
        created_at=data["created_at"],
        note=data["note"],
        change=DeckChange.from_dict(data["change"]),
        deck=deck_from_dict(data["deck"]),
        legal=_legal(data.get("legal")),
    )


def _write_json(path: Path, payload: Any, *, replace: bool) -> None:
    """Write through a temporary file. ``replace`` swaps the target in; otherwise the target must not exist."""
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        if replace:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
    except FileExistsError:
        raise
    except OSError as error:
        raise DeckStoreError(f"cannot write {path}: {error}") from error
    finally:
        temporary.unlink(missing_ok=True)


class DeckStore:
    def __init__(self, root: Path | None = None, *, clock: Callable[[], str] = _utc_now):
        self.root = config.decks_dir() if root is None else root
        self._clock = clock

    # --- saved decks -------------------------------------------------------------------------

    def create(self, name: str, deck: Deck, *, source: str | None = None, legal: bool | None = None) -> DeckVersion:
        """Save ``deck`` as a new deck at version 1. An imported deck becomes an editable copy this way."""
        name = _clean(name, "a deck needs a name")
        with self._index_lock():
            index = self._read_index()
            deck_id, next_id = self._new_id(name, index["next_id"])
            (self.root / deck_id).mkdir()
            index["decks"][deck_id] = {
                "name": name,
                "source": source or deck.source_url or (PASTED_TEXT if deck.importer else BUILT_HERE),
                "created_at": self._clock(),
            }
            index["next_id"] = next_id
            version = DeckVersion(deck_id, 1, self._clock(), "created", DeckChange(), deck, legal=legal)
            self._write_version(version)
            self._write_index(index)
        return version

    def get(self, deck_id: str) -> DeckInfo:
        entry = self._entry(self._read_index(), deck_id)
        return DeckInfo(deck_id, entry["name"], entry["source"], entry["created_at"])

    def rename(self, deck_id: str, name: str) -> None:
        name = _clean(name, "a deck needs a name")
        with self._index_lock():
            index = self._read_index()
            self._entry(index, deck_id)["name"] = name
            self._write_index(index)

    def delete(self, deck_id: str, *, confirm_id: str) -> None:
        if confirm_id != deck_id:
            raise DeleteNotConfirmed(deck_id)
        with self._index_lock():
            index = self._read_index()
            self._known(index, deck_id)
            del index["decks"][deck_id]
            self._write_index(index)
        try:
            shutil.rmtree(self.root / deck_id)
        except OSError as error:
            raise DeckStoreError(f"cannot remove {self.root / deck_id}: {error}") from error

    def list_decks(self) -> tuple[DeckListing, ...]:
        index = self._read_index()
        listings = [self._listing(deck_id, entry) for deck_id, entry in index["decks"].items() if _entry_problem(entry) is None]
        return tuple(sorted(listings, key=lambda listing: (listing.updated_at or "", listing.id), reverse=True))

    def damaged_entries(self) -> tuple[str, ...]:
        """Index entries that listings skip, each named with what is wrong with it."""
        index = self._read_index()
        return tuple(
            f"index.json: entry {deck_id!r}: {problem}"
            for deck_id, entry in index["decks"].items()
            if (problem := _entry_problem(entry))
        )

    # --- versions ----------------------------------------------------------------------------

    def load(self, deck_id: str, version: int | None = None) -> DeckVersion:
        numbers = self._numbers(deck_id)
        if version is None:
            if not numbers:
                raise DeckStoreError(f"deck {deck_id} has no version files")
            version = numbers[-1]
        elif version not in numbers:
            raise UnknownVersion(deck_id, version)
        return self._read_version(deck_id, version)

    def history(self, deck_id: str) -> DeckHistory:
        versions: list[DeckVersion] = []
        damaged: list[str] = []
        for number in self._numbers(deck_id):
            try:
                versions.append(self._read_version(deck_id, number))
            except DamagedVersion as error:
                damaged.append(error.file)
        return DeckHistory(tuple(versions), tuple(damaged))

    def save_version(self, deck_id: str, deck: Deck, *, note: str, base_version: int, legal: bool | None = None) -> DeckVersion:
        """Save ``deck`` as the next version. Refused unless ``base_version`` is still the latest."""
        note = _clean(note, "a version needs a change note")
        numbers = self._numbers(deck_id)
        latest = numbers[-1] if numbers else None
        if base_version != latest:
            raise StaleBaseVersion(deck_id, base_version)
        previous = self.load(deck_id)
        version = DeckVersion(deck_id, base_version + 1, self._clock(), note, change_between(previous.deck, deck), deck, legal=legal)
        self._write_version(version)
        return version

    def revert(self, deck_id: str, to_version: int, *, base_version: int, legal: bool | None = None) -> DeckVersion:
        """A new version whose deck is the earlier one's; the history itself is never rewritten. Legality is unknown unless given."""
        target = self.load(deck_id, to_version)
        return self.save_version(
            deck_id, target.deck, note=f"returns to version {to_version}", base_version=base_version, legal=legal
        )

    # --- files -------------------------------------------------------------------------------

    @contextlib.contextmanager
    def _index_lock(self) -> Iterator[None]:
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / LOCK).open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def _read_index(self) -> dict[str, Any]:
        path = self.root / INDEX
        if not path.exists():
            return {"schema": SCHEMA, "next_id": 1, "decks": {}}
        try:
            index = json.loads(path.read_text())
            if index["schema"] != SCHEMA or not isinstance(index["decks"], dict):
                raise ValueError("unexpected layout")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise DeckStoreError(f"deck index {path} is damaged: {error}") from error
        return index

    def _write_index(self, index: dict[str, Any]) -> None:
        _write_json(self.root / INDEX, index, replace=True)

    def _new_id(self, name: str, counter: int) -> tuple[str, int]:
        slug = _slug(name)
        while (self.root / f"{slug}-{counter}").exists():
            counter += 1
        return f"{slug}-{counter}", counter + 1

    def _known(self, index: Mapping[str, Any], deck_id: str) -> dict[str, Any]:
        if not _ID.match(deck_id) or deck_id not in index["decks"]:
            raise UnknownDeck(deck_id)
        return index["decks"][deck_id]

    def _entry(self, index: Mapping[str, Any], deck_id: str) -> dict[str, Any]:
        entry = self._known(index, deck_id)
        problem = _entry_problem(entry)
        if problem:
            raise DeckStoreError(f"deck index entry {deck_id!r} is damaged: {problem}")
        return entry

    def _numbers(self, deck_id: str) -> tuple[int, ...]:
        self._entry(self._read_index(), deck_id)
        folder = self.root / deck_id
        if not folder.is_dir():
            return ()
        matches = (_VERSION_FILE.match(path.name) for path in folder.iterdir())
        return tuple(sorted(int(match.group(1)) for match in matches if match))

    def _read_version(self, deck_id: str, number: int) -> DeckVersion:
        name = _version_file(number)
        path = self.root / deck_id / name
        try:
            version = version_from_dict(json.loads(path.read_text()))
            if (version.deck_id, version.number) != (deck_id, number):
                raise ValueError("it does not match its file name")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise DamagedVersion(name, f"{type(error).__name__}: {error}") from error
        return version

    def _write_version(self, version: DeckVersion) -> None:
        folder = self.root / version.deck_id
        payload = {"schema": SCHEMA, **version.to_dict()}
        try:
            _write_json(folder / _version_file(version.number), payload, replace=False)
        except FileExistsError as error:
            raise StaleBaseVersion(version.deck_id, version.number - 1) from error

    def _listing(self, deck_id: str, entry: Mapping[str, Any]) -> DeckListing:
        numbers = self._numbers(deck_id)
        damaged: list[str] = []
        for number in reversed(numbers):
            try:
                version = self._read_version(deck_id, number)
            except DamagedVersion as error:
                damaged.append(error.file)
                continue
            return DeckListing(
                id=deck_id,
                name=entry["name"],
                commanders=_commander_label(version.deck),
                latest_version=numbers[-1],
                updated_at=version.created_at,
                damaged=tuple(sorted(damaged)),
            )
        return DeckListing(
            id=deck_id,
            name=entry["name"],
            commanders=NO_READABLE_VERSION,
            latest_version=numbers[-1] if numbers else None,
            updated_at=None,
            damaged=tuple(sorted(damaged)),
        )
