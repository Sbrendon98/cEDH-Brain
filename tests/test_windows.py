import pytest

from cedh_brain.windows import split, unix_days_ago  # one day is 86400 seconds


def test_windows_are_consecutive_and_cover_the_range():
    day = 86400
    assert split(0, 100 * day, 30) == [(0, 30 * day), (30 * day, 60 * day), (60 * day, 90 * day), (90 * day, 100 * day)]


def test_a_single_short_window():
    assert split(0, 10, 30) == [(0, 10)]


def test_unix_days_ago():
    assert unix_days_ago(365, now=1_800_000_000) == 1_800_000_000 - 365 * 86400


def test_zero_window_days_is_rejected():
    with pytest.raises(ValueError):
        split(0, 10, 0)


def test_negative_window_days_is_rejected():
    with pytest.raises(ValueError):
        split(0, 10, -1)
