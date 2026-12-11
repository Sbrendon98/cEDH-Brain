"""The rating report's "Composition against the field" section: the middle halves, the deck's position, and the reasons."""
from __future__ import annotations

from pathlib import Path

import pytest

from cedh_brain.field.composition import FieldComposition, Spread
from cedh_brain.field.rating_report import composition_lines, rating_report
from cedh_brain.snapshot import Snapshot, Standing, Tournament
from tests.helpers import card
from tests.test_deck_report import small_store
from tests.test_rating_report import RATED_TEXT, SAMPLE, combo_fetch

BASICS = ("Forest", "Island", "Swamp", "Mountain", "Plains")
POSITIONS = ("above the middle half", "inside the middle half", "below the middle half")


class EverythingStore:
    """Answers every name: basic lands as basic lands, anything else as a nonland creature. Nothing is unresolved."""

    def get_many(self, names):
        return {
            name: card(name, type_line=f"Basic Land — {name}") if name in BASICS else card(name, mana_cost="{2}", type_line="Creature — Elf")
            for name in names
        }


def report_with(store, tmp_path):
    return rating_report(RATED_TEXT, Snapshot(SAMPLE), store, tmp_path / "combos", combo_fetch, since_days=180)


def section(report, title):
    return next(lines for name, _, lines in report.sections() if name == title)


def test_the_composition_section_follows_the_field_and_places_each_row(tmp_path):
    report = report_with(EverythingStore(), tmp_path)
    titles = [title for title, _, _ in report.sections()]
    assert titles[:3] == ["Field", "Composition against the field", "Card ratings"]
    composed = report.against_field
    lines = section(report, "Composition against the field")
    assert composed.compared == composed.decks - composed.without_list > 0
    assert f"{composed.compared} of {composed.decks} decks compared (counted); {composed.without_list} with no list (counted)" in lines
    assert "unresolved field cards: none (counted)" in lines
    assert "own deck's unresolved cards: none (counted)" in lines
    positions = [line for line in lines if "; position: " in line]
    assert len(positions) == len(composed.rows)
    assert all(any(word in line for word in POSITIONS) for line in positions)


def test_the_composition_is_in_the_data_with_its_positions_and_reasons(tmp_path):
    data = report_with(EverythingStore(), tmp_path).to_dict()
    composed = data["composition"]
    assert composed["compared"] > 0 and composed["reason"] is None
    assert composed["unresolved"] == [] and composed["own_missing"] == []
    row = composed["rows"][0]
    assert set(row) == {"label", "deck", "mean", "lower", "upper", "decks", "position", "position_reason"}
    assert row["position"] is not None and row["position_reason"] is None


def test_a_field_with_no_comparable_deck_says_why_and_names_the_unresolved_cards(tmp_path):
    report = report_with(small_store(), tmp_path)
    lines = section(report, "Composition against the field")
    decks = report.against_field.decks
    assert any(line.startswith(f"no comparison: no deck of the {decks} in the field could be compared") for line in lines)
    reason = next(line for line in lines if line.startswith("no comparison: "))
    assert "unresolved cards: " in reason
    assert not any(line.startswith("unresolved field cards") for line in lines)
    assert not any("; position: " in line for line in lines)


def test_a_field_under_thirty_decks_gets_no_composition_content():
    assert composition_lines(None, 12) == ["not enough data (12 decks)"]


def test_each_row_gives_its_position_or_the_reason_it_has_none():
    rows = (
        Spread("Lands", 2.0, 1.0, 3.0, 40, 2.0, "inside"),
        Spread("Nonlands", 60.0, 55.0, 65.0, 40, 70.0, "above"),
        Spread("Mana value 0", 1.0, 0.5, 1.5, 40, 0.0, "below"),
        Spread("Creature", None, None, None, 0, 3.0, None),
        Spread("Artifact", 1.0, 1.0, 1.0, 5, None, None),
    )
    result = FieldComposition(40, 40, 0, (), (), rows, None)
    lines = composition_lines(result, 40)
    assert "Lands: this deck 2, field mean 2 over 40 decks; middle half 1 to 3 (25th to 75th percentile); position: inside the middle half" in lines
    assert "Nonlands: this deck 70, field mean 60 over 40 decks; middle half 55 to 65 (25th to 75th percentile); position: above the middle half" in lines
    assert "Mana value 0: this deck 0, field mean 1 over 40 decks; middle half 0.5 to 1.5 (25th to 75th percentile); position: below the middle half" in lines
    assert "Creature: this deck 3, field mean n/a over 0 decks; middle half n/a to n/a (25th to 75th percentile); position: n/a (fewer than two decks)" in lines
    assert "Artifact: this deck n/a, field mean 1 over 5 decks; middle half 1 to 1 (25th to 75th percentile); position: n/a (this deck has no value for this row)" in lines


def test_an_owner_deck_with_unresolved_cards_has_no_positions_and_names_them():
    rows = (Spread("Lands", 2.0, 1.0, 3.0, 40, 2.0, None),)
    result = FieldComposition(40, 40, 0, ("Gone Card",), ("Mystery Card",), rows, None)
    lines = composition_lines(result, 40)
    assert "own deck's unresolved cards: 1 (counted): Mystery Card" in lines
    assert "unresolved field cards: 1 (counted): Gone Card" in lines
    assert any(line.endswith("position: n/a (own deck has unresolved cards)") for line in lines)


def test_no_comparison_prints_the_reason_and_no_rows():
    result = FieldComposition(0, 0, 0, (), (), (), "the field has no decks")
    lines = composition_lines(result, 0)
    assert lines[-1] == "no comparison: the field has no decks"


def kinnan_field(decks):
    """A field of ``decks`` complete single-commander Kinnan decks, each holding Sol Ring and filler of its own."""
    standings = tuple(
        Standing(
            f"p{i}",
            f"p{i}",
            2,
            1,
            1,
            ("Kinnan, Bonder Prodigy",),
            (("Sol Ring", "", 1),) + tuple((f"Filler {i} {n}", "", 1) for n in range(98)),
        )
        for i in range(decks)
    )
    return Snapshot(Path("unused.jsonl.gz"), [Tournament("t1", "Cup", 1_800_000_000, 0, standings, frozenset())])


@pytest.mark.parametrize(("decks", "expected"), [(29, False), (30, True)])
def test_the_composition_needs_the_thirty_decks_a_rating_needs(tmp_path, decks, expected):
    report = rating_report(RATED_TEXT, kinnan_field(decks), EverythingStore(), tmp_path / "combos", combo_fetch, since_days=None)
    assert (report.against_field is not None) is expected


def test_the_section_says_the_position_words_describe_and_do_not_advise(tmp_path):
    lines = section(report_with(EverythingStore(), tmp_path), "Composition against the field")
    assert "position words: above, inside or below describe where this deck sits against the field; they are not advice" in lines


@pytest.mark.parametrize(
    ("since_days", "window"),
    [(180, "window: 2026-06-13 to 2026-12-09 (180 days, exact)"), (None, "window: 2026-06-13 to 2026-12-09 (all time, exact)")],
)
def test_the_rating_report_window_line_is_unchanged(tmp_path, since_days, window):
    report = rating_report(RATED_TEXT, Snapshot(SAMPLE), EverythingStore(), tmp_path / "combos", combo_fetch, since_days=since_days)
    assert window in section(report, "Field")
