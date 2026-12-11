"""One labelled report for a deck, from fakes only: no test touches a network."""
import json
import urllib.error
from dataclasses import replace
from pathlib import Path

import pytest

from cedh_brain.cards.resolve import resolve_deck
from cedh_brain.cards.store import CardStore
from cedh_brain.combos import CREDIT as COMBO_CREDIT
from cedh_brain.combos import UnexpectedComboResponse
from cedh_brain.deckstats import report as report_module
from cedh_brain.deckstats.hands import hand_odds
from cedh_brain.deckstats.profile import PLAY_STYLE_RULES
from cedh_brain.deckstats.report import (
    ARCHIDEKT_CREDIT,
    CARD_CREDIT,
    EDHTOP16_CREDIT,
    MOXFIELD_CREDIT,
    deck_report,
    percent,
)
from cedh_brain.importers.load import load_deck
from cedh_brain.importers.spellbook import ImportFailed
from cedh_brain.legality import legality_warnings
from tests.helpers import card
from tests.scryfall_fakes import CollectionFetcher, scryfall_card

FIXTURES = Path(__file__).parent / "fixtures"
COMBOS = (FIXTURES / "spellbook" / "find-my-combos-kinnan.json").read_bytes()
SISAY_PAGE = (FIXTURES / "edhtop16" / "decklist-sisay.html").read_bytes()
SISAY_URL = "https://edhtop16.com/tournament/mana-masters-winter-2026/decklist/1N4T28IVAAM7AP2SFVI1ceizYt73"

TEXT = """// Commander
1 Kinnan, Bonder Prodigy
// Main
1 Basalt Monolith
2 Sol Ring
1 Counterspell
1 Beast Within
2 Forest
1 Island
"""
NO_COMMANDER_TEXT = "1 Sol Ring\n1 Forest\n"

SECTIONS = [
    ("Legality", "exact"),
    ("Composition", "exact"),
    ("Mana", "exact"),
    ("Opening hands", "exact"),
    ("Counted", "counted"),
    ("Combos", "exact"),
    ("Profile", "estimate"),
]


class FakeStore:
    def __init__(self, cards):
        self.cards = {data.name: data for data in cards}

    def get_many(self, names):
        return {name: self.cards.get(name) for name in names}


def small_store():
    return FakeStore(
        [
            replace(
                card("Kinnan, Bonder Prodigy", mana_cost="{G}{U}", type_line="Legendary Creature — Human Druid"),
                color_identity=("G", "U"),
                legalities={"commander": "legal"},
            ),
            card("Basalt Monolith", mana_cost="{3}", type_line="Artifact", produced_mana=("C",)),
            card("Sol Ring", mana_cost="{1}", type_line="Artifact", produced_mana=("C",), oracle_text="{T}: Add {C}{C}."),
            card("Counterspell", mana_cost="{U}{U}", type_line="Instant", oracle_text="Counter target spell."),
            card("Beast Within", mana_cost="{2}{G}", type_line="Instant", oracle_text="Destroy target permanent."),
            card("Forest", type_line="Basic Land — Forest", produced_mana=("G",)),
            card("Island", type_line="Basic Land — Island", produced_mana=("U",)),
        ]
    )


class Fetcher:
    """Answers the EDHTop16 page and the combos request; records every call."""

    def __init__(self, combos=COMBOS, error=None):
        self.combos = combos
        self.error = error
        self.calls = []

    def __call__(self, url, headers, body=None):
        self.calls.append(url)
        if "edhtop16.com" in url:
            return SISAY_PAGE
        if self.error is not None:
            raise self.error
        return self.combos

    def combo_calls(self):
        return [url for url in self.calls if "commanderspellbook" in url]


def report_for(tmp_path, source=TEXT, store=None, fetch=None, **kwargs):
    fetch = Fetcher() if fetch is None else fetch
    return deck_report(source, small_store() if store is None else store, tmp_path, fetch, **kwargs)


def lines_of(report, title):
    return next(lines for name, _basis, lines in report.sections() if name == title)


def line_starting(lines, start):
    return next(line for line in lines if line.startswith(start))


