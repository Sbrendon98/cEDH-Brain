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


def combo_fetch(url, headers, body=None):
    assert "commanderspellbook" in url
    return COMBOS.read_bytes()


def failing_fetch(url, headers, body=None):
    raise urllib.error.URLError("no combos today")


def report_of(source=TEXT, snapshot=None, fetch=combo_fetch, tmp_path=None):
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
    assert re.search(r"top-cut [+-]\d+\.\d\d points \(likely [+-]\d+\.\d\d to [+-]\d+\.\d\d\)", ratings)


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
