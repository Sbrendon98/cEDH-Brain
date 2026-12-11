"""The SVG renderer: well-formed XML with every label, and exact golden output for every drawing path."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from cedh_brain.charts.data import bar_chart, composition_bars, curve_with_band, forest, trend
from cedh_brain.charts.svg import to_svg

GOLDENS = Path(__file__).parent / "fixtures" / "charts"


def _rows() -> list[dict]:
    return [
        {"label": "Sol Ring", "value": 0.4, "low": 0.3, "high": 0.5, "sample": 40},
        {"label": "Mana Crypt", "value": 0.02, "low": None, "high": None, "reason": "fewer than 5 players"},
        {"label": "Mox Opal", "value": None, "reason": "fewer than 30 decks"},
        {"label": "Gilded Goose", "value": 0.1, "low": None, "high": 0.2, "sample": 12},  # a half interval is none
    ]


def _charts() -> dict[str, dict]:
    slices = [
        {"from": "2026-01-01", "to": "2026-02-01", "decks": 10, "matching": 0, "inclusion": {"value": None},
         "win_rate_matching": {"value": None}, "win_rate_rest": {"value": 0.25}},
        {"from": "2026-02-01", "to": "2026-03-01", "decks": 6, "matching": 4, "inclusion": {"value": 0.4},
         "win_rate_matching": {"value": 0.3}, "win_rate_rest": {"value": 0.25}},
    ]
    return {
        "bar": bar_chart(_rows(), title="Shares", unit="points"),
        "forest": forest(
            [
                {"label": "A", "value": 0.02, "low": None, "high": None, "reason": "fewer than 5 players"},
                {"label": "B", "value": -0.01, "low": -0.02, "high": 0.0, "sample": 40},
                {"label": "C", "value": None, "reason": "nothing"},
            ],
            title="Differences",
        ),
        "trend": trend(slices, field_average=0.27, title="Trend"),
        "curve": curve_with_band(
            {"Mana value 0": 1, "Mana value 1": 4}, {"Mana value 0": (0, 2)}, {"Mana value 1": 3.0}, title="Curve"
        ),
        "composition": composition_bars(
            [
                {"label": "Creature", "deck": None, "mean": 10.0, "lower": 8, "upper": 12, "position_reason": "unresolved"},
                {"label": "Lands", "deck": 37, "mean": 36, "lower": 35, "upper": 38, "position": "inside"},
            ],
            title="Composition",
        ),
        "negative": bar_chart(
            [{"label": "Down", "value": -0.3, "low": -0.4, "high": -0.1, "sample": 40}], title="Negative", unit="points"
        ),
        "thinband": curve_with_band(
            {"Mana value 0": 1}, {"Mana value 0": (0, 1)}, {"Mana value 0": 400.0}, title="Thin band"
        ),
        "empty": bar_chart([], title="Nothing"),
    }


@pytest.mark.parametrize("name", sorted(_charts()))
def test_each_kind_matches_its_golden_output_and_parses(name):
    chart = _charts()[name]
    svg = to_svg(chart, 480, 320)
    assert svg == (GOLDENS / f"{name}.svg").read_text()
    root = ET.fromstring(svg)
    content = "".join(root.itertext())
    assert chart["title"] in content
    for label in chart["x"]:
        assert label in content


def _tag(element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def test_an_unknown_value_is_drawn_as_n_a_text_and_not_as_a_bar():
    chart = bar_chart([{"label": "A", "value": None, "reason": "unresolved"}, {"label": "B", "value": 0.2}], title="Shares")
    root = ET.fromstring(to_svg(chart))
    bars = [element for element in root.iter() if _tag(element) == "rect" and element.get("fill") == "#4c78a8"]
    assert len(bars) == 1
    assert "n/a" in "".join(root.itertext())


def test_a_forest_row_without_an_interval_gets_no_whisker():
    rows = [
        {"label": "A", "value": 0.02, "low": None, "high": None, "reason": "fewer than 5 players"},
        {"label": "B", "value": -0.01, "low": -0.02, "high": 0.0},
        {"label": "C", "value": 0.03, "low": 0.01, "high": None},  # a half interval is no interval
    ]
    root = ET.fromstring(to_svg(forest(rows, title="Differences")))
    whiskers = [element for element in root.iter() if _tag(element) == "line" and element.get("stroke-width") == "1.5"]
    assert len(whiskers) == 3  # one horizontal whisker and two caps, for B only


def test_the_minimum_size_is_allowed_and_anything_smaller_is_refused():
    chart = bar_chart([{"label": "A", "value": 1.0}], title="t")
    assert to_svg(chart, 240, 160)
    with pytest.raises(ValueError):
        to_svg(chart, 239, 160)
    with pytest.raises(ValueError):
        to_svg(chart, 500, 159)