def test_sections_come_in_the_ruled_order_with_their_basis(tmp_path):
    report = report_for(tmp_path)
    assert [(title, basis) for title, basis, _lines in report.sections()] == SECTIONS


def test_the_curve_line_names_its_numbers_and_its_sample(tmp_path):
    lines = lines_of(report_for(tmp_path), "Composition")
    assert "Mana curve: 0:0 1:2 2:1 3:2 4:0 5:0 6:0 7+:0 (5 nonland cards, exact)" in lines


def test_the_pips_line_names_its_sample(tmp_path):
    line = line_starting(lines_of(report_for(tmp_path), "Mana"), "Colored pips:")
    assert line.startswith("Colored pips: W:0 U:2 B:0 R:0 G:1")
    assert "5 nonland cards" in line and "exact" in line


def test_the_keepable_line_names_the_chance_and_the_rule(tmp_path):
    report = report_for(tmp_path)
    odds = hand_odds(resolve_deck(load_deck(TEXT), small_store()))
    line = line_starting(lines_of(report, "Opening hands"), "Keepable hand:")
    assert f"{100 * odds.keepable:.1f}%" in line
    assert odds.keepable_rule in line
    assert odds.land_rule in lines_of(report, "Opening hands")


def test_the_interaction_line_names_the_count_and_the_rule(tmp_path):
    lines = lines_of(report_for(tmp_path), "Counted")
    assert "Interaction: 2 cards (counterspell or removal, by oracle-text rules)" in lines


def test_the_counted_section_shows_each_rule_and_the_cards_behind_the_count(tmp_path):
    lines = lines_of(report_for(tmp_path), "Counted")
    assert any(line.startswith("Counterspells: 1 card") and "counter target" in line for line in lines)
    assert "Counterspells (distinct cards): Counterspell" in lines
    assert any(line.startswith("Ramp: 3 cards (by copies;") for line in lines)
    assert "Ramp (distinct cards): Basalt Monolith, Sol Ring" in lines


def test_the_combo_count_line_names_its_source(tmp_path):
    lines = lines_of(report_for(tmp_path), "Combos")
    line = line_starting(lines, "Combos:")
    assert line.startswith("Combos: 15 included")
    assert "Commander Spellbook" in line and "exact" in line
    assert any(line.startswith("129-4131:") and "Kinnan, Bonder Prodigy + Basalt Monolith" in line for line in lines)


def test_the_play_style_line_names_its_label_its_basis_and_its_rules(tmp_path):
    lines = lines_of(report_for(tmp_path), "Profile")
    line = line_starting(lines, "Play style:")
    assert line.startswith("Play style: midrange (estimate, low confidence")
    assert line_starting(lines, "Two-card combos:").startswith("Two-card combos: 1 (")
    for rule_line in PLAY_STYLE_RULES.splitlines():
        assert rule_line in lines


def test_the_legality_section_lists_the_warnings_the_checker_finds(tmp_path):
    report = report_for(tmp_path)
    checked = legality_warnings(load_deck(TEXT), small_store())
    assert list(report.warnings) == checked
    assert [w.kind for w in checked] == ["copies", "card_total"]
    lines = lines_of(report, "Legality")
    assert "Warnings: 2 (9 cards checked against Scryfall legalities and the Commander deck rules, exact)" in lines
    assert "copies: Sol Ring - More copies than the card allows." in lines
    assert "card_total: 9 cards; a Commander deck has 100." in lines


def test_a_deck_without_warnings_says_so(tmp_path):
    store = small_store()
    report = report_for(tmp_path, store=store, source="// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n" + "99 Forest\n")
    lines = lines_of(report, "Legality")
    assert any(line.startswith("Warnings: 0") for line in lines)
    assert not any(line.startswith("card_total") for line in lines)


def test_edhtop16_decks_carry_the_edhtop16_credit_and_text_decks_do_not(tmp_path):
    text_report = report_for(tmp_path / "a")
    assert text_report.credits == (CARD_CREDIT, COMBO_CREDIT)
    assert CARD_CREDIT == "Card data from Scryfall"
    top_report = report_for(tmp_path / "b", source=SISAY_URL, store=FakeStore([]))
    assert top_report.credits == (CARD_CREDIT, COMBO_CREDIT, EDHTOP16_CREDIT)
    assert EDHTOP16_CREDIT == "Deck list from EDHTop16"


