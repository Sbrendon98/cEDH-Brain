"""Card data from Scryfall, saved locally so each card is fetched once."""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping

from cedh_brain.fetch import USER_AGENT, fetch as default_fetch

SCRYFALD_NAMED = "https://api.scryfall.com/cards/named?exact="
MIN_SECONDS_BETWEEN_REQUESTS = 0.1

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


class CardDataError(Exception):
    """Card data could not be read: a damaged cache record or a failed Scryfall request."""


# URLError and HTTPError are OSErrors; JSONDecodeError and UnicodeDecodeError are ValueErrors;
# valid JSON of the wrong shape raises KeyError, TypeError or AttributeError.
_DAMAGED = (OSError, ValueError, KeyError, TypeError, AttributeError)


def _detail(error: Exception) -> str:
    return str(error) if isinstance(error, OSError) else f"{type(error).__name__}: {error}"


def _check_record(record) -> None:
    """Raise when a record is not a usable card record, so a damaged one is never cached or used."""
    if not isinstance(record, dict):
        raise TypeError("a card record must be a JSON object")
    if record["found"]:
        CardData.from_scryfall(record["card"])


class CardStore:
    def __init__(self, cache_dir: Path, fetch: Fetcher = default_fetch) -> None:
        self.cache_dir = cache_dir
        self.fetch = fetch
        self._last_request = 0.0
        self._on_disk: dict[str, dict] = {}

    def _read(self, name: str) -> dict | None:
        if name in self._on_disk:
            return self._on_disk[name]
        path = _cache_path(self.cache_dir, name)
        if not path.exists():
            return None
        try:
            record = json.loads(path.read_text())
            _check_record(record)
            record["retrieved_at"]
        except _DAMAGED as error:
            raise CardDataError(f"card cache file {path} is unusable: {_detail(error)}") from error
        self._on_disk[name] = record
        return record

    def _request(self, name: str) -> dict:
        url = SCRYFALD_NAMED + urllib.parse.quote(name)
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        wait = MIN_SECONDS_BETWEEN_REQUESTS - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()
        try:
            record = {"name": name, "found": True, "card": json.loads(self.fetch(url, headers))}
            _check_record(record)
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            record = {"name": name, "found": False, "card": None}
        return record

    def _save(self, name: str, record: dict) -> None:
        path = _cache_path(self.cache_dir, name)
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record))
        except OSError as error:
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

    def retrieved_at(self, name: str) -> str | None:
        record = self._read(name)
        return record["retrieved_at"] if record else None

    def refresh(self, name: str) -> None:
        _cache_path(self.cache_dir, name).unlink(missing_ok=True)
        self._on_disk.pop(name, None)
        self._download(name)
