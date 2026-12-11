"""Field combo statistics: every combo of a field's Spellbook report with the decks of the field that run it."""
import json
import urllib.error
from pathlib import Path

import pytest

from cedh_brain.combos import parse_combos
from cedh_brain.field import combo_stats, package
from cedh_brain.field.combo_stats import (
    NO_COMBOS,
    NO_DECKS,
    NO_REPORT,
    combo_row_line,
    combo_stats_lines,
    fetch_field_combo_stats,
    field_combo_stats,
)
from cedh_brain.field.field import build_field
from cedh_brain.field.package import NEEDS_PLAYERS, analyse_package
from cedh_brain.snapshot import Snapshot
from tests.helpers_field import KINNAN, entry, field_of

SAMPLE = Path(__file__).parent / "fixtures" / "field" / "kinnan-sample.jsonl.gz"
POOL = Path(__file__).parent / "fixtures" / "spellbook" / "find-my-combos-kinnan-pool.json"
RETRIEVED = "2026-12-09T12:00:00+00:00"


def variant(combo_id, cards, templates=(), produces=()):
    return {
        "id": combo_id,
        "uses": [{"card": {"name": name}, "quantity": 1} for name in cards],
        "requires": [{"template": {"name": name}} for name in templates],
        "produces": [{"feature": {"name": name}} for name in produces],
        "description": f"Steps of {combo_id}.",
        "easyPrerequisites": "",
        "notablePrerequisites": "",
    }


def report_of(*variants):
    return parse_combos({"results": {"included": list(variants)}}, RETRIEVED)


@pytest.fixture(scope="module")
def kinnan_field():
    return build_field(Snapshot(SAMPLE), {KINNAN})


@pytest.fixture(scope="module")
def kinnan_stats(kinnan_field):
    return field_combo_stats(kinnan_field, parse_combos(json.loads(POOL.read_text()), RETRIEVED))


def test_each_row_equals_the_package_analysis_of_the_same_cards(kinnan_field, kinnan_stats):
    assert kinnan_stats.rows
    for row in kinnan_stats.rows:
        package = analyse_package(kinnan_field, include=[name for name in row.combo.cards if name != KINNAN])
        assert row.decks == package.decks
        assert row.field_decks == package.field_decks
        assert row.play_rate == package.share
        assert row.win == package.win
        assert row.conversion == package.conversion
        assert row.evidence == package.evidence


def test_rows_are_ordered_by_play_rate_then_combo_id(kinnan_stats):
    keys = [(-row.play_rate, row.combo.id) for row in kinnan_stats.rows]
    assert keys == sorted(keys)


def test_a_combo_run_by_no_deck_is_listed_apart_with_the_count_not_as_a_row(kinnan_stats):
    played = {row.combo.id for row in kinnan_stats.rows}
    assert kinnan_stats.unplayed
    assert all(row.decks >= 1 for row in kinnan_stats.rows)
    assert played.isdisjoint(combo.id for combo in kinnan_stats.unplayed)
    data = kinnan_stats.to_dict()
    counts = data["counts"]
    partition = ("played", "below_minimum", "unplayed", "uncounted", "untracked")
    assert counts["combos"] == sum(counts[key] for key in partition)
    assert counts["unplayed"] == len(kinnan_stats.unplayed)
    assert counts["played"] == len(kinnan_stats.rows)


def test_a_combo_naming_the_commander_counts_decks_by_its_other_cards_only():
    field = field_of(
        [entry(0, {"A"}, 3, 5, player="p0"), entry(1, {"A", "B"}, 2, 5, player="p1"), entry(2, {"B"}, 1, 5, player="p2")]
    )
    stats = field_combo_stats(field, report_of(variant("1-2", [KINNAN, "A"]), variant("3", [KINNAN])))
    (row,) = stats.rows
    assert row.combo.id == "1-2" and row.decks == 2 and row.field_decks == 3