def test_missing_cards_are_named_and_the_rest_of_the_report_still_prints(tmp_path):
    known = FakeStore([card("Sol Ring", mana_cost="{1}", type_line="Artifact", produced_mana=("C",))])
    report = report_for(tmp_path, source=SISAY_URL, store=known)
    assert "Sol Ring" not in report.missing and len(report.missing) == 99
    lines = lines_of(report, "Composition")
    line = line_starting(lines, "Missing card data:")
    assert line.startswith("Missing card data: 99 cards (99 copies; Sisay, Weatherlight Captain, Abrupt Decay")
    assert "left out of the exact counts" in line and "counted in the hand-odds library" in line
    assert [title for title, _basis, _lines in report.sections()] == [title for title, _ in SECTIONS]
    assert "Mana curve: 0:0 1:1 2:0 3:0 4:0 5:0 6:0 7+:0 (1 nonland card, exact)" in lines


def test_no_missing_line_when_every_card_is_known(tmp_path):
    lines = lines_of(report_for(tmp_path), "Composition")
    assert not any(line.startswith("Missing card data") for line in lines)


def test_combos_that_cannot_load_are_reported_and_the_profile_still_prints(tmp_path):
    fetch = Fetcher(error=urllib.error.HTTPError("u", 503, "down", None, None))
    report = report_for(tmp_path, fetch=fetch)
    combo_lines = lines_of(report, "Combos")
    assert combo_lines == ["Combos unavailable: Commander Spellbook could not load combos: the site answered 503."]
    profile = lines_of(report, "Profile")
    assert line_starting(profile, "Two-card combos:").startswith("Two-card combos: unavailable")
    assert line_starting(profile, "Fast mana:").startswith("Fast mana: 2 cards")
    assert line_starting(profile, "Play style:").startswith("Play style: not decided")
    assert [title for title, _basis, _lines in report.sections()] == [title for title, _ in SECTIONS]


def test_a_failed_combo_request_is_an_import_failure_that_names_the_message(tmp_path):
    report = report_for(tmp_path, fetch=Fetcher(error=ImportFailed("no route")))
    assert lines_of(report, "Combos") == ["Combos unavailable: no route"]


def test_a_deck_without_a_commander_says_so_in_its_warnings_and_how_to_name_one(tmp_path):
    report = report_for(tmp_path, source=NO_COMMANDER_TEXT)
    warning_lines = lines_of(report, "Legality")
    assert any(line.startswith("no_commander:") for line in warning_lines)
    assert "Commander heading" in lines_of(report, "Combos")[0]


def test_a_deck_without_a_commander_never_asks_for_combos(tmp_path):
    fetch = Fetcher()
    report = report_for(tmp_path, source=NO_COMMANDER_TEXT, fetch=fetch)
    assert fetch.calls == []
    (line,) = lines_of(report, "Combos")
    assert line.startswith("Combos unavailable: no commander was found")
    assert [title for title, _basis, _lines in report.sections()] == [title for title, _ in SECTIONS]


def test_combos_are_cached_and_refresh_asks_again(tmp_path):
    fetch = Fetcher()
    report_for(tmp_path, fetch=fetch)
    report_for(tmp_path, fetch=fetch)
    assert len(fetch.combo_calls()) == 1
    report_for(tmp_path, fetch=fetch, refresh_combos=True)
    assert len(fetch.combo_calls()) == 2


def test_an_unsupported_link_is_an_import_failure(tmp_path):
    with pytest.raises(ImportFailed):
        report_for(tmp_path, source="https://example.com/deck")


