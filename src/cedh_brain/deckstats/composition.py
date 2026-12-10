"""Card types, mana value and mana curve, exact from the card list."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from cedh_brain.cards.resolve import ResolvedDeck

_SYMBOL = re.compile(r"\{([^}]*)\}")
_TYPE_WORDS = frozenset(
    {
        "Artifact",
        "Battle",
        "Creature",
        "Enchantment",
        "Instant",
        "Land",
        "Planeswalker",
        "Sorcery",
        "Kindred",
    }
)
_ZERO_SYMBOLS = frozenset({"X", "Y", "Z"})
OVERFLOW_FROM = 7


def _symbol_value(symbol: str) -> int:
    if symbol.isdigit():
        return int(symbol)
    if symbol in _ZERO_SYMBOLS:
        return 0
    if "/" in symbol:
        left, _, _right = symbol.partition("/")
        if left.isdigit():
            return int(left)
    return 1


def mana_value(mana_cost: str) -> int:
    """Total of the mana symbols in a cost; numbers count, X/Y/Z count 0."""
    return sum(_symbol_value(symbol) for symbol in _SYMBOL.findall(mana_cost))


def card_types(type_line: str) -> tuple[str, ...]:
    """The card types in a front-face type line, before the dash."""
    front, _, _ = type_line.partition("—")
    found = (word for word in front.split() if word in _TYPE_WORDS)
    return tuple(dict.fromkeys(found))


@dataclass(frozen=True)
class Composition:
    types: dict[str, int]
    curve: dict[int, int]
    average_mana_value: float | None
    lands: int
    nonlands: int
    commander_values: dict[str, int] = field(default_factory=dict)
    curve_overflow_from: int = OVERFLOW_FROM
    basis: str = "exact"
    missing: tuple[str, ...] = ()


def _commander_values(deck: ResolvedDeck) -> dict[str, int]:
    return {
        resolved.entry.name: mana_value(resolved.data.front_mana_cost)
        for resolved in deck.commanders
        if resolved.data is not None
    }


def composition(deck: ResolvedDeck) -> Composition:
    types: dict[str, int] = {}
    curve: dict[int, int] = {}
    lands = nonlands = 0
    total_value = 0
    for resolved in deck.cards:
        data = resolved.data
        if data is None:
            continue
        quantity = resolved.entry.quantity
        for card_type in card_types(data.front_type_line):
            types[card_type] = types.get(card_type, 0) + quantity
        if data.is_land:
            lands += quantity
            continue
        nonlands += quantity
        value = mana_value(data.front_mana_cost)
        key = min(value, OVERFLOW_FROM)
        curve[key] = curve.get(key, 0) + quantity
        total_value += value * quantity
    return Composition(
        types=types,
        curve=curve,
        average_mana_value=total_value / nonlands if nonlands else None,
        lands=lands,
        nonlands=nonlands,
        commander_values=_commander_values(deck),
        missing=deck.missing,
    )
