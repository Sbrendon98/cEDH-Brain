"""Pod threat analysis: up to four commanders, each read in its own field, with its combos and win conditions."""
import json
import urllib.error
from pathlib import Path

import pytest

from cedh_brain.field.field import build_field
from cedh_brain.field.package import analyse_package
from cedh_brain.field.presentation import round_value
from cedh_brain.field.threat import NO_FIELD, threat_analysis
from cedh_brain.snapshot import Snapshot, Standing, Tournament

PAIRS = Path(__file__).parent / "fixtures" / "field" / "pairs-sample.jsonl.gz"
THRASIOS = "Thrasios, Triton Hero"
TYMNA = "Tymna the Weaver"
KRAUM = "Kraum, Ludevic's Opus"
TT = frozenset({THRASIOS, TYMNA})
KT = frozenset({KRAUM, TYMNA})
TY = frozenset({THRASIOS, "Yoshimaru, Ever Faithful"})
TAYAM = frozenset({"Tayam, Luminous Enigma"})
NOBODY = frozenset({"Nobody Known"})
TT_LABEL = "Thrasios, Triton Hero / Tymna the Weaver"
KT_LABEL = "Kraum, Ludevic's Opus / Tymna the Weaver"
TY_LABEL = "Thrasios, Triton Hero / Yoshimaru, Ever Faithful"
TAYAM_LABEL = "Tayam, Luminous Enigma"
NOBODY_LABEL = "Nobody Known"
DECKS_WITH_LIST = 116  # complete decks in the pairs sample, checked
RETRIEVED = "2026-12-10T12:00:00+00:00"
LINK = "https://commanderspellbook.com/combo/{}"


def variant(combo_id, cards, templates=(), produces=(), steps=None, prerequisites=""):
    return {
        "id": combo_id,
        "uses": [{"card": {"name": name}, "quantity": 1} for name in cards],
        "requires": [{"template": {"name": name}} for name in templates],
        "produces": [{"feature": {"name": name}} for name in produces],
        "description": steps if steps is not None else f"Steps of {combo_id}.",
        "easyPrerequisites": prerequisites,
        "notablePrerequisites": "",
    }


def spellbook(*variants):
    return json.dumps({"results": {"included": list(variants)}}).encode()


def pod_fetch(answers, failing=()):
    """A Spellbook stand-in: each commander set gets its own variants; a set in ``failing`` gets a network error."""

    def fetch(url, headers, body=None):
        names = frozenset(item["card"] for item in json.loads(body)["commanders"])
        fetch.asked.append(names)
        if names in failing:
            raise urllib.error.URLError("network is unreachable")
        return spellbook(*answers.get(names, ()))

    fetch.asked = []
    return fetch


ANSWERS = {
    TT: [
        variant(
            "100",
            ["Chrome Mox", "Ancient Tomb"],
            produces=["Infinite mana"],
            steps="Tap Chrome Mox for mana, then Ancient Tomb.",
            prerequisites="Both cards on the battlefield.",
        ),
        variant("101", ["Lotho, Corrupt Shirriff", "Enlightened Tutor"], produces=["Win the game"]),
        variant("102", ["Card Nobody Plays"]),
    ],
    KT: [
        variant("100", ["Chrome Mox", "Ancient Tomb"], produces=["Infinite mana"]),
        variant("103", ["Dark Ritual", "Chain of Vapor"], produces=["Infinite mana"]),
    ],
}


def text_of(report):
    return "\n".join(line for _, _, lines in report.sections() for line in lines)


def win_list(threat):
    return [(item.feature, item.combos, item.decks) for item in threat.win_conditions]


def deck(player, names, wins=2, draws=1, losses=1, commanders=("Solo Commander",)):
    """A complete 100-card standing: its named cards, then filler unique to the player."""
    cards = [(name, "", 1) for name in names] + [(f"Filler {player} {n}", "", 1) for n in range(99 - len(names))]
    return Standing(player, player, wins, draws, losses, tuple(commanders), tuple(cards))