def test_to_dict_is_plain_json_with_the_raw_numbers(tmp_path):
    data = report_for(tmp_path).to_dict()
    assert json.loads(json.dumps(data)) == data
    assert [section["title"] for section in data["sections"]] == [title for title, _ in SECTIONS]
    assert data["composition"]["curve"] == {"0": 0, "1": 2, "2": 1, "3": 2, "4": 0, "5": 0, "6": 0, "7": 0}
    assert data["mana"]["pips"]["U"] == 2
    assert 0 < data["hands"]["keepable"] <= 1
    assert data["tags"]["counts"]["counterspell"] == 1
    assert data["combos"]["included"][0]["id"] == "129-4131"
    assert data["combos"]["included"][0]["cards"] == ["Kinnan, Bonder Prodigy", "Basalt Monolith"]
    assert data["play_style"]["label"] == "midrange"
    assert data["play_style"]["reasons"]
    assert data["credits"] == [CARD_CREDIT, COMBO_CREDIT]
    assert [w["kind"] for w in data["warnings"]] == ["copies", "card_total"]
    assert data["missing"] == []
    assert "rule" not in data["hands"]["color_access"][0]
    assert data["hands"]["color_access_rule"].startswith("Cards seen are 7 plus")


def test_to_dict_for_a_deck_without_combos_marks_them_unavailable(tmp_path):
    data = report_for(tmp_path, source=NO_COMMANDER_TEXT).to_dict()
    assert json.loads(json.dumps(data)) == data
    assert data["combos"] is None
    assert data["combos_unavailable"].startswith("no commander was found")
    assert data["play_style"] is None
    assert data["profile"]["two_card_combos"] is None


def test_hybrid_free_and_unproductive_cards_get_their_own_lines(tmp_path):
    store = small_store()
    store.cards["Boros Charm"] = card("Boros Charm", mana_cost="{R/W}{R/W}", type_line="Instant")
    store.cards["Mox Opal"] = card("Mox Opal", mana_cost="{0}", type_line="Artifact", produced_mana=("W",))
    store.cards["Command Tower"] = card("Command Tower", type_line="Land")
    source = TEXT + "1 Boros Charm\n1 Mox Opal\n1 Command Tower\n"
    report = report_for(tmp_path, source=source, store=store)
    mana = lines_of(report, "Mana")
    assert "Hybrid cards: Boros Charm (each hybrid symbol counts once per color it names)" in mana
    assert line_starting(mana, "Lands without produced-mana data:").startswith("Lands without produced-mana data: Command Tower")
    assert line_starting(mana, "Commander pips:").startswith("Commander pips: W:0 U:1 B:0 R:0 G:1")
    counted = lines_of(report, "Counted")
    assert line_starting(counted, "Free spells:").startswith("Free spells: 1 card (by copies; 1 always free, 0 conditionally free; rule:")
    assert "Always free (distinct cards): Mox Opal" in counted


def test_a_malformed_combo_payload_is_reported_not_raised(tmp_path):
    for payload in (b'{"foo":1}', b"[1,2]"):
        report = report_for(tmp_path / payload.decode()[:3], fetch=Fetcher(combos=payload))
        assert lines_of(report, "Combos") == ["Combos unavailable: unexpected Commander Spellbook response"]
        profile = lines_of(report, "Profile")
        assert line_starting(profile, "Two-card combos:").startswith("Two-card combos: unavailable")
        assert line_starting(profile, "Play style:").startswith("Play style: not decided")


@pytest.mark.parametrize(
    "value, text",
    [
        (None, "n/a"),
        (0.0, "0.0%"),
        (0.0004, "<0.1%"),
        (0.0005, "0.1%"),
        (0.375, "37.5%"),
        (0.9994, "99.9%"),
        (0.9995, "99.9%+"),
        (0.99999, "99.9%+"),
        (1.0, "100.0%"),
    ],
)
def test_percent_never_rounds_a_chance_to_zero_or_to_certainty(value, text):
    assert percent(value) == text


def test_counts_of_one_are_singular_and_an_empty_type_list_says_none(tmp_path):
    lines = lines_of(report_for(tmp_path), "Opening hands")
    assert line_starting(lines, "Access to U on the play").startswith(
        "Access to U on the play (1 land source, 1 source in 8 cards)"
    )
    commander_only = report_for(tmp_path / "c", source="// Commander\n1 Kinnan, Bonder Prodigy\n")
    composition = lines_of(commander_only, "Composition")
    assert line_starting(composition, "Card types:").startswith("Card types: none (0 cards with card data")


