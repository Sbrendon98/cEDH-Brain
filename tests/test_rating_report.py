import json
import re
import shutil
import urllib.error
from pathlib import Path

import pytest

from cedh_brain.field.associations import builds
from cedh_brain.field.insights import insights
from cedh_brain.field.rating_report import (
    CARD_CREDIT,
    COMBO_CREDIT,
    TOP_DECK_CREDIT,
    RatingReport,
    rating_report,
)
from cedh_brain.snapshot import Snapshot, Standing, Tournament
from tests.helpers_field import KINNAN, entry, field_of
from tests.test_deck_report import TEXT, small_store

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = FIXTURES / "field" / "kinnan-sample.jsonl.gz"
COMBOS = FIXTURES / "spellbook" / "find-my-combos-kinnan-pool.json"
NOW = 1_800_000_000
RATED_TEXT = "// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n1 Mana Vault\n1 Sol Ring\n2 Forest\n1 Island\n"


def combo_fetch(url, headers, body=None):
    assert "commanderspellbook" in url
    return COMBOS.read_bytes()


def failing_fetch(url, headers, body=None):
    raise urllib.error.URLError("no combos today")


def report_of(source=RATED_TEXT, snapshot=None, fetch=combo_fetch, tmp_path=None):
    snapshot = snapshot or Snapshot(SAMPLE)
    return rating_report(source, snapshot, small_store(), tmp_path / "combos", fetch)


@pytest.fixture
def tmp_paths(tmp_path):
    return tmp_path


def test_the_four_sections_come_in_order_with_their_bases(tmp_paths):
    report = report_of(tmp_path=tmp_paths)
    sections = report.sections()
    assert [title for title, _, _ in sections] == ["Field", "Card ratings", "Insights", "Associations"]
    assert [basis for _, basis, _ in sections] == ["exact", "estimate", "estimate", "estimate"]
    field_lines = sections[0][2]
    assert any(line.startswith("commander: Kinnan, Bonder Prodigy") for line in field_lines)
    assert any(line.startswith("decks: 289 (exact)") for line in field_lines)
    assert any("window:" in line and "days" in line for line in field_lines)
    ratings = "\n".join(sections[1][2])
    assert "top-cut " in ratings


def test_the_rule_texts_and_credits_are_shown(tmp_paths):
    report = report_of(tmp_path=tmp_paths)
    text = "\n".join(line for _, _, lines in report.sections() for line in lines)
    assert "Strong: shrunk win-rate difference at least +1.00 points" in text
    assert "Popular cards with above-average win rates" in text
    assert "tests run" in text and "passed discovery" in text and "confirmed" in text
    assert "associated with, not caused by" in text
    assert report.credits == (TOP_DECK_CREDIT, COMBO_CREDIT, CARD_CREDIT)


def test_a_failed_combo_request_is_reported_and_the_rest_prints(tmp_paths):
    report = report_of(fetch=failing_fetch, tmp_path=tmp_paths)
    sections = report.sections()
    assert len(sections) == 4
    associations = "\n".join(sections[3][2])
    assert "Combos unavailable: " in associations and "card pairs:" in associations
    assert report.combos is None and report.combos_unavailable
    assert report.credits == (TOP_DECK_CREDIT, CARD_CREDIT)


def twenty_deck_snapshot():
    standings = tuple(
        Standing(f"p{i}", f"p{i}", 2, 0, 3, ("Kinnan, Bonder Prodigy",), (("Forest", None, 99),)) for i in range(20)
    )
    tournament = Tournament("t1", "twenty", NOW, 0, standings, frozenset(), True)
    return Snapshot(Path("unused.jsonl.gz"), [tournament])


def test_a_field_of_twenty_decks_says_no_ratings(tmp_paths):
    report = report_of(snapshot=twenty_deck_snapshot(), fetch=combo_fetch, tmp_path=tmp_paths)
    lines = {title: lines for title, _, lines in report.sections()}
    assert any("no ratings: field too small (20 decks" in line for line in lines["Field"])
    assert lines["Card ratings"] == ["not enough data (20 decks)"]
    assert lines["Insights"] == ["not enough data (20 decks)"]
    assert lines["Associations"] == ["not enough data (20 decks)"]
    assert report.credits == (TOP_DECK_CREDIT, CARD_CREDIT)  # no combo request for a too-small field


def test_to_dict_round_trips_through_json_without_nan(tmp_paths):
    data = report_of(tmp_path=tmp_paths).to_dict()
    text = json.dumps(data, allow_nan=False)
    assert "NaN" not in text and "Infinity" not in text
    loaded = json.loads(text)
    assert loaded["commander"] == "Kinnan, Bonder Prodigy"
    assert loaded["field"]["decks"] == 289
    assert loaded["ratings"] and loaded["insights"]["rules"] and loaded["associations"]["pairs"]
    assert loaded["associations"]["pairs"]["tests_run"] > 0
    assert all(len(str(rating["play_rate"])) <= 8 for rating in loaded["ratings"])


