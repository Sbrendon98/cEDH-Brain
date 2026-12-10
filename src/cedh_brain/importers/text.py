"""Read a decklist saved as text: one card per line."""
from __future__ import annotations

import re
from dataclasses import replace

from cedh_brain.deck import CardEntry, Deck

MAIN_GROUPS = {"main", "mainboard", "deck"}

_QUANTITY = re.compile(r"^(?:(\d+)x?)?\s*(.+?)$")
_SET = re.compile(r"\s*\(([A-Z0-9]{3,6})\)(?:\s+(\d+))?$")
_TAGS = re.compile(r"\s*\[([^\]]*)\]$")


def _split_tags(line: str) -> tuple[str, tuple[str, ...]]:
    match = _TAGS.search(line)
    if not match:
        return line, ()
    tags = tuple(tag.strip() for tag in match.group(1).split(",") if tag.strip())
    return line[: match.start()], tags


def _split_set(line: str) -> tuple[str, str | None, str | None]:
    match = _SET.search(line)
    if not match:
        return line, None, None
    return line[: match.start()], match.group(1), match.group(2)


def parse_line(line: str) -> CardEntry | None:
    """Parse one card line. Return None when the line has no card name."""
    line, tags = _split_tags(line)
    line, set_code, collector = _split_set(line)
    match = _QUANTITY.match(line)
    if not match or not match.group(2):
        return None
    quantity, name = match.groups()
    return CardEntry(name.strip(), int(quantity) if quantity else 1, "main", collector, set_code, tags)


def _board_for(group: str) -> str:
    """Name the board a group places its cards on."""
    if "commander" in group:
        return "commander"
    if group in MAIN_GROUPS:
        return "main"
    return group


def _board_sections(text: str):
    """Yield each card line with the section it sits in."""
    group = "main"
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("//"):
            group = line[2:].strip().lower() or "main"
            continue
        yield line, group


def _placed_entries(text: str) -> list[tuple[CardEntry, str]]:
    placed: list[tuple[CardEntry, str]] = []
    for line, group in _board_sections(text):
        entry = parse_line(line)
        if entry is not None:
            placed.append((replace(entry, board=_board_for(group)), group))
    return placed


def _split_places(placed: list[tuple[CardEntry, str]]):
    commanders = tuple(entry for entry, place in placed if "commander" in place)
    cards = tuple(entry for entry, place in placed if place in MAIN_GROUPS)
    extra: dict[str, list[CardEntry]] = {}
    for entry, place in placed:
        if place not in MAIN_GROUPS and "commander" not in place:
            extra.setdefault(place, []).append(entry)
    return commanders, cards, extra


def parse_decklist(text: str, *, source_url: str | None = None) -> Deck:
    commanders, cards, extra = _split_places(_placed_entries(text))
    return Deck(
        commanders=commanders,
        cards=cards,
        source_url=source_url,
        importer="text",
        extra_boards={name: tuple(entries) for name, entries in extra.items()},
    )
