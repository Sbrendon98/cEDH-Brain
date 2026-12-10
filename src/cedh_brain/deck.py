"""The one deck format that every importer produces."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping


@dataclass(frozen=True)
class CardEntry:
    name: str
    quantity: int
    board: str
    printing: str | None = None
    set_code: str | None = None
    tags: tuple[str, ...] | None = ()


@dataclass(frozen=True)
class Deck:
    commanders: tuple[CardEntry, ...]
    cards: tuple[CardEntry, ...]
    source_url: str | None = None
    importer: str | None = None
    extra_boards: Mapping[str, tuple[CardEntry, ...]] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()

    def all_entries(self) -> tuple[CardEntry, ...]:
        return self.commanders + self.cards

    def card_count(self) -> int:
        return sum(entry.quantity for entry in self.all_entries())

    def quantities(self) -> dict[str, int]:
        totals: dict[str, int] = {}
        for entry in self.all_entries():
            totals[entry.name] = totals.get(entry.name, 0) + entry.quantity
        return totals
