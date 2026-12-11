"""Card data from Scryfall, saved locally so each card is fetched once."""
from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Mapping

from cedh_brain.fetch import USER_AGENT, fetch as default_fetch, retry_delay
from cedh_brain.snapshot import front_face

SCRYFALD_NAMED = "https://api.scryfall.com/cards/named?exact="
SCRYFALL_COLLECTION = "https://api.scryfall.com/cards/collection"
COLLECTION_LIMIT = 75
MIN_SECONDS_BETWEEN_REQUESTS = 0.25
RATE_LIMIT_FALLBACK_SECONDS = 60.0

Fetcher = Callable[[str, dict[str, str], bytes | None], bytes]


@dataclass(frozen=True)
class CardData:
    name: str
    mana_cost: str
    cmc: float
    type_line: str
    oracle_text: str
    color_identity: tuple[str, ...]
    legalities: Mapping[str, str]
    image_uri: str | None
    scryfall_uri: str | None = None
    produced_mana: tuple[str, ...] = ()
    layout: str = ""
    front_type_line: str = ""
    front_mana_cost: str = ""

    @property
    def is_land(self) -> bool:
        """True when the front face's type words before the dash include Land."""
        front, _, _ = self.front_type_line.partition("—")
        return "Land" in front.split()

    @property
    def back_is_land(self) -> bool:
        """True for a modal double-faced card whose back face is a land."""
        _, _, back = self.type_line.partition(" // ")
        return self.layout == "modal_dfc" and "Land" in back.partition("—")[0].split()

    @classmethod
    def from_scryfall(cls, data: dict) -> "CardData":
        mana_cost, front_type_line, oracle_text, image_uri = _face_fields(data)
        return cls(
            name=data["name"],
            mana_cost=mana_cost,
            cmc=data.get("cmc", 0),
            type_line=data.get("type_line", ""),
            oracle_text=oracle_text,
            color_identity=tuple(data.get("color_identity", ())),
            legalities=dict(data.get("legalities", {})),
            image_uri=image_uri,
            scryfall_uri=data.get("scryfall_uri"),
            produced_mana=_produced_mana(data),
            layout=data.get("layout", ""),
            front_type_line=front_type_line,
            front_mana_cost=mana_cost,
        )


def _produced_mana(data: dict) -> tuple[str, ...]:
    """Every color any face of the card can produce, card order first."""
    values: list[str] = []
    for source in [data, *(data.get("card_faces") or ())]:
        for color in source.get("produced_mana") or ():
            if color not in values:
                values.append(color)
    return tuple(values)


def _image_uri(face: dict | None, data: dict) -> str | None:
    uris = (face.get("image_uris") if face else None) or data.get("image_uris") or {}
    return uris.get("normal")


def _face_fields(data: dict) -> tuple[str, str, str, str | None]:
    """Front-face cost and type, all faces' oracle text, and the image."""
    faces = data.get("card_faces") or ()
    if not faces:
        return (
            data.get("mana_cost") or "",
            data.get("type_line") or "",
            data.get("oracle_text") or "",
            _image_uri(None, data),
        )
    first = faces[0]
    oracle_text = "\n".join(face.get("oracle_text") or "" for face in faces)
    return first.get("mana_cost") or "", first.get("type_line") or "", oracle_text, _image_uri(first, data)


def _cache_path(cache_dir: Path, name: str) -> Path:
    digest = hashlib.sha256(name.encode()).hexdigest()
    return cache_dir / f"{digest}.json"


RULINGS_FOLDER = "rulings"


@dataclass(frozen=True)
class Ruling:
    """One Scryfall ruling; published_at is None when the saved copy carries no date."""

    source: str | None
    published_at: str | None
    comment: str


@dataclass(frozen=True)
class RulingsRecord:
    rulings: tuple[Ruling, ...]
    retrieved_at: str


def _ruling(item) -> Ruling:
    if not isinstance(item, dict) or not isinstance(item.get("comment"), str):
        raise TypeError("a ruling needs a text comment")
    return Ruling(source=item.get("source"), published_at=item.get("published_at"), comment=item["comment"])


def _check_rulings_record(record) -> None:
    if not isinstance(record, dict) or not isinstance(record.get("rulings"), list):
        raise TypeError("a rulings record needs a rulings list")
    for item in record["rulings"]:
        _ruling(item)


class CardDataError(Exception):
    """Card data could not be read: a damaged cache record or a failed Scryfall request."""


# URLError and HTTPError are OSErrors; JSONDecodeError and UnicodeDecodeError are ValueErrors;
# valid JSON of the wrong shape raises KeyError, TypeError or AttributeError; a truncated
# response raises an http.client.HTTPException such as IncompleteRead.
_DAMAGED = (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException)


