"""Opening-hand odds and early color access, every expected number by hand."""
import math

import pytest

from cedh_brain.deckstats.hands import (
    color_access,
    hand_odds,
    hypergeom_at_least_one,
    keepable_chance,
    land_count_distribution,
)
from tests.helpers import card, resolved_card, resolved_deck


def chance_at_least_one(population, successes, draws):
    """1 - C(population - successes, draws) / C(population, draws), by hand."""
    return 1 - math.comb(population - successes, draws) / math.comb(population, draws)


def keepable_by_hand(lands, other_sources, library, hand=7, min_sources=2, max_lands=5):
    """Sum of the multivariate hypergeometric over the splits the rule keeps."""
    rest = library - lands - other_sources
    total = math.comb(library, hand)
    return sum(
        math.comb(lands, kept_lands)
        * math.comb(other_sources, kept_sources)
        * math.comb(rest, hand - kept_lands - kept_sources)
        / total
        for kept_lands in range(0, min(lands, max_lands) + 1)
        for kept_sources in range(0, other_sources + 1)
        if kept_lands + kept_sources >= min_sources
        and kept_lands + kept_sources <= hand
        and hand - kept_lands - kept_sources <= rest
    )


def mountains_and_forests(quantity=6):
    return resolved_card(
        "Stomping Ground", quantity, data=card("Stomping Ground", type_line="Land — Mountain Forest", produced_mana=("R", "G"))
    )


def test_hypergeom_at_least_one_counts_the_complement():
    assert hypergeom_at_least_one(99, 0, 7) == 0.0
    assert hypergeom_at_least_one(99, 99, 7) == 1.0
    assert hypergeom_at_least_one(10, 5, 2) == pytest.approx(1 - 10 / 45)
    assert hypergeom_at_least_one(10, -3, 2) == 0.0
    assert 1 - 10 / 45 == pytest.approx(0.7777777777777778)


def test_hypergeom_never_divides_by_zero_on_a_tiny_library():
    assert hypergeom_at_least_one(5, 2, 7) == 1.0
    assert hypergeom_at_least_one(5, 0, 7) == 0.0
    assert hypergeom_at_least_one(10, 3, 0) == 0.0


def test_hypergeom_one_success_or_one_draw_is_the_plain_ratio():
    assert hypergeom_at_least_one(10, 1, 2) == pytest.approx(0.2)
    assert hypergeom_at_least_one(10, 3, 1) == pytest.approx(0.3)


def test_hypergeom_without_a_draw_is_never_a_success_even_when_every_card_is_one():
    assert hypergeom_at_least_one(10, 10, 0) == 0.0
    assert hypergeom_at_least_one(10, 11, 0) == 0.0
    assert hypergeom_at_least_one(0, 5, 3) == 0.0
    assert hypergeom_at_least_one(0, 0, 0) == 0.0


def test_hypergeom_when_every_card_is_a_success_one_draw_is_enough():
    assert hypergeom_at_least_one(10, 10, 1) == 1.0
    assert hypergeom_at_least_one(10, 12, 1) == 1.0
    assert hypergeom_at_least_one(4, 4, 9) == 1.0


def test_hypergeom_cannot_draw_more_cards_than_the_population_holds():
    assert hypergeom_at_least_one(5, 1, 50) == 1.0
    assert hypergeom_at_least_one(5, 4, 5) == 1.0


def test_land_count_distribution_is_the_hypergeometric_over_zero_to_seven():
    distribution = land_count_distribution(36, 99, 7)
    assert sorted(distribution) == list(range(8))
    assert sum(distribution.values()) == pytest.approx(1.0, abs=1e-9)
    assert distribution[3] == pytest.approx(math.comb(36, 3) * math.comb(63, 4) / math.comb(99, 7))
    assert distribution[0] == pytest.approx(math.comb(63, 7) / math.comb(99, 7))


def test_land_count_distribution_of_a_landless_deck_is_all_at_zero():
    assert land_count_distribution(0, 99, 7) == pytest.approx({0: 1.0, **{lands: 0.0 for lands in range(1, 8)}})


def test_land_count_distribution_of_an_impossible_library_is_zero_for_every_hand_size_count():
    assert land_count_distribution(0, -1, 7) == {count: 0.0 for count in range(8)}
    assert land_count_distribution(0, -1, 3) == {count: 0.0 for count in range(4)}


def test_land_count_distribution_draws_the_whole_of_a_library_smaller_than_the_hand():
    # Five cards in the library, four of them lands: a seven-card hand sees all five.
    distribution = land_count_distribution(4, 5, 7)
    assert distribution[4] == pytest.approx(1.0)
    assert sum(distribution.values()) == pytest.approx(1.0, abs=1e-9)


def test_keepable_chance_is_zero_without_any_mana_source():
    assert keepable_chance(lands=0, other_sources=0) == 0.0


def test_keepable_chance_is_certain_when_every_card_is_a_land_and_seven_are_allowed():
    assert keepable_chance(lands=99, other_sources=0, max_lands=7) == 1.0


