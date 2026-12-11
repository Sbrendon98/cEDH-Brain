"""The calibration tables: structure, determinism, n/a handling, and that the statistics find what they should."""

from __future__ import annotations

import pytest

from cedh_brain.lab.calibrate import (
    NO_CLUSTERING,
    Scenario,
    coverage_table,
    few_player_table,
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


def test_the_few_player_table_has_a_row_for_each_side_size():
    table = few_player_table(runs=2, seed=1, decks=400)
    assert [row[0] for row in table.rows] == [3, 4, 5, 8]


def test_render_prints_the_title_and_every_column_name():
    table = few_player_table(runs=2, seed=1, decks=400)
    text = render(table)
    assert table.title in text
    for column in table.columns:
        assert column in text