def test_colour_access_is_listed_only_for_colours_the_deck_can_make(tmp_path):
    lines = lines_of(report_for(tmp_path), "Opening hands")
    assert any(line.startswith("Access to G on the play (2 land sources, 2 sources in 8 cards): turn 1 100.0% lands") for line in lines)
    assert not any(line.startswith("Access to W") or line.startswith("Access to B") for line in lines)
    assert any(line.startswith("Cards seen are 7 plus the draws") for line in lines)
    bare = report_for(tmp_path / "b", source="// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n1 Counterspell\n")
    assert not any(line.startswith("Access to") for line in lines_of(bare, "Opening hands"))


def test_almost_included_combos_are_listed_with_their_cards(tmp_path):
    lines = lines_of(report_for(tmp_path), "Combos")
    assert "Almost included: 3 combos one card away (listed by Commander Spellbook, not counted as included)" in lines
    assert "513-5034--46: Hullbreaker Horror + Sol Ring" in lines


def test_a_combo_without_details_has_no_empty_parentheses(tmp_path):
    from cedh_brain.combos import Combo
    from cedh_brain.deckstats.report import _combo_line

    assert _combo_line(Combo(id="1-2", cards=("A", "B"))) == "1-2: A + B"
    assert _combo_line(Combo(id="1-2", cards=("A", "B"), produces=("X",))) == "1-2: A + B (produces X)"


def test_the_missing_line_counts_copies_and_the_counted_section_says_what_is_left_out(tmp_path):
    store = small_store()
    del store.cards["Forest"]
    report = report_for(tmp_path, store=store)
    assert line_starting(lines_of(report, "Composition"), "Missing card data:").startswith(
        "Missing card data: 1 card (2 copies; Forest)"
    )
    counted = lines_of(report, "Counted")
    assert "Cards without Scryfall data are not categorised: 1 card (2 copies; Forest)" in counted
    assert report.to_dict()["missing"] == [{"name": "Forest", "copies": 2}]
    assert not any(line.startswith("Cards without Scryfall data") for line in lines_of(report_for(tmp_path / "ok"), "Counted"))


def test_the_composition_lines_state_the_counts_and_order_the_types(tmp_path):
    lines = lines_of(report_for(tmp_path), "Composition")
    assert "Main deck: 8 cards, 3 lands and 5 nonlands (8 with card data, exact)" in lines
    assert line_starting(lines, "Card types:").startswith(
        "Card types: Artifact:3 Land:3 Instant:2 (8 cards with card data; "
    )


def test_card_types_with_equal_counts_are_listed_by_name(tmp_path):
    source = "// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n1 Forest\n1 Sol Ring\n1 Counterspell\n"
    lines = lines_of(report_for(tmp_path, source=source), "Composition")
    assert line_starting(lines, "Card types:").startswith("Card types: Artifact:1 Instant:1 Land:1 (3 cards")


def test_the_share_lines_are_percentages_and_the_other_pip_lines_are_counts(tmp_path):
    mana = lines_of(report_for(tmp_path), "Mana")
    assert line_starting(mana, "Pip share:").startswith("Pip share: W:0.0% U:66.7% B:0.0% R:0.0% G:33.3% (")
    assert line_starting(mana, "Source share:").startswith("Source share: W:0.0% U:33.3% B:0.0% R:0.0% G:66.7% (")
    assert line_starting(mana, "Land sources:").startswith("Land sources: W:0 U:1 B:0 R:0 G:2 (")
    assert line_starting(mana, "All sources:").startswith("All sources: W:0 U:1 B:0 R:0 G:2 (")


def test_free_spells_add_the_always_and_the_conditionally_free(tmp_path):
    store = small_store()
    store.cards["Mox Opal"] = card("Mox Opal", mana_cost="{0}", type_line="Artifact", produced_mana=("W",))
    store.cards["Force of Will"] = card(
        "Force of Will",
        mana_cost="{3}{U}{U}",
        type_line="Instant",
        oracle_text=(
            "You may pay 1 life and exile a blue card from your hand rather than pay "
            "this spell's mana cost.\nCounter target spell."
        ),
    )
    report = report_for(tmp_path, source=TEXT + "1 Mox Opal\n1 Force of Will\n", store=store)
    line = line_starting(lines_of(report, "Counted"), "Free spells:")
    assert line.startswith("Free spells: 2 cards (by copies; 1 always free, 1 conditionally free; rule:")


