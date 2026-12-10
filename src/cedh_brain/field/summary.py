"""The field's own figures: the yardstick every package and card analysis is read against.

Same definitions as the card ratings: win rate = wins / games (draws in the denominator, entries with an unknown
record add no games); conversion score = 100 x cuts / expected cuts, over the entries with a known cut, each expecting
top cut size / tournament size of a cut. Intervals are player-clustered 95% normal intervals from the single
``estimates.ratio_from_cluster_sums``. Counts are "counted"; the intervals are "estimate".
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from cedh_brain.field.estimates import Ratio, normal_interval, ratio_from_cluster_sums
from cedh_brain.field.field import CommanderField, FieldEntry, cluster_key
from cedh_brain.field.ratings import Item, Sums, cluster_sums, win_item

BASIS = "counted for the counts, estimate for the intervals"
CONVERSION_SCALE = 100.0


@dataclass(frozen=True)
class Figure:
    """A clustered ratio: its value, 95% interval (None when not estimable), and the counts it stands on."""

    value: float | None
    low: float | None
    high: float | None
    numerator: float
    denominator: float
    players: int


@dataclass(frozen=True)
class FieldSummary:
    decks: int
    players: int
    games: int
    win: Figure
    cut_entries: int
    cuts: int
    expected_cuts: float
    cut_rate: float | None
    conversion: Figure  # a score: 100 means as many cuts as expected
    basis: str = BASIS


@dataclass(frozen=True)
class EntryItems:
    """Per-entry cluster keys and items of a field, the input of every sum below."""

    keys: tuple[str, ...]
    win: tuple[Item, ...]
    conversion: tuple[Item, ...]


def conversion_item(entry: FieldEntry) -> Item:
    if entry.cut is None or not entry.tournament_size:
        return None
    return (int(entry.cut), entry.top_cut / entry.tournament_size)  # type: ignore[return-value]


def entry_items(field: CommanderField) -> EntryItems:
    entries = field.entries
    keys = tuple(cluster_key(index, entry) for index, entry in enumerate(entries))
    return EntryItems(keys, tuple(map(win_item, entries)), tuple(map(conversion_item, entries)))


def figure(ratio: Ratio, scale: float = 1.0, *, lone_value: bool = False) -> Figure:
    """``lone_value`` keeps the point value of a single player (no interval); a conversion score needs two."""
    value = ratio.value
    if value is None and lone_value and ratio.denominator:
        value = ratio.numerator / ratio.denominator
    if value is None:
        return Figure(None, None, None, ratio.numerator, ratio.denominator, ratio.clusters)
    if ratio.variance is None:
        return Figure(scale * value, None, None, ratio.numerator, ratio.denominator, ratio.clusters)
    low, high = normal_interval(value, math.sqrt(ratio.variance))
    return Figure(scale * value, scale * low, scale * high, ratio.numerator, ratio.denominator, ratio.clusters)


def win_figure(sums: Sums) -> Figure:
    return figure(ratio_from_cluster_sums(sums), lone_value=True)


def conversion_figure(sums: Sums) -> Figure:
    return figure(ratio_from_cluster_sums(sums), CONVERSION_SCALE)


def summarize(field: CommanderField) -> FieldSummary:
    items = entry_items(field)
    everything = range(len(field.entries))
    win = cluster_sums(items.keys, items.win, everything)
    cut = cluster_sums(items.keys, items.conversion, everything)
    cuts = sum(int(y) for y, _ in cut.values())
    known = sum(item is not None for item in items.conversion)
    return FieldSummary(
        decks=len(field.entries),
        players=len(set(items.keys)),
        games=sum(x for _, x in win.values()),
        win=win_figure(win),
        cut_entries=known,
        cuts=cuts,
        expected_cuts=sum(x for _, x in cut.values()),
        cut_rate=cuts / known if known else None,
        conversion=conversion_figure(cut),
    )