def test_keepable_chance_with_only_lands_below_the_cap():
    # Six lands among ten cards: keepable hands hold 2 to 5 lands, one or six do not.
    expected = sum(math.comb(6, lands) * math.comb(4, 7 - lands) for lands in range(2, 6)) / math.comb(10, 7)
    assert expected == pytest.approx(116 / 120)
    assert keepable_chance(lands=6, other_sources=0, library=10) == pytest.approx(expected)


def test_keepable_chance_sums_the_multivariate_splits():
    # 10 lands, 5 mana dorks, 5 other cards: library 20, hand 7.
    expected = keepable_by_hand(lands=10, other_sources=5, library=20)
    assert expected == pytest.approx(
        sum(
            math.comb(10, lands) * math.comb(5, sources) * math.comb(5, 7 - lands - sources) / math.comb(20, 7)
            for lands in range(0, 6)
            for sources in range(0, 6)
            if lands + sources >= 2 and lands + sources <= 7 and 7 - lands - sources <= 5
        )
    )
    assert keepable_chance(lands=10, other_sources=5, library=20) == pytest.approx(expected)


def test_keepable_chance_rejects_sources_that_do_not_fit_the_library():
    with pytest.raises(ValueError):
        keepable_chance(lands=10, other_sources=5, library=12)


def test_hand_odds_count_lands_and_other_sources_from_the_card_list():
    deck = resolved_deck(
        cards=(
            resolved_card("Stomping Ground", 36, data=card("Stomping Ground", type_line="Land — Mountain Forest", produced_mana=("R", "G"))),
            resolved_card("Birds of Paradise", 10, data=card("Birds of Paradise", mana_cost="{G}", produced_mana=("W", "U", "B", "R", "G"))),
            resolved_card("Counterspell", 53, data=card("Counterspell", mana_cost="{U}{U}", type_line="Instant")),
        )
    )
    odds = hand_odds(deck)
    assert odds.library == 99
    assert odds.hand == 7
    assert odds.lands == 36
    assert odds.other_sources == 10
    assert odds.basis == "exact"
    assert odds.distribution[3] == pytest.approx(math.comb(36, 3) * math.comb(63, 4) / math.comb(99, 7))
    assert odds.four_or_more == pytest.approx(sum(land_count_distribution(36, 99, 7)[lands] for lands in range(4, 8)))
    assert odds.keepable == pytest.approx(keepable_chance(36, 10, 99, 7))
    assert "at least 2 mana sources" in odds.keepable_rule
    assert "at most 5 lands" in odds.keepable_rule


def test_hand_odds_of_a_deck_whose_cards_are_all_sources():
    deck = resolved_deck(
        cards=(resolved_card("Elvish Mystic", 10, data=card("Elvish Mystic", mana_cost="{G}", produced_mana=("G",))),)
    )
    odds = hand_odds(deck)
    assert odds.library == 10
    assert odds.lands == 0
    assert odds.distribution[0] == pytest.approx(1.0)
    assert odds.four_or_more == 0.0
    # Every card is a source, so every seven-card hand holds at least two.
    assert odds.keepable == pytest.approx(1.0)


def test_hand_odds_of_a_deck_with_no_lands_but_too_few_sources():
    deck = resolved_deck(
        cards=(
            resolved_card("Elvish Mystic", 3, data=card("Elvish Mystic", mana_cost="{G}", produced_mana=("G",))),
            resolved_card("Counterspell", 7, data=card("Counterspell", mana_cost="{U}{U}", type_line="Instant")),
        )
    )
    odds = hand_odds(deck)
    assert odds.library == 10
    assert odds.lands == 0
    assert odds.other_sources == 3
    assert odds.distribution[0] == pytest.approx(1.0)
    # Unkeepable hands hold none or one of the three Mystics:
    # 1 - (C(3,0)C(7,7) + C(3,1)C(7,6)) / C(10,7) = 1 - 22/120.
    assert odds.keepable == pytest.approx(1 - (math.comb(3, 0) * math.comb(7, 7) + math.comb(3, 1) * math.comb(7, 6)) / math.comb(10, 7))


def test_hand_odds_treat_a_modal_card_with_a_land_back_as_a_non_source():
    deck = resolved_deck(
        cards=(
            resolved_card("Island", 1, data=card("Island", type_line="Basic Land — Island", produced_mana=("U",))),
            resolved_card(
                "Bala Ged Recovery // Bala Ged Sanctuary",
                data=card(
                    "Bala Ged Recovery // Bala Ged Sanctuary",
                    mana_cost="{2}{G}",
                    type_line="Sorcery // Land",
                    layout="modal_dfc",
                    front_type_line="Sorcery",
                    produced_mana=("G",),
                ),
            ),
            resolved_card(
                "Esika, God of the Tree // The Prismatic Bridge",
                data=card(
                    "Esika, God of the Tree // The Prismatic Bridge",
                    mana_cost="{1}{G}{G}",
                    type_line="Legendary Creature — God // Legendary Enchantment",
                    layout="modal_dfc",
                    front_type_line="Legendary Creature — God",
                    produced_mana=("G",),
                ),
            ),
        )
    )
    odds = hand_odds(deck)
    assert odds.lands == 1
    # The land back makes mana only once played as a land, so only the front counts:
    # Esika's front produces green, Bala Ged Recovery's front does not.
    assert odds.other_sources == 1
    assert "modal" in odds.land_rule
    assert "non-land back" in odds.land_rule


