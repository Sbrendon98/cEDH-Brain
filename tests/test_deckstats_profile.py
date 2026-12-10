"""Combo speed and play style: labelled estimates that show their rule and reasons."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from cedh_brain.combos import Combo, ComboReport, parse_combos
from cedh_brain.deckstats.composition import composition
from cedh_brain.deckstats.profile import (
    PLAY_STYLE_RULES,
    ComboSpeed,
    PlayStyle,
    ProfileFacts,
    combo_speed,
    play_style,
    profile_facts,
)
from cedh_brain.deckstats.tags import tag_summary
from tests.helpers import card, resolved_card, resolved_deck

FIXTURE = Path(__file__).parent / "fixtures" / "spellbook" / "find-my-combos-kinnan.json"
RETRIEVED = "2026-12-09T12:00:00+00:00"
KINNAN = "Kinnan, Bonder Prodigy"
VALUES = {
    KINNAN: 2,
    "Basalt Monolith": 3,
    "Bloom Tender": 2,
    "Freed from the Real": 2,
    "Pemmin's Aura": 3,
    "Machine God's Effigy": 3,
    "Devoted Druid": 2,
    "Delighted Halfling": 2,
    "Sanctum Weaver": 3,
    "Pili-Pala": 1,
    "Enduring Vitality": 3,
    "Cryptolith Rite": 3,
    "Marvin, Murderous Mimic": 4,
    "Paradise Mantle": 0,
}


def kinnan_report() -> ComboReport:
    return parse_combos(json.loads(FIXTURE.read_text()), RETRIEVED)


def kinnan_deck(*, without: tuple[str, ...] = ()):
    def built(name):
        return resolved_card(name, data=card(name, mana_cost=f"{{{VALUES[name]}}}", type_line="Creature"))

    return resolved_deck(
        commanders=(built(KINNAN),),
        cards=tuple(built(name) for name in VALUES if name != KINNAN and name not in without),
    )


def value_of(combo: Combo) -> int:
    return sum(VALUES[name] for name in combo.cards)


def combo_of(combo_id: str, *names: str) -> Combo:
    return Combo(id=combo_id, cards=names)


def report_of(*combos: Combo) -> ComboReport:
    return ComboReport(included=combos, almost_included=(), retrieved_at=RETRIEVED)


def facts(**overrides) -> ProfileFacts:
    base = dict(
        fast_mana=0,
        ramp=0,
        draw=0,
        interaction=0,
        free_interaction=0,
        two_card_combos=0,
        average_mana_value=3.0,
        land_count=30,
        nonland_count=60,
    )
    return ProfileFacts(**{**base, **overrides})


# --- combo speed -------------------------------------------------------------


def test_combo_speed_counts_two_card_combos_from_the_parsed_fixture():
    report = kinnan_report()
    two_card = [combo.id for combo in report.included if len(combo.cards) == 2]

    speed = combo_speed(report, kinnan_deck())

    assert two_card == [
        "129-4131",
        "4222-5168",
        "129-4222--140",
        "3525-5168",
        "1562-4762",
        "129-3525--140",
        "1355-4222",
        "1355-3525",
    ]
    assert speed.two_card_count == len(two_card) == 8
    assert speed.included_count == 15


def test_combo_speed_names_the_cheapest_combo_counting_the_commander():
    report = kinnan_report()
    ranked = sorted((value_of(combo), combo.id) for combo in report.included)
    assert ranked[0][0] < ranked[1][0]  # a single cheapest combo, so the test pins one id

    speed = combo_speed(report, kinnan_deck())

    assert (speed.cheapest_value, speed.fastest) == ranked[0]
    assert speed.fastest == "129-1247-4474"  # Kinnan 2 + Pili-Pala 1 + Paradise Mantle 0
    assert speed.basis == "estimate"
    assert speed.confidence == "low"


def test_combo_speed_reasons_state_the_assumption_and_the_winner():
    speed = combo_speed(kinnan_report(), kinnan_deck())

    assert speed.reasons[0] == (
        "mana value of the pieces is a stand-in for how fast the combo comes together; "
        "tutors, ramp and prerequisites are not modelled"
    )
    assert "15 included combos, 8 with two cards" in speed.reasons
    assert "cheapest is 129-1247-4474 at total mana value 3" in speed.reasons


def test_combo_with_a_card_missing_from_the_deck_is_skipped():
    report = kinnan_report()
    deck = kinnan_deck(without=("Paradise Mantle",))
    remaining = [combo for combo in report.included if "Paradise Mantle" not in combo.cards]
    cheapest = min(remaining, key=value_of)  # min keeps the first of equal values, in report order
    expected = (value_of(cheapest), cheapest.id)
    tied = [combo.id for combo in remaining if value_of(combo) == value_of(cheapest)]
    assert len(tied) > 1  # two combos tie, so the report-order rule is what picks one

    speed = combo_speed(report, deck)

    assert (speed.cheapest_value, speed.fastest) == expected
    assert speed.fastest != "129-1247-4474"
    assert speed.included_count == 15
    assert speed.two_card_count == 8
    assert "1 included combo skipped because a card is not in the deck or has no card data" in speed.reasons


def test_two_card_count_trusts_the_cards_not_the_report():
    speed = combo_speed(kinnan_report(), kinnan_deck(without=("Freed from the Real",)))

    assert speed.two_card_count == 8 - 3  # 4222-5168, 129-4222--140, 1355-4222 need it
    assert speed.included_count == 15


def test_a_card_without_scryfall_data_skips_the_combo_but_still_counts_as_present():
    deck = resolved_deck(cards=(resolved_card("Known", data=card("Known", mana_cost="{1}")), resolved_card("Unknown")))
    report = report_of(combo_of("a", "Known", "Unknown"), combo_of("b", "Known", "Known 2"))

    speed = combo_speed(report, deck)

    assert speed.two_card_count == 1
    assert speed.fastest is None
    assert speed.cheapest_value is None
    assert "2 included combos skipped because a card is not in the deck or has no card data" in speed.reasons


def test_lands_in_a_combo_count_zero():
    land = card("Gaea's Cradle", type_line="Land")
    deck = resolved_deck(
        cards=(
            resolved_card("Gaea's Cradle", data=land),
            resolved_card("Ring", data=card("Ring", mana_cost="{2}", type_line="Artifact")),
        )
    )

    speed = combo_speed(report_of(combo_of("land-ring", "Gaea's Cradle", "Ring")), deck)

    assert (speed.fastest, speed.cheapest_value) == ("land-ring", 2)


def test_equal_values_keep_the_first_combo_in_report_order():
    deck = resolved_deck(
        cards=tuple(resolved_card(n, data=card(n, mana_cost="{1}")) for n in ("A", "B", "C"))
    )

    speed = combo_speed(report_of(combo_of("first", "A", "B"), combo_of("second", "B", "C")), deck)

    assert (speed.fastest, speed.cheapest_value) == ("first", 2)


def test_no_included_combos_gives_no_fastest_and_says_so():
    speed = combo_speed(report_of(), kinnan_deck())

    assert speed.fastest is None
    assert speed.cheapest_value is None
    assert (speed.two_card_count, speed.included_count) == (0, 0)
    assert "no combos were found" in speed.reasons
    assert speed.reasons[0].startswith("mana value of the pieces is a stand-in")
    assert speed.basis == "estimate"


# --- play style --------------------------------------------------------------


def test_fast_combo_at_every_threshold_lists_the_deciding_values():
    style = play_style(facts(two_card_combos=3, fast_mana=6, average_mana_value=2.0))

    assert style.label == "fast combo"
    assert style.reasons == (
        "3 two-card combos (rule: 3 or more)",
        "6 fast-mana cards (rule: 6 or more)",
        "average mana value 2.00 (rule: 2.0 or less)",
    )
    assert style.basis == "estimate"


@pytest.mark.parametrize(
    "overrides",
    [
        {"two_card_combos": 2, "fast_mana": 6, "average_mana_value": 2.0},
        {"two_card_combos": 3, "fast_mana": 5, "average_mana_value": 2.0},
        {"two_card_combos": 3, "fast_mana": 6, "average_mana_value": 2.01},
    ],
)
def test_one_step_below_a_fast_combo_threshold_is_not_fast_combo(overrides):
    assert play_style(facts(**overrides)).label == "midrange"


def test_unknown_average_never_satisfies_the_fast_combo_rule_and_the_reason_says_so():
    style = play_style(facts(two_card_combos=3, fast_mana=6, average_mana_value=None))

    assert style.label == "midrange"
    assert "average mana value unknown, so the fast combo rule cannot be met" in style.reasons


def test_known_average_has_no_unknown_average_reason():
    style = play_style(facts())

    assert not any("unknown" in reason for reason in style.reasons)


def test_unknown_average_caveat_only_appears_when_it_could_have_changed_the_label():
    only_average_missing = dict(two_card_combos=3, fast_mana=6, average_mana_value=None)
    caveat = "average mana value unknown, so the fast combo rule cannot be met"

    assert caveat in play_style(facts(**only_average_missing)).reasons
    assert caveat in play_style(facts(**only_average_missing, interaction=8)).reasons
    assert caveat not in play_style(facts(average_mana_value=None)).reasons
    assert caveat not in play_style(facts(average_mana_value=None, two_card_combos=3, fast_mana=5)).reasons
    assert caveat not in play_style(facts(average_mana_value=None, two_card_combos=2, fast_mana=6)).reasons


def test_combo_with_backup_needs_one_combo_and_eight_interaction():
    style = play_style(facts(two_card_combos=1, interaction=8))

    assert style.label == "combo with backup"
    assert style.reasons == (
        "1 two-card combo (rule: 1 or more)",
        "8 interaction cards (rule: 8 or more)",
    )
    assert play_style(facts(two_card_combos=1, interaction=7)).label == "midrange"
    assert play_style(facts(two_card_combos=0, interaction=8)).label == "midrange"


def test_control_needs_twelve_interaction_and_no_combos():
    style = play_style(facts(interaction=12))

    assert style.label == "control"
    assert style.reasons == (
        "12 interaction cards (rule: 12 or more)",
        "0 two-card combos (rule: none)",
    )
    assert play_style(facts(interaction=11)).label == "midrange"
    assert play_style(facts(interaction=12, two_card_combos=1)).label == "combo with backup"


def test_midrange_lists_the_measurements_that_matched_no_row():
    style = play_style(
        facts(two_card_combos=2, fast_mana=4, interaction=7, average_mana_value=2.5)
    )

    assert style.label == "midrange"
    assert style.reasons == (
        "no other row matched: 2 two-card combos, 4 fast-mana cards, "
        "average mana value 2.50, 7 interaction cards",
    )


def test_the_first_matching_row_wins():
    style = play_style(
        facts(two_card_combos=3, fast_mana=6, average_mana_value=2.0, interaction=9)
    )

    assert style.label == "fast combo"
    assert not any("interaction" in reason for reason in style.reasons)


def test_unknown_average_midrange_names_it_in_the_measurements():
    style = play_style(facts(average_mana_value=None))

    assert style.reasons[0] == (
        "no other row matched: 0 two-card combos, 0 fast-mana cards, "
        "average mana value unknown, 0 interaction cards"
    )


@pytest.mark.parametrize("nonlands, confidence", [(0, "low"), (19, "low"), (20, "medium"), (62, "medium")])
def test_confidence_is_low_below_twenty_nonland_cards_and_never_high(nonlands, confidence):
    style = play_style(facts(nonland_count=nonlands))

    assert style.confidence == confidence


def test_low_confidence_says_how_few_cards_were_known():
    style = play_style(facts(nonland_count=19))

    assert "only 19 nonland cards are known (fewer than 20)" in style.reasons
    assert not any("nonland" in reason for reason in play_style(facts(nonland_count=20)).reasons)


def test_rule_text_shows_every_row_and_the_rule_of_thumb_sentence():
    for label in ("fast combo", "combo with backup", "control", "midrange"):
        assert label in PLAY_STYLE_RULES
    assert "Thresholds are this tool's rule of thumb, not an official definition." in PLAY_STYLE_RULES
    for phrase in (
        "3 or more two-card",
        "6 or more fast-mana",
        "2.0 or less",
        "8 or more interaction",
        "12 or more interaction",
    ):
        assert phrase in PLAY_STYLE_RULES


def test_results_are_frozen_estimates():
    assert isinstance(play_style(facts()), PlayStyle)
    assert isinstance(combo_speed(report_of(), kinnan_deck()), ComboSpeed)
    with pytest.raises(AttributeError):
        play_style(facts()).label = "control"


# --- profile facts -----------------------------------------------------------


def profile_deck():
    def built(name, quantity=1, **kwargs):
        return resolved_card(name, quantity, data=card(name, **kwargs))

    return resolved_deck(
        commanders=(built("Boss", mana_cost="{1}", type_line="Artifact Creature", produced_mana=("C",)),),
        cards=(
            built("Sol Ring", mana_cost="{1}", type_line="Artifact", produced_mana=("C",)),
            built("Mana Crypt", mana_cost="{0}", type_line="Artifact", produced_mana=("C",)),
            built("Llanowar", 2, mana_cost="{G}", type_line="Creature", produced_mana=("G",)),
            built("Signet", mana_cost="{2}", type_line="Artifact", produced_mana=("C", "U")),
            built("Big Rock", mana_cost="{3}", type_line="Artifact", produced_mana=("C",)),
            built("Cradle", type_line="Land", produced_mana=("G",)),
            built("Forest", 20, type_line="Basic Land — Forest", produced_mana=("G",)),
            built("Counterspell", mana_cost="{U}{U}", type_line="Instant", oracle_text="Counter target spell."),
            built("Swords", 2, mana_cost="{W}", type_line="Instant", oracle_text="Exile target creature."),
            built(
                "Both",
                3,
                mana_cost="{2}{U}",
                type_line="Instant",
                oracle_text="Counter target spell. Destroy target creature.",
            ),
            built(
                "Force",
                mana_cost="{3}{U}{U}",
                type_line="Instant",
                oracle_text=(
                    "You may pay 1 life and exile a blue card from your hand rather than pay "
                    "this spell's mana cost.\nCounter target spell."
                ),
            ),
            built("Free Wrath", mana_cost="{0}", type_line="Sorcery", oracle_text="Destroy all creatures."),
            built("Brainstorm", mana_cost="{U}", type_line="Instant", oracle_text="Draw three cards."),
        ),
    )


def profile_report() -> ComboReport:
    return report_of(
        combo_of("in-deck-1", "Sol Ring", "Counterspell"),
        combo_of("in-deck-2", "Boss", "Swords"),
        combo_of("card-absent", "Sol Ring", "Not In This Deck"),
        combo_of("three", "Sol Ring", "Counterspell", "Swords"),
    )


def test_profile_facts_read_the_counts_the_rulings_define():
    deck = profile_deck()

    result = profile_facts(deck, tag_summary(deck), profile_report(), composition(deck))

    assert result.fast_mana == 1 + 1 + 1 + 2  # Sol Ring, Mana Crypt, Signet (value 2), 2 Llanowar; not the value-3 rock, lands or commander
    assert result.interaction == 1 + 2 + 3 + 1 + 1  # Counterspell, Swords, Both, Force, Free Wrath
    assert result.free_interaction == 1 + 1  # Force and Free Wrath; Both costs mana
    assert result.two_card_combos == 2
    assert result.land_count == 21
    assert result.nonland_count == 15
    assert result.average_mana_value == composition(deck).average_mana_value


def test_profile_facts_take_ramp_and_draw_from_the_tag_counts():
    deck = profile_deck()
    tags = tag_summary(deck)

    result = profile_facts(deck, tags, report_of(), composition(deck))

    assert result.ramp == tags.counts["ramp"]
    assert result.draw == tags.counts["draw"]
    assert result.draw == 1
    assert result.ramp == 6  # Sol Ring, Mana Crypt, Signet, 2 Llanowar, Big Rock


def test_a_card_tagged_counterspell_and_removal_counts_once_per_copy():
    deck = resolved_deck(
        cards=(
            resolved_card(
                "Both",
                3,
                data=card("Both", oracle_text="Counter target spell. Destroy target creature."),
            ),
        )
    )

    result = profile_facts(deck, tag_summary(deck), report_of(), composition(deck))

    assert result.interaction == 3


def test_a_tagged_name_that_is_not_in_the_deck_adds_no_interaction():
    deck = profile_deck()
    tags = tag_summary(deck)
    tags = replace(
        tags,
        cards={**tags.cards, "counterspell": (*tags.cards["counterspell"], "Ghost")},
        free={**tags.free, "always": (*tags.free["always"], "Ghost")},
    )
    baseline = profile_facts(deck, tag_summary(deck), report_of(), composition(deck))

    result = profile_facts(deck, tags, report_of(), composition(deck))

    assert result.interaction == baseline.interaction
    assert result.free_interaction == baseline.free_interaction


def test_unknown_average_mana_value_is_kept_as_none():
    deck = resolved_deck(cards=(resolved_card("Forest", data=card("Forest", type_line="Basic Land — Forest")),))

    result = profile_facts(deck, tag_summary(deck), report_of(), composition(deck))

    assert result.average_mana_value is None
    assert result.nonland_count == 0
    assert result.land_count == 1


# --- double-faced names, modal land backs, distinct pairs --------------------

ESIKA_FULL = "Esika, God of the Tree // The Prismatic Bridge"
ESIKA_FRONT = "Esika, God of the Tree"


def esika_deck(entry_name: str):
    esika = card(
        entry_name,
        mana_cost="{1}{G}",
        type_line="Legendary Creature — God // Legendary Enchantment",
        layout="transform",
        front_type_line="Legendary Creature — God",
        front_mana_cost="{1}{G}",
    )
    other = card("Other", mana_cost="{1}", type_line="Artifact")
    return resolved_deck(
        cards=(resolved_card(entry_name, data=esika), resolved_card("Other", data=other))
    )


@pytest.mark.parametrize(
    "entry_name, combo_name",
    [(ESIKA_FULL, ESIKA_FRONT), (ESIKA_FRONT, ESIKA_FULL), (ESIKA_FULL, ESIKA_FULL)],
)
def test_double_faced_names_match_by_front_face_in_either_direction(entry_name, combo_name):
    deck = esika_deck(entry_name)
    report = report_of(combo_of("dfc", combo_name, "Other"))

    speed = combo_speed(report, deck)
    result = profile_facts(deck, tag_summary(deck), report, composition(deck))

    assert (speed.fastest, speed.cheapest_value, speed.two_card_count) == ("dfc", 3, 1)
    assert result.two_card_combos == 1


def test_a_commander_with_a_double_faced_name_matches_too():
    commander = resolved_card(ESIKA_FULL, data=card(ESIKA_FULL, mana_cost="{1}{G}", type_line="Creature"))
    other = resolved_card("Other", data=card("Other", mana_cost="{1}"))
    deck = resolved_deck(commanders=(commander,), cards=(other,))

    speed = combo_speed(report_of(combo_of("dfc", ESIKA_FRONT, "Other")), deck)

    assert (speed.fastest, speed.cheapest_value) == ("dfc", 3)


def test_two_included_combos_with_the_same_two_cards_count_once():
    deck = esika_deck(ESIKA_FULL)
    report = report_of(
        combo_of("one", ESIKA_FRONT, "Other"),
        combo_of("two", "Other", ESIKA_FULL),
        combo_of("three", "Other", ESIKA_FRONT, ESIKA_FRONT),
    )

    assert profile_facts(deck, tag_summary(deck), report, composition(deck)).two_card_combos == 1
    assert combo_speed(report, deck).two_card_count == 1


def test_kinnan_fixture_still_has_eight_distinct_two_card_pairs():
    deck = kinnan_deck()

    result = profile_facts(deck, tag_summary(deck), kinnan_report(), composition(deck))

    assert result.two_card_combos == 8


def test_modal_spell_with_a_land_back_is_not_fast_mana_even_with_produced_mana():
    def modal(name, type_line, front):
        return resolved_card(
            name,
            data=card(
                name,
                mana_cost="{1}{G}",
                type_line=type_line,
                layout="modal_dfc",
                front_type_line=front,
                produced_mana=("G",),
            ),
        )

    deck = resolved_deck(
        cards=(
            modal("Spell // Land", "Sorcery // Land", "Sorcery"),
            modal("Creature // Spell", "Creature // Sorcery", "Creature"),
        )
    )

    result = profile_facts(deck, tag_summary(deck), report_of(), composition(deck))

    assert result.fast_mana == 1