def _detail(error: Exception) -> str:
    return str(error) if isinstance(error, OSError) else f"{type(error).__name__}: {error}"


def _check_record(record) -> None:
    """Raise when a record is not a usable card record, so a damaged one is never cached or used."""
    if not isinstance(record, dict):
        raise TypeError("a card record must be a JSON object")
    if record["found"]:
        CardData.from_scryfall(record["card"])


def _announce(message: str) -> None:
    print(message, file=sys.stderr)


class CardStore:
    def __init__(
        self,
        cache_dir: Path,
        fetch: Fetcher = default_fetch,
        wait: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        notify: Callable[[str], None] = _announce,
    ) -> None:
        self.cache_dir = cache_dir
        self.fetch = fetch
        self.wait = wait
        self.clock = clock
        self.notify = notify
        self._last_request: float | None = None
        self._on_disk: dict[str, dict] = {}

    @staticmethod
    def _load(path: Path) -> dict | None:
        """The record in a cache file, or None when the file is missing or unusable."""
        try:
            record = json.loads(path.read_text())
            _check_record(record)
            record["retrieved_at"]
        except _DAMAGED:
            return None
        return record

    def _read(self, name: str) -> dict | None:
        """The saved record, or None when there is none or it is unusable (a fresh fetch replaces it)."""
        if name in self._on_disk:
            return self._on_disk[name]
        record = self._load(_cache_path(self.cache_dir, name))
        if record is not None:
            self._on_disk[name] = record
        return record

    def known_names(self) -> list[str]:
        """The front face of every usable card in the cache, read from disk; nothing is fetched."""
        if not self.cache_dir.is_dir():
            return []
        names = set()
        for path in self.cache_dir.glob("*.json"):
            record = self._load(path)
            if record is not None and record["found"]:
                names.add(front_face(record["card"]["name"]))
        return sorted(names)

    def _paced_fetch(self, url: str, headers: dict[str, str], body: bytes | None = None) -> bytes:
        """One request, no sooner than MIN_SECONDS_BETWEEN_REQUESTS after the previous one."""
        if self._last_request is not None:
            remaining = MIN_SECONDS_BETWEEN_REQUESTS - (self.clock() - self._last_request)
            if remaining > 0:
                self.wait(remaining)
        self._last_request = self.clock()
        return self.fetch(url, headers, body)

    @staticmethod
    def _rate_limit_seconds(error: urllib.error.HTTPError) -> float:
        """What Scryfall asked for in Retry-After, 60 s when it said nothing usable, at most five minutes."""
        return retry_delay(error.headers, RATE_LIMIT_FALLBACK_SECONDS, floor=0)

    def _fetch(self, url: str, headers: dict[str, str], body: bytes | None = None) -> bytes:
        """Honour Scryfall's Retry-After once; a second rate limit stops with the time to wait."""
        try:
            return self._paced_fetch(url, headers, body)
        except urllib.error.HTTPError as error:
            if error.code != 429:
                raise
            seconds = self._rate_limit_seconds(error)
            self.notify(f"Scryfall asked us to wait {seconds:g} seconds; waiting")
            self.wait(seconds)
        try:
            return self._paced_fetch(url, headers, body)
        except urllib.error.HTTPError as error:
            if error.code != 429:
                raise
            seconds = self._rate_limit_seconds(error)
            raise CardDataError(f"Scryfall is rate-limiting requests; try again after {seconds:g} seconds") from error

    def _request(self, name: str) -> dict:
        url = SCRYFALD_NAMED + urllib.parse.quote(name)
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        try:
            record = {"name": name, "found": True, "card": json.loads(self._fetch(url, headers))}
            _check_record(record)
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            record = {"name": name, "found": False, "card": None}
        return record

    def _save(self, name: str, record: dict) -> None:
        self._write(_cache_path(self.cache_dir, name), record)

    @staticmethod
    def _write(path: Path, record: dict) -> None:
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(record))
            temporary.replace(path)
        except OSError as error:
            with contextlib.suppress(OSError):
                temporary.unlink()
            raise CardDataError(f"card cache file {path} cannot be written: {_detail(error)}") from error

    def _download(self, name: str) -> dict:
        try:
            record = self._request(name)
        except _DAMAGED as error:
            raise CardDataError(f"Scryfall request for {name} failed: {_detail(error)}") from error
        record["retrieved_at"] = datetime.now(timezone.utc).isoformat()
        self._save(name, record)
        self._on_disk[name] = record
        return record

    def get(self, name: str) -> CardData | None:
        record = self._read(name) or self._download(name)
        return CardData.from_scryfall(record["card"]) if record["found"] else None

    def get_many(self, names: Iterable[str]) -> dict[str, CardData | None]:
        """Every distinct name's card, or None; only names not cached are asked of Scryfall, 75 per request."""
        distinct = list(dict.fromkeys(names))
        records = {name: self._read(name) for name in distinct}
        unknown = [name for name in distinct if records[name] is None]
        by_face: dict[str, list[str]] = {}
        for name in unknown:
            by_face.setdefault(front_face(name).casefold(), []).append(name)
        faces = list(by_face)
        for start in range(0, len(faces), COLLECTION_LIMIT):
            chunk = {face: by_face[face] for face in faces[start : start + COLLECTION_LIMIT]}
            records.update(self._download_collection(chunk))
        return {name: CardData.from_scryfall(records[name]["card"]) if records[name]["found"] else None for name in distinct}

    def _collection_records(self, chunk: dict[str, list[str]]) -> dict[str, dict]:
        """One POST for these front faces (each with the names asking for it): a record per answered name."""
        body = json.dumps({"identifiers": [{"name": front_face(names[0])} for names in chunk.values()]}).encode()
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json", "Content-Type": "application/json"}
        answer = json.loads(self._fetch(SCRYFALL_COLLECTION, headers, body))
        data, not_found = answer["data"], answer["not_found"]
        if not isinstance(data, list) or not isinstance(not_found, list):
            raise TypeError("a collection answer needs a data list and a not_found list")
        cards = {front_face(card["name"]).casefold(): card for card in reversed(data)}
        missing = {front_face(item["name"]).casefold() for item in not_found}
        records: dict[str, dict] = {}
        for face, names in chunk.items():
            if face in cards or face in missing:
                card = cards.get(face)
                for name in names:
                    records[name] = {"name": name, "found": card is not None, "card": card}
                    _check_record(records[name])
        return records

    def _download_collection(self, chunk: dict[str, list[str]]) -> dict[str, dict]:
        names = [name for names in chunk.values() for name in names]
        try:
            records = self._collection_records(chunk)
        except _DAMAGED as error:
            asked = names[0] if len(names) == 1 else f"{len(names)} cards"
            raise CardDataError(f"Scryfall request for {asked} failed: {_detail(error)}") from error
        retrieved_at = datetime.now(timezone.utc).isoformat()
        for name, record in records.items():
            record["retrieved_at"] = retrieved_at
            self._save(name, record)
            self._on_disk[name] = record
        for name in names:
            if name not in records:
                records[name] = self._download(name)
        return records

    def retrieved_at(self, name: str) -> str | None:
        record = self._read(name)
        return record["retrieved_at"] if record else None

    def _rulings_path(self, name: str) -> Path:
        return _cache_path(self.cache_dir / RULINGS_FOLDER, name)

    def _read_rulings(self, name: str) -> dict | None:
        """The saved rulings record, or None when there is none or it is unusable (a fresh fetch replaces it)."""
        path = self._rulings_path(name)
        if not path.exists():
            return None
        try:
            record = json.loads(path.read_text())
            _check_rulings_record(record)
            record["retrieved_at"]
        except _DAMAGED:
            return None
        return record

    def _download_rulings(self, name: str) -> dict:
        card = self._read(name) or self._download(name)
        if not card["found"]:
            raise CardDataError(f"{name} is not a Scryfall card, so it has no rulings")
        uri = card["card"].get("rulings_uri")
        if not uri:
            raise CardDataError(f"the card data for {name} has no rulings link")
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        try:
            payload = json.loads(self._fetch(uri, headers))
            record = {"name": name, "rulings": payload.get("data")}
            _check_rulings_record(record)
        except _DAMAGED as error:
            raise CardDataError(f"Scryfall request for the rulings of {name} failed: {_detail(error)}") from error
        record["retrieved_at"] = datetime.now(timezone.utc).isoformat()
        self._write(self._rulings_path(name), record)
        return record

    def rulings(self, name: str, refresh: bool = False) -> RulingsRecord:
        """A card's Scryfall rulings with the time they were saved; read from disk unless refresh is asked."""
        record = None if refresh else self._read_rulings(name)
        if record is None:
            record = self._download_rulings(name)
        return RulingsRecord(
            rulings=tuple(_ruling(item) for item in record["rulings"]),
            retrieved_at=record["retrieved_at"],
        )

    def refresh(self, name: str) -> None:
        _cache_path(self.cache_dir, name).unlink(missing_ok=True)
        self._on_disk.pop(name, None)
        self._download(name)
