"""Edits to a saved deck, and the local card search behind the add-a-card box.

Every edit returns the new deck with the legality warnings for it. A draft is never blocked: an edit that breaks a rule
is applied and labelled. A name may be held on several boards; set_quantity and move_to_board need a single entry and
refuse otherwise. add_card adds to the copy already on the board named, or starts one there.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Mapping

from cedh_brain.cards.store import CardData, CardStore
from cedh_brain.deck import CardEntry, Deck
from cedh_brain.legality import LegalityWarning, legality_warnings
from cedh_brain.snapshot import front_face

MAIN = "main"
COMMANDER = "commander"
SEARCH_LIMIT = 20

Location = tuple[str, int]


class DeckEditError(ValueError):
    """An edit the deck cannot take; the message names the card."""


@dataclass(frozen=True)
class EditResult:
    deck: Deck
    warnings: tuple[LegalityWarning, ...]

    @property
    def legal(self) -> bool:
        return not self.warnings


@dataclass(frozen=True)
class NameHit:
    name: str
    play_rate: float | None


def exact_card(name: str, store: CardStore) -> CardData | None:
    """The card for a typed full name: one bulk request to the store, cached afterwards."""
    return store.get_many([name])[name]


def local_candidates(deck: Deck, field_play_rates: Mapping[str, float], cached_names: Iterable[str] = ()) -> dict[str, float | None]:
    """Every name the add-a-card box may suggest, each with its field play rate (None when the field has none)."""
    deck_names = [entry.name for entries in _boards(deck).values() for entry in entries]
    return {name: field_play_rates.get(name) for name in dict.fromkeys([*deck_names, *cached_names, *field_play_rates])}


def search_candidates(deck: Deck, store: CardStore, field_play_rates: Mapping[str, float]) -> dict[str, float | None]:
    """local_candidates with the cards cached on disk as the card source; no network."""
    return local_candidates(deck, field_play_rates, store.known_names())


def suggest_names(query: str, candidates: Mapping[str, float | None], limit: int = SEARCH_LIMIT) -> tuple[NameHit, ...]:
    """Prefix matches, then substring matches; within each, the higher play rate first, then the name."""
    needle = query.strip().casefold()
    if not needle:
        return ()
    prefix: list[tuple[str, float | None]] = []
    substring: list[tuple[str, float | None]] = []
    for name, rate in candidates.items():
        folded = name.casefold()
        if folded.startswith(needle):
            prefix.append((name, rate))
        elif needle in folded:
            substring.append((name, rate))
    ordered = _by_play_rate(prefix) + _by_play_rate(substring)
    return tuple(NameHit(name, rate) for name, rate in ordered[:limit])


def _by_play_rate(matches: list[tuple[str, float | None]]) -> list[tuple[str, float | None]]:
    """Rated names by play rate, highest first, then unrated names; ties by name."""
    rated = sorted((match for match in matches if match[1] is not None), key=lambda match: (-match[1], match[0]))
    unrated = sorted((match for match in matches if match[1] is None), key=lambda match: match[0])
    return rated + unrated


def add_card(deck: Deck, store: CardStore, name: str, *, board: str = MAIN, quantity: int = 1) -> EditResult:
    return _result(store, _added(deck, name, board, quantity))


def remove_card(deck: Deck, store: CardStore, name: str) -> EditResult:
    return _result(store, _removed(deck, name))


def swap(deck: Deck, store: CardStore, out: str, incoming: str) -> EditResult:
    """Remove the card taken out, then add the incoming card on the same board with the same quantity."""
    (board, _), entry = _single(deck, out)
    return _result(store, _added(_removed(deck, out), incoming, board, entry.quantity))


def set_quantity(deck: Deck, store: CardStore, name: str, quantity: int) -> EditResult:
    _check_quantity(quantity)
    location, entry = _single(deck, name)
    boards = _replaced(_boards(deck), location, replace(entry, quantity=quantity))
    return _result(store, _rebuilt(deck, boards))


def move_to_board(deck: Deck, store: CardStore, name: str, board: str) -> EditResult:
    _check_board(board)
    location, entry = _single(deck, name)
    if location[0] == board:
        return _result(store, deck)
    boards = _without(_boards(deck), [location])
    boards[board] = boards.get(board, ()) + (replace(entry, board=board),)
    return _result(store, _rebuilt(deck, boards))


def _result(store: CardStore, deck: Deck) -> EditResult:
    return EditResult(deck, tuple(legality_warnings(deck, store)))


def _key(name: str) -> str:
    return front_face(name).casefold()


def _boards(deck: Deck) -> dict[str, tuple[CardEntry, ...]]:
    """A fresh mapping of every board to its entries, commanders included. A board may not take a deck list's name."""
    for reserved in (MAIN, COMMANDER):
        if reserved in deck.extra_boards:
            raise DeckEditError(f"A board cannot be named {reserved}; that name belongs to the deck's own list.")
    return {COMMANDER: deck.commanders, MAIN: deck.cards, **deck.extra_boards}


