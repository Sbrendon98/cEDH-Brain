"""The tournament field of one commander (a set of names): its entries with card names made comparable.

Definitions:
- a commander is the set of front-face names of a deck's commanders, so a partner pair is one commander and the
  order of its two names does not matter (``cedh_brain.commanders``);
- the field is the entries of ``commander_entries`` (exactly that set) that have a complete decklist, inside an
  optional window that ends at the newest saved tournament (``Snapshot.last_days``) and an optional minimum
  tournament size (``Snapshot.min_players``: standings, with or without a list), both applied before anything is
  counted;
- a deck's ``cards`` are the front-face names of its main-deck cards, without basic lands or any commander, each name
  once; ``duplicates`` gives the copies of each non-basic name held more than once (usually none), and ``basics`` the
  basic lands by quantity;
- an entry's ``cut`` is True or False only in a tournament with ``top_cut > 0 and cut_known`` and only when the entry
  has a player id; otherwise it is None, because an unknown cut is not a miss;
- the cluster of an entry is its player id; an entry with no id is its own cluster (``cluster_key``).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from cedh_brain.commanders import commander_names
from cedh_brain.fieldstats import commander_entries
from cedh_brain.snapshot import Snapshot, Standing, Tournament, front_face, is_complete

_BASIC_NAMES = ("Forest", "Island", "Swamp", "Mountain", "Plains", "Wastes")
BASIC_LANDS: frozenset[str] = frozenset(_BASIC_NAMES) | frozenset(f"Snow-Covered {name}" for name in _BASIC_NAMES)
DEFAULT_WINDOW_DAYS = 180


@dataclass(frozen=True)
class FieldEntry:
    tid: str
    player_id: str
    cards: frozenset[str]
    wins: int | None
    draws: int | None
    losses: int | None
    cut: bool | None
    started_at: int | None
    tournament_size: int
    top_cut: int = 0  # the tournament's top cut size; 0 means it has no cut (an unknown cut keeps its real size)
    tournament_name: str = ""
    player_name: str = ""
    basics: int | None = None  # basic-land cards in the main deck, by quantity; None when the standing has no list
    duplicates: tuple[tuple[str, int], ...] = ()  # (front-face name, copies) of each non-basic name held more than once


@dataclass(frozen=True)
class CommanderField:
    commanders: tuple[str, ...]  # the sorted front-face names of the commander set
    entries: tuple[FieldEntry, ...]
    window_days: int | None
    snapshot_span: tuple[int, int] | None
    min_players: int | None = None

    def __len__(self) -> int:
        return len(self.entries)


def cluster_key(index: int, entry: FieldEntry) -> str:
    """The cluster of an entry: its player id, or, with no id, a key of its own (``index`` is its place in the field)."""
    return entry.player_id or f"~{entry.tid}~{index}"


def normalise_cards(cards: Iterable[str], commanders: Iterable[str] = ()) -> frozenset[str]:
    """Front-face names without basic lands and without any of the commanders' own names."""
    return frozenset({front_face(name) for name in cards} - BASIC_LANDS - commander_names(commanders))


def _cut(tournament: Tournament, standing: Standing) -> bool | None:
    """None without a known cut, and for an entry with no player id: it cannot be matched, so it is unknown."""
    if not (tournament.top_cut and tournament.cut_known and standing.player_id):
        return None
    return standing.player_id in tournament.cut_player_ids


def _basics(standing: Standing) -> int | None:
    """The quantities of the basic-land names (snow-covered and Wastes included); None without a list."""
    if standing.cards is None:
        return None
    return sum(count for name, _, count in standing.cards if front_face(name) in BASIC_LANDS)


def _duplicates(standing: Standing, commanders: frozenset[str]) -> tuple[tuple[str, int], ...]:
    """Each non-basic, non-commander name held more than once, with its total copies; usually none."""
    excluded = BASIC_LANDS | commander_names(commanders)
    totals: dict[str, int] = {}
    for name, _, count in standing.cards or ():
        front = front_face(name)
        if front not in excluded:
            totals[front] = totals.get(front, 0) + count
    return tuple(sorted((name, count) for name, count in totals.items() if count > 1))


def entry_of_standing(tournament: Tournament, standing: Standing, commanders: frozenset[str]) -> FieldEntry:
    return FieldEntry(
        tid=tournament.tid,
        player_id=standing.player_id,
        cards=normalise_cards((name for name, _, _ in standing.cards or ()), commanders),
        wins=standing.wins,
        draws=standing.draws,
        losses=standing.losses,
        cut=_cut(tournament, standing),
        started_at=tournament.started_at,
        tournament_size=len(tournament.standings),
        top_cut=tournament.top_cut or 0,
        tournament_name=tournament.name,
        player_name=standing.player,
        basics=_basics(standing),
        duplicates=_duplicates(standing, commanders),
    )


def windowed(snapshot: Snapshot, since_days: int | None, min_players: int | None) -> Snapshot:
    """The tournaments a field is read from: the window before the newest one, then the minimum size.

    ``min_players`` below 1 is refused.
    """
    if min_players is not None and min_players < 1:
        raise ValueError(f"min_players must be at least 1, not {min_players}")
    window = snapshot if since_days is None else snapshot.last_days(since_days)
    return window if min_players is None else window.min_players(min_players)


def build_field(
    snapshot: Snapshot,
    commanders: Iterable[str],
    *,
    since_days: int | None = DEFAULT_WINDOW_DAYS,
    min_players: int | None = None,
) -> CommanderField:
    """The field of the commander set ``commanders`` (front-face names, any order); the span is that of the tournaments used.

    ``min_players`` keeps tournaments of at least that many players; below 1 is refused.
    """
    window = windowed(snapshot, since_days, min_players)
    names = commander_names(commanders)
    entries = tuple(
        entry_of_standing(tournament, standing, names)
        for tournament, standing in commander_entries(window, names)
        if is_complete(standing)
    )
    return CommanderField(tuple(sorted(names)), entries, since_days, window.span(), min_players)
