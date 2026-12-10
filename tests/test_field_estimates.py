import math

import pytest

from cedh_brain.field.estimates import (
    Difference,
    Ratio,
    combine_ratios,
    difference,
    normal_interval,
    ratio_estimate,
    ratio_from_cluster_sums,
)


def test_one_cluster_has_no_variance_and_so_no_estimate():
    ratio = ratio_estimate([("a", 1, 2)])
    assert ratio == Ratio(value=None, variance=None, numerator=1, denominator=2, clusters=1)


def test_nothing_or_no_exposure_gives_no_estimate():
    assert ratio_estimate([]) == Ratio(None, None, 0, 0, 0)
    assert ratio_estimate([("a", 0, 0), ("b", 0, 0)]) == Ratio(None, None, 0, 0, 2)


def test_two_clusters_give_the_stated_ratio_and_variance():
    # p = (1 + 0) / (2 + 2) = 0.25
    # u_a = 1 - 0.25 * 2 = 0.5, u_b = 0 - 0.25 * 2 = -0.5
    # V = m/(m-1) * sum(u^2) / (sum x)^2 = 2/1 * (0.25 + 0.25) / 16 = 0.0625
    ratio = ratio_estimate([("a", 1, 2), ("b", 0, 2)])
    assert ratio.value == pytest.approx(0.25)
    assert ratio.variance == pytest.approx(0.0625)
    assert (ratio.numerator, ratio.denominator, ratio.clusters) == (1, 4, 2)


def test_residuals_are_summed_inside_a_cluster_before_squaring():
    # clusters: a = (2,4) + (1,1); b = (0,3); c = (3,2)
    # p = (2+1+0+3) / (4+1+3+2) = 6/10 = 0.6
    # u_a = (2 - 2.4) + (1 - 0.6) = -0.4 + 0.4 = 0, u_b = 0 - 1.8 = -1.8, u_c = 3 - 1.2 = 1.8
    # V = 3/2 * (0 + 3.24 + 3.24) / 100 = 1.5 * 6.48 / 100 = 0.0972
    # (squaring the two entries of a separately would add 0.16 + 0.16 and give a different answer)
    ratio = ratio_estimate([("a", 2, 4), ("a", 1, 1), ("b", 0, 3), ("c", 3, 2)])
    assert ratio.value == pytest.approx(0.6)
    assert ratio.variance == pytest.approx(0.0972)
    assert ratio.clusters == 3


def test_a_player_with_several_decks_is_one_cluster_and_widens_the_variance():
    distinct = [("a1", 1, 1), ("a2", 1, 1), ("b", 0, 1), ("c", 0, 1)]
    merged = [("a", 1, 1), ("a", 1, 1), ("b", 0, 1), ("c", 0, 1)]
    # distinct: p = 2/4 = 0.5; u = 0.5, 0.5, -0.5, -0.5; V = 4/3 * 1 / 16 = 1/12
    # merged:   p = 0.5;       u_a = 1, u_b = -0.5, u_c = -0.5 -> sum u^2 = 1.5; V = 3/2 * 1.5 / 16 = 0.140625
    low, high = ratio_estimate(distinct), ratio_estimate(merged)
    assert low.value == high.value == pytest.approx(0.5)
    assert low.variance == pytest.approx(1 / 12)
    assert high.variance == pytest.approx(0.140625)
    assert high.variance > low.variance
    assert (low.clusters, high.clusters) == (4, 3)


def test_the_order_of_the_items_does_not_matter():
    items = [("a", 2, 4), ("a", 1, 1), ("b", 0, 3), ("c", 3, 2)]
    assert ratio_estimate(items) == ratio_estimate(reversed(items))


def test_difference_is_the_gap_of_two_ratios_with_added_variances():
    with_items = [("a", 1, 2), ("b", 0, 2)]  # p = 0.25, V = 0.0625 (worked above)
    without_items = [("a", 2, 4), ("a", 1, 1), ("b", 0, 3), ("c", 3, 2)]  # p = 0.6, V = 0.0972
    result = difference(with_items, without_items)
    # delta = 0.25 - 0.6 = -0.35; se = sqrt(0.0625 + 0.0972) = sqrt(0.1597) = 0.399625
    assert isinstance(result, Difference)
    assert result.delta == pytest.approx(-0.35)
    assert result.se == pytest.approx(0.399625, abs=1e-6)
    assert result.with_.value == pytest.approx(0.25)
    assert result.without.value == pytest.approx(0.6)


def test_difference_is_none_when_either_side_has_no_estimate():
    two = [("a", 1, 2), ("b", 0, 2)]
    for result in (difference(two, [("a", 1, 2)]), difference([], two)):
        assert result.delta is None and result.se is None
    lone = difference([("a", 1, 2)], two)
    assert lone.with_.clusters == 1 and lone.without.value == pytest.approx(0.25)


def test_normal_interval_is_estimate_plus_or_minus_z_standard_errors():
    low, high = normal_interval(0.1, 0.02)  # 1.96 * 0.02 = 0.0392
    assert low == pytest.approx(0.1 - 0.0392)
    assert high == pytest.approx(0.1 + 0.0392)
    low, high = normal_interval(0.1, 0.02, z=2.0)
    assert (low, high) == (pytest.approx(0.06), pytest.approx(0.14))
    assert normal_interval(-0.3, 0.0) == (-0.3, -0.3)
    assert math.isclose(high - low, 0.08)


def test_cluster_sums_give_the_same_ratio_as_the_items_they_come_from():
    # the same three clusters as the summing test above, handed over already added up:
    # a = (2+1, 4+1) = (3, 5), b = (0, 3), c = (3, 2); p = 6/10; V = 0.0972
    ratio = ratio_from_cluster_sums({"a": (3, 5), "b": (0, 3), "c": (3, 2)})
    assert ratio.value == pytest.approx(0.6)
    assert ratio.variance == pytest.approx(0.0972)
    assert (ratio.numerator, ratio.denominator, ratio.clusters) == (6, 10, 3)
    assert ratio == ratio_estimate([("a", 2, 4), ("a", 1, 1), ("b", 0, 3), ("c", 3, 2)])


def test_cluster_sums_without_exposure_or_with_one_cluster_have_no_estimate():
    assert ratio_from_cluster_sums({}) == Ratio(None, None, 0, 0, 0)
    assert ratio_from_cluster_sums({"a": (1, 2)}).value is None


def test_combine_ratios_is_what_difference_does():
    with_, without = ratio_estimate([("a", 1, 2), ("b", 0, 2)]), ratio_from_cluster_sums({"a": (3, 5), "b": (0, 3), "c": (3, 2)})
    combined = combine_ratios(with_, without)
    assert combined == difference([("a", 1, 2), ("b", 0, 2)], [("a", 2, 4), ("a", 1, 1), ("b", 0, 3), ("c", 3, 2)])
    assert combined.delta == pytest.approx(-0.35)
    assert combine_ratios(with_, Ratio(None, None, 0, 0, 0)).delta is None