def _rebuilt(deck: Deck, boards: dict[str, tuple[CardEntry, ...]]) -> Deck:
    extra = {board: entries for board, entries in boards.items() if board not in (COMMANDER, MAIN) and entries}
    return replace(deck, commanders=boards[COMMANDER], cards=boards[MAIN], extra_boards=extra)


def _locations(deck: Deck, name: str) -> list[Location]:
    key = _key(name)
    return [(board, index) for board, entries in _boards(deck).items() for index, entry in enumerate(entries) if _key(entry.name) == key]


def _refuse_commander(name: str, locations: list[Location]) -> None:
    if any(board == COMMANDER for board, _ in locations):
        raise DeckEditError(f"{name} is a commander; commanders are not edited here.")


def _single(deck: Deck, name: str) -> tuple[Location, CardEntry]:
    locations = _locations(deck, name)
    if not locations:
        raise DeckEditError(f"{name} is not in the deck.")
    _refuse_commander(name, locations)
    if len(locations) > 1:
        raise DeckEditError(f"{name} is on more than one board; remove it, then add it back.")
    location = locations[0]
    return location, _boards(deck)[location[0]][location[1]]


def _without(boards: dict[str, tuple[CardEntry, ...]], locations: list[Location]) -> dict[str, tuple[CardEntry, ...]]:
    gone = set(locations)
    return {board: tuple(entry for index, entry in enumerate(entries) if (board, index) not in gone) for board, entries in boards.items()}


def _replaced(boards: dict[str, tuple[CardEntry, ...]], location: Location, entry: CardEntry) -> dict[str, tuple[CardEntry, ...]]:
    board, index = location
    entries = boards[board]
    return {**boards, board: entries[:index] + (entry,) + entries[index + 1 :]}


def _check_quantity(quantity: int) -> None:
    if quantity < 1:
        raise DeckEditError("A quantity must be at least 1; remove the card to take it out.")


def _check_board(board: str) -> None:
    if not board or board == COMMANDER:
        raise DeckEditError("Commanders are set on the deck, not added to a board; name a board other than commander.")


def _added(deck: Deck, name: str, board: str, quantity: int) -> Deck:
    """Adds to the copy of the card already on the board named, or starts one there; a draft is never refused."""
    _check_quantity(quantity)
    _check_board(board)
    boards = _boards(deck)
    held = [index for index, entry in enumerate(boards.get(board, ())) if _key(entry.name) == _key(name)]
    if held:
        entry = boards[board][held[0]]
        boards = _replaced(boards, (board, held[0]), replace(entry, quantity=entry.quantity + quantity))
    else:
        boards[board] = boards.get(board, ()) + (CardEntry(name, quantity, board),)
    return _rebuilt(deck, boards)


def _removed(deck: Deck, name: str) -> Deck:
    locations = _locations(deck, name)
    if not locations:
        raise DeckEditError(f"{name} is not in the deck.")
    _refuse_commander(name, locations)
    return _rebuilt(deck, _without(_boards(deck), locations))
