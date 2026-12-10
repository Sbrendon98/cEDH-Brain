"""Attach Scryfall data to every card of a deck."""
from __future__ import annotations

from dataclasses import dataclass

from cedh_brain.cards.store import CardData, CardStore
from cedh_brain.deck import CardEntry, Deck


@dataclass(frozen=True)
class ResolvedCard:
    entry: CardEntry
    data: CardData | None


@dataclass(frozen=True)
class ResolvedDeck:
    deck: Deck
    commanders: tuple[ResolvedCard, ...]
    cards: tuple[ResolvedCard, ...]

    @property
    def missing(self) -> tuple[str, ...]:
        """Names the store could not answer, once each, in deck order."""
        names: list[str] = []
        for resolved in self.commanders + self.cards:
            if resolved.data is None and resolved.entry.name not in names:
                names.append(resolved.entry.name)
        return tuple(names)


def resolve_deck(deck: Deck, store: CardStore) -> ResolvedDeck:
    """Look every distinct name up in one call, so the store can ask for them in bulk."""
    found = store.get_many(entry.name for entry in deck.all_entries())
    return ResolvedDeck(
        deck=deck,
        commanders=tuple(ResolvedCard(entry, found[entry.name]) for entry in deck.commanders),
        cards=tuple(ResolvedCard(entry, found[entry.name]) for entry in deck.cards),
    )
