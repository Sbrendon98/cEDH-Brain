"""Best results: the matching decks of a field that made a known top cut.

Only an entry whose cut is known and True is a result: an unknown cut is neither a miss nor a result, and a False cut is
not listed. Results are ordered by tournament size (larger first), then by record (more wins first, an unknown record
after every known one), then by tournament name and player name, which keep the order stable. At most
``BEST_RESULTS_LIMIT`` are listed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from cedh_brain.commanders import commander_names
from cedh_brain.field.field import BASIC_LANDS, CommanderField, FieldEntry, windowed
from cedh_brain.field.package import package_roles
from cedh_brain.fieldstats import commander_entries
from cedh_brain.snapshot import Snapshot, front_face, is_complete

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
    wins = math.inf if entry.wins is None else -entry.wins
    return (-entry.tournament_size, wins, entry.tournament_name, entry.player_name)


def best_results(
    field: CommanderField,
    include: Iterable[str] = (),
    exclude: Iterable[str] = (),
    limit: int = BEST_RESULTS_LIMIT,
) -> tuple[BestResult, ...]:
    """The matching decks of ``field`` that made a known cut, best first, at most ``limit``."""
    roles = package_roles(field.commanders, include, exclude)
    cut = sorted((e for e in field.entries if e.cut is True and roles.matches(e)), key=_order)[:limit]
    return tuple(
        BestResult(e.tournament_name, e.started_at, e.tournament_size, e.player_name, e.wins, e.draws, e.losses)
        for e in cut
    )


@dataclass(frozen=True)
class BestList:
    """One tournament standing's deck of the commander set, with quantities kept, ready to open or compare."""

    tournament_name: str
    tid: str
    started_at: int | None
    tournament_size: int
    player_name: str
    player_id: str
    wins: int | None
    draws: int | None
    losses: int | None
    cut: bool | None
    commanders: tuple[str, ...]
    cards: tuple[tuple[str, int], ...]  # (front-face name, total copies across the main deck)

    def to_dict(self) -> dict:
        from cedh_brain.field.presentation import day_text
        return {
            "tournament": self.tournament_name,
            "tid": self.tid,
            "started": day_text(self.started_at),
            "tournament_size": self.tournament_size,
            "player": self.player_name,
            "player_id": self.player_id,
            "record": None if self.wins is None else f"{self.wins}-{self.losses}-{self.draws}",
            "cut": self.cut,
            "commanders": list(self.commanders),
            "cards": [{"name": name, "count": count} for name, count in self.cards],
        }

    def source_text(self) -> str:
        """The list as deck text: the commanders under a // Commander line, then one card per line."""
        lines = ["// Commander", *(f"1 {name}" for name in self.commanders), "// Main"]
        lines += [f"{count} {name}" for name, count in self.cards]
        return "\n".join(lines)


def best_lists(
    snapshot: Snapshot,
    commanders: Iterable[str],
    *,
    since_days: int | None = None,
    min_players: int | None = None,
    limit: int = BEST_RESULTS_LIMIT,
) -> list[BestList]:
    """A commander set's best tournament lists, read from the standings themselves so quantities survive.

    Complete decks only, ordered like the package best results: larger tournaments first, then more wins (an
    unknown record after every known one), then tournament and player name for a stable order.
    """
    window = windowed(snapshot, since_days, min_players)
    wanted = commander_names(commanders)
    rows = []
    for tournament, standing in commander_entries(window, wanted):
        if not is_complete(standing):
            continue
        totals: dict[str, int] = {}
        for name, _, count in standing.cards or ():
            front = front_face(name)
            if front not in BASIC_LANDS and front not in wanted:
                totals[front] = totals.get(front, 0) + count
        rows.append((tournament, standing, totals))
    rows.sort(key=lambda row: _standing_order(row[0], row[1]))
    return [
        BestList(
            tournament_name=tournament.name,
            tid=tournament.tid,
            started_at=tournament.started_at,
            tournament_size=len(tournament.standings),
            player_name=standing.player,
            player_id=standing.player_id,
            wins=standing.wins,
            draws=standing.draws,
            losses=standing.losses,
            cut=_entry_cut(tournament, standing),
            commanders=tuple(sorted(set(standing.commanders))),
            cards=tuple(sorted(totals.items())),
        )
        for tournament, standing, totals in rows[:limit]
    ]


def _standing_order(tournament, standing) -> tuple:
    wins = math.inf if standing.wins is None else -standing.wins
    return (-len(tournament.standings), wins, tournament.name, standing.player)


def _entry_cut(tournament, standing) -> bool | None:
    if not (tournament.top_cut and tournament.cut_known and standing.player_id):
        return None
    return standing.player_id in tournament.cut_player_ids
