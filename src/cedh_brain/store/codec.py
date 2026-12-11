"""JSON-ready views of a Deck. Every field round-trips; an absent optional value stays None (or () for tags), never empty."""
from __future__ import annotations

from typing import Any, Callable, Mapping

from cedh_brain.deck import CardEntry, Deck


def entry_to_dict(entry: CardEntry) -> dict[str, Any]:
    return {
        "name": entry.name,
        "quantity": entry.quantity,
        "board": entry.board,
        "printing": entry.printing,
        "set_code": entry.set_code,
        "tags": None if entry.tags is None else list(entry.tags),
    }


def entry_from_dict(data: Mapping[str, Any]) -> CardEntry:
    tags = data["tags"]
    return CardEntry(
        name=text_field(data, "name"),
        quantity=count_field(data, "quantity"),
        board=text_field(data, "board"),
        printing=optional_text_field(data, "printing"),
        set_code=optional_text_field(data, "set_code"),
        tags=None if tags is None else _texts(tags, "tags"),
    )


def deck_to_dict(deck: Deck) -> dict[str, Any]:
    return {
        "commanders": [entry_to_dict(entry) for entry in deck.commanders],
        "cards": [entry_to_dict(entry) for entry in deck.cards],
        "extra_boards": {board: [entry_to_dict(entry) for entry in entries] for board, entries in deck.extra_boards.items()},
        "warnings": list(deck.warnings),
        "source_url": deck.source_url,
        "importer": deck.importer,
    }


def deck_from_dict(data: Mapping[str, Any]) -> Deck:
    return Deck(
        commanders=_entries(data["commanders"]),
        cards=_entries(data["cards"]),
        source_url=optional_text_field(data, "source_url"),
        importer=optional_text_field(data, "importer"),
        extra_boards={board: _entries(entries) for board, entries in _mapping(data["extra_boards"]).items()},
        warnings=_texts(data["warnings"], "warnings"),
    )


def _entries(value: Any) -> tuple[CardEntry, ...]:
    if not isinstance(value, list):
        raise ValueError("a card list must be a list")
    return tuple(entry_from_dict(item) for item in value)


def _mapping(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("extra boards must be an object")
    return value


def text_field(data: Mapping[str, Any], key: str) -> str:
    return _field(data, key, _is_text, "text")


def count_field(data: Mapping[str, Any], key: str) -> int:
    return _field(data, key, _is_count, "a whole number")


def optional_text_field(data: Mapping[str, Any], key: str) -> str | None:
    return _field(data, key, lambda value: value is None or _is_text(value), "text or null")


def _field(data: Mapping[str, Any], key: str, valid: Callable[[Any], bool], expected: str) -> Any:
    value = data[key]
    if not valid(value):
        raise ValueError(f"{key} must be {expected}")
    return value


def _is_text(value: Any) -> bool:
    return isinstance(value, str)


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _texts(value: Any, key: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{key} must be a list of text")
    return tuple(value)
