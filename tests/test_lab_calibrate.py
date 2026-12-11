"""The calibration tables: structure, determinism, n/a handling, and that the statistics find what they should."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cedh_brain.lab.calibrate import (
    BIG_EFFECT,
    NO_CLUSTERING,
    Scenario,
    _bin,
    _closer,
    _covers,
    _is_big,
    _nulls,
    _smallest_found,
    coverage_table,
    false_discovery_tables,
    few_player_table,
    population_table,
    power_of,
    render,
    run_all,
    wilson,
)

EXPECTED_KEYS = {
    "coverage",
    "shrinkage_rmse",
    "shrinkage_bias",
    "false_ratings",
    "false_pairs",
    "power",
    "power_population",
    "few_players",
}


def test_the_wilson_interval_of_fifty_in_a_hundred_is_the_known_one():
    low, high = wilson(50, 100)
    assert low == pytest.approx(0.4038, abs=1e-4)
    assert high == pytest.approx(0.5962, abs=1e-4)


def test_a_wilson_interval_without_trials_is_unknown():
    assert wilson(0, 0) is None


def test_the_quick_run_has_every_table_and_each_row_matches_its_columns():
    tables = run_all(runs=2, seed=1, quick=True)
    assert {table.key for table in tables} == EXPECTED_KEYS
    for table in tables:
        assert table.rows, table.key
        for row in table.rows:
            assert len(row) == len(table.columns), table.key


def test_the_same_seeds_give_the_same_tables():
    first = [table.to_dict() for table in run_all(runs=2, seed=3, quick=True)]
    second = [table.to_dict() for table in run_all(runs=2, seed=3, quick=True)]
    assert first == second


def test_the_quick_run_matches_its_golden_tables():
    tables = [table.to_dict() for table in run_all(runs=2, seed=1, quick=True)]
    golden = json.loads((Path(__file__).parent / "fixtures" / "lab" / "calibration-quick.json").read_text())
    assert tables == golden


def test_a_side_under_five_players_gives_no_scored_interval_and_no_coverage():
    table = coverage_table(runs=3, seed=1, decks=200, scenarios=(Scenario("two players", 2, 0.0),))
    (row,) = table.rows
    scored, coverage = row[3], row[5]
    assert scored == 0
    assert coverage is None


def test_a_planted_three_point_effect_is_found_more_often_than_a_one_point_effect():
    three = power_of(0.03, 240, runs=40, seed=1, scenario=NO_CLUSTERING)
    one = power_of(0.01, 240, runs=40, seed=1, scenario=NO_CLUSTERING)
    assert three is not None and one is not None
    assert three > one


def test_the_few_player_table_has_a_row_for_each_side_size_and_skill():
    table = few_player_table(runs=2, seed=1, decks=400)
    assert [row[0] for row in table.rows] == [3, 4, 5, 8, 3, 4, 5, 8]
    assert [row[1] for row in table.rows] == [0.08, 0.08, 0.08, 0.08, 0.0, 0.0, 0.0, 0.0]


def test_a_lone_effect_loses_its_power_in_a_big_null_field():
    found = power_of(0.06, 240, runs=10, seed=1, scenario=NO_CLUSTERING, others=11)
    lost = power_of(0.06, 240, runs=10, seed=1, scenario=NO_CLUSTERING, others=100)
    assert found == 0.6  # pinned: seeds 1 to 10, 11 other cards
    assert lost == 0.0  # pinned: the same seeds with 100 other cards find it never


def test_the_population_table_has_a_row_per_scenario_and_population():
    table = population_table(runs=2, seed=1)
    assert [row[:2] for row in table.rows] == [
        ("no clustering (400 players)", 11),
        ("no clustering (400 players)", 100),
        ("strong clustering (100 players)", 11),
        ("strong clustering (100 players)", 100),
    ]
    for row in table.rows:
        assert len(row) == 4


def test_render_prints_the_title_and_every_column_name():
    table = few_player_table(runs=2, seed=1, decks=400)
    text = render(table)
    assert table.title in text
    for column in table.columns:
        assert column in text


def test_the_null_population_needs_two_cards():
    assert len(_nulls(2)) == 2
    with pytest.raises(ValueError):
        _nulls(1)


def test_an_interval_covers_its_endpoints():
    assert _covers(0.5, 1.0, 0.5) and _covers(0.5, 1.0, 1.0)
    assert not _covers(0.5, 1.0, 0.4) and not _covers(0.5, 1.0, 1.1)
    assert not _covers(None, 1.0, 0.5)


def test_the_deck_bins_cut_at_their_bounds():
    assert _bin(29) is None
    assert _bin(30) == 0 and _bin(99) == 0
    assert _bin(100) == 1 and _bin(199) == 1
    assert _bin(200) == 2 and _bin(201) == 2


def test_equal_is_not_closer_and_the_big_effect_is_its_bound():
    assert _closer(2.0, 2.0) == "no"
    assert _closer(2.0, 1.9) == "yes"
    assert _closer(None, 1.0) is None
    assert _is_big(BIG_EFFECT) and not _is_big(BIG_EFFECT - 0.001)


def test_the_smallest_found_line_counts_an_exact_eighty_percent():
    assert _smallest_found({0.01: 0.8, 0.02: None, 0.03: None}) == "+1 points"


def test_power_needs_runs_and_defaults_to_seed_one():
    assert power_of(0.06, 240, runs=0) is None
    assert power_of(0.06, 240, runs=1) is not None
    assert power_of(0.06, 240, runs=10, scenario=NO_CLUSTERING) == 0.6  # pinned: the default seed is 1


def test_the_false_discovery_rows_are_pinned_for_seed_four():
    ratings, pairs = false_discovery_tables(runs=3, seed=4, decks=400)
    rating_row = ratings.rows[5]
    assert rating_row[0] == "20 players, no skill spread"
    assert (rating_row[3], rating_row[4]) == (1, 1)  # pinned: seed 4, runs 3
    assert rating_row[5] == pytest.approx((rating_row[3] + rating_row[4]) / rating_row[2])
    pair_row = pairs.rows[3]
    assert pair_row[0] == "10 players"
    assert pair_row[4] == 1  # pinned: exactly one confirmed pair
    assert pair_row[6] == pytest.approx(1 / 3)
