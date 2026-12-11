"""Chart data: the schema, unknowns kept as n/a rows, and the builders on real report output."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cedh_brain.charts.data import (
    bar_chart,
    composition_bars,
    composition_curve,
    composition_type_bars,
    curve_with_band,
    forest,
    rating_rows,
    ratings_forest,
    trend,
)
from cedh_brain.field.package_report import package_report
from cedh_brain.snapshot import Snapshot
from tests.test_rating_report import report_of

PAIRS = Path(__file__).parent / "fixtures" / "field" / "pairs-sample.jsonl.gz"
PAIR = ("Thrasios, Triton Hero", "Tymna the Weaver")
SCHEMA = {"kind", "title", "basis", "sample", "x", "y", "low", "high", "series", "reference", "ticks", "unit", "notes", "table"}


def _check_schema(chart: dict) -> None:
    assert set(chart) == SCHEMA
    assert json.loads(json.dumps(chart, allow_nan=False)) == chart
    assert chart["table"][0] and all(len(row) == len(chart["table"][0]) for row in chart["table"])
    assert chart["ticks"] == sorted(chart["ticks"])


def test_the_real_ratings_are_a_forest_sorted_with_unknown_rows_last(tmp_path):
    ratings = report_of(tmp_path=tmp_path).to_dict()["ratings"]
    chart = ratings_forest(ratings)
    _check_schema(chart)
    assert chart["kind"] == "forest"
    assert sorted(chart["x"]) == sorted(card["name"] for card in ratings)
    known = [value for value in chart["y"] if value is not None]
    assert known == sorted(known)
    assert chart["y"][len(known):] == [None] * (len(chart["y"]) - len(known))
    assert chart["reference"] == {"label": "no difference", "value": 0.0}


def test_a_bar_row_without_a_value_stays_as_an_n_a_row_with_its_reason():
    chart = bar_chart(
        [
            {"label": "Sol Ring", "value": 0.4, "low": 0.3, "high": 0.5, "sample": 40},
            {"label": "Mana Crypt", "value": None, "reason": "fewer than 30 decks"},
        ],
        title="Shares",
    )
    _check_schema(chart)
    assert chart["x"] == ["Sol Ring", "Mana Crypt"]
    assert chart["y"] == [0.4, None]
    assert chart["table"][2][1] == "n/a (fewer than 30 decks)"
    assert chart["ticks"][0] <= 0 and chart["ticks"][-1] >= 0.5


def test_a_forest_row_without_an_interval_has_no_whisker_and_says_why():
    rows = [
        {"label": "A", "value": 0.02, "low": None, "high": None, "reason": "fewer than 5 players"},
        {"label": "B", "value": -0.01, "low": -0.02, "high": 0.0},
    ]
    chart = forest(rows, title="Differences")
    _check_schema(chart)
    assert chart["x"] == ["B", "A"]
    assert chart["low"] == [-0.02, None]
    assert chart["notes"] == ["A: no interval, fewer than 5 players"]
    assert chart["table"][2][1] == "+2.00 points"


def test_a_forest_with_no_known_value_still_has_a_zero_centred_axis():
    chart = forest([{"label": "A", "value": None, "reason": "nothing"}], title="Differences")
    assert chart["ticks"][0] <= 0 <= chart["ticks"][-1]
    assert chart["table"][1][1] == "n/a (nothing)"


def test_a_trend_gap_is_a_none_value_with_a_note_and_the_average_is_the_reference():
    empty = {
        "from": "2026-01-01",
        "to": "2026-02-01",
        "decks": 10,
        "matching": 0,
        "inclusion": {"value": None},
        "win_rate_matching": {"value": None},
        "win_rate_rest": {"value": 0.25},
    }
    filled = {
        "from": "2026-02-01",
        "to": "2026-03-01",
        "decks": 10,
        "matching": 4,
        "inclusion": {"value": 0.4},
        "win_rate_matching": {"value": 0.3},
        "win_rate_rest": {"value": 0.25},
    }
    chart = trend([empty, filled], field_average=0.27)
    _check_schema(chart)
    assert chart["y"] == [None, 0.4]
    assert chart["series"][0]["values"] == [None, 0.3]
    assert chart["reference"] == {"label": "commander average", "value": 0.27}
    assert chart["notes"] == ["2026-01-01 to 2026-02-01: no matching decks, so no value"]


def test_the_mana_curve_band_is_the_middle_half_and_an_unknown_band_is_kept():
    chart = curve_with_band(
        {"Mana value 0": 0, "Mana value 1": 2},
        {"Mana value 0": (0, 1), "Mana value 1": None},
        {"Mana value 0": 0.5, "Mana value 1": 2.0},
        sample=40,
    )
    _check_schema(chart)
    assert chart["y"] == [0, 2]
    assert chart["low"] == [0, None]
    assert chart["high"] == [1, None]
    assert chart["table"][2][2] == "n/a (no field value)"


def test_a_composition_row_with_no_deck_value_keeps_its_reason():
    rows = [
        {"label": "Creature", "deck": None, "mean": 10.0, "lower": 8, "upper": 12, "position_reason": "unresolved card"},
        {"label": "Lands", "deck": 37, "mean": 36, "lower": 35, "upper": 38, "position": "inside"},
    ]
    chart = composition_bars(rows, sample=40)
    _check_schema(chart)
    assert chart["y"] == [None, 37]
    assert chart["table"][1][1] == "n/a (unresolved card)"
    assert chart["notes"] == ["Creature: unresolved card"]


def test_the_real_composition_without_a_comparison_is_an_empty_chart_with_its_deck_count(tmp_path):
    composition = report_of(tmp_path=tmp_path).to_dict()["composition"]
    assert composition["compared"] == 0 and composition["reason"]
    curve = composition_curve(composition)
    types = composition_type_bars(composition)
    _check_schema(curve)
    _check_schema(types)
    assert curve["x"] == [] and types["x"] == []
    assert curve["sample"] == types["sample"] == composition["decks"]


def test_the_real_package_trend_becomes_a_trend_chart_with_the_field_average():
    data = package_report(Snapshot(PAIRS), PAIR, since_days=None, include=()).to_dict()
    average = data["matching_versus_rest"]["win_rate"]["field_average"]["value"]
    chart = trend(data["trend"]["slices"], field_average=average)
    _check_schema(chart)
    assert chart["kind"] == "trend"
    assert len(chart["x"]) == len(data["trend"]["slices"])
    assert chart["reference"]["value"] == average


def test_an_unknown_unit_is_refused():
    with pytest.raises(ValueError):
        bar_chart([{"label": "A", "value": 1.0}], title="t", unit="money")


def _slice(start, decks, matching, share, win, rest):
    return {
        "from": start,
        "to": start + "-end",
        "decks": decks,
        "matching": matching,
        "inclusion": {"value": share},
        "win_rate_matching": {"value": win},
        "win_rate_rest": {"value": rest},
    }


def test_a_trend_sums_its_decks_and_shows_percent_cells_and_the_rest_series():
    chart = trend([_slice("a", 10, 4, 0.4, 0.3, 0.25), _slice("b", 6, 1, 1 / 6, 0.5, 0.2)])
    assert chart["sample"] == 16
    assert chart["series"][1] == {"name": "win rate, rest", "values": [0.25, 0.2]}
    assert chart["table"][1] == ["a to a-end", "10", "4", "40.0%", "30.0%", "25.0%"]
    assert chart["table"][2][3] == "16.7%"


def test_a_trend_without_decks_has_no_sample_and_no_reference():
    chart = trend([_slice("a", 0, 0, None, None, None)])
    assert chart["sample"] is None
    assert chart["reference"] is None


def test_a_half_known_band_is_an_unknown_band():
    chart = curve_with_band({"Mana value 0": 1}, {"Mana value 0": (None, 2)}, {"Mana value 0": 1.0})
    assert chart["table"][1][2] == "n/a (no field value)"


def test_composition_positions_and_reasons_are_kept_only_where_given():
    rows = [
        {"label": "A", "deck": 3, "mean": 2.0, "lower": 1, "upper": 4, "position": "inside"},
        {"label": "B", "deck": 3, "mean": 2.0, "lower": 1, "upper": 4, "position_reason": "ignored: the deck has a value"},
        {"label": "C", "deck": None, "mean": 2.0, "lower": 1, "upper": 4},
    ]
    chart = composition_bars(rows)
    assert [row[4] for row in chart["table"][1:]] == ["inside", "n/a", "n/a"]
    assert chart["notes"] == []


def test_rating_rows_keep_the_first_reason_only_for_an_unrated_card():
    rated = {"name": "A", "decks_with": 40, "win_delta": {"shrunk": 0.01, "low": 0.0, "high": 0.02}, "reasons": ["why"]}
    unrated = {"name": "B", "decks_with": 3, "win_delta": None, "reasons": ["too few", "second"]}
    bare = {"name": "C", "decks_with": 3, "win_delta": None}
    rows = rating_rows([rated, unrated, bare])
    assert [row["reason"] for row in rows] == [None, "too few", None]
    assert [row["value"] for row in rows] == [0.01, None, None]
    assert rows[1]["sample"] == 3


def test_the_type_bars_leave_out_the_mana_value_rows_and_the_average():
    composition = {
        "decks": 9,
        "rows": [
            {"label": label, "deck": 1, "mean": 1.0, "lower": 0, "upper": 2}
            for label in ("Creature", "Mana value 1", "Mana value 7+", "Nonland mana value", "Lands")
        ],
    }
    assert composition_type_bars(composition)["x"] == ["Creature", "Lands"]
    assert composition_curve(composition)["x"] == ["Mana value 1", "Mana value 7+"]


def test_a_bar_row_keeps_its_reason_in_the_table_note():
    chart = bar_chart([{"label": "A", "value": 0.5, "reason": "why"}], title="T")
    assert chart["table"][1][-1] == "why"
