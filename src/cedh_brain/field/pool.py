"""The card pool of a field, and its combos from one Commander Spellbook request."""
from __future__ import annotations

from pathlib import Path

from cedh_brain.cards.store import Fetcher
from cedh_brain.combos import ComboReport, find_combos
from cedh_brain.deck import CardEntry, Deck
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.field.field import CommanderField

POOL_MIN_DECKS = 10


def pool_cards(field: CommanderField, min_decks: int = POOL_MIN_DECKS) -> tuple[str, ...]:
    """Sorted names of cards in at least ``min_decks`` decks; the field's cards exclude basics and the commander."""
    counts: dict[str, int] = {}
    for entry in field.entries:
        for card in entry.cards:
            counts[card] = counts.get(card, 0) + 1
    return tuple(sorted(card for card, count in counts.items() if count >= min_decks))


def field_combos(
    field: CommanderField, cache_dir: Path, fetch: Fetcher = default_fetch, refresh: bool = False
) -> ComboReport:
    """The field's pool as one deck (commander plus every pool card once) through plan 3's cached request."""
    deck = Deck(
        commanders=tuple(CardEntry(name, 1, "commander") for name in field.commanders),
        cards=tuple(CardEntry(name, 1, "main") for name in pool_cards(field)),
    )
    return find_combos(deck, cache_dir, fetch, refresh)
