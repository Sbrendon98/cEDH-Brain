"""Load a deck from an EDHTop16 tournament decklist page."""
from __future__ import annotations

import http.client
import json
import urllib.error

from cedh_brain.cards.store import Fetcher
from cedh_brain.deck import CardEntry, Deck
from cedh_brain.fetch import USER_AGENT
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.importers.spellbook import ImportFailed

_ITEMS_MARKER = '"decklistItems":'
_COMMANDER_MARKER = '"commander":'


def _string_index(html: str, marker: str) -> int | None:
    start = html.find(marker)
    if start < 0:
        return None
    index = start + len(marker)
    while index < len(html) and html[index].isspace():
        index += 1
    return index


def _string_state(char: str, escaped: bool) -> tuple[bool, bool]:
    """After one character inside a JSON string: (still inside the string, next character escaped)."""
    if escaped:
        return True, False
    if char == "\\":
        return True, True
    return char != '"', False


def _matching_json(html: str, start: int, open_char: str, close_char: str) -> str | None:
    """The JSON value from an opening bracket to its match, quotes understood."""
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(html)):
        char = html[index]
        if in_string:
            in_string, escaped = _string_state(char, escaped)
        elif char == '"':
            in_string = True
        elif char == open_char:
            depth += 1
        elif char == close_char:
            depth -= 1
            if depth == 0:
                return html[start : index + 1]
    return None


def _page_value(html: str, marker: str, open_char: str) -> dict | list | None:
    """One JSON value from the page data, or None when the page lacks it."""
    start = _string_index(html, marker)
    if start is None or html[start : start + 1] != open_char:
        return None
    text = _matching_json(html, start, open_char, "]" if open_char == "[" else "}")
    if text is None:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _card_name(item: dict) -> str | None:
    card = item.get("card")
    return card.get("name") if isinstance(card, dict) else None


def _commander_names(html: str) -> tuple[str, ...]:
    commander = _page_value(html, _COMMANDER_MARKER, "{")
    if not isinstance(commander, dict):
        return ()
    names = [card.get("name") for card in commander.get("cards") or ()]
    if not any(names):
        names = [commander.get("name")]
    return tuple(name for name in names if name)


def parse_decklist_page(html: str, url: str) -> Deck:
    items = _page_value(html, _ITEMS_MARKER, "[")
    if not isinstance(items, list):
        raise ImportFailed(f"EDHTop16 page {url} holds no decklist.")
    names = _commander_names(html)
    if not names:
        raise ImportFailed(f"EDHTop16 page {url} names no commander.")
    cards = tuple(_entry(item, url) for item in items)
    commanders = tuple(CardEntry(name, 1, "commander", tags=None) for name in names)
    total = sum(entry.quantity for entry in cards) + len(commanders)
    warnings = ()
    if total != 100:
        warnings = (f"EDHTop16 list has {total} cards, expected 100",)
    return Deck(commanders=commanders, cards=cards, source_url=url, importer="edhtop16", warnings=warnings)


def _entry(item: dict, url: str) -> CardEntry:
    name = _card_name(item) if isinstance(item, dict) else None
    if not name:
        raise ImportFailed(f"EDHTop16 page {url} holds a decklist item without a card name.")
    return CardEntry(name, item.get("count", 1), "main", tags=None)


def import_decklist_page(url: str, fetch: Fetcher = default_fetch) -> Deck:
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}
    try:
        body = fetch(url, headers)
    except urllib.error.HTTPError as error:
        raise ImportFailed(f"EDHTop16 could not load {url}: the site answered {error.code}.") from error
    except urllib.error.URLError as error:
        raise ImportFailed(f"EDHTop16 could not load {url}: {error.reason}.") from error
    except (OSError, http.client.HTTPException) as error:
        raise ImportFailed(f"EDHTop16 could not load {url}: {error}") from error
    try:
        html = body.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ImportFailed(f"EDHTop16 did not return readable HTML for {url}.") from error
    return parse_decklist_page(html, url)
