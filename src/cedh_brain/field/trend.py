"""Package trend: how a package's share and results moved over time in one field.

The dated decks of the field are cut into slices of ``SLICE_DAYS`` counted back from the newest dated deck, oldest
slice first. A deck's age is the seconds between it and that newest date. Slice 0 holds ages 0 to one slice inclusive
(so a deck exactly ``SLICE_DAYS`` before the newest is in the newest slice, and one a second older is in the next);
slice k > 0 holds the ages above k slices up to (k + 1) slices, so its older edge is inclusive and its newer edge is
not. Every slice is kept, empty or not. Decks without a date are left out and only counted.

Per slice: decks, decks matching the package, inclusion (matching / decks), games and win rate of the matching decks
and of the rest (wins / games, None where that side has no games). Counts are counted; the rates are plain ratios of
those counts, with no interval, so a slice with few decks reads as such through its counts.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from cedh_brain.field.field import CommanderField, FieldEntry
from cedh_brain.field.package import Roles, package_roles
from cedh_brain.field.ratings import win_item
from cedh_brain.windows import DAY_SECONDS

SLICE_DAYS = 30
WIDTH = SLICE_DAYS * DAY_SECONDS
SLICE_RULE = (
    f"Slices of {SLICE_DAYS} days counted back from the newest dated deck of the field, oldest first. A deck exactly "
    f"{SLICE_DAYS} days before the newest is in the newest slice; one just older (up to {2 * SLICE_DAYS} days) is in "
    f"the next slice, and so on. Each slice includes "
    "its older edge; the newest slice also includes the newest date."
)
BASIS = "counted for the counts; the win rates and inclusion are plain ratios of those counts, with no interval"


@dataclass(frozen=True)
class TrendSlice:
    older_edge: int  # unix seconds, inclusive
    newer_edge: int  # unix seconds, exclusive, except the newest slice, which ends at the newest date
    decks: int
    matching: int
    inclusion: float | None  # matching / decks; None for an empty slice
    games_with: int
    games_rest: int
    win_with: float | None  # matching decks' wins / games; None without games
    win_rest: float | None

    @property
    def games(self) -> int:
        return self.games_with + self.games_rest


@dataclass(frozen=True)
class PackageTrend:
    commanders: tuple[str, ...]
    include: tuple[str, ...]
    exclude: tuple[str, ...]
    newest: int | None
    undated: int
    slices: tuple[TrendSlice, ...]  # oldest first
    rule: str = SLICE_RULE
    basis: str = BASIS


def slice_index(age: int) -> int:
    """The slice of a deck ``age`` seconds before the newest dated deck: 0 up to one slice, then one per slice."""
    return max(0, (age - 1) // WIDTH)


def _record(entries: Iterable[FieldEntry]) -> tuple[int, int]:
    items = [item for item in map(win_item, entries) if item is not None]
    return sum(wins for wins, _ in items), sum(games for _, games in items)


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _slice(index: int, newest: int, entries: list[FieldEntry], roles: Roles, held: frozenset[str]) -> TrendSlice:
    matching, rest = [], []
    for entry in entries:
        (matching if roles.matches(entry, held) else rest).append(entry)
    wins_with, games_with = _record(matching)
    wins_rest, games_rest = _record(rest)
    decks = len(entries)
    return TrendSlice(
        older_edge=newest - (index + 1) * WIDTH,
        newer_edge=newest - index * WIDTH,
        decks=decks,
        matching=len(matching),
        inclusion=len(matching) / decks if decks else None,
        games_with=games_with,
        games_rest=games_rest,
        win_with=_rate(wins_with, games_with),
        win_rest=_rate(wins_rest, games_rest),
    )


def package_trend(field: CommanderField, include: Iterable[str] = (), exclude: Iterable[str] = ()) -> PackageTrend:
    """The package's decks per 30-day slice of ``field``, counted back from its newest dated deck."""
    roles = package_roles(field.commanders, include, exclude)
    held = frozenset(field.commanders)
    dated = [entry for entry in field.entries if entry.started_at is not None]
    undated = len(field.entries) - len(dated)
    if not dated:
        return PackageTrend(field.commanders, roles.include, roles.exclude, None, undated, ())
    newest = max(entry.started_at for entry in dated)
    groups: dict[int, list[FieldEntry]] = {}
    for entry in dated:
        groups.setdefault(slice_index(newest - entry.started_at), []).append(entry)
    slices = tuple(
        _slice(index, newest, groups.get(index, []), roles, held) for index in range(max(groups), -1, -1)
    )
    return PackageTrend(field.commanders, roles.include, roles.exclude, newest, undated, slices)