def test_the_closest_build_is_measured_against_the_leader_not_the_defining_cards():
    # 30 decks with A1..A5 (the first 20 also with X1) and 30 with B1..B5. The A build's leader is
    # {A1..A5, X1}; its defining cards are A1..A5 because X1's 0.333 difference is under the 0.5 rule.
    # A deck of {A1, X1} is 2/6 = 0.33 alike to the leader and only 1/5 = 0.20 to the defining cards.
    entries = [entry(i, {"A1", "A2", "A3", "A4", "A5"} | ({"X1"} if i < 20 else set()), 2, 5,
                     player=f"p{i}", tid=f"t{i}") for i in range(30)]
    entries += [entry(30 + i, {"B1", "B2", "B3", "B4", "B5"}, 2, 5, player=f"q{i}", tid=f"t{i}")
                for i in range(30)]  # fmt: skip
    field = field_of(entries)
    build = builds(field)[0]
    report = RatingReport(
        commander=KINNAN, field=field, since_days=180, deck_cards=("A1", "X1"), stats={},
        groups=insights(field, ()), pairs=None, combos=None, builds=(build,), warnings=(),
        combos_unavailable=None, credits=(),
    )  # fmt: skip
    lines = report._association_lines()
    assert any("0.33 alike" in line for line in lines)
    assert not any("0.20 alike" in line for line in lines)


def test_pair_lines_quote_the_real_lift_with_cell_counts(tmp_paths):
    report = report_of(tmp_path=tmp_paths)
    text = "\n".join(report.sections()[3][2])
    rows = [row for row in report.pairs.details if row.half == "confirmation"] or report.pairs.details
    assert rows
    row = next(row for row in rows if f"{row.a} + {row.b}" in text)
    assert f"lift {row.lift:.2f}" in text  # the observed-over-expected lift, not exp(log odds)
    assert f"{row.both} decks with both, {row.only_a} only {row.a}, {row.only_b} only {row.b}" in text
    # the lines are ordered by the real lift, not by the log-odds estimate
    detail = {(item.a + " + " + item.b): item for item in report.pairs.details if item.half == "confirmation"}
    deck = set(report.deck_cards)
    relevant = [f.label for f in report.pairs.findings if deck & set(f.label.split(" + ")) and f.label in detail]
    ordered = [line.strip().split(": ")[0] for line in text.splitlines() if " lift " in line]
    assert ordered == sorted(relevant, key=lambda label: -detail[label].lift)[: len(ordered)]


def test_to_dict_pair_entries_carry_log_odds_lift_and_cells(tmp_paths):
    pairs = report_of(tmp_path=tmp_paths).to_dict()["associations"]["pairs"]
    assert pairs["findings"]
    finding = pairs["findings"][0]
    for key in ("log_odds", "interval_on_lift", "lift", "both", "only_first", "only_second", "field_size"):
        assert key in finding
    assert finding["log_odds"] == finding["estimate"]
    assert finding["lift"] is not None and finding["lift"] > 0
    assert finding["both"] is not None and finding["only_first"] is not None


def test_an_internal_error_in_card_pairs_is_not_swallowed(monkeypatch, tmp_paths):
    import cedh_brain.field.rating_report as module

    def broken(field):
        raise ValueError("bug in the pair code")

    monkeypatch.setattr(module, "card_pairs", broken)
    with pytest.raises(ValueError, match="bug in the pair code"):
        report_of(tmp_path=tmp_paths)


def test_a_bare_value_error_from_the_combo_fetcher_is_not_swallowed(tmp_paths):
    # UnexpectedComboResponse subclasses ValueError, so only that subclass may be caught; a plain ValueError is a bug
    def fetch(url, headers, body=None):
        raise ValueError("bug in a fetcher")

    with pytest.raises(ValueError, match="bug in a fetcher"):
        report_of(fetch=fetch, tmp_path=tmp_paths)


def test_a_collapsed_top_cut_difference_says_so_instead_of_a_single_number():
    from cedh_brain.field.rating_report import _cut_phrase
    from cedh_brain.field.ratings import CardStat
    from cedh_brain.field.shrinkage import Shrunk

    collapsed = Shrunk(0.0, 0.02, 0.05, 0.05, 0.05, 0.0, 0.0, "no spread beyond sampling noise (tau2 = 0)")
    stat = CardStat("X", 50, 50, 0.5, 0, 0, None, None, None, None, None, collapsed, "Average", ())
    phrase = _cut_phrase(stat)
    assert phrase == "top-cut difference not available (no spread beyond sampling noise (tau2 = 0))"
    assert "0.05 points" not in phrase


