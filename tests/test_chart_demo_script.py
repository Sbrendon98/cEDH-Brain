"""scripts/chart_demo.py: the HTML page of a rating report's charts, with and without a composition."""

from __future__ import annotations

import copy
import html
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts import chart_demo
from tests.test_rating_report import report_of

POPULATED = {
    "decks": 40,
    "compared": 30,
    "reason": None,
    "rows": [
        {"label": "Mana value 0", "deck": 1, "mean": 0.5, "lower": 0, "upper": 1, "position": "above", "position_reason": None},
        {"label": "Mana value 1", "deck": 4, "mean": 3.0, "lower": 2, "upper": 4, "position": "inside", "position_reason": None},
        {"label": "Lands", "deck": 37, "mean": 36, "lower": 35, "upper": 38, "position": "inside", "position_reason": None},
        {"label": "Nonlands", "deck": 62, "mean": 63, "lower": 60, "upper": 66, "position": "inside", "position_reason": None},
        {"label": "Nonland mana value", "deck": 2.5, "mean": 2.9, "lower": 2.4, "upper": 3.3, "position": "inside", "position_reason": None},
    ],
}


def _report_dict() -> dict:
    return report_of(tmp_path=Path(tempfile.mkdtemp())).to_dict()


def _svg_count(page: str) -> int:
    return page.count("<svg ")


def test_a_composition_with_rows_draws_its_three_charts_under_the_title():
    data = copy.deepcopy(_report_dict())
    data["composition"] = POPULATED
    page = chart_demo.page(data)
    assert "Chart demo: Kinnan, Bonder Prodigy" in page
    assert _svg_count(page) == 3


def test_a_real_composition_without_rows_says_why_and_draws_only_the_ratings():
    data = _report_dict()
    page = chart_demo.page(data)
    assert html.escape(data["composition"]["reason"]) in page
    assert _svg_count(page) == 1


def test_a_report_without_a_composition_says_so_and_draws_only_the_ratings():
    data = copy.deepcopy(_report_dict())
    data["composition"] = None
    page = chart_demo.page(data)
    assert chart_demo.NO_COMPOSITION in page
    assert _svg_count(page) == 1


def test_every_svg_in_the_page_parses_as_xml():
    data = copy.deepcopy(_report_dict())
    data["composition"] = POPULATED
    page = chart_demo.page(data)
    start = 0
    while (begin := page.find("<svg ", start)) != -1:
        end = page.index("</svg>", begin) + len("</svg>")
        ET.fromstring(page[begin:end])
        start = end
