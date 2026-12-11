"""Edit operations on a submitted deck, nothing saved.

The page keeps its unsaved working copy locally; this module only applies one edit to a deck it is given
and returns the deck with its legality warnings, so the page can show them before anything is stored.
"""
from __future__ import annotations

from typing import Any, Mapping

from cedh_brain.cards.store import CardStore
from cedh_brain.deck import Deck
from cedh_brain.edit import EditResult, add_card, move_to_board, remove_card, set_quantity, swap
from cedh_brain.store.codec import deck_from_dict
from cedh_brain.workspace.errors import bad_input
from cedh_brain.workspace.refs import require_text

KINDS = ("add", "remove", "swap", "set_quantity", "move_to_board")


def apply_edit_operation(deck: Deck, store: CardStore, operation: Any) -> EditResult:
    """One edit applied to the deck; the result carries the new deck and its legality warnings."""
    if not isinstance(operation, dict):
        raise bad_input("operation must be an object")
    kind = operation.get("kind")
    try:
        if kind == "add":
            return add_card(
                deck,
                store,
                _name(operation, "name"),
                board=_board(operation),
                quantity=_count(operation, "quantity", 1),
            )
        if kind == "remove":
            return remove_card(deck, store, _name(operation, "name"))
        if kind == "swap":
            return swap(deck, store, _name(operation, "out"), _name(operation, "in"))
        if kind == "set_quantity":
            return set_quantity(deck, store, _name(operation, "name"), _count(operation, "quantity"))
        if kind == "move_to_board":
            return move_to_board(deck, store, _name(operation, "name"), _board(operation))
    except ValueError as error:
        raise bad_input(str(error)) from None
    raise bad_input(f"kind must be one of {', '.join(KINDS)}, not {kind!r}")


def deck_from_body(data: Any) -> Deck:
    """A deck sent as JSON by the page; a value of the wrong shape is bad input, not a crash."""
    if not isinstance(data, dict):
        raise bad_input("deck must be an object")
    try:
        return deck_from_dict(data)
    except (ValueError, KeyError, TypeError) as error:
        raise bad_input(f"deck is not a readable deck: {error}") from None


def _name(operation: Mapping[str, Any], key: str) -> str:
    return require_text(operation.get(key), key, "a card name")


def _board(operation: Mapping[str, Any]) -> str:
    value = operation.get("board", "main")
    if not isinstance(value, str) or not value.strip():
        raise bad_input("board must be a board name")
    return value.strip()


def _count(operation: Mapping[str, Any], key: str, default: int | None = None) -> int:
    value = operation.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise bad_input(f"{key} must be a whole number of at least 1")
    return value


def describe_edit(operation: Any) -> str:
    """A one-line change note for an edit the caller gave no note for."""
    kind = operation.get("kind") if isinstance(operation, dict) else None
    if kind == "add":
        return f"added {operation['name']}"
    if kind == "remove":
        return f"removed {operation['name']}"
    if kind == "swap":
        return f"swapped {operation['out']} for {operation['in']}"
    if kind == "set_quantity":
        return f"set {operation['name']} to {operation['quantity']}"
    if kind == "move_to_board":
        return f"moved {operation['name']} to {operation.get('board', 'main')}"
    return "edited"