def test_colour_access_is_on_the_play_so_turn_one_sees_seven_cards(tmp_path):
    lines = lines_of(report_for(tmp_path), "Opening hands")
    assert line_starting(lines, "Access to U on the play").startswith(
        "Access to U on the play (1 land source, 1 source in 8 cards): "
        "turn 1 87.5% lands / 87.5% any source, turn 2 100.0% lands / 100.0% any source, "
        "turn 3 100.0% lands / 100.0% any source (exact)"
    )


def test_a_colour_with_a_single_listed_turn_still_prints_its_access_line(tmp_path, monkeypatch):
    monkeypatch.setattr(report_module, "ACCESS_TURNS", (1,))
    lines = lines_of(report_for(tmp_path), "Opening hands")
    assert line_starting(lines, "Access to U on the play").startswith(
        "Access to U on the play (1 land source, 1 source in 8 cards): turn 1 87.5% lands / 87.5% any source (exact)"
    )


def counting_store(tmp_path, names):
    fetch = CollectionFetcher([scryfall_card(name) for name in names])
    return CardStore(tmp_path / "cards", fetch), fetch


def test_the_whole_report_costs_one_scryfall_request_cold_and_none_warm(tmp_path):
    names = ["Kinnan, Bonder Prodigy", "Basalt Monolith", "Sol Ring", "Counterspell", "Beast Within", "Forest", "Island"]
    store, fetch = counting_store(tmp_path, names)
    report_for(tmp_path / "first", store=store)
    assert len(fetch.calls) == 1
    assert sorted(fetch.sent()) == sorted(names)
    warm = CardStore(tmp_path / "cards", fetch)
    report_for(tmp_path / "second", store=warm)
    assert len(fetch.calls) == 1


def test_a_large_deck_costs_at_most_ceil_of_names_over_seventy_five_requests(tmp_path):
    names = [f"Card {number:03d}" for number in range(98)]
    store, fetch = counting_store(tmp_path, ["Kinnan, Bonder Prodigy", *names])
    text = "// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n" + "".join(f"1 {name}\n" for name in names)
    report_for(tmp_path / "combos", source=text, store=store)
    assert len(fetch.calls) == 2
    assert [len(fetch.sent(call)) for call in range(2)] == [75, 24]


def with_almost(tmp_path, count):
    import dataclasses

    from cedh_brain.combos import Combo, ComboReport

    report = report_for(tmp_path)
    almost = tuple(Combo(id=f"a-{n}", cards=(f"Card {n}", "Sol Ring")) for n in range(count))
    combos = ComboReport(included=report.combos.included, almost_included=almost, retrieved_at="then")
    return dataclasses.replace(report, combos=combos)


def almost_lines(report):
    return [line for line in lines_of(report, "Combos") if line.startswith("a-")]


def test_only_the_first_ten_almost_included_combos_are_printed_with_the_count_of_the_rest(tmp_path):
    report = with_almost(tmp_path, 25)
    lines = lines_of(report, "Combos")
    assert "Almost included: 25 combos one card away (listed by Commander Spellbook, not counted as included)" in lines
    assert almost_lines(report) == [f"a-{n}: Card {n} + Sol Ring" for n in range(10)]
    assert lines[-1] == "... and 15 more (listed by Commander Spellbook, not counted as included)"


@pytest.mark.parametrize("count", [10, 1])
def test_ten_or_fewer_almost_included_combos_are_all_printed_without_a_more_line(tmp_path, count):
    report = with_almost(tmp_path, count)
    assert len(almost_lines(report)) == count
    assert not any(line.startswith("... and") for line in lines_of(report, "Combos"))


def test_no_almost_included_combos_print_no_section_lines(tmp_path):
    lines = lines_of(with_almost(tmp_path, 0), "Combos")
    assert not any(line.startswith(("Almost included", "a-", "...")) for line in lines)


def test_to_dict_keeps_every_almost_included_combo(tmp_path):
    data = with_almost(tmp_path, 25).to_dict()
    assert [combo["id"] for combo in data["combos"]["almost_included"]] == [f"a-{n}" for n in range(25)]