def snapshot_of(tmp_path, *standings):
    return Snapshot(
        tmp_path / "topdeck" / "snapshot.jsonl.gz",
        [Tournament("t1", "Cup", 1_700_000_000, 0, tuple(standings), frozenset())],
    )


@pytest.fixture
def report(tmp_path):
    return threat_analysis(Snapshot(PAIRS), [TT_LABEL, KT_LABEL], cache_dir=tmp_path, fetch=pod_fetch(ANSWERS))


def test_each_commander_is_read_in_its_own_field(report):
    first, second = report.threats
    assert (first.field_decks, second.field_decks) == (22, 68)
    assert first.combos.rows and second.combos.rows
    for threat in report.threats:
        field = build_field(Snapshot(PAIRS), threat.commanders)
        for row in threat.combos.rows:
            package = analyse_package(field, include=[name for name in row.combo.cards if name not in field.commanders])
            assert (row.decks, row.field_decks, row.play_rate) == (package.decks, package.field_decks, package.share)


def test_a_combo_of_another_field_is_not_a_row_of_this_one(report):
    _, second = report.threats
    assert "101" not in {row.combo.id for row in second.combos.rows}


def test_the_meta_share_is_the_decks_of_the_set_over_the_decks_with_a_list(report):
    first, second = report.threats
    assert (first.decks_with_list, second.decks_with_list) == (DECKS_WITH_LIST, DECKS_WITH_LIST)
    assert first.meta_share == pytest.approx(22 / DECKS_WITH_LIST)
    assert second.meta_share == pytest.approx(68 / DECKS_WITH_LIST)


def test_a_combo_run_by_two_commanders_is_listed_once_with_each_play_rate(report):
    assert [item.combo.id for item in report.shared] == ["100"]
    (item,) = report.shared
    decks = {names: row.decks for names, row in item.by_commander}
    assert decks == {tuple(sorted(TT)): 22, tuple(sorted(KT)): 68}


def test_the_win_conditions_count_each_deck_once_per_feature(tmp_path):
    snapshot = snapshot_of(
        tmp_path,
        deck("d1", ["A", "B", "C"]),
        deck("d2", ["A", "B"]),
        deck("d3", ["A", "C"]),
        deck("d4", ["D"]),
    )
    fetch = pod_fetch(
        {
            frozenset({"Solo Commander"}): [
                variant("1", ["A", "B"], produces=["Infinite mana"]),
                variant("2", ["A", "C"], produces=["Infinite mana", "Win the game"]),
            ]
        }
    )
    report = threat_analysis(snapshot, ["Solo Commander"], cache_dir=tmp_path, fetch=fetch)
    (threat,) = report.threats
    assert threat.field_decks == 4
    assert win_list(threat) == [("Infinite mana", 2, 3), ("Win the game", 1, 2)]


def test_a_commander_with_no_field_says_so_and_the_others_still_print(tmp_path):
    fetch = pod_fetch(ANSWERS)
    report = threat_analysis(Snapshot(PAIRS), [TT_LABEL, NOBODY_LABEL], cache_dir=tmp_path, fetch=fetch)
    first, nobody = report.threats
    assert nobody.field_decks == 0 and nobody.combos.rows == () and nobody.combos.reason == NO_FIELD
    assert NOBODY not in fetch.asked
    text = text_of(report)
    assert f"no combo rows: {NO_FIELD}" in text
    assert "[100]" in text
    assert f"win conditions: n/a ({NO_FIELD})" in text
    nobody_plain = report.to_dict()["threats"][1]
    assert nobody_plain["win_conditions"] is None and nobody_plain["win_conditions_reason"] == NO_FIELD


