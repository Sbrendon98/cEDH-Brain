"""The tournament field of one commander: its entries with card names made comparable.

Definitions:
- the field is the entries of ``commander_entries`` that have a complete decklist, inside an optional window that
  ends at the newest saved tournament (``Snapshot.last_days``);
- a deck's cards are the front-face names of its main-deck cards, basic lands and the commander removed; quantity is
  ignored, so a card played twice is one name (singleton format makes this the same thing, apart from
  relentless-style cards, which is accepted);
- an entry's ``cut`` is True or False only in a tournament with ``top_cut > 0 and cut_known`` and only when the entry
  has a player id; otherwise it is None, because an unknown cut is not a miss;
- the cluster of an entry is its player id; an entry with no id is its own cluster (``cluster_key``).

Limit: partner pairs are not handled as a pair. An entry whose commanders are two names is counted in the field of
each name, as ``commander_entries`` does, and the field's ``commanders`` records only the one name asked for.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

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


@dataclass(frozen=True)
class CommanderField:
    commanders: tuple[str, ...]
    entries: tuple[FieldEntry, ...]
    window_days: int | None
    snapshot_span: tuple[int, int] | None

    def __len__(self) -> int:
        return len(self.entries)


def cluster_key(index: int, entry: FieldEntry) -> str:
    """The cluster of an entry: its player id, or, with no id, a key of its own (``index`` is its place in the field)."""
    return entry.player_id or f"~{entry.tid}~{index}"


def normalise_cards(cards: Iterable[str], commander: str | None = None) -> frozenset[str]:
    """Front-face names without basic lands and without the commander's own name."""
    names = {front_face(name) for name in cards}
    names -= BASIC_LANDS
    if commander is not None:
        names.discard(front_face(commander))
    return frozenset(names)


def _cut(tournament: Tournament, standing: Standing) -> bool | None:
    """None without a known cut, and for an entry with no player id: it cannot be matched, so it is unknown."""
    if not (tournament.top_cut and tournament.cut_known and standing.player_id):
        return None
    return standing.player_id in tournament.cut_player_ids


def _entry(tournament: Tournament, standing: Standing, commander: str) -> FieldEntry:
    return FieldEntry(
        tid=tournament.tid,
        player_id=standing.player_id,
        cards=normalise_cards((name for name, _, _ in standing.cards or ()), commander),
        wins=standing.wins,
        draws=standing.draws,
        losses=standing.losses,
        cut=_cut(tournament, standing),
        started_at=tournament.started_at,
        tournament_size=len(tournament.standings),
    )


def build_field(snapshot: Snapshot, commander: str, *, since_days: int | None = DEFAULT_WINDOW_DAYS) -> CommanderField:
    """The field of ``commander`` (matched on its front face); the span is that of the tournaments used."""
    commander = front_face(commander)
    window = snapshot if since_days is None else snapshot.last_days(since_days)
    entries = tuple(
        _entry(tournament, standing, commander)
        for tournament, standing in commander_entries(window, commander)
        if is_complete(standing)
    )
    return CommanderField((commander,), entries, since_days, window.span())
