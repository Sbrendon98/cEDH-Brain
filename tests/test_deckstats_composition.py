import pytest

from cedh_brain.deckstats.composition import card_types, composition, mana_value
from tests.helpers import card, resolved_card, resolved_deck


@pytest.mark.parametrize(
    ("mana_cost", "value"),
    [
        ("{2}{U}{U}", 4),
        ("{X}{R}", 1),
        ("{W/U}{W/U}", 2),
        ("{2/W}{G}", 3),
        ("{G/P}", 1),
        ("", 0),
        ("{0}", 0),
        ("{X}{Y}{Z}", 0),
        ("{S}", 1),
        ("{C}", 1),
        ("{10}{G}", 11),
        ("{W/P}", 1),
    ],
)
def test_mana_value_adds_each_symbol_but_numbers_and_x(mana_cost, value):
    assert mana_value(mana_cost) == value


@pytest.mark.parametrize(
    ("type_line", "types"),
    [
        ("Artifact Creature — Human Soldier", ("Artifact", "Creature")),
        ("Legendary Land", ("Land",)),
        ("Land — Swamp Forest", ("Land",)),
        ("Basic Snow Land — Island", ("Land",)),
        ("Legendary Planeswalker — Kinnan", ("Planeswalker",)),
        ("Kindred Instant — Wizard", ("Kindred", "Instant")),
        ("Tribal Enchantment — Elf", ("Enchantment",)),
        ("", ()),
    ],
)
def test_card_types_keeps_the_type_words_before_the_dash(type_line, types):
    assert card_types(type_line) == types


def test_composition_counts_types_curve_and_average_exactly():
    deck = resolved_deck(
        commanders=(
            resolved_card(
                "Kinnan, Bonder Prodigy",
                data=card(
                    "Kinnan, Bonder Prodigy",
                    mana_cost="{G}{U}",
                    type_line="Legendary Creature — Human Wizard",
                ),
            ),
        ),
        cards=(
            resolved_card("Sol Ring", 2, data=card("Sol Ring", mana_cost="{1}", type_line="Artifact")),
            resolved_card(
                "Counterspell", 2, data=card("Counterspell", mana_cost="{U}{U}", type_line="Instant")
            ),
            resolved_card(
                "Cultivate", data=card("Cultivate", mana_cost="{2}{G}", type_line="Sorcery")
            ),
            resolved_card(
                "Baleful Strix",
                data=card(
                    "Baleful Strix", mana_cost="{U}{B}", type_line="Artifact Creature — Bird"
                ),
            ),
            resolved_card(
                "Island", 3, data=card("Island", type_line="Basic Land — Island")
            ),
            resolved_card(
                "Big Spell", data=card("Big Spell", mana_cost="{7}{R}", type_line="Sorcery")
            ),
        ),
    )

    result = composition(deck)

    assert result.types == {
        "Artifact": 3,
        "Creature": 1,
        "Instant": 2,
        "Sorcery": 2,
        "Land": 3,
    }
    assert result.curve == {1: 2, 2: 3, 3: 1, 7: 1}
    assert result.curve_overflow_from == 7
    assert result.lands == 3
    assert result.nonlands == 7
    assert result.average_mana_value == pytest.approx(19 / 7)
    assert result.commander_values == {"Kinnan, Bonder Prodigy": 2}
    assert result.basis == "exact"
    assert result.missing == ()


def test_commander_is_outside_types_curve_and_average():
    deck = resolved_deck(
        commanders=(
            resolved_card(
                "Kinnan, Bonder Prodigy",
                data=card(
                    "Kinnan, Bonder Prodigy",
                    mana_cost="{G}{U}",
                    type_line="Legendary Creature — Human Wizard",
                ),
            ),
        ),
        cards=(
            resolved_card("Sol Ring", data=card("Sol Ring", mana_cost="{1}", type_line="Artifact")),
        ),
    )

    result = composition(deck)

    assert result.types == {"Artifact": 1}
    assert result.curve == {1: 1}
    assert result.nonlands == 1
    assert result.average_mana_value == 1.0
    assert result.commander_values == {"Kinnan, Bonder Prodigy": 2}


def test_missing_cards_are_excluded_and_listed():
    deck = resolved_deck(
        cards=(
            resolved_card("Sol Ring", data=card("Sol Ring", mana_cost="{1}", type_line="Artifact")),
            resolved_card("Unknown Card"),
        ),
    )

    result = composition(deck)

    assert result.types == {"Artifact": 1}
    assert result.curve == {1: 1}
    assert result.nonlands == 1
    assert result.missing == ("Unknown Card",)


def test_a_modal_double_faced_card_is_curved_by_its_front_face():
    deck = resolved_deck(
        cards=(
            resolved_card(
                "Shatterskull Smashing // Shatterskull, the Hammer Pass",
                data=card(
                    "Shatterskull Smashing // Shatterskull, the Hammer Pass",
                    mana_cost="{X}{R}{R}",
                    type_line="Sorcery // Land",
                    layout="modal_dfc",
                    front_type_line="Sorcery",
                    front_mana_cost="{X}{R}{R}",
                ),
            ),
        ),
    )

    result = composition(deck)

    assert result.types == {"Sorcery": 1}
    assert result.curve == {2: 1}
    assert result.lands == 0
    assert result.nonlands == 1
    assert result.average_mana_value == 2.0


def test_an_empty_deck_has_no_average_and_no_curve():
    result = composition(resolved_deck())

    assert result.types == {}
    assert result.curve == {}
    assert result.lands == 0
    assert result.nonlands == 0
    assert result.average_mana_value is None
    assert result.commander_values == {}