def test_an_internal_value_error_in_the_combo_step_is_not_reported_as_unavailable_combos(tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("a bug")

    monkeypatch.setattr(report_module, "find_combos", broken)
    with pytest.raises(ValueError, match="a bug"):
        report_for(tmp_path)


def test_an_unexpected_combo_response_is_reported_as_unavailable_combos(tmp_path, monkeypatch):
    def refused(*args, **kwargs):
        raise UnexpectedComboResponse("unexpected Commander Spellbook response")

    monkeypatch.setattr(report_module, "find_combos", refused)
    assert lines_of(report_for(tmp_path), "Combos") == ["Combos unavailable: unexpected Commander Spellbook response"]


# credits


def test_the_combo_credit_needs_a_combo_report(tmp_path):
    assert report_for(tmp_path / "a").credits == (CARD_CREDIT, COMBO_CREDIT)
    assert report_for(tmp_path / "b", source=NO_COMMANDER_TEXT).credits == (CARD_CREDIT,)
    failed = report_for(tmp_path / "c", fetch=Fetcher(error=ImportFailed("no route")))
    assert failed.credits == (CARD_CREDIT,)


def test_a_cached_combo_report_is_credited_even_when_no_request_is_made(tmp_path):
    report_for(tmp_path)
    offline = Fetcher(error=ImportFailed("no route"))
    report = report_for(tmp_path, fetch=offline)
    assert offline.combo_calls() == []
    assert report.credits == (CARD_CREDIT, COMBO_CREDIT)


def spellbook_fetch(url, headers, body=None):
    if "card-list-from-url" in url:
        return json.dumps(
            {
                "commanders": [{"card": "Kinnan, Bonder Prodigy", "quantity": 1}],
                "main": [{"card": "Sol Ring", "quantity": 1}],
            }
        ).encode()
    return COMBOS


@pytest.mark.parametrize(
    "link, credit",
    [
        ("https://www.moxfield.com/decks/abc", MOXFIELD_CREDIT),
        ("https://archidekt.com/decks/123/kinnan", ARCHIDEKT_CREDIT),
    ],
)
def test_a_moxfield_or_archidekt_deck_credits_its_site_through_spellbook(tmp_path, link, credit):
    report = report_for(tmp_path, source=link, fetch=spellbook_fetch)
    assert report.credits == (CARD_CREDIT, COMBO_CREDIT, credit)
    assert MOXFIELD_CREDIT == "Deck list from Moxfield (through Commander Spellbook)"
    assert ARCHIDEKT_CREDIT == "Deck list from Archidekt (through Commander Spellbook)"


def test_a_deck_that_came_from_another_host_through_spellbook_gets_no_site_credit(tmp_path, monkeypatch):
    deck = load_deck("1 Sol Ring\n")
    monkeypatch.setattr(report_module, "load_deck", lambda source, fetch: replace(deck, source_url="https://example.com/x", importer="spellbook"))
    assert report_for(tmp_path, source="x").credits == (CARD_CREDIT,)


# an empty main deck


def test_a_commander_only_list_prints_no_hand_chances(tmp_path):
    report = report_for(tmp_path, source="// Commander\n1 Kinnan, Bonder Prodigy\n")
    lines = lines_of(report, "Opening hands")
    for start in ("Lands in a 7-card opening hand:", "Four or more lands:", "Keepable hand:"):
        assert line_starting(lines, start).endswith("n/a (no cards in the main deck)")
    assert not any("0.0%" in line for line in lines)
    data = report.to_dict()["hands"]
    assert data["keepable"] is None and data["distribution"] is None and data["four_or_more"] is None


def test_a_report_does_not_refresh_a_warm_combo_cache(tmp_path):
    from cedh_brain.combos import find_combos
    from cedh_brain.deckstats.report import deck_report_of
    from cedh_brain.importers.text import parse_decklist

    def no_fetch(*args, **kwargs):
        raise AssertionError("no network expected: the combo cache is warm")

    deck = parse_decklist(TEXT)
    find_combos(deck, tmp_path / "combos", Fetcher(), refresh=True)
    report = deck_report_of(deck, small_store(), tmp_path / "combos", no_fetch)
    assert report.combos is not None and report.combos.included
