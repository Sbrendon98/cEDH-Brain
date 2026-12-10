"""Best results: the matching decks of a field that made a known top cut.

Only an entry whose cut is known and True is a result: an unknown cut is neither a miss nor a result, and a False cut is
not listed. Results are ordered by tournament size (larger first), then by record (more wins first, an unknown record
after every known one), then by tournament name and player name, which keep the order stable. At most
``BEST_RESULTS_LIMIT`` are listed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from cedh_brain.field.field import CommanderField, FieldEntry
from cedh_brain.field.package import package_roles

BEST_RESULTS_LIMIT = 10


@dataclass(frozen=True)
class BestResult:
    tournament_name: str
    started_at: int | None
    tournament_size: int
    player_name: str
    wins: int | None
    draws: int | None
    losses: int | None


def _order(entry: FieldEntry) -> tuple:
    return (
        -entry.tournament_size,
        entry.wins is None,
        -(entry.wins or 0),
        entry.tournament_name,
        entry.player_name,
    )


def best_results(
    field: CommanderField,
    include: Iterable[str] = (),
    exclude: Iterable[str] = (),
    limit: int = BEST_RESULTS_LIMIT,
) -> tuple[BestResult, ...]:
    """The matching decks of ``field`` that made a known cut, best first, at most ``limit``."""
    roles = package_roles(field.commanders, include, exclude)
    held = frozenset(field.commanders)
    cut = sorted((e for e in field.entries if e.cut is True and roles.matches(e, held)), key=_order)[:limit]
    return tuple(
        BestResult(e.tournament_name, e.started_at, e.tournament_size, e.player_name, e.wins, e.draws, e.losses)
        for e in cut
    )
