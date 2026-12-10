"""One rule for a modal double-faced card whose back is a land: it is none of land, source, ramp or fast mana."""
from cedh_brain.deckstats.hands import hand_odds
from cedh_brain.deckstats.mana import mana_analysis
from cedh_brain.deckstats.profile import profile_facts
from cedh_brain.deckstats.tags import tag_summary
from cedh_brain.deckstats.composition import composition
from cedh_brain.combos import ComboReport
from tests.helpers import card, resolved_card, resolved_deck

SMASHING = "Shatterskull Smashing // Shatterskull, the Hammer Pass"


def test_every_section_agrees_that_a_modal_spell_land_is_not_a_mana_source():
    modal = card(
        SMASHING,
        mana_cost="{X}{R}{R}",
        type_line="Sorcery // Land",
        produced_mana=("R",),
        oracle_text="Shatterskull Smashing deals damage.\n{T}: Add {R}.",
        layout="modal_dfc",
        front_type_line="Sorcery",
        front_mana_cost="{X}{R}{R}",
    )
    forest = card("Forest", type_line="Basic Land — Forest", produced_mana=("G",))
    deck = resolved_deck(cards=(resolved_card(SMASHING, data=modal), resolved_card("Forest", data=forest)))

    mana = mana_analysis(deck)
    tags = tag_summary(deck)
    facts = profile_facts(deck, tags, ComboReport(included=(), almost_included=(), retrieved_at=""), composition(deck))

    assert mana.all_sources["R"] == 0 and mana.land_sources["R"] == 0
    assert tags.counts["ramp"] == 0
    assert hand_odds(deck).other_sources == 0
    assert facts.fast_mana == 0
