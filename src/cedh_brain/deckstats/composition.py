"""Card types, mana value and mana curve, exact from the card list."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from cedh_brain.cards.resolve import ResolvedDeck
from cedh_brain.cards.store import CardData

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
_LAND = "Land"
CARD_TYPES: tuple[str, ...] = tuple(sorted(_TYPE_WORDS))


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


@dataclass
class Tally:
    """Counts of the cards added so far: by type, by mana-value bucket, lands and nonlands."""

    types: dict[str, int] = field(default_factory=dict)
    curve: dict[int, int] = field(default_factory=dict)
    lands: int = 0
    nonlands: int = 0
    total_value: int = 0

    def add_card(self, data: CardData, quantity: int) -> None:
        """The one place a card's type, land and mana-value contribution is counted (deck and field alike)."""
        self._add_types(card_types(data.front_type_line), quantity)
        if data.is_land:
            self.lands += quantity
            return
        value = mana_value(data.front_mana_cost)
        self.nonlands += quantity
        key = min(value, OVERFLOW_FROM)
        self.curve[key] = self.curve.get(key, 0) + quantity
        self.total_value += value * quantity

    def add_basic_lands(self, quantity: int) -> None:
        """Basic lands are lands by type and carry no mana value, so they never enter the curve."""
        self._add_types((_LAND,), quantity)
        self.lands += quantity

    def _add_types(self, names: tuple[str, ...], quantity: int) -> None:
        for name in names:
            self.types[name] = self.types.get(name, 0) + quantity

    def to_composition(self, commander_values: dict[str, int], missing: tuple[str, ...]) -> Composition:
        return Composition(
            types=self.types,
            curve=self.curve,
            average_mana_value=self.total_value / self.nonlands if self.nonlands else None,
            lands=self.lands,
            nonlands=self.nonlands,
            commander_values=commander_values,
            missing=missing,
        )


def composition(deck: ResolvedDeck) -> Composition:
    tally = Tally()
    for resolved in deck.cards:
        if resolved.data is not None:
            tally.add_card(resolved.data, resolved.entry.quantity)
    return tally.to_composition(_commander_values(deck), deck.missing)
