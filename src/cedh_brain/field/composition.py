"""The deck's composition against its field: where one deck sits among the decks of its commander.

For each card type, for lands, for nonlands and for each mana value (0 to 6, and 7 or more, the buckets of
``composition``) the field gives the mean per deck and the middle half: the 25th and 75th percentile of the deck values,
by linear interpolation between the two nearest decks. The mean mana value of the nonland cards is taken per deck, then
averaged over the decks that have nonlands.

A field deck's counts come from its ``FieldEntry``: the names it holds, each counted by its copies (``duplicates`` gives
the copies of a non-basic card held more than once), and ``basics``, its basic lands by quantity, which count as lands.
Only decks whose every card resolved take part; the rest are left out, and the unresolved card names are named. Each
deck's counts go through the same ``Tally`` as the deck's own ``composition``, so the two cannot drift.

A deck's position is "above" the middle half, "inside" it or "below" it: where the deck sits, not advice.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Callable, Iterable, Mapping

from cedh_brain.cards.store import CardData
from cedh_brain.deckstats.composition import CARD_TYPES, OVERFLOW_FROM, Composition, Tally
from cedh_brain.field.field import CommanderField, FieldEntry

MIDDLE_HALF_RULE = (
    "middle half: 25th to 75th percentile of the decks, linear interpolation between the two nearest decks"
)
GetMany = Callable[[Iterable[str]], Mapping[str, CardData | None]]


@dataclass(frozen=True)
class Spread:
    label: str
    mean: float | None  # over the decks that took part; None when none did
    lower: float | None  # the 25th percentile of the decks
    upper: float | None  # the 75th percentile of the decks
    decks: int
    deck: float | None  # this deck's own value; None where the deck has no such value
    position: str | None  # "above", "inside" or "below" the middle half; None without a deck value or fewer than two decks


@dataclass(frozen=True)
class FieldComposition:
    decks: int  # the decks of the field
    compared: int  # the decks whose every card resolved
    without_list: int  # the field's entries with no decklist
    unresolved: tuple[str, ...]  # the card names of the listed decks that the card data did not answer, sorted
    own_missing: tuple[str, ...]  # the owner's own cards that did not resolve, sorted; while any, no row has a position
    rows: tuple[Spread, ...]
    reason: str | None  # why nothing was compared; None when a comparison was made
    basis: str = "counted"
    rule: str = MIDDLE_HALF_RULE


def deck_composition(entry: FieldEntry, found: Mapping[str, CardData | None]) -> Composition | None:
    """A field deck's composition, or None when its list is unknown or one of its cards did not resolve."""
    if entry.basics is None:
        return None
    tally = Tally()
    copies = dict(entry.duplicates)
    for name in entry.cards:
        data = found.get(name)
        if data is None:
            return None
        tally.add_card(data, copies.get(name, 1))
    tally.add_basic_lands(entry.basics)
    return tally.to_composition({}, ())


def _quantile(ordered: list[float], fraction: float) -> float:
    """The value at ``fraction`` of the way through sorted values, interpolating linearly between neighbours."""
    place = (len(ordered) - 1) * fraction
    low = math.floor(place)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (place - low) * (ordered[high] - ordered[low])


def _position(own: float | None, lower: float, upper: float) -> str | None:
    if own is None:
        return None
    if own > upper:
        return "above"
    if own < lower:
        return "below"
    return "inside"


def _spread(label: str, values: list[float], own: float | None) -> Spread:
    if not values:
        return Spread(label, None, None, None, 0, own, None)
    ordered = sorted(values)
    lower, upper = _quantile(ordered, 0.25), _quantile(ordered, 0.75)
    position = _position(own, lower, upper) if len(ordered) > 1 else None  # one deck's middle half says nothing
    return Spread(label, sum(ordered) / len(ordered), lower, upper, len(ordered), own, position)


def _curve_label(value: int) -> str:
    return f"Mana value {value}+" if value == OVERFLOW_FROM else f"Mana value {value}"


def _rows(compositions: list[Composition], deck: Composition) -> tuple[Spread, ...]:
    # the Lands row carries the Land type's count (every land counts as Lands), so the Land type gets no row of its own
    rows = [
        _spread(name, [c.types.get(name, 0) for c in compositions], deck.types.get(name, 0))
        for name in CARD_TYPES
        if name != "Land"
    ]
    rows.append(_spread("Lands", [c.lands for c in compositions], deck.lands))
    rows.append(_spread("Nonlands", [c.nonlands for c in compositions], deck.nonlands))
    for value in range(OVERFLOW_FROM + 1):
        values = [c.curve.get(value, 0) for c in compositions]
        rows.append(_spread(_curve_label(value), values, deck.curve.get(value, 0)))
    averages = [c.average_mana_value for c in compositions if c.average_mana_value is not None]
    rows.append(_spread("Nonland mana value", averages, deck.average_mana_value))
    return tuple(rows)


def _reason(decks: int, without_list: int, unresolved: tuple[str, ...]) -> str:
    if decks == 0:
        return "the field has no decks"
    parts = [f"no deck of the {decks} in the field could be compared"]
    if without_list:
        parts.append(f"{without_list} with no list")
    if unresolved:
        parts.append("unresolved cards: " + ", ".join(unresolved))
    return "; ".join(parts)


def field_composition(field: CommanderField, deck: Composition, get_many: GetMany) -> FieldComposition:
    """The deck's composition set against the field's decks; ``get_many`` answers front-face names with card data."""
    listed = [entry for entry in field.entries if entry.basics is not None]
    names = sorted(set().union(*(entry.cards for entry in listed)))
    found = get_many(names)
    compositions = [composed for entry in listed if (composed := deck_composition(entry, found)) is not None]
    unresolved = tuple(name for name in names if found.get(name) is None)
    without_list = len(field.entries) - len(listed)
    own_missing = tuple(sorted(deck.missing))
    if not compositions:
        return FieldComposition(
            decks=len(field.entries),
            compared=0,
            without_list=without_list,
            unresolved=unresolved,
            own_missing=own_missing,
            rows=(),
            reason=_reason(len(field.entries), without_list, unresolved),
        )
    rows = _rows(compositions, deck)
    if own_missing:
        rows = tuple(replace(row, position=None) for row in rows)
    return FieldComposition(
        decks=len(field.entries),
        compared=len(compositions),
        without_list=without_list,
        unresolved=unresolved,
        own_missing=own_missing,
        rows=rows,
        reason=None,
    )