def test_a_one_deck_combo_is_anecdotal_with_no_difference_and_says_why():
    field = field_of(
        [entry(0, {"A", "B"}, 3, 5, cut=True, player="p0"), entry(1, {"B"}, 2, 5, cut=False, player="p1")]
    )
    stats = field_combo_stats(field, report_of(variant("1-2", ["A", "B"], produces=["Infinite mana"])))
    (row,) = stats.rows
    assert row.decks == 1 and row.evidence == "anecdotal"
    assert row.win.delta is None and row.win.reason == NEEDS_PLAYERS
    assert row.conversion.delta is None
    line = combo_row_line(row)
    assert "1 of 2 decks" in line and "evidence anecdotal" in line
    assert f"win rate difference n/a ({NEEDS_PLAYERS})" in line
    assert "produces: Infinite mana" in line


@pytest.mark.parametrize(("holders", "shown"), [(4, False), (5, True)])
def test_a_difference_prints_only_with_five_players_on_each_side(holders, shown):
    field = field_of(
        [entry(i, {"A"}, 3 + i % 2, 5, cut=True, player=f"h{i}") for i in range(holders)]
        + [entry(10 + i, set(), 1 + i % 2, 5, cut=False, player=f"r{i}") for i in range(6)]
    )
    (row,) = field_combo_stats(field, report_of(variant("1", ["A"]))).rows
    assert row.players == holders
    assert (row.win.delta is not None) is shown
    assert (row.win.low is not None) is shown


def test_templates_are_carried_and_the_count_uses_the_named_cards_only():
    field = field_of([entry(0, {"A"}, 3, 5, player="p0"), entry(1, {"B"}, 1, 5, player="p1")])
    stats = field_combo_stats(field, report_of(variant("1-2", ["A", "Forest"], templates=["any creature"])))
    (row,) = stats.rows
    assert row.decks == 1 and row.untracked == ("Forest",)
    assert row.note == "field count uses the named cards only (basic lands not tracked: Forest)"
    line = combo_row_line(row)
    assert "also needs: any creature" in line and row.note in line


def test_a_combo_with_no_named_card_is_not_counted_and_not_listed_as_unplayed():
    field = field_of([entry(0, {"A"}, 3, 5, player="p0")])
    stats = field_combo_stats(field, report_of(variant("0", []), variant("1", ["A"])))
    assert [row.combo.id for row in stats.rows] == ["1"]
    assert stats.unplayed == ()
    assert stats.to_dict()["counts"]["uncounted"] == 1


def test_top_and_minimum_decks_are_stated_and_counted():
    field = field_of(
        [entry(i, {"A"}, 3, 5, player=f"a{i}") for i in range(5)]
        + [entry(10 + i, {"B"}, 2, 5, player=f"b{i}") for i in range(3)]
        + [entry(20, {"C"}, 1, 5, player="c0")]
    )
    report = report_of(variant("1", ["A"]), variant("2", ["B"]), variant("3", ["C"]), variant("4", ["D"]))
    stats = field_combo_stats(field, report, top=1, min_decks=2)
    assert [row.combo.id for row in stats.rows] == ["1"]
    data = stats.to_dict()
    assert data["top"] == 1 and data["min_decks"] == 2
    assert data["counts"] == {"combos": 4, "uncounted": 0, "played": 2, "below_minimum": 1, "unplayed": 1, "untracked": 0}
    assert data["unplayed"] == ["4"]
    lines = combo_stats_lines(stats)
    assert "rows: top 1 of 2 combos run by at least 2 decks (counted)" in lines
    assert "run by fewer decks, not shown: 1 combo (counted)" in lines
    assert "run by no deck, listed apart: 1 combo (counted): 4" in lines


@pytest.mark.parametrize("options", [{"top": 0}, {"min_decks": 0}])
def test_top_and_minimum_decks_must_be_at_least_one(options):
    with pytest.raises(ValueError):
        field_combo_stats(field_of([entry(0, {"A"}, 3, 5)]), report_of(), **options)


def test_no_spellbook_data_gives_no_rows_and_the_reason():
    stats = field_combo_stats(field_of([entry(0, {"A"}, 3, 5)]), None)
    assert stats.rows == () and stats.unplayed == ()
    assert stats.reason == NO_REPORT
    assert stats.to_dict()["reason"] == NO_REPORT


