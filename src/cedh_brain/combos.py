"""Combos from Commander Spellbook, cached on disk, and a comparison of two decks."""
from __future__ import annotations

import hashlib
import http.client
import json
import time
import urllib.error
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from cedh_brain.cards.store import Fetcher
from cedh_brain.deck import CardEntry, Deck
from cedh_brain.fetch import USER_AGENT, retry_delay
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.importers.spellbook import ImportFailed

COMBOS_URL = "https://backend.commanderspellbook.com/find-my-combos"
SOURCE = "Commander Spellbook"
CREDIT = "Combos from Commander Spellbook"
UNEXPECTED = "unexpected Commander Spellbook response"
RETRY_FALLBACK_SECONDS = 1.0


class UnexpectedComboResponse(ValueError):
    """Commander Spellbook answered with something other than a find-my-combos result."""


def wait(seconds: float) -> None:
    """Pause after a rate limit; tests replace this so nothing sleeps."""
    time.sleep(seconds)


@dataclass(frozen=True)
class Combo:
    id: str
    cards: tuple[str, ...]
    templates: tuple[str, ...] = ()
    produces: tuple[str, ...] = ()
    steps: str = ""
    prerequisites: str = ""
    mana_needed: str | None = None
    mana_value_needed: int | None = None
    bracket_tag: str | None = None
    popularity: int | None = None
    status: str = ""
    identity: str = ""


@dataclass(frozen=True)
class ComboReport:
    included: tuple[Combo, ...]
    almost_included: tuple[Combo, ...]
    retrieved_at: str
    source: str = SOURCE


@dataclass(frozen=True)
class ComboComparison:
    both: tuple[str, ...]
    only_first: tuple[str, ...]
    only_second: tuple[str, ...]
    by_id: Mapping[str, Combo] = field(default_factory=dict)


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _optional_text(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_int(value) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _nested_name(item: dict, key: str) -> str:
    inner = item.get(key) or {}
    return _text(inner.get("name")) if isinstance(inner, dict) else ""


def _names(items, key: str) -> tuple[str, ...]:
    return tuple(_nested_name(item, key) for item in items or () if isinstance(item, dict))


def _combo(variant: dict) -> Combo:
    easy = _text(variant.get("easyPrerequisites")).strip()
    notable = _text(variant.get("notablePrerequisites")).strip()
    return Combo(
        id=_text(variant.get("id")),
        cards=_names(variant.get("uses"), "card"),
        templates=_names(variant.get("requires"), "template"),
        produces=_names(variant.get("produces"), "feature"),
        steps=_text(variant.get("description")),
        prerequisites="\n".join(part for part in (easy, notable) if part),
        mana_needed=_optional_text(variant.get("manaNeeded")),
        mana_value_needed=_optional_int(variant.get("manaValueNeeded")),
        bracket_tag=_optional_text(variant.get("bracketTag")),
        popularity=_optional_int(variant.get("popularity")),
        status=_text(variant.get("status")),
        identity=_text(variant.get("identity")),
    )


def _variants(value) -> tuple[dict, ...]:
    return tuple(item for item in value if isinstance(item, dict)) if isinstance(value, list) else ()


def parse_combos(payload: dict, retrieved_at: str) -> ComboReport:
    """Read one saved find-my-combos response; missing optional fields stay empty."""
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, dict):
        raise UnexpectedComboResponse(UNEXPECTED)
    return ComboReport(
        included=tuple(_combo(variant) for variant in _variants(results.get("included"))),
        almost_included=tuple(_combo(variant) for variant in _variants(results.get("almostIncluded"))),
        retrieved_at=retrieved_at,
    )


def _quantities(entries: tuple[CardEntry, ...]) -> list[tuple[str, int]]:
    totals: dict[str, int] = {}
    for entry in entries:
        totals[entry.name] = totals.get(entry.name, 0) + entry.quantity
    return list(totals.items())


def _request_body(deck: Deck) -> dict:
    commanders = _quantities(deck.commanders)
    commander_names = {name for name, _ in commanders}
    return {
        "commanders": [{"card": name, "quantity": quantity} for name, quantity in commanders],
        "main": [
            {"card": name, "quantity": quantity}
            for name, quantity in _quantities(deck.cards)
            if name not in commander_names
        ],
    }


