"""scripts/lab_calibrate.py: the calibration tables as text or JSON, quick or with the defaults."""

from __future__ import annotations

import json

import pytest

from scripts import lab_calibrate as script


def test_quick_json_prints_one_entry_per_table(capsys):
    assert script.main(["--quick", "--runs", "2", "--json"]) == 0
    tables = json.loads(capsys.readouterr().out)
    assert {table["key"] for table in tables} >= {"coverage", "power", "few_players"}


def test_text_output_has_each_table_title(capsys):
    assert script.main(["--quick", "--runs", "2"]) == 0
    out = capsys.readouterr().out
    assert "Interval coverage" in out
    assert "Few-player rule" in out


@pytest.mark.parametrize("argv", [["--runs", "0"], ["--runs", "many"]])
def test_runs_must_be_a_positive_integer(argv):
    with pytest.raises(SystemExit):
        script.main(argv)
