import pytest

from cedh_brain.cards.store import CardData
from cedh_brain.deck import CardEntry, Deck
from cedh_brain.edit import (
    DeckEditError,
    add_card,
    move_to_board,
    remove_card,
    set_quantity,
    swap,
)


def card(name, identity=("G",), type_line="Creature — Elf Druid", oracle_text="", commander_legal="legal"):
    return CardData(
        name=name,
        mana_cost="{G}",
        cmc=1,
        type_line=type_line,
        oracle_text=oracle_text,
        color_identity=identity,
        legalities={"commander": commander_legal},
        image_uri=None,
    )


CATALOGUE = {
    card.name: card
    for card in (
        card("Kinnan, Bonder Prodigy", ("G", "U"), "Legendary Creature — Human Artificer"),
        card("Forest", (), "Basic Land — Forest"),
        card("Island", (), "Basic Land — Island"),
        card("Llanowar Elves"),
        card("Sol Ring", (), "Artifact", "{T}: Add {C}{C}."),
        card("Arcane Signet", (), "Artifact"),
        card("Relentless Rats", ("B",), "Creature — Rat", "A deck can have any number of cards named Relentless Rats."),
        card("Banned Card", ("G",), "Creature — Elf", commander_legal="banned"),
        card("Fire // Ice", ("U",), "Instant // Instant"),
    )
}


class Store:
    def __init__(self, cards=CATALOGUE):
        self.cards = cards

    def get_many(self, names):
        return {name: self.cards.get(name) for name in names}


STORE = Store()


def make(*cards, extra=None):
    return Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander"),),
        cards=tuple(CardEntry(name, quantity, "main") for name, quantity in cards),
        extra_boards={board: tuple(entries) for board, entries in (extra or {}).items()},
    )


def kinds(warnings):
    return sorted(warning.kind for warning in warnings)


def test_an_edit_that_keeps_a_deck_legal_returns_no_warnings():
    result = swap(make(("Forest", 98), ("Llanowar Elves", 1)), STORE, "Llanowar Elves", "Sol Ring")
    assert result.warnings == ()
    assert result.legal is True
    assert result.deck.cards == (CardEntry("Forest", 98, "main"), CardEntry("Sol Ring", 1, "main"))


def test_add_puts_the_card_at_the_end_of_the_main_board():
    result = add_card(make(("Forest", 98)), STORE, "Llanowar Elves")
    assert result.deck.cards[-1] == CardEntry("Llanowar Elves", 1, "main")
    assert result.warnings == ()


def test_adding_to_another_board_places_it_there_and_leaves_the_main_board_alone():
    result = add_card(make(("Forest", 99)), STORE, "Sol Ring", board="sideboard")
    assert result.deck.extra_boards == {"sideboard": (CardEntry("Sol Ring", 1, "sideboard"),)}
    assert result.deck.cards == (CardEntry("Forest", 99, "main"),)


def test_a_101_card_deck_is_applied_and_warned():
    result = add_card(make(("Forest", 99)), STORE, "Llanowar Elves")
    assert result.deck.card_count() == 101
    assert kinds(result.warnings) == ["card_total"]
    assert result.legal is False


def test_adding_a_card_the_deck_already_holds_adds_a_copy_and_warns():
    result = add_card(make(("Llanowar Elves", 1), ("Forest", 97)), STORE, "Llanowar Elves")
    assert result.deck.cards[0] == CardEntry("Llanowar Elves", 2, "main")
    assert kinds(result.warnings) == ["copies"]


def test_adding_a_held_card_by_its_front_face_adds_a_copy_under_the_held_name():
    result = add_card(make(("Fire // Ice", 1), ("Forest", 97)), STORE, "Fire")
    assert result.deck.cards[0] == CardEntry("Fire // Ice", 2, "main")
    assert kinds(result.warnings) == ["copies"]


def test_removing_a_split_card_by_its_front_face_takes_it_out():
    result = remove_card(make(("Fire // Ice", 1), ("Forest", 98)), STORE, "Fire")
    assert result.deck.cards == (CardEntry("Forest", 98, "main"),)


def test_adding_a_basic_land_again_adds_to_its_quantity_without_a_copies_warning():
    result = add_card(make(("Forest", 99)), STORE, "Forest")
    assert result.deck.cards == (CardEntry("Forest", 100, "main"),)
    assert kinds(result.warnings) == ["card_total"]


def test_adding_a_card_that_allows_any_number_adds_to_its_quantity():
    result = add_card(make(("Relentless Rats", 1), ("Forest", 98)), STORE, "Relentless Rats", quantity=2)
    assert result.deck.cards[0] == CardEntry("Relentless Rats", 3, "main")
    assert "copies" not in kinds(result.warnings)


def test_adding_a_many_copy_card_held_on_another_board_lands_on_the_board_named():
    deck = make(("Forest", 98), extra={"sideboard": (CardEntry("Relentless Rats", 1, "sideboard"),)})
    result = add_card(deck, STORE, "Relentless Rats")
    assert result.deck.cards[-1] == CardEntry("Relentless Rats", 1, "main")
    assert result.deck.extra_boards == {"sideboard": (CardEntry("Relentless Rats", 1, "sideboard"),)}
    assert kinds(result.warnings) == ["color_identity"]


def test_adding_a_card_outside_the_store_is_applied_and_warned_unknown():
    result = add_card(make(("Forest", 98)), STORE, "Made Up Card")
    assert "Made Up Card" in [entry.name for entry in result.deck.cards]
    assert "unknown_card" in kinds(result.warnings)


