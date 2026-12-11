import dataclasses

import pytest

from cedh_brain.field.field import CommanderField
from cedh_brain.field.trend import SLICE_DAYS, package_trend
from tests.helpers_field import NOW, entry, field_of

DAY = 86_400


def dated(item, days_ago):
    return dataclasses.replace(item, started_at=NOW - days_ago * DAY)


def test_the_slices_count_back_from_the_newest_entry_oldest_first_and_an_empty_slice_is_kept():
    field = field_of([dated(entry(0, {"A"}, 3, 5, player="p0"), 0), dated(entry(1, set(), 1, 5, player="p1"), 70)])
    trend = package_trend(field, include=["A"])
    assert [s.older_edge for s in trend.slices] == [NOW - 90 * DAY, NOW - 60 * DAY, NOW - 30 * DAY]
    assert [s.newer_edge for s in trend.slices] == [NOW - 60 * DAY, NOW - 30 * DAY, NOW]
    assert [s.decks for s in trend.slices] == [1, 0, 1]
    assert trend.slices[1].matching == 0 and trend.slices[1].inclusion.value is None
    assert trend.newest == NOW


def test_thirty_days_older_than_the_newest_shares_its_slice_and_thirty_one_days_older_does_not():
    field = field_of([dated(entry(i, {"A"}, 3, 5, player=f"p{i}"), days) for i, days in enumerate((0, 30, 31, 60, 61))])
    trend = package_trend(field, include=["A"])
    assert [s.decks for s in trend.slices] == [1, 2, 2]
    assert trend.slices[0].decks == 1 and trend.slices[0].older_edge == NOW - 90 * DAY
    assert trend.slices[-1].older_edge == NOW - SLICE_DAYS * DAY
    assert trend.slices[-1].decks == 2 and trend.slices[-1].newer_edge == NOW


def test_a_tournament_at_the_newest_date_is_in_the_newest_slice():
    field = field_of([dated(entry(0, {"A"}, 3, 5), 0)])
    (only,) = package_trend(field, include=["A"]).slices
    assert only.decks == 1 and only.matching == 1


def test_slice_decks_add_up_to_the_dated_decks_and_undated_decks_are_counted_apart():
    undated = dataclasses.replace(entry(9, {"A"}, 1, 5, player="u"), started_at=None)
    field = field_of([dated(entry(i, {"A"} if i % 2 else set(), 1, 5, player=f"p{i}"), i * 7) for i in range(12)] + [undated])
    trend = package_trend(field, include=["A"])
    assert sum(s.decks for s in trend.slices) == 12
    assert trend.undated == 1
    assert sum(s.matching for s in trend.slices) == 6


def test_win_rates_of_matching_and_rest_are_pooled_per_slice_and_none_without_games():
    field = field_of(
        [
            dated(entry(0, {"A"}, 3, 5, player="p0"), 1),
            dated(entry(1, set(), 1, 4, player="p1"), 2),
            dated(entry(2, set(), 0, 0, player="p2", record=False), 3),
        ]
    )
    (only,) = package_trend(field, include=["A"]).slices
    assert (only.games_with, only.games_rest, only.games) == (5, 4, 9)
    assert only.win_with.value == pytest.approx(0.6)
    assert only.win_rest.value == pytest.approx(0.25)
    assert only.inclusion.value == pytest.approx(1 / 3)


def test_a_side_with_no_games_has_no_win_rate():
    field = field_of([dated(entry(0, {"A"}, 3, 5, player="p0"), 1), dated(entry(1, set(), 0, 0, player="p1", record=False), 2)])
    (only,) = package_trend(field, include=["A"]).slices
    assert only.win_rest.value is None and only.games_rest == 0
    assert only.win_with.value == pytest.approx(0.6)


def test_no_dated_entries_gives_no_slices():
    field = CommanderField(("Kinnan, Bonder Prodigy",), (dataclasses.replace(entry(0, {"A"}, 1, 5), started_at=None),), 180, None)
    trend = package_trend(field, include=["A"])
    assert trend.slices == () and trend.newest is None and trend.undated == 1


def test_a_card_that_is_a_commander_is_refused_as_a_package_card():
    with pytest.raises(ValueError, match="commander"):
        package_trend(field_of([dated(entry(0, {"A"}, 1, 5), 0)]), include=["Kinnan, Bonder Prodigy"])


def test_each_rate_carries_its_counts_and_its_own_counted_basis():
    field = field_of([dated(entry(0, {"A"}, 3, 5, player="p0"), 1), dated(entry(1, set(), 1, 4, player="p1"), 2)])
    (only,) = package_trend(field, include=["A"]).slices
    assert (only.inclusion.value, only.inclusion.numerator, only.inclusion.denominator) == (0.5, 1, 2)
    assert (only.win_with.value, only.win_with.numerator, only.win_with.denominator) == (0.6, 3, 5)
    assert (only.win_rest.value, only.win_rest.numerator, only.win_rest.denominator) == (0.25, 1, 4)
    assert {only.inclusion.basis, only.win_with.basis, only.win_rest.basis} == {"counted"}