def test_unresolved_cards_are_counted_in_the_library_but_not_as_sources():
    deck = resolved_deck(
        cards=(
            resolved_card("Island", 4, data=card("Island", type_line="Basic Land — Island", produced_mana=("U",))),
            resolved_card("Mana Dork", 3, data=card("Mana Dork", mana_cost="{1}{U}", produced_mana=("U",))),
            resolved_card("Mystery Card", 3),
        )
    )
    odds = hand_odds(deck)
    # The ten main-deck cards are the library; the three unresolved ones are real
    # draws but count as neither lands nor sources.
    assert odds.library == 10
    assert odds.lands == 4
    assert odds.other_sources == 3
    assert odds.missing == ("Mystery Card",)
    assert odds.distribution[3] == pytest.approx(math.comb(4, 3) * math.comb(6, 4) / math.comb(10, 7))
    expected = sum(
        math.comb(4, lands) * math.comb(3, sources) * math.comb(3, 7 - lands - sources)
        for lands in range(0, 5)
        for sources in range(0, 4)
        if lands + sources >= 2 and lands + sources <= 7 and 7 - lands - sources <= 3
    ) / math.comb(10, 7)
    assert odds.keepable == pytest.approx(expected)
    assert "cards without Scryfall data" in odds.land_rule


def color_deck():
    return resolved_deck(
        cards=(
            resolved_card("Island", 6, data=card("Island", type_line="Basic Land — Island", produced_mana=("U",))),
            resolved_card("Forest", 4, data=card("Forest", type_line="Basic Land — Forest", produced_mana=("G",))),
            resolved_card("Mana Dork", 2, data=card("Mana Dork", mana_cost="{1}{U}", produced_mana=("U",))),
            resolved_card("Mountain", 8, data=card("Mountain", type_line="Basic Land — Mountain", produced_mana=("R",))),
        )
    )


def test_color_access_counts_the_cards_seen_for_each_play_or_draw():
    deck = color_deck()
    assert color_access(deck, "U", 1, on_the_play=True).cards_seen == 7
    assert color_access(deck, "U", 1, on_the_play=False).cards_seen == 8
    assert color_access(deck, "U", 3, on_the_play=True).cards_seen == 9
    assert color_access(deck, "U", 3, on_the_play=True).draws == 2


def test_color_access_reports_the_land_and_all_source_probabilities():
    deck = color_deck()
    access = color_access(deck, "U", 1, on_the_play=True)
    assert access.library == 20
    assert access.lands == 18
    assert access.other_sources == 2
    assert access.land_sources == 6
    assert access.all_sources == 8
    assert access.land_probability == pytest.approx(chance_at_least_one(20, 6, 7))
    assert access.any_probability == pytest.approx(chance_at_least_one(20, 8, 7))
    assert access.basis == "exact"
    assert access.hand == 7


def test_color_access_accepts_a_lower_case_color():
    access = color_access(color_deck(), "u", 1, on_the_play=True)
    assert access.color == "U"
    assert access.all_sources == 8
    assert access.any_probability == pytest.approx(chance_at_least_one(20, 8, 7))


def test_color_access_accepts_colorless_but_refuses_an_unknown_color():
    assert color_access(color_deck(), "C", 1, on_the_play=True).color == "C"
    for color in ("X", "UR", ""):
        with pytest.raises(ValueError):
            color_access(color_deck(), color, 1, on_the_play=True)


def test_color_access_for_a_color_the_deck_does_not_make_is_zero():
    access = color_access(color_deck(), "B", 2, on_the_play=True)
    assert access.land_sources == 0
    assert access.all_sources == 0
    assert access.land_probability == 0.0
    assert access.any_probability == 0.0


def test_color_access_before_the_first_turn_raises():
    with pytest.raises(ValueError):
        color_access(color_deck(), "U", 0, on_the_play=True)


def test_an_empty_main_deck_has_no_land_distribution_and_no_keepable_chance():
    odds = hand_odds(resolved_deck())
    assert (odds.library, odds.hand, odds.lands, odds.other_sources) == (0, 7, 0, 0)
    assert odds.missing == ()
    assert odds.distribution is None
    assert odds.four_or_more is None
    assert odds.keepable is None


def test_one_card_is_enough_for_odds():
    odds = hand_odds(resolved_deck(cards=(resolved_card("Forest", data=card("Forest", type_line="Basic Land — Forest", produced_mana=("G",))),)))
    assert odds.distribution is not None and odds.keepable == 0.0
