"""The rating report's "Combos against the field" section: the deck's own Spellbook report with the field's numbers."""
import json
import urllib.error
from pathlib import Path

from cedh_brain.field.presentation import CARD_CREDIT, COMBO_CREDIT, TOP_DECK_CREDIT
from cedh_brain.field.rating_report import rating_report
from cedh_brain.snapshot import Snapshot
from tests.test_deck_report import small_store
from tests.test_field_deck_combos import kinnan_source
from tests.test_rating_report import POOL_SIZE, twenty_deck_snapshot

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = FIXTURES / "field" / "kinnan-sample.jsonl.gz"
DECK_JSON = FIXTURES / "spellbook" / "find-my-combos-kinnan.json"
POOL_JSON = FIXTURES / "spellbook" / "find-my-combos-kinnan-pool.json"
SECTION = "Combos against the field"


class Requests:
    """Answers the deck's request with its saved report and the pool request with the field's; counts each."""

    def __init__(self, *, deck_fails=False, pool_fails=False):
        self.calls = []
        self.deck_fails = deck_fails
        self.pool_fails = pool_fails

    def __call__(self, url, headers, body=None):
        assert "commanderspellbook" in url
        self.calls.append(json.loads(body))
        if len(self.calls[-1]["main"]) > POOL_SIZE:
            if self.pool_fails:
                raise urllib.error.URLError("pool down")
            return POOL_JSON.read_bytes()
        if self.deck_fails:
            raise urllib.error.URLError("deck down")
        return DECK_JSON.read_bytes()


def report_of(tmp_path, fetch=None, *, snapshot=None, refresh=False):
    return rating_report(
        kinnan_source(),
        snapshot or Snapshot(SAMPLE),
        small_store(),
        tmp_path / "combos",
        fetch or Requests(),
        since_days=180,
        refresh_combos=refresh,
    )


def lines_of(report, title):
    return next(lines for name, _, lines in report.sections() if name == title)


def test_the_combos_section_comes_last_and_the_five_before_it_are_unchanged(tmp_path):
    sections = report_of(tmp_path).sections()
    assert [title for title, _, _ in sections] == [
        "Field",
        "Composition against the field",
        "Card ratings",
        "Insights",
        "Associations",
        SECTION,
    ]
    assert sections[-1][1] == "estimate"


def test_the_kinnan_deck_prints_its_included_combos_and_both_near_combo_groups(tmp_path):
    lines = lines_of(report_of(tmp_path), SECTION)
    assert lines[1].startswith("included in this deck: 15 combos (counted")
    assert "one card missing: 3 combos (counted)" in lines
    assert "two cards missing: none (counted)" in lines
    assert "    missing Hullbreaker Horror: field play rate 78.8% (228 of 289 decks, counted); rating Average" in lines
    assert any(line.startswith("  Kinnan, Bonder Prodigy + Basalt Monolith [129-4131]: 235 of 289 decks") for line in lines)


def test_the_two_sections_say_how_they_relate(tmp_path):
    report = report_of(tmp_path)
    associations = "\n".join(lines_of(report, "Associations"))
    assert "every combo of this deck with its field play rate is under Combos against the field" in associations
    assert lines_of(report, SECTION)[0].endswith("so a combo can be in both sections")


def test_a_failed_deck_request_does_not_claim_the_deck_combos_are_listed(tmp_path):
    associations = "\n".join(lines_of(report_of(tmp_path, Requests(deck_fails=True)), "Associations"))
    assert "every combo of this deck" not in associations
    assert "not listed under Combos against the field: its request failed (see its no combo rows line)" in associations


def test_a_failed_deck_request_is_reported_and_the_rest_prints(tmp_path):
    report = report_of(tmp_path, Requests(deck_fails=True))
    assert lines_of(report, SECTION)[1].startswith("no combo rows: Commander Spellbook could not load combos: deck down")
    associations = "\n".join(lines_of(report, "Associations"))
    assert "combos: " in associations and "card pairs:" in associations
    assert report.credits == (TOP_DECK_CREDIT, COMBO_CREDIT, CARD_CREDIT)


def test_a_failed_pool_request_leaves_the_deck_section_and_its_credit(tmp_path):
    report = report_of(tmp_path, Requests(pool_fails=True))
    assert "Combos unavailable: " in "\n".join(lines_of(report, "Associations"))
    assert lines_of(report, SECTION)[1].startswith("included in this deck: 15 combos")
    assert COMBO_CREDIT in report.credits


def test_each_request_is_made_once_and_the_cache_serves_the_second_report(tmp_path):
    requests = Requests()
    report_of(tmp_path, requests)
    assert len(requests.calls) == 2
    report_of(tmp_path, requests)
    assert len(requests.calls) == 2
    report_of(tmp_path, requests, refresh=True)
    assert len(requests.calls) == 4


def test_a_field_too_small_for_ratings_makes_no_combo_request_and_says_why(tmp_path):
    requests = Requests()
    report = report_of(tmp_path, requests, snapshot=twenty_deck_snapshot())
    assert lines_of(report, SECTION) == ["not enough data (20 decks)"]
    assert requests.calls == []


def test_the_dict_carries_the_section_counts_groups_and_missing_cards(tmp_path):
    data = report_of(tmp_path).to_dict()
    text = json.dumps(data, allow_nan=False)
    assert "NaN" not in text
    combos = data["deck_combos"]
    assert combos["counts"]["included"] == 15 and combos["counts"]["one_missing"] == 3
    assert combos["one_missing"][0]["missing"][0]["name"] == "Hullbreaker Horror"
    basalt = next(item for item in combos["included"] if item["combo_id"] == "129-4131")
    assert basalt["field"]["matching_decks"] == 235 and basalt["status"] == "played"
