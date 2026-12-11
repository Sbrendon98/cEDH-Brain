"""Unit pins for the workspace's request-side pieces: references, preview tokens and edit operations.

Each test here pins one behaviour a mutation run survived; together they hold the request boundary shut.
"""
from __future__ import annotations

import pytest

from cedh_brain.deck import CardEntry, Deck
from cedh_brain.workspace.errors import ApiError
from cedh_brain.workspace.preview import apply_edit_operation, describe_edit
from cedh_brain.workspace.refs import DeckRef, Previews, Query, ref_from, ref_from_body


def deck(commanders=("Kinnan, Bonder Prodigy",), extra=None) -> Deck:
    cards = tuple(CardEntry(name, 1, "main") for name in ("Sol Ring", "Forest"))
    return Deck(
        tuple(CardEntry(name, 1, "commander") for name in commanders),
        cards,
        extra_boards={board: tuple(CardEntry(name, 1, board) for name in names) for board, names in (extra or {}).items()},
    )


class Store:
    """A card store that knows nothing: every edit's card is unknown, warned about and still applied."""

    def get_many(self, names):
        return {name: None for name in names}


# --- deck references --------------------------------------------------------------------------


def test_a_body_version_must_be_a_whole_number():
    assert ref_from_body({"deck_id": "a"}) == DeckRef("a", None, None)
    with pytest.raises(ApiError, match="whole number"):
        ref_from_body({"deck_id": "a", "version": "2"})
    with pytest.raises(ApiError, match="whole number"):
        ref_from_body({"deck_id": "a", "version": True})


def test_a_body_reference_names_exactly_one_deck():
    with pytest.raises(ApiError, match="exactly one"):
        ref_from_body({})
    with pytest.raises(ApiError, match="exactly one"):
        ref_from_body({"deck_id": "a", "token": "t"})
    assert ref_from_body({"token": "t"}) == DeckRef(None, None, "t")


def test_a_reference_from_the_query_takes_a_version_for_its_own_name():
    query = Query("first=kraum-tymna&first_version=3&second=preview%3Aabc")
    assert ref_from(query, "first") == DeckRef("kraum-tymna", 3, None)
    assert ref_from(query, "second") == DeckRef(None, None, "abc")


# --- preview tokens ----------------------------------------------------------------------------


def test_a_preview_token_is_twelve_hex_characters_and_equal_for_equal_decks():
    previews = Previews()
    first = previews.remember(deck())
    second = previews.remember(deck())
    assert first == second
    assert len(first) == 12
    int(first, 16)


def test_equal_decks_get_one_token_whatever_order_their_boards_were_built_in():
    """The digest sorts keys, so the insertion order of equal boards cannot make two equal decks differ."""
    first = deck(extra={"Consider": ("Counterspell",), "Sideboard": ("Force of Will",)})
    second = deck(extra={"Sideboard": ("Force of Will",), "Consider": ("Counterspell",)})
    assert Previews().remember(first) == Previews().remember(second)


def test_different_decks_get_different_tokens():
    previews = Previews()
    assert previews.remember(deck()) != previews.remember(deck(commanders=("Tymna the Weaver",)))


def test_previews_evict_the_oldest_beyond_the_limit_and_keep_exactly_the_limit():
    previews = Previews(limit=2)
    first = previews.remember(deck(("Kinnan, Bonder Prodigy",)))
    second = previews.remember(deck(("Tymna the Weaver",)))
    assert previews.deck(first) is not None and previews.deck(second) is not None
    third = previews.remember(deck(("Kraum, Ludevic's Opus",)))
    with pytest.raises(ApiError, match="unknown preview token"):
        previews.deck(first)
    assert previews.deck(second) is not None and previews.deck(third) is not None


STORE = Store()


# --- edit operations ---------------------------------------------------------------------------


def test_a_board_must_be_a_non_blank_name():
    working = deck()
    for board in ("   ", "", 3, None):
        with pytest.raises(ApiError, match=r"^bad input: board must be a board name$"):
            apply_edit_operation(
                working, STORE, {"kind": "move_to_board", "name": "Sol Ring", "board": board}
            )


def test_a_quantity_must_be_a_whole_number_of_at_least_one():
    working = deck()
    for quantity in (0, -1, True, "2", 1.5, None):
        with pytest.raises(ApiError, match="whole number"):
            apply_edit_operation(working, STORE, {"kind": "add", "name": "Mox Opal", "quantity": quantity})


def test_a_missing_quantity_defaults_to_one_and_a_named_quantity_is_kept():
    result = apply_edit_operation(deck(), STORE, {"kind": "add", "name": "Mox Opal"})
    assert [entry.quantity for entry in result.deck.cards if entry.name == "Mox Opal"] == [1]
    result = apply_edit_operation(deck(), STORE, {"kind": "add", "name": "Mox Opal", "quantity": 2})
    assert [entry.quantity for entry in result.deck.cards if entry.name == "Mox Opal"] == [2]


def test_the_default_note_names_the_move_and_its_board():
    assert describe_edit({"kind": "move_to_board", "name": "Sol Ring"}) == "moved Sol Ring to main"
    assert describe_edit({"kind": "move_to_board", "name": "Sol Ring", "board": "Consider"}) == (
        "moved Sol Ring to Consider"
    )
