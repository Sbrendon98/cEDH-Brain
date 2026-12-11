"""The package in other commanders: every other commander set that plays the package, with its own comparison.

The snapshot is listed once: complete decks are grouped by their commander set as (tournament, standing) references,
then each set is built into entries, checked and, when a deck of it holds the package, analysed with the same
estimator as the in-field package analysis (``analyse_roles``), so a row's numbers equal those of a field built for
that set alone. Only one set's entries exist at a time, so the peak is the largest set. The home set is left out. No
pooled "all commanders" average is given: commanders differ in their decks and their cut rates, so one number would
mix them.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

from cedh_brain.commanders import commander_label, commander_names
from cedh_brain.field.field import CommanderField, entry_of_standing, windowed
from cedh_brain.field.package import EVIDENCE_RULE, Comparison, Roles, analyse_roles, package_roles
from cedh_brain.snapshot import Snapshot, Standing, Tournament, is_complete

NO_POOLED_AVERAGE = (
    "No average over all commanders is given: each commander has its own decks, cut rates and players, so one pooled "
    "number would mix them and say little about any one commander. Each row is compared only with its own commander's "
    "other decks."
)


@dataclass(frozen=True)
class ElsewhereRow:
    commanders: tuple[str, ...]
    label: str
    decks: int  # matching decks of this commander set
    field_decks: int  # all of its complete decks in the window
    play_rate: float | None  # decks / field_decks
    players: int  # players among the matching decks
    win: Comparison
    conversion: Comparison  # matching versus the rest of this set; scores: 100 means as many cuts as expected
    evidence: str | None


@dataclass(frozen=True)
class Elsewhere:
    home: tuple[str, ...]
    include: tuple[str, ...]
    exclude: tuple[str, ...]
    since_days: int | None
    min_players: int | None
    rows: tuple[ElsewhereRow, ...]  # most matching decks first
    reason: str = NO_POOLED_AVERAGE
    evidence_rule: str = EVIDENCE_RULE


def _pairs_by_set(
    window: Snapshot, home: frozenset[str]
) -> dict[frozenset[str], list[tuple[Tournament, Standing]]]:
    groups: dict[frozenset[str], list[tuple[Tournament, Standing]]] = defaultdict(list)
    for tournament in window.tournaments():
        for standing in tournament.standings:
            if not is_complete(standing):
                continue
            names = commander_names(standing.commanders)
            if names != home:
                groups[names].append((tournament, standing))
    return groups


def _row(field: CommanderField, roles: Roles) -> ElsewhereRow | None:
    if not any(roles.matches(entry) for entry in field.entries):
        return None
    result = analyse_roles(field, roles)
    return ElsewhereRow(
        commanders=result.commanders,
        label=commander_label(result.commanders),
        decks=result.decks,
        field_decks=result.field_decks,
        play_rate=result.share,
        players=result.players,
        win=result.win,
        conversion=result.conversion,
        evidence=result.evidence,
    )


def package_elsewhere(
    snapshot: Snapshot,
    include: Iterable[str],
    exclude: Iterable[str],
    since_days: int | None,
    min_players: int | None,
    home: Iterable[str],
) -> Elsewhere:
    """Every commander set other than ``home`` with a deck that holds the package, most matching decks first."""
    home_names = commander_names(home)
    roles = package_roles(home_names, include, exclude)
    window = windowed(snapshot, since_days, min_players)
    span = window.span()
    rows = []
    for names, pairs in _pairs_by_set(window, home_names).items():
        entries = tuple(entry_of_standing(tournament, standing, names) for tournament, standing in pairs)
        field = CommanderField(tuple(sorted(names)), entries, since_days, span, min_players)
        row = _row(field, roles)
        if row is not None:
            rows.append(row)
    rows.sort(key=lambda row: (-row.decks, row.label))
    return Elsewhere(tuple(sorted(home_names)), roles.include, roles.exclude, since_days, min_players, tuple(rows))
