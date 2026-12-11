"""The deck's combos against the field: included combos, near-combos by missing card, and each missing card's statistics."""
import json
from pathlib import Path

import pytest

from cedh_brain.combos import parse_combos
from cedh_brain.field.deck_combos import (
    BASIC_NOTE,
    NO_DECKS,
    NOTES,
    deck_combo_lines,
    deck_combos,
    deck_combos_dict,
)
from cedh_brain.field.field import CommanderField, build_field
from cedh_brain.field.ratings import card_stats
from cedh_brain.importers.load import load_deck
from cedh_brain.snapshot import Snapshot
from tests.helpers_field import KINNAN

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = FIXTURES / "field" / "kinnan-sample.jsonl.gz"
DECK_LIST = FIXTURES / "spellbook" / "kinnan-decklist.txt"
DECK_COMBOS = FIXTURES / "spellbook" / "find-my-combos-kinnan.json"
RETRIEVED = "2026-12-09T12:00:00+00:00"
HULLBREAKER = "Hullbreaker Horror"


def kinnan_source() -> str:
    """The saved Kinnan list with its commander named, as a text decklist."""
    names = DECK_LIST.read_text().splitlines()
    return "// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n" + "".join(f"1 {name}\n" for name in names[1:])


def variant(combo_id, cards, templates=()):
    return {
        "id": combo_id,
        "uses": [{"card": {"name": name}, "quantity": 1} for name in cards],
        "requires": [{"template": {"name": name}} for name in templates],
        "produces": [],
        "description": "",
        "easyPrerequisites": "",
        "notablePrerequisites": "",
    }


def report_of(included=(), almost=()):
    payload = {"results": {"included": list(included), "almostIncluded": list(almost)}}
    return parse_combos(payload, RETRIEVED)


@pytest.fixture(scope="module")
def field() -> CommanderField:
    return build_field(Snapshot(SAMPLE), {KINNAN})


@pytest.fixture(scope="module")
def deck():
    return load_deck(kinnan_source())


@pytest.fixture(scope="module")
def saved_report():
    return parse_combos(json.loads(DECK_COMBOS.read_text()), RETRIEVED)


@pytest.fixture(scope="module")
def saved(field, deck, saved_report):
    return deck_combos(field, deck, saved_report)


def test_the_included_combos_are_the_decks_own_each_with_its_field_row(saved):
    assert len(saved.included) == 15
    assert all(item.status == "played" and item.row is not None for item in saved.included)
    combo = next(item for item in saved.included if item.combo.id == "129-4131")
    assert combo.row.decks == 235 and combo.row.field_decks == 289
    assert combo.row.play_rate == pytest.approx(235 / 289)
    assert combo.missing == ()


def test_the_near_combos_one_card_away_are_grouped_under_their_missing_card(saved, field):
    assert len(saved.one_missing) == 3 and saved.two_missing == () and saved.more_missing == 0
    for item in saved.one_missing:
        assert [card.name for card in item.missing] == [HULLBREAKER]
    stat = saved.one_missing[0].missing[0].stat
    assert stat.decks_with == 228 and stat.play_rate == pytest.approx(228 / 289)
    assert stat.rating == "Average"
    assert stat.rating == card_stats(field, [HULLBREAKER])[HULLBREAKER].rating


def test_two_cards_away_are_listed_apart_and_three_or_more_are_counted_not_listed(field, deck):
    one = variant("one", ("Fellwar Stone", "Sol Ring"))
    two = variant("two", ("Flusterstorm", "Rhystic Study", "Sol Ring"))
    three = variant("three", ("Flusterstorm", "Rhystic Study", "Chord of Calling", "Sol Ring"))
    result = deck_combos(field, deck, report_of(almost=(one, two, three)))
    assert [item.combo.id for item in result.one_missing] == ["one"]
    assert [item.combo.id for item in result.two_missing] == ["two"]
    assert [card.name for card in result.two_missing[0].missing] == ["Flusterstorm", "Rhystic Study"]
    assert result.more_missing == 1


def test_a_card_no_field_deck_runs_reads_zero_decks_and_its_combo_is_not_seen(field, deck):
    near = variant("near", ("Nobody Plays This", "Sol Ring"))
    held = variant("held", ("Nobody Plays This", "Sol Ring"))
    result = deck_combos(field, deck, report_of(included=(held,), almost=(near,)))
    card = result.one_missing[0].missing[0]
    assert card.stat.decks_with == 0 and card.stat.play_rate == 0.0 and card.stat.rating == "Not enough data"
    assert result.one_missing[0].status == "not seen" and result.one_missing[0].row is None
    assert result.included[0].status == "not seen"