def test_a_report_without_combos_gives_no_rows_and_says_so():
    stats = field_combo_stats(field_of([entry(0, {"A"}, 3, 5)]), report_of())
    assert stats.rows == () and stats.reason == NO_COMBOS


def test_a_field_without_decks_has_no_play_rate_and_every_combo_is_unplayed():
    stats = field_combo_stats(field_of([]), report_of(variant("1", ["A"])))
    assert stats.rows == () and [combo.id for combo in stats.unplayed] == ["1"]
    assert stats.reason == NO_DECKS


def test_an_offline_spellbook_gives_no_rows_and_the_reason(tmp_path):
    def fetch(url, headers, body=None):
        raise urllib.error.URLError("network is unreachable")

    stats = fetch_field_combo_stats(field_of([entry(0, {"A"}, 3, 5)]), tmp_path, fetch)
    assert stats.rows == () and stats.unplayed == ()
    assert stats.reason == "Commander Spellbook could not load combos: network is unreachable."


def test_an_unexpected_spellbook_answer_gives_no_rows_and_the_reason(tmp_path):
    def fetch(url, headers, body=None):
        return b"[]"

    stats = fetch_field_combo_stats(field_of([entry(0, {"A"}, 3, 5)]), tmp_path, fetch)
    assert stats.rows == ()
    assert stats.reason == "unexpected Commander Spellbook response"


def test_the_fetching_form_gives_the_same_rows_as_the_parsed_report(kinnan_field, kinnan_stats, tmp_path):
    def fetch(url, headers, body=None):
        return POOL.read_bytes()

    fetched = fetch_field_combo_stats(kinnan_field, tmp_path, fetch)
    assert [row.combo.id for row in fetched.rows] == [row.combo.id for row in kinnan_stats.rows]
    assert [combo.id for combo in fetched.unplayed] == [combo.id for combo in kinnan_stats.unplayed]


def test_the_plain_data_is_json_with_none_for_unknowns():
    stats = field_combo_stats(field_of([entry(0, {"A"}, 3, 5)]), report_of(variant("1", ["A"])))
    data = json.loads(json.dumps(stats.to_dict()))
    row = data["rows"][0]
    assert data["reason"] is None and data["rows"][0]["matching_decks"] == 1
    assert row["win_rate"]["difference"]["value"] is None
    assert row["win_rate"]["difference"]["reason"] == NEEDS_PLAYERS
    assert row["play_rate"] == 1.0
    assert set(row) >= {"combo_id", "cards", "templates", "produces", "steps", "prerequisites", "evidence"}


@pytest.mark.parametrize(
    ("cards", "templates", "note"),
    [
        (["A"], (), None),
        (["A"], ("any creature",), "field count uses the named cards only"),
        (["A", "Forest"], (), "field count uses the named cards only (basic lands not tracked: Forest)"),
        (["A", "Forest"], ("any creature",), "field count uses the named cards only (basic lands not tracked: Forest)"),
    ],
)
def test_the_note_says_when_only_the_named_cards_are_counted(cards, templates, note):
    field = field_of([entry(0, {"A"}, 3, 5, player="p0")])
    (row,) = field_combo_stats(field, report_of(variant("1", cards, templates=templates))).rows
    assert row.note == note


def test_a_cached_spellbook_request_is_read_again_without_a_fetch(tmp_path):
    field = field_of([entry(0, {"A"}, 3, 5, player="p0")])
    payload = {"results": {"included": [variant("1", ["A"])]}}
    calls = []

    def fetch(url, headers, body=None):
        calls.append(body)
        return json.dumps(payload).encode()

    first = fetch_field_combo_stats(field, tmp_path, fetch)
    second = fetch_field_combo_stats(field, tmp_path, fetch)
    assert len(calls) == 1
    assert [row.combo.id for row in second.rows] == [row.combo.id for row in first.rows] == ["1"]