def _cache_path(cache_dir: Path, deck: Deck) -> Path:
    body = _request_body(deck)
    key = {
        "commanders": [[item["card"], item["quantity"]] for item in body["commanders"]],
        "main": sorted([item["card"], item["quantity"]] for item in body["main"]),
    }
    digest = hashlib.sha256(json.dumps(key).encode()).hexdigest()
    return Path(cache_dir) / f"find-my-combos-{digest}.json"


def _read_cache(path: Path) -> ComboReport | None:
    try:
        saved = json.loads(path.read_text())
        return parse_combos(saved["payload"], saved["retrieved_at"])
    except (OSError, KeyError, TypeError, ValueError, UnicodeDecodeError):
        return None


def _write_cache(path: Path, payload: dict, retrieved_at: str) -> None:
    """Write through a temporary file; a cache that cannot be written is not an error."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps({"retrieved_at": retrieved_at, "payload": payload}))
        temporary.replace(path)
    except OSError:
        pass


def _post(fetch: Fetcher, body: dict) -> dict:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json", "Content-Type": "application/json"}
    data = json.dumps(body).encode()
    try:
        payload = json.loads(_fetch_once_retrying(fetch, headers, data))
    except urllib.error.HTTPError as error:
        raise ImportFailed(f"Commander Spellbook could not load combos: the site answered {error.code}.") from error
    except urllib.error.URLError as error:
        raise ImportFailed(f"Commander Spellbook could not load combos: {error.reason}.") from error
    except (OSError, http.client.HTTPException) as error:
        raise ImportFailed(f"Commander Spellbook could not load combos: {error}") from error
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ImportFailed("Commander Spellbook did not return JSON for the combos.") from error
    if not isinstance(payload, dict):
        raise UnexpectedComboResponse(UNEXPECTED)
    return payload


def _fetch_once_retrying(fetch: Fetcher, headers: dict[str, str], data: bytes) -> bytes:
    try:
        return fetch(COMBOS_URL, headers, data)
    except urllib.error.HTTPError as error:
        if error.code != 429:
            raise
        wait(retry_delay(error.headers, RETRY_FALLBACK_SECONDS))
        return fetch(COMBOS_URL, headers, data)


def find_combos(
    deck: Deck, cache_dir: Path, fetch: Fetcher = default_fetch, refresh: bool = False
) -> ComboReport:
    """The deck's combos from one cached request, or a fresh one when asked."""
    path = _cache_path(cache_dir, deck)
    if not refresh:
        cached = _read_cache(path)
        if cached is not None:
            return cached
    payload = _post(fetch, _request_body(deck))
    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report = parse_combos(payload, retrieved_at)
    _write_cache(path, payload, retrieved_at)
    return report


NO_COMMANDER = (
    "no commander was found in the deck list (put it under a Commander heading or on its own line), "
    "so Commander Spellbook was not asked"
)


def load_combos(
    deck: Deck, cache_dir: Path, fetch: Fetcher = default_fetch, refresh: bool = False
) -> tuple[ComboReport | None, str | None]:
    """The deck's combos, or None with the reason: no commander to ask for, or Commander Spellbook failed."""
    if not deck.commanders:
        return None, NO_COMMANDER
    try:
        return find_combos(deck, cache_dir, fetch, refresh), None
    except (ImportFailed, UnexpectedComboResponse) as error:
        return None, str(error)


def compare_combos(first: ComboReport, second: ComboReport) -> ComboComparison:
    """Combo ids held by both decks, and by only one of them; every combo by id."""
    first_ids = [combo.id for combo in first.included]
    second_ids = [combo.id for combo in second.included]
    shared = set(first_ids) & set(second_ids)
    by_id = {combo.id: combo for combo in (*second.included, *first.included)}
    return ComboComparison(
        both=tuple(combo_id for combo_id in first_ids if combo_id in shared),
        only_first=tuple(combo_id for combo_id in first_ids if combo_id not in shared),
        only_second=tuple(combo_id for combo_id in second_ids if combo_id not in set(first_ids)),
        by_id=by_id,
    )
