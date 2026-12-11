"""The saved Comprehensive Rules: effective date, rule lookup, refusals (a real excerpt, no network)."""
from __future__ import annotations

from pathlib import Path

import pytest

from cedh_brain.rules.comprehensive import (
    InvalidRuleNumber,
    RulesCopyMissing,
    load_rules,
)

EXCERPT = Path(__file__).parent / "fixtures" / "rules" / "comprehensive-excerpt.txt"


@pytest.fixture
def rules():
    return load_rules(EXCERPT)


def test_the_effective_date_is_read_from_the_copy(rules):
    assert rules.effective == "November 6, 2026"


def test_an_exact_rule_number_returns_that_rule_only(rules):
    lines = rules.lookup("704.5k")
    assert [line.number for line in lines] == ["704.5k"]
    assert lines[0].text.startswith("If two or more permanents have the supertype world")


def test_a_parent_number_returns_its_subrules_in_order(rules):
    numbers = [line.number for line in rules.lookup("704.5")]
    assert numbers[0] == "704.5"
    assert numbers[1:3] == ["704.5a", "704.5b"]
    assert numbers[-1] == "704.5m"


def test_an_unknown_rule_gives_no_lines_not_an_error(rules):
    assert rules.lookup("999.9") == ()


def test_a_malformed_rule_number_is_refused(rules):
    with pytest.raises(InvalidRuleNumber, match="704.5k"):
        rules.lookup("rule seven")


def test_a_missing_copy_says_where_it_was_looked_for(tmp_path):
    missing = tmp_path / "comprehensive-rules.txt"
    with pytest.raises(RulesCopyMissing, match="comprehensive-rules.txt"):
        load_rules(missing)


def test_a_copy_without_an_effective_line_has_no_date(tmp_path):
    copy = tmp_path / "rules.txt"
    copy.write_text("100.1. These Magic rules apply to any Magic game.\n", encoding="utf-8")
    rules = load_rules(copy)
    assert rules.effective is None
    assert rules.lookup("100.1")[0].text.startswith("These Magic rules")