def test_a_spellbook_failure_for_one_commander_leaves_the_others(tmp_path):
    fetch = pod_fetch(ANSWERS, failing={KT})
    report = threat_analysis(Snapshot(PAIRS), [TT_LABEL, KT_LABEL], cache_dir=tmp_path, fetch=fetch)
    first, second = report.threats
    reason = "Commander Spellbook could not load combos: network is unreachable."
    assert second.combos.reason == reason and second.combos.rows == ()
    assert first.combos.reason is None and first.combos.rows
    assert f"no combo rows: {reason}" in text_of(report)
    assert f"win conditions: n/a ({reason})" in text_of(report)
    failed = report.to_dict()["threats"][1]
    assert failed["win_conditions"] is None and failed["win_conditions_reason"] == reason
    assert report.to_dict()["threats"][0]["win_conditions_reason"] is None


@pytest.mark.parametrize(
    ("labels", "message"),
    [
        ([TT_LABEL, KT_LABEL, TY_LABEL, TAYAM_LABEL, NOBODY_LABEL], "at most 4"),
        ([TT_LABEL, "Tymna the Weaver / Thrasios, Triton Hero"], "given twice"),
        ([], "give 1 to 4"),
        ([" "], "a commander is empty"),
    ],
)
def test_a_pod_of_more_than_four_or_repeated_or_empty_commanders_is_refused(labels, message):
    with pytest.raises(ValueError, match=message):
        threat_analysis(Snapshot(PAIRS), labels, cache_dir=Path("/nonexistent"), fetch=pod_fetch(ANSWERS))


def test_a_pod_of_four_is_accepted(tmp_path):
    labels = [TT_LABEL, KT_LABEL, TY_LABEL, TAYAM_LABEL]
    report = threat_analysis(Snapshot(PAIRS), labels, cache_dir=tmp_path, fetch=pod_fetch(ANSWERS))
    assert [threat.commanders for threat in report.threats] == [tuple(sorted(names)) for names in (TT, KT, TY, TAYAM)]


def test_steps_prerequisites_and_the_spellbook_link_are_printed(report):
    text = text_of(report)
    assert "steps: Tap Chrome Mox for mana, then Ancient Tomb." in text
    assert "prerequisites: Both cards on the battlefield." in text
    assert f"spellbook: {LINK.format('100')}" in text


def test_top_trims_each_list_and_the_shared_list_keeps_every_combo(tmp_path):
    report = threat_analysis(Snapshot(PAIRS), [TT_LABEL, KT_LABEL], cache_dir=tmp_path, fetch=pod_fetch(ANSWERS), top=1)
    assert all(len(threat.combos.rows) == 1 for threat in report.threats)
    assert [item.combo.id for item in report.shared] == ["100"]
    assert "rows: top 1 of 2 combos run by at least 1 deck (counted)" in text_of(report)


def test_the_win_conditions_are_counted_over_every_played_combo_not_the_top(tmp_path):
    report = threat_analysis(Snapshot(PAIRS), [TT_LABEL], cache_dir=tmp_path, fetch=pod_fetch(ANSWERS), top=1)
    (threat,) = report.threats
    assert win_list(threat) == [("Infinite mana", 1, 22), ("Win the game", 1, 22)]
    assert "win conditions: Infinite mana 1 combo, run by 22 of 22 decks; Win the game 1 combo, run by 22 of 22 decks" in text_of(report)


def test_the_min_players_rule_applies_to_every_field(tmp_path):
    report = threat_analysis(Snapshot(PAIRS), [TT_LABEL, KT_LABEL], cache_dir=tmp_path, fetch=pod_fetch(ANSWERS), min_players=100)
    assert [threat.field_decks for threat in report.threats] == [3, 8]
    assert report.tournaments == 1


def test_the_plain_data_is_json_and_carries_the_link_and_the_shares(report):
    data = json.loads(json.dumps(report.to_dict()))
    first, second = data["threats"]
    assert len(data["threats"]) == 2
    assert first["meta_share"]["value"] == round_value(22 / DECKS_WITH_LIST)
    assert first["combos"]["rows"][0]["spellbook_url"] == LINK.format("100")
    assert [item["combo_id"] for item in data["shared"]] == ["100"]
    assert data["credits"] == ["Data provided by TopDeck.gg"]


