"""Card ratings: how decks with a card did against decks without it, in one commander's field.

Per card the field is split into decks with and without it. Win rate uses the items ``(player, wins, games)`` of
entries whose record is known and has at least one game; top-cut conversion uses ``(player, cut, 1)`` of entries
that have a cut outcome. Both go through the clustered ratio and difference of ``estimates`` (cluster = player, an
entry with no id is its own cluster). Decks counted as with/without are all field decks, whether or not their
record is known.

A card is measured only with at least ``min_decks_with`` decks with it, ``min_decks_without`` without it and
``min_players`` clusters on each side. The measured differences of all such cards are shrunk together
(``shrinkage.shrink``), win rate and top cut separately; the rating reads the shrunk win-rate difference:
Strong when ``shrunk >= strong_delta`` and the likely range is above 0, Sub-optimal when
``shrunk <= suboptimal_delta`` and the range is below 0, otherwise Average. When the shrinkage finds no spread
between cards (``factor == 0``) every card sits at the common average with a zero-width range, so no card is
singled out: Average, or Not enough data when there were fewer than 3 cards to estimate the spread from.

The statistics are accumulated per cluster once for the whole field (inverted index card -> entries); the group
without a card is the field total minus the group with it, so the work grows with the card slots, not with
cards times decks. The variance itself is the single ``estimates.ratio_from_cluster_sums``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Iterable

from cedh_brain.field.estimates import Difference, combine_ratios, ratio_from_cluster_sums
from cedh_brain.field.field import CommanderField, cluster_key, normalise_cards
from cedh_brain.field.shrinkage import REASON_FEW_ITEMS, Shrunk, shrink

NOT_ENOUGH = "Not enough data"
REASON_NO_SPREAD = "no measurable spread (every deck with it, or every deck without it, has the same rate)"

Item = tuple[float, float] | None  # (y, x) of one entry, None when the entry has no such item
Sums = dict[str, tuple[int, int]]  # cluster -> (sum y, sum x)


@dataclass(frozen=True)
class RatingRules:
    min_decks_with: int = 30
    min_decks_without: int = 30
    min_players: int = 5
    strong_delta: float = 0.01
    suboptimal_delta: float = -0.01
    popular_play_rate: float = 0.25


@dataclass(frozen=True)
class CardStat:
    name: str
    decks_with: int
    decks_without: int
    play_rate: float | None  # None without decks in the field: no deck says nothing about a card's play rate
    games_with: int
    games_without: int
    win_rate_with: float | None
    win_rate_without: float | None
    win_delta: Shrunk | None
    cut_with: float | None
    cut_without: float | None
    cut_delta: Shrunk | None
    rating: str
    reasons: tuple[str, ...]
    basis: str = "estimate"


@dataclass(frozen=True)
class _Prepared:
    size: int
    keys: tuple[str, ...]
    win: tuple[Item, ...]
    cut: tuple[Item, ...]
    win_totals: Sums
    cut_totals: Sums
    index: dict[str, list[int]]


@dataclass(frozen=True)
class _Measure:
    decks_with: int
    games_with: int
    games_without: int
    win: Difference | None
    cut: Difference | None


def points(value: float) -> str:
    """Percentage points to two decimals, cut toward zero: a shown +1.00 always met a 1-point threshold."""
    cut = math.floor(abs(value) * 10_000 + 1e-9) / 100
    return f"{math.copysign(cut, value):+.2f}"


def rules_text(rules: RatingRules) -> str:
    return (
        f"Strong: shrunk win-rate difference at least {points(rules.strong_delta)} points and its likely range above 0. "
        f"Sub-optimal: at most {points(rules.suboptimal_delta)} points and its likely range below 0. "
        f"Otherwise Average. Rated only with at least {rules.min_decks_with} decks with the card, "
        f"{rules.min_decks_without} without it, and {rules.min_players} players on each side."
    )


def win_item(entry) -> Item:
    if None in (entry.wins, entry.draws, entry.losses):
        return None
    games = entry.wins + entry.draws + entry.losses
    return (entry.wins, games) if games > 0 else None


def cluster_sums(keys: tuple[str, ...], items: tuple[Item, ...], positions: Iterable[int]) -> Sums:
    sums: Sums = {}
    for position in positions:
        item = items[position]
        if item is None:
            continue
        sum_y, sum_x = sums.get(keys[position], (0, 0))
        sums[keys[position]] = (sum_y + item[0], sum_x + item[1])
    return sums


def rest_sums(totals: Sums, taken: Sums) -> Sums:
    """The totals with the taken sums removed; a cluster with nothing left is no longer a cluster."""
    rest = dict(totals)
    for key, (taken_y, taken_x) in taken.items():
        total_y, total_x = totals[key]
        if total_x == taken_x:
            del rest[key]
        else:
            rest[key] = (total_y - taken_y, total_x - taken_x)
    return rest


def _prepare(field: CommanderField) -> _Prepared:
    entries = field.entries
    keys = tuple(cluster_key(index, entry) for index, entry in enumerate(entries))
    win = tuple(win_item(entry) for entry in entries)
    cut = tuple(None if entry.cut is None else (int(entry.cut), 1) for entry in entries)
    index: dict[str, list[int]] = {}
    for position, entry in enumerate(entries):
        for name in entry.cards:
            index.setdefault(name, []).append(position)
    everything = range(len(entries))
    return _Prepared(len(entries), keys, win, cut, cluster_sums(keys, win, everything), cluster_sums(keys, cut, everything), index)


def compare_sums(totals: Sums, taken: Sums) -> Difference:
    return combine_ratios(ratio_from_cluster_sums(taken), ratio_from_cluster_sums(rest_sums(totals, taken)))


def _deck_shortfall(decks_with: int, decks_without: int, rules: RatingRules) -> str | None:
    if decks_with < rules.min_decks_with:
        return f"fewer than {rules.min_decks_with} decks with the card"
    if decks_without < rules.min_decks_without:
        return f"fewer than {rules.min_decks_without} decks without the card"
    return None


def _measure(prep: _Prepared, positions: list[int], rules: RatingRules) -> _Measure:
    win_with = cluster_sums(prep.keys, prep.win, positions)
    games_with = sum(x for _, x in win_with.values())
    games_without = sum(x for _, x in prep.win_totals.values()) - games_with
    decks_with = len(positions)
    if _deck_shortfall(decks_with, prep.size - decks_with, rules):
        return _Measure(decks_with, games_with, games_without, None, None)
    cut_with = cluster_sums(prep.keys, prep.cut, positions)
    return _Measure(
        decks_with,
        games_with,
        games_without,
        compare_sums(prep.win_totals, win_with),
        compare_sums(prep.cut_totals, cut_with),
    )


def _measurable(difference: Difference) -> bool:
    return (
        difference.delta is not None
        and difference.se is not None
        and math.isfinite(difference.delta)
        and math.isfinite(difference.se)
        and difference.se > 0
    )


def _problem(difference: Difference, rules: RatingRules) -> str | None:
    """Why a measured difference cannot be shrunk and rated, or None when it can."""
    if difference.with_.clusters < rules.min_players:
        return f"fewer than {rules.min_players} players with the card"
    if difference.without.clusters < rules.min_players:
        return f"fewer than {rules.min_players} players without the card"
    return None if _measurable(difference) else REASON_NO_SPREAD


def _population(
    measures: dict[str, _Measure], pick: Callable[[_Measure], Difference | None], rules: RatingRules
) -> dict[str, Shrunk]:
    usable = [
        (name, difference)
        for name, measure in measures.items()
        if (difference := pick(measure)) is not None and _problem(difference, rules) is None
    ]
    shrunk = shrink([(difference.delta, difference.se) for _, difference in usable])
    return dict(zip((name for name, _ in usable), shrunk))


def _why_not(measure: _Measure, pick: Callable[[_Measure], Difference | None], size: int, rules: RatingRules) -> str | None:
    short = _deck_shortfall(measure.decks_with, size - measure.decks_with, rules)
    if short:
        return short
    return _problem(pick(measure), rules)


def _line(delta: Shrunk, decks_with: int) -> str:
    return (
        f"shrunk win-rate difference {points(delta.shrunk)} points "
        f"(likely range {points(delta.low)} to {points(delta.high)}), {decks_with} decks with the card"
    )


def _average_cause(delta: Shrunk, rules: RatingRules) -> str:
    if delta.shrunk >= rules.strong_delta or delta.shrunk <= rules.suboptimal_delta:
        return "likely range includes 0"
    if delta.shrunk >= 0:
        return f"below {points(rules.strong_delta)} points"
    return f"above {points(rules.suboptimal_delta)} points"


def classify(delta: Shrunk, decks_with: int, rules: RatingRules) -> tuple[str, str]:
    """The rating of a shrunk win-rate difference and the sentence that decided it."""
    if delta.factor == 0:
        note = f"{delta.reason}; every rated card sits at the average difference {points(delta.shrunk)} points"
        return (NOT_ENOUGH if delta.reason == REASON_FEW_ITEMS else "Average"), note
    if delta.shrunk >= rules.strong_delta and delta.low > 0:
        return "Strong", _line(delta, decks_with)
    if delta.shrunk <= rules.suboptimal_delta and delta.high < 0:
        return "Sub-optimal", _line(delta, decks_with)
    return "Average", f"{_line(delta, decks_with)}; not Strong or Sub-optimal: {_average_cause(delta, rules)}"


def _value(difference: Difference | None, side: str) -> float | None:
    return None if difference is None else getattr(difference, side).value


def _stat(
    name: str,
    measure: _Measure,
    size: int,
    shrunk: tuple[Shrunk | None, Shrunk | None],
    whys: tuple[str | None, str | None],
    rules: RatingRules,
) -> CardStat:
    win_delta, cut_delta = shrunk
    win_why, cut_why = whys
    if win_delta is None:
        rating, reasons = NOT_ENOUGH, [win_why]
    else:
        rating, line = classify(win_delta, measure.decks_with, rules)
        reasons = [line]
        if cut_delta is None and cut_why:
            reasons.append(f"top-cut difference not available: {cut_why}")
    return CardStat(
        name=name,
        decks_with=measure.decks_with,
        decks_without=size - measure.decks_with,
        play_rate=measure.decks_with / size if size else None,
        games_with=measure.games_with,
        games_without=measure.games_without,
        win_rate_with=_value(measure.win, "with_"),
        win_rate_without=_value(measure.win, "without"),
        win_delta=win_delta,
        cut_with=_value(measure.cut, "with_"),
        cut_without=_value(measure.cut, "without"),
        cut_delta=cut_delta,
        rating=rating,
        reasons=tuple(reasons),
    )


def _wanted(field: CommanderField, cards: Iterable[str] | None, known: Iterable[str]) -> list[str]:
    if cards is None:
        return sorted(known)
    return sorted(normalise_cards(cards, field.commanders))


def card_stats(
    field: CommanderField, cards: Iterable[str] | None = None, rules: RatingRules = RatingRules()
) -> dict[str, CardStat]:
    """Statistics per card in name order: all cards of the field, or the ones asked for (front-face names).

    The shrinkage population is always every measurable card of the whole field, so a card has the same numbers
    whichever cards were asked for.
    """
    prep = _prepare(field)
    measures = {name: _measure(prep, positions, rules) for name, positions in sorted(prep.index.items())}
    win_shrunk = _population(measures, lambda measure: measure.win, rules)
    cut_shrunk = _population(measures, lambda measure: measure.cut, rules)
    games = sum(x for _, x in prep.win_totals.values())
    absent = _Measure(0, 0, games, None, None)
    stats = {}
    for name in _wanted(field, cards, measures):
        measure = measures.get(name, absent)
        whys = (
            _why_not(measure, lambda m: m.win, prep.size, rules),
            _why_not(measure, lambda m: m.cut, prep.size, rules),
        )
        stats[name] = _stat(name, measure, prep.size, (win_shrunk.get(name), cut_shrunk.get(name)), whys, rules)
    return stats


def _deck_order(stat: CardStat) -> tuple[bool, float, str]:
    unrated = stat.rating == NOT_ENOUGH
    return unrated, 0.0 if unrated else -stat.win_delta.shrunk, stat.name


def rate_deck(field: CommanderField, deck_cards: Iterable[str], rules: RatingRules = RatingRules()) -> list[CardStat]:
    """The deck's own cards, best shrunk win-rate difference first; every Not enough data card comes last, by name."""
    stats = card_stats(field, deck_cards, rules).values()
    return sorted(stats, key=_deck_order)
