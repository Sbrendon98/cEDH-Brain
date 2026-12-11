"""The SVG renderer: well-formed XML with the title and every label, and unknowns drawn as text, never as bars."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from cedh_brain.charts.data import bar_chart, composition_bars, curve_with_band, forest, trend
from cedh_brain.charts.svg import COLORS, to_svg

BAR_FILL = f'fill="{COLORS[0]}"'


def _charts() -> list[dict]:
    rows = [
        {"label": "Sol & Ring", "value": 0.04, "low": 0.02, "high": 0.06, "sample": 40},
        {"label": "Mana <Crypt>", "value": None, "reason": "fewer than 30 decks"},
    ]
    return [
        bar_chart(rows, title="Shares & more"),
        forest(rows, title="Differences"),
        curve_with_band({"Mana value 0": 1, "Mana value 1": 4}, {"Mana value 0": (0, 2)}, {"Mana value 1": 3.0}, title="Curve"),
        trend(
            [
                {"from": "2026-01-01", "to": "2026-02-01", "decks": 10, "matching": 0, "inclusion": {"value": None},
                 "win_rate_matching": {"value": None}, "win_rate_rest": {"value": 0.25}},
                {"from": "2026-02-01", "to": "2026-03-01", "decks": 10, "matching": 4, "inclusion": {"value": 0.4},
                 "win_rate_matching": {"value": 0.3}, "win_rate_rest": {"value": 0.25}},
            ],
            field_average=0.27,
            title="Trend",
        ),
        composition_bars(
            [
                {"label": "Creature", "deck": None, "mean": 10.0, "lower": 8, "upper": 12, "position_reason": "unresolved"},
                {"label": "Lands", "deck": 37, "mean": 36, "lower": 35, "upper": 38, "position": "inside"},
            ],
            title="Composition",
        ),
    ]


def _parse(text: str) -> ET.Element:
    return ET.fromstring(text)


@pytest.mark.parametrize("chart", _charts(), ids=lambda chart: chart["kind"])
def test_each_kind_is_well_formed_and_carries_its_title_and_every_label(chart):
    root = _parse(to_svg(chart))
    assert root.tag.endswith("svg")
    content = "".join(root.itertext())
    assert chart["title"] in content
    for label in chart["x"]:
        assert label in content


def test_an_unknown_value_is_drawn_as_n_a_text_and_not_as_a_bar():
    chart = bar_chart(
        [{"label": "A", "value": None, "reason": "unresolved"}, {"label": "B", "value": 0.2}], title="Shares"
    )
    root = _parse(to_svg(chart))
    bars = [element for element in root.iter() if element.tag.endswith("rect") and BAR_FILL in ET.tostring(element, encoding="unicode")]
    assert len(bars) == 1
    assert "n/a" in "".join(root.itertext())


def test_a_forest_row_without_an_interval_gets_no_whisker():
    rows = [
        {"label": "A", "value": 0.02, "low": None, "high": None, "reason": "fewer than 5 players"},
        {"label": "B", "value": -0.01, "low": -0.02, "high": 0.0},
    ]
    root = _parse(to_svg(forest(rows, title="Differences")))
    whiskers = [element for element in root.iter() if element.tag.endswith("line") and element.get("stroke-width") == "1.5"]
    assert len(whiskers) == 3  # one horizontal whisker and two caps, for B only


def test_a_chart_smaller_than_the_minimum_is_refused():
    with pytest.raises(ValueError):
        to_svg(bar_chart([{"label": "A", "value": 1.0}], title="t"), 100, 100)
