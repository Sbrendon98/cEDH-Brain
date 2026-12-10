"""Tournament records saved locally in a small, normal form."""
from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

DECK_SIZE = 100


@dataclass(frozen=True)
class Standing:
    player: str
    player_id: str
    wins: int
    draws: int
    losses: int
    commanders: tuple[str, ...]
    cards: tuple[tuple[str, str, int], ...] | None


@dataclass(frozen=True)
class Tournament:
    tid: str
    name: str
    started_at: int
    top_cut: int
    standings: tuple[Standing, ...]
    cut_player_ids: frozenset[str]
    cut_known: bool = True


def front_face(name: str) -> str:
    return name.split(" // ")[0].strip()


def is_complete(standing: Standing) -> bool:
    if standing.cards is None or not standing.commanders:
        return False
    return sum(count for _, _, count in standing.cards) + len(standing.commanders) == DECK_SIZE


def _standing(row: dict) -> Standing:
    deck = row.get("deckObj") or {}
    main = deck.get("Mainboard") or {}
    cards = tuple((name, data["id"], data["count"]) for name, data in main.items()) if deck else None
    return Standing(
        player=row.get("name", ""),
        player_id=row.get("id", ""),
        wins=row.get("wins") or 0,
        draws=row.get("draws") or 0,
        losses=row.get("losses") or 0,
        commanders=tuple(front_face(name) for name in (deck.get("Commanders") or {}).keys()),
        cards=cards,
    )


def _cut_ids(rounds: list[dict]) -> frozenset[str]:
    ids = set()
    for played in rounds:
        if not str(played.get("round", "")).lower().startswith("top"):
            continue
        for table in played.get("tables", []):
            for player in table.get("players", []):
                if player.get("id"):
                    ids.add(player["id"])
    return frozenset(ids)


def _has_top_round(rounds: list[dict]) -> bool:
    return any(str(played.get("round", "")).lower().startswith("top") for played in rounds)


def _tournament(item: dict, rounds: list[dict]) -> Tournament:
    top_cut = item.get("topCut") or 0
    return Tournament(
        tid=item["TID"],
        name=item.get("tournamentName") or "",
        started_at=item.get("startDate") or 0,
        top_cut=top_cut,
        standings=tuple(_standing(row) for row in item.get("standings") or []),
        cut_player_ids=_cut_ids(rounds),
        cut_known=top_cut == 0 or _has_top_round(rounds),
    )


def normalise(raw: list[dict], rounds_raw: list[dict] | None = None, *, now: int | None = None) -> list[Tournament]:
    rounds_by_tid = {item["TID"]: item.get("rounds") or [] for item in rounds_raw or []}
    tournaments = []
    for item in raw:
        if now is not None and (item.get("startDate") or 0) > now:
            continue
        tournaments.append(_tournament(item, rounds_by_tid.get(item["TID"], [])))
    return tournaments


def to_records(tournaments: Iterable[Tournament]) -> list[dict]:
    records = []
    for tournament in tournaments:
        standings = []
        for standing in tournament.standings:
            standings.append(
                {
                    "player": standing.player,
                    "player_id": standing.player_id,
                    "wins": standing.wins,
                    "draws": standing.draws,
                    "losses": standing.losses,
                    "commanders": list(standing.commanders),
                    "cards": [list(card) for card in standing.cards] if standing.cards is not None else None,
                }
            )
        records.append(
            {
                "tid": tournament.tid,
                "name": tournament.name,
                "started_at": tournament.started_at,
                "top_cut": tournament.top_cut,
                "cut": sorted(tournament.cut_player_ids),
                "cut_known": tournament.cut_known,
                "standings": standings,
            }
        )
    return records


def from_records(records: list[dict]) -> list[Tournament]:
    tournaments = []
    for record in records:
        standings = []
        for row in record["standings"]:
            cards = tuple((card[0], card[1], card[2]) for card in row["cards"]) if row["cards"] is not None else None
            standings.append(
                Standing(
                    player=row["player"],
                    player_id=row["player_id"],
                    wins=row["wins"],
                    draws=row["draws"],
                    losses=row["losses"],
                    commanders=tuple(row["commanders"]),
                    cards=cards,
                )
            )
        tournaments.append(
            Tournament(
                tid=record["tid"],
                name=record["name"],
                started_at=record["started_at"],
                top_cut=record["top_cut"],
                standings=tuple(standings),
                cut_player_ids=frozenset(record["cut"]),
                cut_known=record.get("cut_known", True),
            )
        )
    return tournaments


class Snapshot:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._by_tid: dict[str, Tournament] = {t.tid: t for t in self._read()}

    def _read(self) -> list[Tournament]:
        if not self.path.exists():
            return []
        with gzip.open(self.path, "rt", encoding="utf-8") as handle:
            return from_records([json.loads(line) for line in handle])

    def tournaments(self) -> list[Tournament]:
        return sorted(self._by_tid.values(), key=lambda t: (t.started_at, t.tid))

    def merge(self, tournaments: Iterable[Tournament]) -> int:
        added = 0
        for tournament in tournaments:
            if tournament.tid not in self._by_tid:
                self._by_tid[tournament.tid] = tournament
                added += 1
        return added

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        with gzip.open(temporary, "wt", encoding="utf-8") as handle:
            for record in to_records(self.tournaments()):
                handle.write(json.dumps(record, separators=(",", ":")) + "\n")
        temporary.replace(self.path)

    def span(self) -> tuple[int, int] | None:
        starts = [t.started_at for t in self._by_tid.values()]
        return (min(starts), max(starts)) if starts else None