def test_a_warm_cache_is_read_without_a_new_request_by_default(tmp_path):
    fetch = pod_fetch(ANSWERS)
    threat_analysis(Snapshot(PAIRS), [TT_LABEL], cache_dir=tmp_path, fetch=fetch)
    threat_analysis(Snapshot(PAIRS), [TT_LABEL], cache_dir=tmp_path, fetch=fetch)
    assert fetch.asked == [TT]


def test_top_must_be_at_least_one():
    with pytest.raises(ValueError, match="top must be at least 1"):
        threat_analysis(Snapshot(PAIRS), [TT_LABEL], cache_dir=Path("/nonexistent"), fetch=pod_fetch(ANSWERS), top=0)


def test_a_combo_naming_the_commander_and_a_basic_land_counts_decks_by_its_other_card(tmp_path):
    snapshot = snapshot_of(tmp_path, deck("d1", ["A"]), deck("d2", ["B"]))
    fetch = pod_fetch({frozenset({"Solo Commander"}): [variant("1", ["Solo Commander", "A", "Forest"], produces=["Win the game"])]})
    (threat,) = threat_analysis(snapshot, ["Solo Commander"], cache_dir=tmp_path, fetch=fetch).threats
    assert win_list(threat) == [("Win the game", 1, 1)]


def test_features_with_the_same_deck_count_are_ordered_by_name(tmp_path):
    snapshot = snapshot_of(tmp_path, deck("d1", ["A"]), deck("d2", ["B"]))
    fetch = pod_fetch(
        {frozenset({"Solo Commander"}): [variant("1", ["A"], produces=["Win the game"]), variant("2", ["B"], produces=["Infinite mana"])]}
    )
    (threat,) = threat_analysis(snapshot, ["Solo Commander"], cache_dir=tmp_path, fetch=fetch).threats
    assert win_list(threat) == [("Infinite mana", 1, 1), ("Win the game", 1, 1)]


def test_a_combo_shared_by_more_commanders_is_listed_first(tmp_path):
    snapshot = snapshot_of(
        tmp_path,
        deck("x1", ["A", "B"], commanders=("X",)),
        deck("x2", ["A", "B"], commanders=("X",)),
        deck("y1", ["A", "B"], commanders=("Y",)),
        deck("y2", ["A", "B"], commanders=("Y",)),
        deck("z1", ["A"], commanders=("Z",)),
        deck("z2", ["A"], commanders=("Z",)),
    )
    fetch = pod_fetch(
        {
            frozenset({"X"}): [variant("1", ["A"]), variant("2", ["B"])],
            frozenset({"Y"}): [variant("1", ["A"]), variant("2", ["B"])],
            frozenset({"Z"}): [variant("1", ["A"])],
        }
    )
    report = threat_analysis(snapshot, ["X", "Y", "Z"], cache_dir=tmp_path, fetch=fetch)
    assert [item.combo.id for item in report.shared] == ["1", "2"]
    assert len(report.shared[0].by_commander) == 3 and len(report.shared[1].by_commander) == 2


def test_the_meta_share_counts_complete_lists_of_the_set_over_complete_lists_of_all(tmp_path):
    incomplete = Standing("x3", "x3", 2, 1, 1, ("X",), None)
    snapshot = snapshot_of(
        tmp_path,
        deck("x1", ["A"], commanders=("X",)),
        deck("x2", ["A"], commanders=("X",)),
        incomplete,
        deck("y1", ["B"], commanders=("Y",)),
    )
    report = threat_analysis(snapshot, ["X"], cache_dir=tmp_path, fetch=pod_fetch({}))
    (threat,) = report.threats
    assert (threat.field_decks, threat.decks_with_list) == (2, 3)
    assert threat.meta_share == pytest.approx(2 / 3)


