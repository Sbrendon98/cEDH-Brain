"""Field statistics computed from the local tournament snapshot.

Formulas, stated once:
- an entry is one player's standings row in one tournament;
- win rate = wins / (wins + draws + losses), so draws count in the denominator;
- conversion rate = top cuts / entries with a known cut, where a top cut is the player appearing in a "Top N" round;
- conversion score = 100 * top cuts / expected top cuts, where each entry in a tournament with a
  cut adds top_cut_size / field_size to the expected count;
- play rate = entries running the card / entries with a complete 100-card deck;
- meta share = entries running the commander / all entries.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from cedh_brain.snapshot import Snapshot, Standing, Tournament, is_complete

RELIABLE_ENTRIES = 30


@dataclass(frozen=True)
class EntryStats:
    entries: int
    wins: int
    draws: int
    losses: int
    top_cuts: int
    expected_top_cuts: float
    cut_unknown: int = 0


def commander_entries(snapshot: Snapshot, commander: str) -> list[tuple[Tournament, Standing]]:
    return [
        (tournament, standing)
        for tournament in snapshot.tournaments()
        for standing in tournament.standings
        if commander in standing.commanders
    ]


def entry_stats(pairs: Iterable[tuple[Tournament, Standing]]) -> EntryStats | None:
    pairs = list(pairs)
    if not pairs:
        return None
    known = [pair for pair in pairs if pair[0].cut_known]
    expected = sum(
        tournament.top_cut / len(tournament.standings)
        for tournament, _ in known
        if tournament.top_cut and tournament.standings
    )
    return EntryStats(
        entries=len(pairs),
        wins=sum(standing.wins for _, standing in pairs),
        draws=sum(standing.draws for _, standing in pairs),
        losses=sum(standing.losses for _, standing in pairs),
        top_cuts=sum(1 for tournament, standing in known if standing.player_id in tournament.cut_player_ids),
        cut_unknown=len(pairs) - len(known),
        expected_top_cuts=expected,
    )


def win_rate(stats: EntryStats) -> float | None:
    games = stats.wins + stats.draws + stats.losses
    return stats.wins / games if games else None


def conversion_rate(stats: EntryStats) -> float | None:
    known = stats.entries - stats.cut_unknown
    return stats.top_cuts / known if known else None


def conversion_score(stats: EntryStats) -> float | None:
    return 100 * stats.top_cuts / stats.expected_top_cuts if stats.expected_top_cuts else None


def coverage(snapshot: Snapshot) -> dict:
    entries = [standing for tournament in snapshot.tournaments() for standing in tournament.standings]
    with_deck = sum(1 for standing in entries if is_complete(standing))
    return {"entries": len(entries), "with a deck": with_deck, "share": with_deck / len(entries) if entries else 0.0}


def _cut_rates(pairs: list[tuple[Tournament, Standing]]) -> dict:
    games = sum(s.wins + s.draws + s.losses for _, s in pairs)
    wins = sum(s.wins for _, s in pairs)
    cuts = sum(1 for t, s in pairs if s.player_id in t.cut_player_ids)
    return {"win rate": wins / games if games else None, "conversion": cuts / len(pairs)}


def selection_gap(snapshot: Snapshot) -> dict | None:
    in_cut_tournaments = [
        (tournament, standing)
        for tournament in snapshot.tournaments()
        if tournament.top_cut and tournament.cut_known
        for standing in tournament.standings
    ]
    covered = [pair for pair in in_cut_tournaments if is_complete(pair[1])]
    if not in_cut_tournaments or not covered:
        return None
    theirs, ours = _cut_rates(in_cut_tournaments), _cut_rates(covered)
    return {
        "covered win rate": ours["win rate"],
        "all entries win rate": theirs["win rate"],
        "covered conversion": ours["conversion"],
        "all entries conversion": theirs["conversion"],
    }


def play_rate(snapshot: Snapshot, commander: str, card: str) -> tuple[int, int]:
    complete = [standing for _, standing in commander_entries(snapshot, commander) if is_complete(standing)]
    with_card = sum(1 for standing in complete if card in {name for name, _, _ in standing.cards or ()})
    return with_card, len(complete)


def meta_share(snapshot: Snapshot, commander: str) -> float:
    entries = [standing for tournament in snapshot.tournaments() for standing in tournament.standings]
    if not entries:
        return 0.0
    return sum(1 for standing in entries if commander in standing.commanders) / len(entries)


def is_reliable(entries: int) -> bool:
    return entries >= RELIABLE_ENTRIES
