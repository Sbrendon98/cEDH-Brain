"""Field statistics computed from the local tournament snapshot.

Formulas, stated once:
- an entry is one player's standings row in one tournament;
- win rate = wins / (wins + draws + losses), so draws count in the denominator, and entries
  whose result record is unknown add no games;
- conversion rate = top cuts / entries in tournaments with a known top cut, where a top cut is
  the player appearing in a "Top N" round;
- conversion score = 100 * top cuts / expected top cuts, where each entry in a tournament with a
  cut adds top_cut_size / field_size to the expected count;
- play rate = entries running the card / entries with a complete 100-card deck;
- meta share = entries running the commander / entries with a submitted deck.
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
    known_cut_entries: int = 0
    cut_unknown: int = 0


def commander_entries(snapshot: Snapshot, commander: str) -> list[tuple[Tournament, Standing]]:
    return [
        (tournament, standing)
        for tournament in snapshot.tournaments()
        for standing in tournament.standings
        if commander in standing.commanders
    ]


def deck_entries(snapshot: Snapshot) -> list[Standing]:
    return [standing for tournament in snapshot.tournaments() for standing in tournament.standings if standing.commanders]


def _has_record(standing: Standing) -> bool:
    return standing.wins is not None and standing.draws is not None and standing.losses is not None


def entry_stats(pairs: Iterable[tuple[Tournament, Standing]]) -> EntryStats | None:
    pairs = list(pairs)
    if not pairs:
        return None
    with_a_cut = [pair for pair in pairs if pair[0].top_cut]
    known = [pair for pair in with_a_cut if pair[0].cut_known]
    recorded = [standing for _, standing in pairs if _has_record(standing)]
    expected = sum(
        tournament.top_cut / len(tournament.standings) for tournament, _ in known if tournament.standings
    )
    return EntryStats(
        entries=len(pairs),
        wins=sum(standing.wins for standing in recorded),
        draws=sum(standing.draws for standing in recorded),
        losses=sum(standing.losses for standing in recorded),
        top_cuts=sum(1 for tournament, standing in known if standing.player_id in tournament.cut_player_ids),
        known_cut_entries=len(known),
        cut_unknown=len(with_a_cut) - len(known),
        expected_top_cuts=expected,
    )


def win_rate(stats: EntryStats) -> float | None:
    games = stats.wins + stats.draws + stats.losses
    return stats.wins / games if games else None


def conversion_rate(stats: EntryStats) -> float | None:
    return stats.top_cuts / stats.known_cut_entries if stats.known_cut_entries else None


def conversion_score(stats: EntryStats) -> float | None:
    return 100 * stats.top_cuts / stats.expected_top_cuts if stats.expected_top_cuts else None


def coverage(snapshot: Snapshot) -> dict:
    entries = [standing for tournament in snapshot.tournaments() for standing in tournament.standings]
    with_deck = sum(1 for standing in entries if is_complete(standing))
    return {"entries": len(entries), "with a deck": with_deck, "share": with_deck / len(entries) if entries else 0.0}


def _cut_rates(pairs: list[tuple[Tournament, Standing]]) -> dict:
    recorded = [standing for _, standing in pairs if _has_record(standing)]
    games = sum(standing.wins + standing.draws + standing.losses for standing in recorded)
    wins = sum(standing.wins for standing in recorded)
    cuts = sum(1 for tournament, standing in pairs if standing.player_id in tournament.cut_player_ids)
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
    entries = deck_entries(snapshot)
    if not entries:
        return 0.0
    return sum(1 for standing in entries if commander in standing.commanders) / len(entries)


def is_reliable(entries: int) -> bool:
    return entries >= RELIABLE_ENTRIES