def test_a_banned_card_is_applied_and_warned():
    result = add_card(make(("Forest", 98)), STORE, "Banned Card")
    assert "Banned Card" in [entry.name for entry in result.deck.cards]
    assert "banned" in kinds(result.warnings)
    assert result.legal is False


def test_an_off_colour_card_is_applied_and_warned():
    result = add_card(make(("Forest", 98)), STORE, "Relentless Rats")
    assert "Relentless Rats" in [entry.name for entry in result.deck.cards]
    assert "color_identity" in kinds(result.warnings)


def test_a_second_copy_of_an_ordinary_card_is_applied_and_warned():
    result = set_quantity(make(("Llanowar Elves", 1), ("Forest", 98)), STORE, "Llanowar Elves", 2)
    assert result.deck.cards[0] == CardEntry("Llanowar Elves", 2, "main")
    assert "copies" in kinds(result.warnings)


def test_removing_a_card_not_in_the_deck_names_it():
    with pytest.raises(DeckEditError, match="Made Up Card"):
        remove_card(make(("Forest", 99)), STORE, "Made Up Card")


def test_swapping_out_a_card_not_in_the_deck_names_it():
    with pytest.raises(DeckEditError, match="Made Up Card"):
        swap(make(("Forest", 99)), STORE, "Made Up Card", "Sol Ring")


def test_swap_is_remove_then_add():
    deck = make(("Llanowar Elves", 1), ("Forest", 98))
    swapped = swap(deck, STORE, "Llanowar Elves", "Sol Ring")
    stepwise = add_card(remove_card(deck, STORE, "Llanowar Elves").deck, STORE, "Sol Ring")
    assert swapped.deck == stepwise.deck
    assert swapped.warnings == stepwise.warnings


def test_a_swap_keeps_the_board_and_quantity_of_the_card_taken_out():
    deck = make(("Forest", 99), extra={"sideboard": (CardEntry("Sol Ring", 2, "sideboard"),)})
    result = swap(deck, STORE, "Sol Ring", "Arcane Signet")
    assert result.deck.extra_boards == {"sideboard": (CardEntry("Arcane Signet", 2, "sideboard"),)}


def test_a_commander_cannot_be_removed():
    with pytest.raises(DeckEditError, match="commander"):
        remove_card(make(("Forest", 99)), STORE, "Kinnan, Bonder Prodigy")


def test_a_commander_cannot_be_added_to_a_board():
    with pytest.raises(DeckEditError, match="commander"):
        add_card(make(("Forest", 99)), STORE, "Sol Ring", board="commander")


def test_a_quantity_below_one_is_refused_for_add_and_for_set():
    with pytest.raises(DeckEditError):
        add_card(make(("Forest", 99)), STORE, "Sol Ring", quantity=0)
    with pytest.raises(DeckEditError):
        set_quantity(make(("Forest", 99)), STORE, "Forest", 0)


def test_a_card_on_two_boards_cannot_have_its_quantity_set():
    deck = make(("Forest", 98), ("Sol Ring", 1), extra={"sideboard": (CardEntry("Sol Ring", 1, "sideboard"),)})
    with pytest.raises(DeckEditError, match="more than one board"):
        set_quantity(deck, STORE, "Sol Ring", 2)


def test_moving_a_card_keeps_its_quantity():
    result = move_to_board(make(("Forest", 98), ("Sol Ring", 2)), STORE, "Sol Ring", "sideboard")
    assert result.deck.cards == (CardEntry("Forest", 98, "main"),)
    assert result.deck.extra_boards == {"sideboard": (CardEntry("Sol Ring", 2, "sideboard"),)}


def test_moving_a_card_to_the_board_it_is_on_changes_nothing():
    deck = make(("Sol Ring", 2), ("Forest", 98))
    assert move_to_board(deck, STORE, "Sol Ring", "main").deck == deck


def test_moving_a_card_to_the_commander_board_is_refused():
    with pytest.raises(DeckEditError, match="commander"):
        move_to_board(make(("Forest", 98), ("Sol Ring", 2)), STORE, "Sol Ring", "commander")


def test_an_edit_leaves_the_original_deck_as_it_was():
    deck = make(("Forest", 99))
    add_card(deck, STORE, "Sol Ring")
    assert deck == make(("Forest", 99))


def test_an_ordinary_card_held_on_another_board_is_copied_onto_the_board_named():
    deck = make(("Forest", 98), extra={"sideboard": (CardEntry("Llanowar Elves", 1, "sideboard"),)})
    result = add_card(deck, STORE, "Llanowar Elves")
    assert result.deck.cards[-1] == CardEntry("Llanowar Elves", 1, "main")
    assert result.deck.extra_boards == {"sideboard": (CardEntry("Llanowar Elves", 1, "sideboard"),)}
    assert result.warnings == ()


@pytest.mark.parametrize("reserved", ["main", "commander"])
def test_an_extra_board_cannot_take_the_name_of_a_deck_list(reserved):
    deck = make(("Forest", 98), extra={reserved: (CardEntry("Sol Ring", 1, reserved),)})
    with pytest.raises(DeckEditError, match=reserved):
        add_card(deck, STORE, "Llanowar Elves")


def test_moving_the_only_card_off_the_main_board_leaves_it_empty():
    result = move_to_board(make(("Sol Ring", 2)), STORE, "Sol Ring", "sideboard")
    assert result.deck.cards == ()
    assert result.deck.extra_boards == {"sideboard": (CardEntry("Sol Ring", 2, "sideboard"),)}