def test_build_lines_print_rates_ranges_games_and_the_note():
    # one build of 30 A-decks and 30 B-decks; the deck's A1 is closer to Build 1, but B1 to Build 2
    entries = [entry(i, {"A1", "A2", "A3", "A4", "A5", "Staple"}, 2, 5, cut=i % 2 == 0, player=f"p{i}")
               for i in range(30)]
    entries += [entry(30 + i, {"B1", "B2", "B3", "B4", "B5", "Staple"}, 3, 5, cut=i % 2 == 0, player=f"q{i}")
                for i in range(30)]
    field = field_of(entries)
    report = RatingReport(
        commander=KINNAN, field=field, since_days=180, deck_cards=("B1", "B2", "B3", "Staple"), stats={},
        groups=insights(field, ()), pairs=None, combos=None, builds=builds(field), warnings=(),
        combos_unavailable=None, credits=(),
    )
    lines = "\n".join(report._association_lines())
    assert "Build 1:" in lines and "Build 2:" in lines
    assert "win rate " in lines and "likely " in lines and " conversion " in lines
    assert "150 games" in lines and "30 cut entries" in lines
    assert "not a named archetype" in lines
    build_lines = [line for line in lines.splitlines() if line.startswith("  Build ")]
    assert len(build_lines) == 2
    assert "<- closest to this deck (0.60 alike)" in build_lines[1]
    assert "closest" not in build_lines[0]
    # Staple is in every deck, so it is a staple: it is in no build's set and cannot raise the similarity
    assert all("Staple" not in build.leader_cards for build in builds(field))
    assert "0.75 alike" not in lines


def test_to_dict_has_warnings_closest_build_leader_cards_and_combo_details(tmp_paths):
    data = report_of(tmp_path=tmp_paths).to_dict()
    assert isinstance(data["warnings"], list)
    builds_data = data["associations"]["builds"]
    assert builds_data and all("leader_cards" in build for build in builds_data)
    assert data["associations"]["closest_build"] in [build["label"] for build in builds_data]
    assert data["field"]["field_too_small"] is False
    # combo entries are pinned with a constructed confirmed combo in
    # test_combo_dict_entries_carry_decks_running_and_deck_runs_it; the real sample confirms none


def test_a_measurable_top_cut_difference_prints_its_numbers():
    from cedh_brain.field.rating_report import _cut_phrase
    from cedh_brain.field.ratings import CardStat
    from cedh_brain.field.shrinkage import Shrunk

    measured = Shrunk(-0.02, 0.01, -0.02, -0.0396, -0.0004, 0.0, 0.5)
    stat = CardStat("X", 50, 50, 0.5, 0, 0, None, None, None, None, None, measured, "Average", ())
    assert _cut_phrase(stat) == "top-cut -2.00 points (likely -3.96 to -0.04)"


def test_no_build_resembles_a_deck_that_matches_nothing():
    entries = [entry(i, {"A1", "A2", "A3", "A4", "A5"}, 2, 5, player=f"p{i}") for i in range(30)]
    entries += [entry(30 + i, {"B1", "B2", "B3", "B4", "B5"}, 2, 5, player=f"q{i}") for i in range(30)]
    field = field_of(entries)
    report = RatingReport(
        commander=KINNAN, field=field, since_days=180, deck_cards=("Z1", "Z2"), stats={},
        groups=insights(field, ()), pairs=None, combos=None, builds=builds(field), warnings=(),
        combos_unavailable=None, credits=(),
    )
    lines = report._association_lines()
    assert "no build resembles this deck" in "\n".join(lines)


def test_combo_dict_entries_carry_decks_running_and_deck_runs_it():
    from cedh_brain.field.associations import ComboAssociation
    from cedh_brain.field.rating_report import _combo_family_dict
    from cedh_brain.field.safeguards import FamilyResult, Finding

    field = field_of([entry(i, {"A", "B"} if i < 60 else {"C"}, 2, 5, player=f"p{i}") for i in range(100)])
    finding = Finding("win: z: A + B", 0.1, (0.05, 0.2), 0.001, 0.01, True, True, 60, 60)
    detail = ComboAssociation("z", ("A", "B"), 60, 0.6)
    result = FamilyResult("combo win rate / combo top cut", 2, 1, 1, (finding,), (), (), details=(detail,))
    for deck_cards, expected in ((("A", "B"), True), (("A",), False)):
        report = RatingReport(
            commander=KINNAN, field=field, since_days=180, deck_cards=deck_cards, stats={},
            groups=insights(field, ()), pairs=None, combos=result, builds=(), warnings=(),
            combos_unavailable=None, credits=(),
        )  # fmt: skip
        row = _combo_family_dict(report)["findings"][0]
        assert row["decks_running"] == 60 and row["deck_runs_it"] is expected
        assert row["share_of_field"] == pytest.approx(0.6)


def test_report_percentages_are_cut_toward_zero_like_the_insight_groups():
    from cedh_brain.field.insights import percent

    assert percent(0.2496) == "24.9%"  # never shows the 25.0% threshold it has not reached
    assert percent(0.25) == "25.0%"