def test_a_basic_land_the_deck_lacks_is_missing_with_no_play_rate(field, deck):
    near = variant("swamp", ("Flusterstorm", "Swamp", "Sol Ring"))
    result = deck_combos(field, deck, report_of(almost=(near,)))
    swamp, flusterstorm = result.two_missing[0].missing[1], result.two_missing[0].missing[0]
    assert swamp.name == "Swamp" and swamp.stat is None and swamp.reason == BASIC_NOTE
    assert flusterstorm.stat.decks_with == 258


def test_the_commander_is_never_a_missing_card(field, deck):
    near = variant("k", (KINNAN, "Flusterstorm"))
    result = deck_combos(field, deck, report_of(almost=(near,)))
    assert [card.name for card in result.one_missing[0].missing] == ["Flusterstorm"]


def test_a_near_combo_missing_only_templates_is_counted_apart(field, deck):
    near = variant("templates", ("Sol Ring", "Mana Vault"), templates=("any creature",))
    result = deck_combos(field, deck, report_of(almost=(near,)))
    assert result.templates_only == 1 and result.one_missing == () and result.two_missing == ()


def test_a_combo_naming_the_commander_and_basics_only_is_untracked(field, deck):
    result = deck_combos(field, deck, report_of(included=(variant("land", (KINNAN, "Forest")),)))
    assert result.included[0].status == "untracked" and result.included[0].row is None
    assert any(NOTES["untracked"] in line for line in deck_combo_lines(result))


def test_a_combo_naming_no_card_is_uncounted_not_seen(field, deck):
    result = deck_combos(field, deck, report_of(included=(variant("none", ()),)))
    assert result.included[0].status == "uncounted"
    assert any(NOTES["uncounted"] in line for line in deck_combo_lines(result))


def test_an_empty_field_gives_its_reason_and_no_rows(deck, saved_report):
    empty = CommanderField((KINNAN,), (), 180, None)
    result = deck_combos(empty, deck, saved_report)
    assert result.reason == NO_DECKS
    assert result.included == () and result.one_missing == () and result.two_missing == ()
    assert result.more_missing is None and result.templates_only is None


def test_a_missing_deck_report_gives_its_reason_and_unknown_counts(field, deck):
    result = deck_combos(field, deck, None, "Commander Spellbook could not load combos")
    assert result.reason == "Commander Spellbook could not load combos"
    assert result.included == () and result.retrieved_at is None
    data = deck_combos_dict(result)
    assert data["counts"] is None and data["included"] is None and data["one_missing"] is None
    assert data["reason"] == "Commander Spellbook could not load combos"


def test_the_lines_state_the_relation_and_print_each_group_with_its_missing_card(saved):
    lines = deck_combo_lines(saved)
    assert lines[0].startswith("the combos of this deck:") and "combo can be in both" in lines[0]
    assert lines[1].startswith("included in this deck: 15 combos (counted")
    assert "one card missing: 3 combos (counted)" in lines
    assert "two cards missing: none (counted)" in lines
    missing = next(line for line in lines if line.strip().startswith("missing Hullbreaker Horror"))
    assert "field play rate 78.8% (228 of 289 decks, counted); rating Average" in missing


def test_the_lines_mark_a_missing_basic_land_and_a_card_no_deck_runs(field, deck):
    near = variant("swamp", ("Nobody Plays This", "Swamp"))
    lines = deck_combo_lines(deck_combos(field, deck, report_of(almost=(near,))))
    assert any(f"missing Swamp: {BASIC_NOTE}" in line for line in lines)
    assert any("missing Nobody Plays This: field play rate 0.0% (0 of 289 decks, counted)" in line for line in lines)
    assert any(NOTES["not seen"] in line for line in lines)


def test_the_lines_print_the_reason_when_there_are_no_figures(field, deck):
    lines = deck_combo_lines(deck_combos(field, deck, None, "boom"))
    assert lines[1] == "no combo rows: boom"


def test_the_dict_has_the_counts_groups_and_each_missing_card(saved):
    data = deck_combos_dict(saved)
    text = json.dumps(data, allow_nan=False)
    assert "NaN" not in text
    assert data["counts"] == {
        "included": 15,
        "one_missing": 3,
        "two_missing": 0,
        "three_or_more_missing": 0,
        "templates_only": 0,
    }
    first = data["one_missing"][0]
    assert first["status"] == "played"
    assert first["missing"][0] == {
        "name": HULLBREAKER,
        "decks_with": 228,
        "play_rate": pytest.approx(0.7889, abs=0.0001),
        "rating": "Average",
        "rating_reason": None,
        "reason": None,
    }
    assert deck_combos_dict(None) is None