def test_min_players_moves_the_meta_share_denominator_with_the_field(tmp_path):
    small = Tournament(
        "small", "Small", 1_700_000_000, 0, (deck("x1", ["A"], commanders=("X",)), deck("y1", ["B"], commanders=("Y",))), frozenset()
    )
    big = Tournament(
        "big",
        "Big",
        1_700_000_500,
        0,
        (deck("x2", ["A"], commanders=("X",)), deck("y2", ["B"], commanders=("Y",)), deck("y3", ["B"], commanders=("Y",))),
        frozenset(),
    )
    snapshot = Snapshot(tmp_path / "snapshot.jsonl.gz", [small, big])
    everything = threat_analysis(snapshot, ["X"], cache_dir=tmp_path, fetch=pod_fetch({}), since_days=None)
    (threat,) = everything.threats
    assert (threat.field_decks, threat.decks_with_list) == (2, 5)
    only_big = threat_analysis(snapshot, ["X"], cache_dir=tmp_path, fetch=pod_fetch({}), since_days=None, min_players=3)
    (threat,) = only_big.threats
    assert (threat.field_decks, threat.decks_with_list) == (1, 3)
    assert threat.meta_share == pytest.approx(1 / 3)


def test_features_with_the_same_deck_count_list_the_one_with_more_combos_first(tmp_path):
    snapshot = snapshot_of(tmp_path, deck("d1", ["A", "B"]), deck("d2", ["A"]))
    fetch = pod_fetch(
        {
            frozenset({"Solo Commander"}): [
                variant("1", ["A"], produces=["Alpha"]),
                variant("2", ["A"], produces=["Zeta"]),
                variant("3", ["B"], produces=["Zeta"]),
            ]
        }
    )
    (threat,) = threat_analysis(snapshot, ["Solo Commander"], cache_dir=tmp_path, fetch=fetch).threats
    assert win_list(threat) == [("Zeta", 2, 2), ("Alpha", 1, 2)]


def test_a_win_line_says_combos_with_templates_are_counted_on_their_named_cards(tmp_path):
    snapshot = snapshot_of(tmp_path, deck("d1", ["A"]))
    fetch = pod_fetch(
        {frozenset({"Solo Commander"}): [variant("1", ["A"], templates=["any creature"], produces=["Win the game"])]}
    )
    report = threat_analysis(snapshot, ["Solo Commander"], cache_dir=tmp_path, fetch=fetch)
    assert "combos with templates are counted on their named cards only" in text_of(report)


def test_a_shared_combo_that_is_not_the_top_row_of_a_commander_is_still_shared(tmp_path):
    snapshot = snapshot_of(
        tmp_path,
        deck("x1", ["A", "B"], commanders=("X",)),
        deck("x2", ["A"], commanders=("X",)),
        deck("y1", ["B"], commanders=("Y",)),
        deck("y2", ["B"], commanders=("Y",)),
    )
    fetch = pod_fetch({frozenset({"X"}): [variant("1", ["A"]), variant("2", ["B"])], frozenset({"Y"}): [variant("2", ["B"])]})
    report = threat_analysis(snapshot, ["X", "Y"], cache_dir=tmp_path, fetch=fetch, top=1)
    first, _ = report.threats
    assert [row.combo.id for row in first.combos.rows] == ["1"]
    (item,) = report.shared
    assert item.combo.id == "2"
    assert {names: row.decks for names, row in item.by_commander} == {("X",): 1, ("Y",): 2}


def test_every_key_of_the_plain_data_is_a_string(report):
    def keys_are_strings(value):
        if isinstance(value, dict):
            assert all(isinstance(key, str) for key in value)
            for item in value.values():
                keys_are_strings(item)
        elif isinstance(value, list):
            for item in value:
                keys_are_strings(item)

    keys_are_strings(report.to_dict())
