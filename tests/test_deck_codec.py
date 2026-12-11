import json
from pathlib import Path

import pytest

from cedh_brain.deck import CardEntry, Deck
from cedh_brain.importers.text import parse_decklist
from cedh_brain.store.codec import deck_from_dict, deck_to_dict

KINNAN = Path(__file__).parent / "fixtures" / "spellbook" / "kinnan-decklist.txt"


def through_json(deck: Deck) -> Deck:
    return deck_from_dict(json.loads(json.dumps(deck_to_dict(deck))))


def test_the_kinnan_decklist_survives_a_json_round_trip():
    deck = parse_decklist(KINNAN.read_text())
    assert through_json(deck) == deck


def test_extra_boards_partners_printings_and_warnings_survive():
    deck = Deck(
        commanders=(
            CardEntry("Thrasios, Triton Hero", 1, "commander", "123", "EOC", ("gc",)),
            CardEntry("Tymna the Weaver", 1, "commander", tags=None),
        ),
        cards=(CardEntry("Sol Ring", 1, "main", "1", "C21", ()), CardEntry("Forest", 3, "main")),
        source_url="https://example.test/deck",
        importer="text",
        extra_boards={"considering": (CardEntry("Mana Crypt", 1, "considering", "4", "2X2"),)},
        warnings=("Unknown card: Mystery Card",),
    )
    assert through_json(deck) == deck


def test_a_field_the_importer_did_not_supply_stays_none_or_empty_as_it_was():
    deck = Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander", tags=None),),
        cards=(CardEntry("Island", 1, "main"),),
    )
    loaded = through_json(deck)
    assert loaded.commanders[0].tags is None
    assert loaded.cards[0].tags == ()
    assert loaded.cards[0].printing is None
    assert loaded.source_url is None
    assert loaded.importer is None


def test_a_hand_edited_quantity_of_the_wrong_type_is_refused():
    data = deck_to_dict(Deck(commanders=(), cards=(CardEntry("Island", 1, "main"),)))
    data["cards"][0]["quantity"] = "two"
    with pytest.raises(ValueError, match="quantity"):
        deck_from_dict(data)


def test_a_warning_that_is_not_text_is_refused():
    data = deck_to_dict(Deck(commanders=(), cards=()))
    data["warnings"] = ["fine", 3]
    with pytest.raises(ValueError, match="warnings"):
        deck_from_dict(data)


def test_extra_boards_named_like_the_main_and_commander_boards_round_trip_apart():
    deck = Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander"),),
        cards=(CardEntry("Island", 1, "main"),),
        extra_boards={
            "main": (CardEntry("Mana Crypt", 1, "main"),),
            "commander": (CardEntry("Thrasios, Triton Hero", 1, "commander"),),
        },
    )
    assert deck_from_dict(deck_to_dict(deck)) == deck