@pytest.mark.parametrize(("top", "scope"), [(None, "all 3"), (3, "all 3"), (2, "top 2 of 3")])
def test_the_header_states_the_top_only_when_it_cuts_the_rows(top, scope):
    field = field_of([entry(i, {name}, 3, 5, player=f"{name}{i}") for i, name in enumerate("ABC")])
    stats = field_combo_stats(field, report_of(variant("1", ["A"]), variant("2", ["B"]), variant("3", ["C"])), top=top)
    assert f"rows: {scope} combos run by at least 1 deck (counted)" in combo_stats_lines(stats)


def test_a_combo_naming_only_the_commander_and_basic_lands_is_untracked_not_played_by_every_deck():
    field = field_of([entry(0, {"A"}, 3, 5, player="p0"), entry(1, {"B"}, 1, 5, player="p1")])
    report = report_of(
        variant("1", [KINNAN]), variant("2", [KINNAN, "Forest"]), variant("3", ["Forest"]), variant("4", ["A"])
    )
    stats = field_combo_stats(field, report)
    assert [row.combo.id for row in stats.rows] == ["4"]
    assert [combo.id for combo in stats.untracked_combos] == ["1", "2", "3"]
    assert stats.unplayed == ()
    data = stats.to_dict()
    assert data["untracked"] == ["1", "2", "3"] and data["counts"]["untracked"] == 3
    assert "only the commander and basic lands, not tracked: 3 combos (counted): 1, 2, 3" in combo_stats_lines(stats)


def test_running_decks_are_the_decks_holding_a_tracked_card_and_none_for_untracked_or_uncounted_combos():
    field = field_of([entry(0, {"A"}, 3, 5, player="p0"), entry(1, {"B"}, 1, 5, player="p1")])
    combos = report_of(variant("1", [KINNAN, "A"]), variant("2", [KINNAN, "Forest"]), variant("3", []))
    running = {combo.id: combo_stats.running_decks(field, combo) for combo in combos.included}
    assert running == {"1": frozenset({0}), "2": frozenset(), "3": frozenset()}


def test_the_unplayed_ids_print_at_most_twenty_inline_and_the_data_keeps_them_all():
    field = field_of([entry(0, {"A"}, 3, 5, player="p0")])
    stats = field_combo_stats(field, report_of(*[variant(str(k), [f"Missing {k}"]) for k in range(25)]))
    ids = sorted(combo.id for combo in stats.unplayed)
    assert len(stats.unplayed) == 25 and len(stats.to_dict()["unplayed"]) == 25
    line = next(line for line in combo_stats_lines(stats) if line.startswith("run by no deck, listed apart"))
    assert line.endswith(f"25 combos (counted): {', '.join(ids[:20])} and 5 more")


def test_the_field_wide_pieces_are_built_once_per_field(monkeypatch):
    calls = {"entry_items": 0, "field_cards": 0}
    real_items, real_cards = package.entry_items, combo_stats.field_cards

    def counting_items(field):
        calls["entry_items"] += 1
        return real_items(field)

    def counting_cards(field):
        calls["field_cards"] += 1
        return real_cards(field)

    monkeypatch.setattr(package, "entry_items", counting_items)
    monkeypatch.setattr(combo_stats, "field_cards", counting_cards)
    field = field_of([entry(0, {"A"}, 3, 5, player="p0"), entry(1, {"A", "B"}, 1, 5, player="p1")])
    stats = field_combo_stats(field, report_of(variant("1", ["A"]), variant("2", ["B"]), variant("3", ["A", "B"])))
    assert len(stats.rows) == 3
    assert calls == {"entry_items": 1, "field_cards": 1}


@pytest.mark.parametrize(("count", "tail"), [(20, ""), (21, " and 1 more")])
def test_the_id_list_adds_a_tail_only_past_twenty(count, tail):
    field = field_of([entry(0, {"A"}, 3, 5, player="p0")])
    stats = field_combo_stats(field, report_of(*[variant(str(k), [f"Missing {k}"]) for k in range(count)]))
    ids = sorted(combo.id for combo in stats.unplayed)
    line = next(line for line in combo_stats_lines(stats) if line.startswith("run by no deck, listed apart"))
    assert line.endswith(f"{count} combos (counted): {', '.join(ids[:20])}{tail}")
