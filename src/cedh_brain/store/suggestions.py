"""Suggestions for a saved deck: proposed swaps, cuts and adds, kept until they are applied or dismissed.

Layout under the suggestions folder: one folder per deck holding ``s0001.json``, ``s0002.json``, ... Each
suggestion is written whole and replaced in place under the per-deck ``.lock``, so a concurrent create cannot
lose a suggestion and two writers cannot both apply the same pending one. A damaged suggestion file is named
and skipped by listings. Applying goes through the deck store: the swapped deck is saved as a new version
whose note carries the suggestion id, and the suggestion is marked applied with that version number. A
suggestion never edits a deck by itself: creating one changes nothing.
"""
from __future__ import annotations

import contextlib
import dataclasses
import fcntl
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

from cedh_brain import config
from cedh_brain.cards.store import CardStore
from cedh_brain.deck import Deck
from cedh_brain.edit import DeckEditError, EditResult, add_card, remove_card, swap
from cedh_brain.snapshot import front_face
from cedh_brain.store.codec import count_field, optional_text_field, text_field
from cedh_brain.store.decks import DeckStore, _clean, _utc_now, _write_json

SCHEMA = 1
LOCK = ".lock"
PENDING = "pending"
APPLIED = "applied"
DISMISSED = "dismissed"
STALE = "stale"
STATUSES = (PENDING, APPLIED, DISMISSED, STALE)
_SUGGESTION_FILE = re.compile(r"^s(\d{4,})\.json$")
_SUGGESTION_ID = re.compile(r"^s\d{4,}$")


class SuggestionStoreError(Exception):
    """A suggestion could not be read or written; the message says where and why."""


class UnknownSuggestion(SuggestionStoreError):
    """No suggestion is stored under the id given, or the id is not one of this store's."""


class DamagedSuggestion(SuggestionStoreError):
    """A suggestion file exists but cannot be read as a suggestion."""


class NotPendingSuggestion(SuggestionStoreError):
    """The suggestion is no longer pending, so it cannot be applied or dismissed again."""


class StaleSuggestion(SuggestionStoreError):
    """The deck moved on and the suggested change no longer makes sense; the suggestion was marked stale."""


@dataclass(frozen=True)
class Suggestion:
    id: str
    deck_id: str
    base_version: int
    card_out: str | None
    card_in: str | None
    reason: str
    author: str
    created_at: str
    status: str
    note: str | None = None
    applied_version: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "deck_id": self.deck_id,
            "base_version": self.base_version,
            "card_out": self.card_out,
            "card_in": self.card_in,
            "reason": self.reason,
            "author": self.author,
            "created_at": self.created_at,
            "status": self.status,
            "note": self.note,
            "applied_version": self.applied_version,
        }


@dataclass(frozen=True)
class SuggestionListing:
    suggestions: tuple[Suggestion, ...]
    damaged: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"suggestions": [item.to_dict() for item in self.suggestions], "damaged": list(self.damaged)}


def suggestion_from_dict(data: Mapping[str, Any]) -> Suggestion:
    if data["schema"] != SCHEMA:
        raise ValueError(f"unsupported schema {data['schema']!r}")
    status = data["status"]
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    applied_version = data["applied_version"]
    if (status == APPLIED) != (applied_version is not None):
        raise ValueError("an applied suggestion must name the version it created; no other status has one")
    if applied_version is not None:
        applied_version = count_field(data, "applied_version")
    return Suggestion(
        id=text_field(data, "id"),
        deck_id=text_field(data, "deck_id"),
        base_version=count_field(data, "base_version"),
        card_out=optional_text_field(data, "card_out"),
        card_in=optional_text_field(data, "card_in"),
        reason=text_field(data, "reason"),
        author=text_field(data, "author"),
        created_at=text_field(data, "created_at"),
        status=status,
        note=optional_text_field(data, "note"),
        applied_version=applied_version,
    )


