"""The package report: every figure it must print, labelled, with unknowns as n/a and a reason, never as zero."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from cedh_brain.field.elsewhere import NO_POOLED_AVERAGE
from cedh_brain.field.package import EVIDENCE_RULE, READING
from cedh_brain.field.package_report import package_report
from cedh_brain.field.presentation import TOP_DECK_CREDIT
from cedh_brain.snapshot import Snapshot, Standing, Tournament

PAIRS = Path(__file__).parent / "fixtures" / "field" / "pairs-sample.jsonl.gz"
THRASIOS = "Thrasios, Triton Hero"
TYMNA = "Tymna the Weaver"
PAIR = (THRASIOS, TYMNA)
OTAWARA = "Otawara, Soaring City"  # held by 20 of the pair's 22 decks
SOL_RING = "Sol Ring"  # held by every deck of the pair
FORCE = "Force of Will"


@pytest.fixture(scope="module")
def pairs():
    return Snapshot(PAIRS)


def report_of(snapshot, commanders=PAIR, **options):
    options.setdefault("since_days", None)
    return package_report(snapshot, commanders, **options)


def section(report, title):
    return next(lines for name, _, lines in report.sections() if name == title)


def every_line(report):
    return [line for _, _, lines in report.sections() for line in lines]


def deck(player, names=(), wins=2, draws=1, losses=1):
    """A complete 100-card standing of the pair: its named cards, then filler unique to the player."""
    cards = [(name, "", 1) for name in names]
    cards += [(f"Filler {player} {n}", "", 1) for n in range(98 - len(names))]
    return Standing(player, player, wins, draws, losses, PAIR, tuple(cards))


def snapshot_of(*standings, started_at=1_700_000_000):
    tournament = Tournament("t1", "Cup", started_at, 0, tuple(standings), frozenset())
    return Snapshot(Path("unused.jsonl.gz"), [tournament])


def test_the_filter_is_printed_in_words(pairs):
    report = report_of(pairs, include=[OTAWARA], exclude=[FORCE], any_=[SOL_RING], min_players=25)
    lines = section(report, "Filter")
    assert "commander: Thrasios, Triton Hero / Tymna the Weaver" in lines
    assert "tournaments: at least 25 players (exact)" in lines
    assert "window: 2026-11-28 to 2026-12-06 (all time, exact)" in lines
    assert f"includes: {OTAWARA} (the deck must hold all of them)" in lines
    assert f"excludes: {FORCE} (the deck must hold none of them)" in lines
    assert f"any: {SOL_RING} (shown, never filters)" in lines


def test_a_minimum_tournament_size_keeps_only_its_decks(pairs):
    report = report_of(pairs, include=[OTAWARA], min_players=25)
    assert report.result.field_decks == 18  # the pair's decks in tournaments of 25+ players
    assert f"matching decks: {report.result.decks} of 18 in the field (counted)" in section(report, "Package")


def test_counts_and_their_basis_labels_are_printed(pairs):
    lines = section(report_of(pairs, include=[OTAWARA]), "Package")
    assert "matching decks: 20 of 22 in the field (counted)" in lines
    assert "share of the field's decks: 90.9% (counted)" in lines
    assert "players among the matching decks: 19 (counted)" in lines
    assert "games of the matching decks: 95 (counted)" in lines


def test_the_evidence_word_and_its_rule_are_printed_and_the_wording_is_associated_with(pairs):
    lines = section(report_of(pairs, include=[OTAWARA]), "Package")
    assert "evidence: indicative (20 matching decks)" in lines
    assert EVIDENCE_RULE in lines
    assert any("associated with" in line for line in lines)


def test_matching_the_rest_and_the_field_average_are_printed_with_which_reading_is_which(pairs):
    lines = section(report_of(pairs, include=[OTAWARA]), "Matching versus the rest")
    assert any(line.startswith("win rate, matching decks: 13.6% (") for line in lines)
    assert any(line.startswith("win rate, rest of the field: 27.2% (") for line in lines)
    assert any("conversion score, rest of the field: 246.2 (" in line and "1 cut of 0.4 expected from 2 players" in line for line in lines)
    assert any(line.startswith("win rate, field average (includes the matching decks): ") for line in lines)
    assert any(line.startswith("win rate difference, matching minus rest: n/a (needs at least 5 players") for line in lines)
    assert any(line.startswith("win rate, rest of the field: 27.2% (no interval, needs at least 5 players") for line in lines)
    assert f"reading: {READING}" in lines


def test_a_package_no_deck_holds_prints_n_a_with_the_reason_and_the_never_seen_note(pairs):
    report = report_of(pairs, include=["Ghost Card"])
    package = section(report, "Package")
    assert "matching decks: 0 of 22 in the field (counted)" in package
    assert "share of the field's decks: 0.0% (counted)" in package
    assert "evidence: none (no matching decks)" in package
    assert "note: Ghost Card: never seen in this field" in package
    assert "note: no deck matches this package, so there are no figures for it" in package
    comparison = section(report, "Matching versus the rest")
    assert "win rate, matching decks: n/a (no decks on this side)" in comparison
    assert any(
        line.startswith("win rate difference, matching minus rest: n/a (needs at least 5 players with a known result")
        for line in comparison
    )
    data = report.to_dict()
    assert data["matching_versus_rest"]["win_rate"]["matching"]["value"] is None
    assert data["matching_versus_rest"]["win_rate"]["difference"]["value"] is None
    assert data["package"]["evidence"] is None


def test_a_commander_with_no_decks_prints_n_a_for_the_share_and_the_figures(pairs):
    report = report_of(pairs, commanders={"Kinnan, Bonder Prodigy"}, include=[OTAWARA])
    assert "matching decks: 0 of 0 in the field (counted)" in section(report, "Package")
    assert "share of the field's decks: n/a (the field has no decks)" in section(report, "Package")
    assert "win rate, field average (includes the matching decks): n/a (no decks in the field)" in section(
        report, "Matching versus the rest"
    )


def test_one_player_on_a_side_has_a_value_but_no_interval():
    snapshot = snapshot_of(deck("p0", [OTAWARA]), deck("p1", [SOL_RING]), deck("p2", [SOL_RING]))
    report = report_of(snapshot, include=[OTAWARA])
    lines = section(report, "Matching versus the rest")
    assert any(
        line.startswith("win rate, matching decks: 50.0% (no interval, needs at least 5 players with a known result")
        and "2 wins of 4 games from 1 player" in line
        for line in lines
    )
    assert report.to_dict()["matching_versus_rest"]["win_rate"]["matching"]["low"] is None


def _sides(count_matching: int, count_rest: int):
    matching = [deck(f"m{i}", [OTAWARA], wins=2 + i % 3) for i in range(count_matching)]
    rest = [deck(f"r{i}", [SOL_RING], wins=i % 2) for i in range(count_rest)]
    return snapshot_of(*matching, *rest)


def test_a_side_under_five_players_prints_plain_values_and_n_a_for_the_difference_and_the_interval():
    report = report_of(_sides(4, 5), include=[OTAWARA])
    lines = section(report, "Matching versus the rest")
    matching = next(line for line in lines if line.startswith("win rate, matching decks: "))
    assert "(no interval, needs at least 5 players with a known result on each side;" in matching
    assert "95%" not in matching
    difference = "win rate difference, matching minus rest: "
    assert f"{difference}n/a (needs at least 5 players with a known result on each side)" in lines
    data = report.to_dict()["matching_versus_rest"]["win_rate"]["difference"]
    assert data["value"] is None and data["low"] is None and data["high"] is None
    assert data["reason"] == "needs at least 5 players with a known result on each side"


def test_a_side_of_five_players_each_prints_the_difference_with_its_interval():
    report = report_of(_sides(5, 5), include=[OTAWARA])
    lines = section(report, "Matching versus the rest")
    assert any(
        line.startswith("win rate difference, matching minus rest: ") and "95% interval" in line for line in lines
    )
    assert report.to_dict()["matching_versus_rest"]["win_rate"]["difference"]["reason"] is None


def test_the_trend_prints_the_newest_date_the_undated_count_and_each_slice(pairs):
    report = report_of(pairs, include=[OTAWARA])
    trend = section(report, "Trend")
    assert "newest dated deck: 2026-12-06" in trend
    assert "undated decks, left out: 0 (counted)" in trend
    assert any("22 decks, 20 matching" in line for line in trend)
    assert len(report.to_dict()["trend"]["slices"]) == 1


def test_the_best_results_list_the_top_cut_decks_best_first(pairs):
    report = report_of(pairs)
    best = section(report, "Best results")
    assert best[0] == "best results: 6 shown, best first, at most 10 (exact)"
    assert "  Crave: Commander Invitational Qualifier - The Gathering Place (SINGLE DAY TOURNAMENT), 92 players, 2026-12-05; record 2-3-1 (exact)" in best


def test_the_elsewhere_section_gives_the_reason_for_no_pooled_average(pairs):
    lines = section(report_of(pairs, include=[OTAWARA]), "Elsewhere")
    assert NO_POOLED_AVERAGE in lines
    assert "  Kraum, Ludevic's Opus / Tymna the Weaver: 63 matching of 68 decks (counted; play rate 92.6%); 63 players (counted); evidence solid; win rate difference -10.08 points (95% interval -30.45 to +10.27; estimate); conversion score difference -83.8 score points (95% interval -261.0 to +93.4; estimate)" in lines
    assert EVIDENCE_RULE in lines


def test_the_credits_name_topdeck_and_never_scryfall(pairs):
    report = report_of(pairs, include=[OTAWARA])
    assert report.credits == (TOP_DECK_CREDIT,)
    assert not any("Scryfall" in line for line in every_line(report))


def test_to_dict_is_plain_data_with_the_same_figures(pairs):
    data = report_of(pairs, include=[OTAWARA]).to_dict()
    assert json.loads(json.dumps(data)) == data
    assert data["commander"] == "Thrasios, Triton Hero / Tymna the Weaver"
    assert data["commanders"] == sorted(PAIR)
    assert data["filter"] == {
        "since_days": None,
        "all_time": True,
        "min_players": None,
        "include": [OTAWARA],
        "exclude": [],
        "any": [],
        "from_deck": False,
    }
    assert data["package"]["matching_decks"] == 20
    assert data["package"]["field_decks"] == 22
    assert data["package"]["share"] == {"value": 0.9091, "basis": "counted"}
    assert data["package"]["evidence"] == "indicative"
    assert data["matching_versus_rest"]["win_rate"]["difference"]["basis"] == "estimate"
    assert data["credits"] == [TOP_DECK_CREDIT]
