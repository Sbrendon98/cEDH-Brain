import math
from pathlib import Path

import pytest

from cedh_brain.field.estimates import normal_interval, ratio_estimate
from cedh_brain.field.field import build_field
from cedh_brain.field.summary import summarize
from cedh_brain.fieldstats import commander_entries, conversion_score, entry_stats, win_rate
from cedh_brain.snapshot import Snapshot, is_complete
from tests.helpers_field import KINNAN, entry, field_of

SAMPLE = Path(__file__).parent / "fixtures" / "field" / "kinnan-sample.jsonl.gz"


def test_summary_matches_entry_stats_on_the_kinnan_fixture():
    snapshot = Snapshot(SAMPLE)
    field = build_field(snapshot, {KINNAN}, since_days=None)
    pairs = [(t, s) for t, s in commander_entries(snapshot, {KINNAN}) if is_complete(s)]
    reference = entry_stats(pairs)
    summary = summarize(field)
    assert summary.decks == len(field) == reference.entries
    assert summary.games == reference.wins + reference.draws + reference.losses
    assert summary.win.value == pytest.approx(win_rate(reference))
    assert summary.conversion.value == pytest.approx(conversion_score(reference))
    assert summary.cuts == reference.top_cuts
    assert summary.expected_cuts == pytest.approx(reference.expected_top_cuts)
    assert summary.cut_entries == reference.known_cut_entries


def _items_field():
    return field_of(
        [
            entry(0, set(), 3, 5, cut=True, player="a"),
            entry(1, set(), 1, 5, cut=False, player="a"),
            entry(2, set(), 2, 4, cut=False, player="b"),
            entry(3, set(), 4, 5, cut=True, player="c"),
        ]
    )


def test_interval_is_the_clustered_ratio_estimate():
    summary = summarize(_items_field())
    ratio = ratio_estimate([("a", 3, 5), ("a", 1, 5), ("b", 2, 4), ("c", 4, 5)])
    assert summary.win.value == pytest.approx(10 / 19)
    assert (summary.win.low, summary.win.high) == pytest.approx(normal_interval(ratio.value, math.sqrt(ratio.variance)))
    assert summary.players == 3 and summary.decks == 4 and summary.games == 19


def test_conversion_interval_uses_cut_size_over_tournament_size():
    summary = summarize(_items_field())  # top cut 4 of 16 players: each entry expects 0.25 of a cut
    ratio = ratio_estimate([("a", 1, 0.25), ("a", 0, 0.25), ("b", 0, 0.25), ("c", 1, 0.25)])
    assert summary.expected_cuts == pytest.approx(1.0)
    assert (summary.cuts, summary.cut_entries, summary.cut_rate) == (2, 4, 0.5)
    assert summary.conversion.value == pytest.approx(100 * ratio.value)
    low, high = normal_interval(ratio.value, math.sqrt(ratio.variance))
    assert (summary.conversion.low, summary.conversion.high) == pytest.approx((100 * low, 100 * high))


def test_unknown_records_add_no_games_and_unknown_cuts_no_conversion():
    summary = summarize(field_of([entry(0, set(), 3, 5, record=False, player="a"), entry(1, set(), 1, 5, player="b")]))
    assert summary.decks == 2 and summary.games == 5
    assert summary.win.value == pytest.approx(0.2)
    assert summary.cut_entries == 0
    assert summary.conversion.value is None and summary.conversion.low is None and summary.cut_rate is None


def test_one_player_has_a_figure_without_an_interval_and_no_conversion():
    summary = summarize(field_of([entry(0, set(), 3, 5, cut=True, player="a"), entry(1, set(), 1, 5, cut=False, player="a")]))
    assert summary.players == 1
    assert summary.win.value == pytest.approx(0.4) and summary.win.low is None and summary.win.high is None
    assert summary.conversion.value is None


def test_an_empty_field_is_all_none_and_zero_counts():
    summary = summarize(field_of([]))
    assert (summary.decks, summary.players, summary.games) == (0, 0, 0)
    assert summary.win.value is None and summary.conversion.value is None and summary.cut_rate is None


def test_basis_labels_counts_and_estimates():
    assert summarize(_items_field()).basis == "counted for the counts, estimate for the intervals"


def test_an_entry_with_a_cut_but_no_cut_size_has_no_exposure():
    import dataclasses

    base = entry(0, set(), 3, 5, cut=True, player="a")
    summary = summarize(field_of([dataclasses.replace(base, top_cut=0), entry(1, set(), 1, 5, cut=False, player="b")]))
    assert summary.cut_entries == 1 and summary.cuts == 0


def test_an_entry_with_no_tournament_size_has_no_exposure():
    import dataclasses

    base = entry(0, set(), 3, 5, cut=True, player="a")
    summary = summarize(field_of([dataclasses.replace(base, tournament_size=0), entry(1, set(), 1, 5, cut=False, player="b")]))
    assert summary.cut_entries == 1
