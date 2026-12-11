"""What changed between two versions of a deck, card by card and board by board."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Mapping

from cedh_brain.deck import Deck
from cedh_brain.store.codec import count_field, text_field


@dataclass(frozen=True)
class CardChange:
    name: str
    board: str
    quantity: int

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "board": self.board, "quantity": self.quantity}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CardChange":
        return cls(name=text_field(data, "name"), board=text_field(data, "board"), quantity=count_field(data, "quantity"))


@dataclass(frozen=True)
class DeckChange:
    added: tuple[CardChange, ...] = ()
    removed: tuple[CardChange, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"added": [change.to_dict() for change in self.added], "removed": [change.to_dict() for change in self.removed]}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DeckChange":
        return cls(
            added=tuple(CardChange.from_dict(item) for item in data["added"]),
            removed=tuple(CardChange.from_dict(item) for item in data["removed"]),
        )


def card_counts(deck: Deck) -> Counter[tuple[str, str, str]]:
    """Copies per (section, board, name). The section keeps an extra board named like a main board apart from it."""
    counts: Counter[tuple[str, str, str]] = Counter()
    for entry in deck.commanders:
        counts[("commanders", entry.board, entry.name)] += entry.quantity
    for entry in deck.cards:
        counts[("cards", entry.board, entry.name)] += entry.quantity
    for board, entries in deck.extra_boards.items():
        for entry in entries:
            counts[("extra", board, entry.name)] += entry.quantity
    return counts


def change_between(before: Deck, after: Deck) -> DeckChange:
    old = card_counts(before)
    new = card_counts(after)
    keys = sorted(set(old) | set(new))
    added = tuple(CardChange(key[2], key[1], new[key] - old[key]) for key in keys if new[key] > old[key])
    removed = tuple(CardChange(key[2], key[1], old[key] - new[key]) for key in keys if old[key] > new[key])
    return DeckChange(added=added, removed=removed)
