"""Package analysis: decks of one field that include / exclude a set of cards, against the rest of the field.

A package is cards marked include (the deck must hold them), exclude (it must not) or any (shown, never filters).
Names are matched on the front face. The matching decks are compared with the rest of the field (not with the field
average, which already contains them; the average is printed beside, so both readings are possible), using the same
clustered ratio and difference as the card ratings. Everything reads "decks that include / exclude these cards" and
"associated with", never as causes. The evidence word comes from the number of matching decks alone.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from cedh_brain.commanders import commander_names
from cedh_brain.field.estimates import Ratio, normal_interval, proportion
from cedh_brain.field.field import BASIC_LANDS, CommanderField, FieldEntry
from cedh_brain.field.ratings import RatingRules, Sums, cluster_sums, compare_sums
from cedh_brain.field.summary import (
    CONVERSION_SCALE,
    EntryItems,
    Figure,
    conversion_figure,
    entry_items,
    figure,
    win_figure,
)
from cedh_brain.snapshot import front_face

MIN_PLAYERS = RatingRules().min_players
NEEDS_PLAYERS = f"needs at least {MIN_PLAYERS} players with a known result on each side"
ANECDOTAL_BELOW = 10
SOLID_FROM = 30
EVIDENCE_RULE = (
    f"Evidence from the number of matching decks: fewer than {ANECDOTAL_BELOW} anecdotal, "
    f"{ANECDOTAL_BELOW} to {SOLID_FROM - 1} indicative, {SOLID_FROM} or more solid."
)
BASIS = "counted for the deck, player and game counts, estimate for the rates, scores and differences"
READING = (
    "Decks that include / exclude these cards are compared with the rest of the field (matching versus the rest), "
    "which is not the commander average cedh.io shows: that average contains the matching decks, so it is printed "
    "beside as the field average. A difference is associated with the package, not caused by it."
)


@dataclass(frozen=True)
class Comparison:
    """A figure of the matching decks, the same figure of the rest, and their difference with its 95% interval.

    The difference and its interval are printed only when each side has ``MIN_PLAYERS`` players with a known result;
    below that a side keeps its plain value without an interval, and the difference is None.
    """

    with_: Figure
    rest: Figure
    delta: float | None
    low: float | None
    high: float | None

    @property
    def reason(self) -> str | None:
        """Why the difference is unknown, or None when printed: a missing difference is always a side under the minimum."""
        return None if self.delta is not None else NEEDS_PLAYERS


@dataclass(frozen=True)
class Roles:
    """The validated cards of a package, each name once, in one of three roles."""

    include: tuple[str, ...]
    exclude: tuple[str, ...]
    any_: tuple[str, ...]

    def matches(self, entry: FieldEntry) -> bool:
        """Whether the deck's main-deck cards hold every include card and no exclude card (commanders do not count)."""
        cards = entry.cards
        return all(name in cards for name in self.include) and not any(name in cards for name in self.exclude)


@dataclass(frozen=True)
class PackageResult:
    commanders: tuple[str, ...]
    include: tuple[str, ...]
    exclude: tuple[str, ...]
    any_: tuple[str, ...]
    field_decks: int
    decks: int
    share: float | None
    players: int
    games: int
    win: Comparison
    field_win: Figure
    conversion: Comparison  # scores: 100 means as many cuts as expected
    field_conversion: Figure
    evidence: str | None
    evidence_rule: str
    any_decks: dict[str, int]  # per any card: matching decks that hold it
    never_seen: tuple[str, ...]
    notes: tuple[str, ...]
    reading: str = READING
    basis: str = BASIS


def evidence_word(decks: int) -> str | None:
    if decks <= 0:
        return None
    if decks < ANECDOTAL_BELOW:
        return "anecdotal"
    return "indicative" if decks < SOLID_FROM else "solid"


def _names(cards: Iterable[str], commanders: frozenset[str]) -> tuple[str, ...]:
    names = sorted({front_face(card) for card in cards})
    for name in names:
        if name in BASIC_LANDS:
            raise ValueError(f"{name} is a basic land: basic lands are not tracked, so they cannot be in a package")
        if name in commanders:
            raise ValueError(f"{name} is a commander of this field: every deck has it, so it cannot be in a package")
    return tuple(names)


