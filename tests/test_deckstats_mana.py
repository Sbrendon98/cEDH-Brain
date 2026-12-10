import json
from pathlib import Path

import pytest

from cedh_brain.cards.store import CardData
from cedh_brain.deckstats.mana import mana_analysis, pips
from tests.helpers import card, resolved_card, resolved_deck

FIXTURES = Path(__file__).parent / "fixtures" / "scryfall"


@pytest.mark.parametrize(
    ("mana_cost", "expected"),
    [
        ("{1}{U}{U}", {"U": 2}),
        ("{W/U}", {"W": 1, "U": 1}),
        ("{G/P}{G}", {"G": 2}),
        ("{2/W}", {"W": 1}),
        ("{X}{R}", {"R": 1}),
        ("{W/P}", {"W": 1}),
        ("{W}{U}{B}{R}{G}", {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}),
        ("{C}{2}{X}", {}),
        ("", {}),
    ],
)
def test_pips_counts_colors_by_the_written_symbol_rule(mana_cost, expected):
    assert pips(mana_cost) == expected


@pytest.fixture
def sample_deck():
    return resolved_deck(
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
            resolved_card(
                "Island", 3, data=card("Island", type_line="Basic Land — Island", produced_mana=("U",))
            ),
            resolved_card(
                "Forest", 2, data=card("Forest", type_line="Basic Land — Forest", produced_mana=("G",))
            ),
            resolved_card(
                "Birds of Paradise",
                data=card(
                    "Birds of Paradise",
                    mana_cost="{G}",
                    type_line="Creature — Bird",
                    produced_mana=("W", "U", "B", "R", "G"),
                ),
            ),
            resolved_card(
                "Sol Ring",
                data=card(
                    "Sol Ring",
                    mana_cost="{1}",
                    type_line="Artifact",
                    produced_mana=("C", "C"),
                ),
            ),
            resolved_card(
                "Counterspell",
                data=card("Counterspell", mana_cost="{1}{U}{U}", type_line="Instant"),
            ),
            resolved_card(
                "Cultivate",
                data=card("Cultivate", mana_cost="{G}{G}", type_line="Sorcery"),
            ),
        ),
    )


def test_pips_and_sources_are_counted_per_color(sample_deck):
    result = mana_analysis(sample_deck)

    assert result.pips == {"W": 0, "U": 2, "B": 0, "R": 0, "G": 3}
    assert result.pip_share == {"W": 0.0, "U": 0.4, "B": 0.0, "R": 0.0, "G": 0.6}
    assert result.land_sources == {"W": 0, "U": 3, "B": 0, "R": 0, "G": 2}
    assert result.all_sources == {"W": 1, "U": 4, "B": 1, "R": 1, "G": 3}
    assert result.source_share == {"W": 0.1, "U": 0.4, "B": 0.1, "R": 0.1, "G": 0.3}
    assert result.commander_pips == {"W": 0, "U": 1, "B": 0, "R": 0, "G": 1}
    assert result.hybrid_cards == ()
    assert result.lands_without_production == ()
    assert result.free_spell_pips == {}
    assert result.basis == "exact"
    assert result.missing == ()


def test_a_land_without_produced_mana_counts_for_nothing_and_is_listed():
    deck = resolved_deck(
        cards=(
            resolved_card(
                "Mystery Land", 2, data=card("Mystery Land", type_line="Land", produced_mana=())
            ),
            resolved_card(
                "Birds of Paradise",
                data=card(
                    "Birds of Paradise",
                    mana_cost="{G}",
                    type_line="Creature — Bird",
                    produced_mana=("W", "U", "B", "R", "G"),
                ),
            ),
        ),
    )

    result = mana_analysis(deck)

    assert result.lands_without_production == ("Mystery Land",)
    assert result.land_sources == {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0}
    assert result.all_sources == {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}


def test_hybrid_symbols_count_once_per_color_and_list_the_card():
    deck = resolved_deck(
        cards=(
            resolved_card(
                "Hybrid Charm",
                data=card("Hybrid Charm", mana_cost="{W/U}", type_line="Instant"),
            ),
        ),
    )

    result = mana_analysis(deck)

    assert result.pips == {"W": 1, "U": 1, "B": 0, "R": 0, "G": 0}
    assert result.hybrid_cards == ("Hybrid Charm",)


def test_a_modal_double_faced_card_with_a_land_back_counts_its_front_pips_but_is_no_mana_source():
    deck = resolved_deck(
        cards=(
            resolved_card(
                "Shatterskull Smashing // Shatterskull, the Hammer Pass",
                data=card(
                    "Shatterskull Smashing // Shatterskull, the Hammer Pass",
                    mana_cost="{X}{R}{R}",
                    type_line="Sorcery // Land",
                    produced_mana=("R",),
                    layout="modal_dfc",
                    front_type_line="Sorcery",
                    front_mana_cost="{X}{R}{R}",
                ),
            ),
        ),
    )

    result = mana_analysis(deck)

    assert result.pips == {"W": 0, "U": 0, "B": 0, "R": 2, "G": 0}
    assert result.land_sources == {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0}
    assert result.all_sources == {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0}
    assert result.source_share == {color: None for color in "WUBRG"}


def test_a_modal_double_faced_card_whose_back_is_not_a_land_is_still_a_mana_source():
    deck = resolved_deck(
        cards=(
            resolved_card(
                "Rock // Creature",
                data=card(
                    "Rock // Creature",
                    mana_cost="{2}",
                    type_line="Artifact // Creature",
                    produced_mana=("R",),
                    layout="modal_dfc",
                    front_type_line="Artifact",
                ),
            ),
        ),
    )

    assert mana_analysis(deck).all_sources == {"W": 0, "U": 0, "B": 0, "R": 1, "G": 0}


def test_missing_cards_are_excluded_and_listed():
    deck = resolved_deck(
        cards=(
            resolved_card("Counterspell", data=card("Counterspell", mana_cost="{U}{U}", type_line="Instant")),
            resolved_card("Unknown Card"),
        ),
    )

    result = mana_analysis(deck)

    assert result.pips == {"W": 0, "U": 2, "B": 0, "R": 0, "G": 0}
    assert result.missing == ("Unknown Card",)


def test_an_empty_deck_has_zero_pips_and_no_shares():
    result = mana_analysis(resolved_deck())

    assert result.pips == {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0}
    assert result.pip_share == {"W": None, "U": None, "B": None, "R": None, "G": None}
    assert result.land_sources == {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0}
    assert result.all_sources == {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0}
    assert result.source_share == {"W": None, "U": None, "B": None, "R": None, "G": None}
    assert result.free_spell_pips == {}
    assert result.missing == ()


def test_free_spell_pips_counts_the_pips_on_free_cards_only():
    force_of_will = CardData.from_scryfall(
        json.loads((FIXTURES / "force-of-will.json").read_text())
    )
    deck = resolved_deck(
        cards=(
            resolved_card("Force of Will", data=force_of_will),
            resolved_card(
                "Counterspell",
                data=card(
                    "Counterspell",
                    mana_cost="{U}{U}",
                    type_line="Instant",
                    oracle_text="Counter target spell.",
                ),
            ),
        )
    )

    result = mana_analysis(deck)

    assert result.free_spell_pips == {"U": 2}


def test_free_spell_pips_multiplies_by_quantity():
    force_of_will = CardData.from_scryfall(
        json.loads((FIXTURES / "force-of-will.json").read_text())
    )
    deck = resolved_deck(cards=(resolved_card("Force of Will", 2, data=force_of_will),))

    assert mana_analysis(deck).free_spell_pips == {"U": 4}


