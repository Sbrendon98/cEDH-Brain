"""Counted interaction, ramp, card draw and free spells from real card text."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from cedh_brain.cards.store import CardData
from cedh_brain.deckstats.tags import CATEGORIES, Tag, tag_card, tag_summary
from tests.helpers import card, resolved_card, resolved_deck

FIXTURES = Path(__file__).parent / "fixtures" / "scryfall"


def fixture(slug: str) -> CardData:
    return CardData.from_scryfall(json.loads((FIXTURES / f"{slug}.json").read_text()))


def tagged(slug: str, quantity: int = 1):
    data = fixture(slug)
    return resolved_card(data.name, quantity, data=data)


def categories(card_data: CardData) -> tuple[str, ...]:
    return tuple(tag.category for tag in tag_card(card_data))


def free_tag(card_data: CardData) -> Tag:
    return next(tag for tag in tag_card(card_data) if tag.category == "free")


def test_counterspell_is_a_counterspell_with_the_matched_sentence_as_evidence():
    tags = tag_card(fixture("counterspell"))

    assert [(tag.category, tag.evidence, tag.condition) for tag in tags] == [
        ("counterspell", "Counter target spell.", None)
    ]


def test_flusterstorm_is_a_counterspell():
    assert categories(fixture("flusterstorm")) == ("counterspell",)


def test_swords_to_plowshares_is_removal_and_not_free():
    tags = tag_card(fixture("swords-to-plowshares"))

    assert [tag.category for tag in tags] == ["removal"]
    assert tags[0].evidence == "Exile target creature."
    assert tags[0].condition is None


def test_force_of_will_is_a_counterspell_and_conditionally_free():
    force = fixture("force-of-will")

    assert categories(force) == ("counterspell", "free")
    free = free_tag(force)
    assert free.condition is not None
    assert "exile a blue card from your hand" in free.condition
    assert free.evidence == free.condition

    summary = tag_summary(resolved_deck(cards=(tagged("force-of-will"),)))

    assert summary.counts["counterspell"] == 1
    assert summary.counts["free"] == 1
    assert summary.free == {"always": (), "conditional": ("Force of Will",)}
    assert "exile a blue card from your hand" in summary.conditions["Force of Will"]


def test_deflecting_swat_is_only_free():
    assert categories(fixture("deflecting-swat")) == ("free",)


def test_reminder_text_is_not_matched_as_rules_text():
    bloodbraid = fixture("bloodbraid-elf")
    vision = fixture("ancestral-vision")

    # Both phrases exist only inside parentheses.
    assert "without paying its mana cost" in bloodbraid.oracle_text
    assert "without paying its mana cost" in vision.oracle_text
    assert "free" not in categories(bloodbraid)
    assert "free" not in categories(vision)


def test_evoke_creatures_are_conditionally_free():
    fury = free_tag(fixture("fury"))
    solitude = free_tag(fixture("solitude"))

    assert "Evoke" in fury.condition
    assert "Exile a red card" in fury.condition
    assert "Evoke" in solitude.condition
    assert "Exile a white card" in solitude.condition


@pytest.mark.parametrize(
    ("slug", "phrase"),
    [
        ("deflecting-swat", "commander"),
        ("fierce-guardianship", "commander"),
        ("snuff-out", "pay 4 life"),
    ],
)
def test_conditionally_free_cards_show_the_full_condition_sentence(slug, phrase):
    data = fixture(slug)

    assert "free" in categories(data)
    free = free_tag(data)
    assert free.condition is not None
    assert phrase in free.condition

    summary = tag_summary(resolved_deck(cards=(tagged(slug),)))

    assert summary.free == {"always": (), "conditional": (data.name,)}
    assert phrase in summary.conditions[data.name]


def test_pact_of_negation_is_always_free_and_shows_the_upkeep_note():
    pact = fixture("pact-of-negation")

    assert categories(pact) == ("counterspell", "free")
    free = free_tag(pact)
    assert free.evidence == "{0}"
    assert free.condition is not None
    assert "pay {3}{U}{U}" in free.condition
    assert "lose the game" in free.condition

    summary = tag_summary(resolved_deck(cards=(tagged("pact-of-negation"),)))

    assert summary.free == {"always": ("Pact of Negation",), "conditional": ()}
    assert "pay {3}{U}{U}" in summary.conditions["Pact of Negation"]


def test_mental_misstep_is_not_free_because_its_phyrexian_cost_is_not_zero_and_the_text_never_says_so():
    # {U/P} is neither {0} nor an empty cost, and the text has no
    # "without paying" or "rather than pay" phrase, so the stated rules do not
    # make it free even though it can be paid with 2 life.
    misstep = fixture("mental-misstep")
    assert misstep.front_mana_cost == "{U/P}"

    assert categories(misstep) == ("counterspell",)
    summary = tag_summary(resolved_deck(cards=(tagged("mental-misstep"),)))
    assert summary.free == {"always": (), "conditional": ()}
    assert summary.conditions == {}


@pytest.mark.parametrize(
    "slug",
    ["sol-ring", "mana-vault", "birds-of-paradise", "rampant-growth", "mox-diamond"],
)
def test_cards_that_add_mana_or_fetch_a_land_are_ramp(slug):
    assert "ramp" in categories(fixture(slug))


def test_the_add_rule_fires_on_text_without_produced_mana():
    dark_ritual = card(
        "Dark Ritual",
        mana_cost="{B}",
        type_line="Instant",
        oracle_text="Add {B}{B}{B}.",
    )

    assert categories(dark_ritual) == ("ramp",)


@pytest.mark.parametrize(
    "slug", ["dockside-extortionist", "smothering-tithe", "mana-drain"]
)
def test_scryfall_produced_mana_makes_a_card_ramp(slug):
    tag = next(tag for tag in tag_card(fixture(slug)) if tag.category == "ramp")

    assert tag.evidence.startswith("produces ")


def test_damage_dealt_to_you_is_not_removal():
    # Mana Vault says "it deals 1 damage to you"; the removal rule needs "to target".
    mana_vault = fixture("mana-vault")

    assert "deals 1 damage to you" in mana_vault.oracle_text
    assert "removal" not in categories(mana_vault)


def test_a_land_with_produced_mana_is_never_ramp():
    boseiju = fixture("boseiju-who-endures")

    assert boseiju.is_land
    assert boseiju.produced_mana == ("G",)
    assert "ramp" not in categories(boseiju)
    # The same land's channel ability destroys an opponent's permanent.
    assert "removal" in categories(boseiju)


@pytest.mark.parametrize("slug", ["rhystic-study", "brainstorm"])
def test_cards_that_draw_a_card_are_draw(slug):
    assert "draw" in categories(fixture(slug))


@pytest.mark.parametrize(
    "oracle_text",
    ["Target player draws a card.", "Target opponent draws a card."],
)
def test_a_clause_that_draws_for_an_opponent_is_not_counted(oracle_text):
    data = card("Opponent Draw", type_line="Enchantment", oracle_text=oracle_text)

    assert "draw" not in categories(data)


@pytest.mark.parametrize(
    "slug", ["orcish-bowmasters", "smothering-tithe", "ancestral-vision"]
)
def test_real_opponent_draws_are_not_counted(slug):
    assert "draw" not in categories(fixture(slug))


def test_a_wheel_that_each_player_draws_from_is_counted():
    assert "draw" in categories(fixture("wheel-of-fortune"))


@pytest.mark.parametrize(
    "oracle_text",
    ["Players can't draw a card.", "You don't draw a card."],
)
def test_a_negated_draw_is_not_counted(oracle_text):
    data = card("No Draw", type_line="Enchantment", oracle_text=oracle_text)

    assert "draw" not in categories(data)


def test_mishra_s_bauble_is_always_free_by_its_zero_cost():
    bauble = fixture("mishra-s-bauble")

    assert free_tag(bauble).evidence == "{0}"
    summary = tag_summary(resolved_deck(cards=(tagged("mishra-s-bauble"),)))

    assert summary.free["always"] == ("Mishra's Bauble",)
    assert summary.free["conditional"] == ()


def test_lands_tokens_and_empty_costs_get_no_free_tag():
    boseiju = fixture("boseiju-who-endures")
    token = card("Treasure", mana_cost="{0}", type_line="Token Artifact — Treasure")
    vision = fixture("ancestral-vision")

    assert boseiju.is_land and boseiju.front_mana_cost == ""
    assert vision.front_mana_cost == ""
    assert "free" not in categories(boseiju)
    assert "free" not in categories(token)
    assert "free" not in categories(vision)


def test_the_free_sets_are_disjoint_and_an_explicit_zero_cost_wins():
    pitch_zero = card(
        "Pitch Zero",
        mana_cost="{0}",
        type_line="Artifact",
        oracle_text=(
            "You may exile a blue card from your hand rather than pay this "
            "spell's mana cost."
        ),
    )

    assert categories(pitch_zero) == ("free",)
    free = free_tag(pitch_zero)
    assert free.evidence == "{0}"
    assert free.condition is None

    summary = tag_summary(
        resolved_deck(cards=(resolved_card("Pitch Zero", data=pitch_zero),))
    )
    assert summary.free == {"always": ("Pitch Zero",), "conditional": ()}
    assert summary.counts["free_always"] + summary.counts["free_conditional"] == (
        summary.counts["free"]
    )


def test_removal_that_only_targets_your_own_permanent_is_not_removal():
    own = card(
        "Careful Demolition",
        type_line="Instant",
        oracle_text="Destroy target artifact you control.",
    )
    opponent = card(
        "Shatter",
        type_line="Instant",
        oracle_text="Destroy target artifact an opponent controls.",
    )

    assert "removal" not in categories(own)
    assert "removal" in categories(opponent)


def test_the_you_control_exclusion_is_scoped_to_the_target_phrase():
    sacrifice = card(
        "Sacrifice Outlet",
        type_line="Enchantment",
        oracle_text="Sacrifice an artifact you control: Destroy target creature.",
    )
    own = card(
        "Careful Demolition",
        type_line="Instant",
        oracle_text="Destroy target creature you control.",
    )
    rift = fixture("cyclonic-rift")

    assert "removal" in categories(sacrifice)
    assert "removal" not in categories(own)
    assert "removal" in categories(rift)


@pytest.mark.parametrize(
    ("slug", "condition"),
    [
        ("chain-of-vapor", None),
        ("cyclonic-rift", None),
        ("wrath-of-god", "affects all"),
        ("solitude", None),
        ("lightning-bolt", None),
        ("fury", None),
        ("orcish-bowmasters", None),
    ],
)
def test_every_removal_branch_matches_real_cards(slug, condition):
    tags = [tag for tag in tag_card(fixture(slug)) if tag.category == "removal"]

    assert len(tags) == 1
    assert tags[0].condition == condition


def test_the_minus_x_minus_x_and_exile_all_branches_match():
    shrink = card(
        "Shrink",
        type_line="Instant",
        oracle_text="Target creature gets -3/-3 until end of turn.",
    )
    sweep = card("Final Exile", type_line="Sorcery", oracle_text="Exile all creatures.")

    assert [(tag.category, tag.condition) for tag in tag_card(shrink)] == [
        ("removal", None)
    ]
    assert [(tag.category, tag.condition) for tag in tag_card(sweep)] == [
        ("removal", "affects all")
    ]


def test_a_leading_bullet_is_stripped_from_evidence():
    data = card(
        "Bullet Removal",
        type_line="Instant",
        oracle_text="• Destroy target creature.",
    )

    tag = tag_card(data)[0]

    assert tag.category == "removal"
    assert tag.evidence == "Destroy target creature."


def test_a_card_with_two_matching_clauses_counts_once_per_category():
    data = card(
        "Double Duty",
        mana_cost="{U}",
        type_line="Instant",
        oracle_text="Counter target spell. Counter all other spells.",
    )

    assert categories(data) == ("counterspell",)
    summary = tag_summary(resolved_deck(cards=(resolved_card("Double Duty", data=data),)))
    assert summary.counts["counterspell"] == 1
    assert summary.cards["counterspell"] == ("Double Duty",)


def test_a_card_with_tags_in_two_categories_counts_in_each():
    data = card(
        "Spite and Study",
        mana_cost="{U}{U}",
        type_line="Instant",
        oracle_text="Counter target spell. Draw a card.",
    )

    assert categories(data) == ("counterspell", "draw")
    summary = tag_summary(resolved_deck(cards=(resolved_card("Spite and Study", data=data),)))
    assert summary.counts["counterspell"] == 1
    assert summary.counts["draw"] == 1


def test_counts_multiply_by_quantity_and_list_each_name_once():
    deck = resolved_deck(
        cards=(
            tagged("counterspell", 2),
            tagged("flusterstorm", 3),
            tagged("counterspell", 1),
        )
    )

    summary = tag_summary(deck)

    assert summary.counts["counterspell"] == 6
    assert summary.cards["counterspell"] == ("Counterspell", "Flusterstorm")


def test_missing_cards_are_excluded_from_counts_and_listed():
    deck = resolved_deck(
        cards=(tagged("counterspell"), resolved_card("Unknown Card"))
    )

    summary = tag_summary(deck)

    assert summary.counts["counterspell"] == 1
    assert summary.missing == ("Unknown Card",)
    assert all("Unknown Card" not in names for names in summary.cards.values())


def test_tag_summary_on_a_five_card_deck_counts_each_category():
    deck = resolved_deck(
        cards=(
            tagged("force-of-will"),
            tagged("sol-ring"),
            tagged("brainstorm"),
            tagged("swords-to-plowshares"),
            resolved_card("Unknown Card"),
        )
    )

    summary = tag_summary(deck)

    assert summary.basis == "counted"
    assert summary.counts == {
        "counterspell": 1,
        "removal": 1,
        "ramp": 1,
        "draw": 1,
        "free": 1,
        "free_always": 0,
        "free_conditional": 1,
    }
    assert summary.cards == {
        "counterspell": ("Force of Will",),
        "removal": ("Swords to Plowshares",),
        "ramp": ("Sol Ring",),
        "draw": ("Brainstorm",),
        "free": ("Force of Will",),
    }
    assert summary.free == {"always": (), "conditional": ("Force of Will",)}
    assert summary.missing == ("Unknown Card",)


def test_every_category_carries_its_written_rule():
    summary = tag_summary(resolved_deck())

    assert set(summary.rules) == set(CATEGORIES)
    assert "counter target" in summary.rules["counterspell"]
    assert "you control" in summary.rules["removal"]
    assert "produced_mana" in summary.rules["ramp"]
    assert "lands are never ramp" in summary.rules["ramp"]
    assert "target player draws" in summary.rules["draw"]
    assert "{0}" in summary.rules["free"]


def test_the_summary_states_its_limits():
    summary = tag_summary(resolved_deck())

    assert summary.limits == (
        "Tutors, rituals' timing, wheel timing and effects the text rules do not "
        "recognise are not categorised; counts show the cards behind them so a "
        "miss can be seen."
    )


def test_a_modal_card_with_a_land_back_is_not_ramp_by_produced_mana():
    modal = card(
        "Spell // Land",
        mana_cost="{2}{G}",
        type_line="Sorcery // Land",
        layout="modal_dfc",
        front_type_line="Sorcery",
        produced_mana=("G",),
    )

    assert "ramp" not in categories(modal)


def test_a_modal_card_with_a_land_back_is_not_ramp_by_its_text_either():
    modal = card(
        "Rock // Land",
        mana_cost="{2}",
        type_line="Artifact // Land",
        oracle_text="{T}: Add {C}.",
        layout="modal_dfc",
        front_type_line="Artifact",
        produced_mana=("C",),
    )

    assert categories(modal) == ()


def test_a_modal_card_whose_back_is_not_a_land_is_still_ramp_from_its_text():
    modal = card(
        "Rock // Creature",
        mana_cost="{2}",
        type_line="Artifact // Creature",
        oracle_text="{T}: Add {C}.",
        layout="modal_dfc",
        front_type_line="Artifact",
        produced_mana=("C",),
    )

    assert categories(modal) == ("ramp",)
