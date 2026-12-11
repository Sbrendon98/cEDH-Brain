"""What changed between two versions of a deck, card by card and board by board."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterator, Mapping

from cedh_brain.deck import CardEntry, Deck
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


def _entries(deck: Deck) -> Iterator[CardEntry]:
    yield from deck.commanders
    yield from deck.cards
    for entries in deck.extra_boards.values():
        yield from entries


def card_counts(deck: Deck) -> Counter[tuple[str, str]]:
    """Copies per (board, name) over every board; two decks with equal counts hold the same cards."""
    counts: Counter[tuple[str, str]] = Counter()
    for entry in _entries(deck):
        counts[(entry.board, entry.name)] += entry.quantity
    return counts


def change_between(before: Deck, after: Deck) -> DeckChange:
    old = card_counts(before)
    new = card_counts(after)
    keys = sorted(set(old) | set(new))
    added = tuple(CardChange(name, board, new[(board, name)] - old[(board, name)]) for board, name in keys if new[(board, name)] > old[(board, name)])
    removed = tuple(CardChange(name, board, old[(board, name)] - new[(board, name)]) for board, name in keys if old[(board, name)] > new[(board, name)])
    return DeckChange(added=added, removed=removed)