def package_roles(
    commanders: Iterable[str],
    include: Iterable[str] = (),
    exclude: Iterable[str] = (),
    any_: Iterable[str] = (),
) -> Roles:
    """The package's roles, checked against the commanders of the field they are read in (names, any order)."""
    names = commander_names(commanders)
    roles = Roles(*(_names(cards, names) for cards in (include, exclude, any_)))
    every = [name for role in (roles.include, roles.exclude, roles.any_) for name in role]
    if len(set(every)) < len(every):
        raise ValueError("a card can have only one role (found one card in more than one of include, exclude, any)")
    return roles


def _side(ratio: Ratio, scale: float, lone_value: bool) -> Figure:
    """A side's figure; under the minimum number of players its plain value stays but its interval does not."""
    side = figure(ratio, scale, lone_value=lone_value)
    return side if ratio.clusters >= MIN_PLAYERS else replace(side, low=None, high=None)


def _comparison(totals: Sums, taken: Sums, scale: float = 1.0, *, lone_value: bool = False) -> Comparison:
    """``taken`` are the matching decks' cluster sums; the rest is the field's totals without them."""
    difference = compare_sums(totals, taken)
    with_, rest = (_side(ratio, scale, lone_value) for ratio in (difference.with_, difference.without))
    enough = min(difference.with_.clusters, difference.without.clusters) >= MIN_PLAYERS
    if difference.delta is None or not enough:
        return Comparison(with_, rest, None, None, None)
    low, high = normal_interval(difference.delta, difference.se)
    return Comparison(with_, rest, scale * difference.delta, scale * low, scale * high)


def _notes(never_seen: tuple[str, ...], decks: int) -> tuple[str, ...]:
    notes = [f"{name}: never seen in this field" for name in never_seen]
    if decks == 0:
        notes.append("no deck matches this package, so there are no figures for it")
    return tuple(notes)


def analyse_package(
    field: CommanderField,
    include: Iterable[str] = (),
    exclude: Iterable[str] = (),
    any_: Iterable[str] = (),
) -> PackageResult:
    """The decks of ``field`` holding every include and no exclude card, against the rest of the field."""
    return analyse_roles(field, package_roles(field.commanders, include, exclude, any_))


@dataclass(frozen=True)
class FieldCards:
    """What every analysis of one field shares: the entry items, the cards its decks run, and the field's totals."""

    items: EntryItems
    seen: frozenset[str]
    win_totals: Sums
    cut_totals: Sums
    field_win: Figure
    field_conversion: Figure


def field_cards(field: CommanderField) -> FieldCards:
    items = entry_items(field)
    everything = range(len(field.entries))
    win_totals = cluster_sums(items.keys, items.win, everything)
    cut_totals = cluster_sums(items.keys, items.conversion, everything)
    seen = frozenset().union(*(entry.cards for entry in field.entries))
    return FieldCards(items, seen, win_totals, cut_totals, win_figure(win_totals), conversion_figure(cut_totals))


def analyse_roles(field: CommanderField, roles: Roles, shared: FieldCards | None = None) -> PackageResult:
    """The same analysis for roles already checked by ``package_roles``; every caller shares this estimator.

    ``shared`` is the field's ``field_cards``, for a caller that analyses many roles of one field.
    """
    shared = field_cards(field) if shared is None else shared
    positions = [i for i, entry in enumerate(field.entries) if roles.matches(entry)]
    matching = [field.entries[i] for i in positions]
    unseen = (*roles.include, *roles.exclude, *roles.any_)
    never_seen = tuple(sorted(name for name in unseen if name not in shared.seen))
    return _result(field, shared, positions, roles, matching, never_seen)


def _result(field, shared: FieldCards, positions, roles: Roles, matching, never_seen) -> PackageResult:
    items = shared.items
    win_taken = cluster_sums(items.keys, items.win, positions)
    cut_taken = cluster_sums(items.keys, items.conversion, positions)
    decks, size = len(positions), len(field.entries)
    return PackageResult(
        commanders=field.commanders,
        include=roles.include,
        exclude=roles.exclude,
        any_=roles.any_,
        field_decks=size,
        decks=decks,
        share=proportion(decks, size),
        players=len({items.keys[i] for i in positions}),
        games=sum(x for _, x in win_taken.values()),
        win=_comparison(shared.win_totals, win_taken, lone_value=True),
        field_win=shared.field_win,
        conversion=_comparison(shared.cut_totals, cut_taken, CONVERSION_SCALE),
        field_conversion=shared.field_conversion,
        evidence=evidence_word(decks),
        evidence_rule=EVIDENCE_RULE,
        any_decks={name: sum(name in entry.cards for entry in matching) for name in roles.any_},
        never_seen=never_seen,
        notes=_notes(never_seen, decks),
    )