class SuggestionStore:
    def __init__(self, root: Path | None = None, *, decks: DeckStore | None = None, clock: Callable[[], str] = _utc_now):
        self.root = config.suggestions_dir() if root is None else root
        self._decks = decks if decks is not None else DeckStore()
        self._clock = clock

    # --- reading -----------------------------------------------------------------------------

    def get(self, deck_id: str, suggestion_id: str) -> Suggestion:
        self._decks.get(deck_id)
        return self._read(deck_id, suggestion_id)

    def list_suggestions(self, deck_id: str, status: str | None = None) -> SuggestionListing:
        """The deck's suggestions, oldest first, optionally only one status; damaged files are named and skipped."""
        self._decks.get(deck_id)
        if status is not None and status not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        folder = self.root / deck_id
        if not folder.is_dir():
            return SuggestionListing((), ())
        found: list[Suggestion] = []
        damaged: list[str] = []
        for path in sorted(folder.iterdir()):
            suggestion = self._listed(deck_id, path, damaged)
            if suggestion is not None and (status is None or suggestion.status == status):
                found.append(suggestion)
        return SuggestionListing(tuple(found), tuple(damaged))

    def _listed(self, deck_id: str, path: Path, damaged: list[str]) -> Suggestion | None:
        """One listing entry, or None when the file is not a suggestion or is damaged."""
        match = _SUGGESTION_FILE.match(path.name)
        if not match:
            return None
        try:
            suggestion = suggestion_from_dict(json.loads(path.read_text()))
            if (suggestion.deck_id, suggestion.id) != (deck_id, _id_from_file(match)):
                raise ValueError("it does not match its file name")
        except (OSError, ValueError, KeyError, TypeError):
            damaged.append(path.name)
            return None
        return suggestion

    # --- lifecycle ---------------------------------------------------------------------------

    def create(
        self, deck_id: str, base_version: int, card_out: str | None, card_in: str | None, *, reason: str, author: str
    ) -> Suggestion:
        """Store a pending suggestion. It changes nothing about the deck: applying it is a separate step."""
        out = _card(card_out)
        incoming = _card(card_in)
        reason = _clean(reason, "a suggestion needs a reason")
        author = _clean(author, "a suggestion needs an author")
        if out is None and incoming is None:
            raise ValueError("a suggestion needs a card to take out or a card to put in")
        if out is not None and incoming is not None and _same_card(out, incoming):
            raise ValueError(f"a suggestion cannot swap {out} for itself")
        if not isinstance(base_version, int) or isinstance(base_version, bool):
            raise ValueError("base_version must be a whole number")
        self._decks.get(deck_id)
        self._decks.load(deck_id, base_version)
        with self._deck_lock(deck_id):
            number = self._next_number(deck_id)
            suggestion = Suggestion(
                id=f"s{number:04d}",
                deck_id=deck_id,
                base_version=base_version,
                card_out=out,
                card_in=incoming,
                reason=reason,
                author=author,
                created_at=self._clock(),
                status=PENDING,
            )
            self._write(suggestion)
        return suggestion

    def apply(self, deck_id: str, suggestion_id: str, cards: CardStore) -> Suggestion:
        """Save the swapped deck as a new version through the deck store, then mark the suggestion applied."""
        with self._deck_lock(deck_id):
            suggestion = self._recover(deck_id, suggestion_id)
            if suggestion.status != PENDING:
                raise _not_pending(suggestion, "applied")
            latest = self._decks.load(deck_id)
            try:
                result = self._edit(latest.deck, suggestion, cards)
            except DeckEditError as error:
                raise self._stale(suggestion, str(error)) from error
            version = self._decks.save_version(
                deck_id, result.deck, note=self._note(suggestion, latest.number), base_version=latest.number, legal=result.legal
            )
            return self._record(suggestion, status=APPLIED, applied_version=version.number)

    def dismiss(self, deck_id: str, suggestion_id: str, *, note: str | None = None) -> Suggestion:
        with self._deck_lock(deck_id):
            suggestion = self._recover(deck_id, suggestion_id)
            if suggestion.status != PENDING:
                raise _not_pending(suggestion, "dismissed")
            text = None if note is None else " ".join(note.split()) or None
            return self._record(suggestion, status=DISMISSED, note=text)

    # --- applying ----------------------------------------------------------------------------

    def _recover(self, deck_id: str, suggestion_id: str) -> Suggestion:
        """A crash between the saved version and the applied status is finished here instead of applied twice."""
        suggestion = self._read(deck_id, suggestion_id)
        if suggestion.status == PENDING:
            applied = self._applied_version(deck_id, suggestion_id)
            if applied is not None:
                return self._record(suggestion, status=APPLIED, applied_version=applied)
        return suggestion

    def _applied_version(self, deck_id: str, suggestion_id: str) -> int | None:
        marker = f"applies suggestion {suggestion_id}"
        for version in self._decks.history(deck_id).versions:
            if version.note == marker or version.note.startswith(marker + " "):
                return version.number
        return None

    def _note(self, suggestion: Suggestion, latest: int) -> str:
        note = f"applies suggestion {suggestion.id}"
        if suggestion.base_version != latest:
            note += f" on top of version {latest} (the suggestion was made against version {suggestion.base_version})"
        return note

    def _edit(self, deck: Deck, suggestion: Suggestion, cards: CardStore) -> EditResult:
        """A pure cut removes the card, a pure add puts one in, and either way a held card in is stale."""
        if suggestion.card_in is not None and _holds(deck, suggestion.card_in):
            raise DeckEditError(f"{suggestion.card_in} is already in the deck.")
        if suggestion.card_out is None:
            return add_card(deck, cards, suggestion.card_in)
        if suggestion.card_in is None:
            return remove_card(deck, cards, suggestion.card_out)
        return swap(deck, cards, suggestion.card_out, suggestion.card_in)

    def _stale(self, suggestion: Suggestion, reason: str) -> StaleSuggestion:
        self._record(suggestion, status=STALE, note=reason)
        return StaleSuggestion(f"suggestion {suggestion.id} no longer applies: {reason}")

    # --- files -------------------------------------------------------------------------------

    def _record(self, suggestion: Suggestion, **fields: Any) -> Suggestion:
        updated = dataclasses.replace(suggestion, **fields)
        self._write(updated)
        return updated

    def _write(self, suggestion: Suggestion) -> None:
        path = self.root / suggestion.deck_id / f"{suggestion.id}.json"
        _write_json(path, {"schema": SCHEMA, **suggestion.to_dict()}, replace=True)

    def _read(self, deck_id: str, suggestion_id: str) -> Suggestion:
        name = f"{suggestion_id}.json"
        path = self.root / deck_id / name
        if not _SUGGESTION_ID.match(suggestion_id) or not path.exists():
            raise UnknownSuggestion(f"deck {deck_id} has no suggestion {suggestion_id!r}")
        try:
            suggestion = suggestion_from_dict(json.loads(path.read_text()))
            if (suggestion.deck_id, suggestion.id) != (deck_id, suggestion_id):
                raise ValueError("it does not match its file name")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise DamagedSuggestion(f"suggestion file {name} is damaged and was skipped: {type(error).__name__}: {error}") from error
        return suggestion

    def _next_number(self, deck_id: str) -> int:
        folder = self.root / deck_id
        numbers = [int(match.group(1)) for path in folder.iterdir() if (match := _SUGGESTION_FILE.match(path.name))]
        return max(numbers, default=0) + 1

    @contextlib.contextmanager
    def _deck_lock(self, deck_id: str) -> Iterator[None]:
        self._decks.get(deck_id)  # an unknown or malformed id is refused before any folder is made
        folder = self.root / deck_id
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / LOCK).open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield


def _card(value: str | None) -> str | None:
    """An empty card slot stays unknown; a named card is kept on one line."""
    if value is None:
        return None
    return " ".join(value.split()) or None


def _not_pending(suggestion: Suggestion, action: str) -> NotPendingSuggestion:
    return NotPendingSuggestion(f"suggestion {suggestion.id} is {suggestion.status}, not pending; it cannot be {action}")


def _same_card(out: str, incoming: str) -> bool:
    return front_face(out).casefold() == front_face(incoming).casefold()


def _holds(deck: Deck, name: str) -> bool:
    key = front_face(name).casefold()
    boards = (deck.commanders, deck.cards, *deck.extra_boards.values())
    return any(front_face(entry.name).casefold() == key for board in boards for entry in board)


def _id_from_file(match: re.Match[str]) -> str:
    return f"s{int(match.group(1)):04d}"
