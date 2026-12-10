import pytest

from cedh_brain.field.shrinkage import Shrunk, shrink


def test_nothing_to_shrink_gives_nothing():
    assert shrink([]) == []


def test_identical_deltas_and_equal_se_give_no_heterogeneity_and_the_mean():
    # k = 4, se = 0.02, delta = 0.05 each: w = 2500, sum w = 10000, weighted mean = 0.05, Q = 0
    # tau2 = max(0, (0 - 3) / denominator) = 0, so factor 0 and every shrunk value is the weighted mean
    result = shrink([(0.05, 0.02)] * 4)
    assert len(result) == 4
    for item in result:
        assert isinstance(item, Shrunk)
        assert item.tau2 == 0.0 and item.factor == 0.0
        assert item.shrunk == pytest.approx(0.05)
        assert (item.low, item.high) == (pytest.approx(0.05), pytest.approx(0.05))
        assert (item.raw, item.se) == (0.05, 0.02)
        assert item.reason == "no spread beyond sampling noise (tau2 = 0)"


def test_spread_smaller_than_the_noise_is_also_pulled_all_the_way_to_the_mean():
    # k = 3, se = 0.01 each, deltas 0.005, -0.005, 0.0: w = 10000, mean = 0
    # Q = 10000 * (0.000025 + 0.000025 + 0) = 0.5; k - 1 = 2; Q - (k-1) < 0 so tau2 = 0
    result = shrink([(0.005, 0.01), (-0.005, 0.01), (0.0, 0.01)])
    assert [item.tau2 for item in result] == [0.0, 0.0, 0.0]
    assert [item.shrunk for item in result] == [pytest.approx(0.0, abs=1e-12)] * 3
    assert [item.raw for item in result] == [0.005, -0.005, 0.0]  # input order kept


def test_large_dispersion_with_small_noise_leaves_values_near_the_raw_ones():
    # deltas 0.10, -0.10, 0.12, -0.08; se 0.01 each; w = 10000 each; sum w = 40000
    # weighted mean = 10000 * (0.10 - 0.10 + 0.12 - 0.08) / 40000 = 0.04 / 4 = 0.01
    # deviations 0.09, -0.11, 0.11, -0.09; squares 0.0081, 0.0121, 0.0121, 0.0081; sum 0.0404
    # Q = 10000 * 0.0404 = 404; k - 1 = 3
    # denominator = sum w - sum w^2 / sum w = 40000 - 4e8 / 40000 = 40000 - 10000 = 30000
    # tau2 = (404 - 3) / 30000 = 401 / 30000 = 0.0133667
    # factor = tau2 / (tau2 + se^2) = (401 / 30000) / (401 / 30000 + 3 / 30000) = 401 / 404 = 0.992574
    # shrunk = 0.01 + factor * deviation: 0.01 + 0.992574 * 0.09 = 0.0993317 for the first item,
    #   0.01 + 0.992574 * (-0.11) = -0.0991832, 0.01 + 0.992574 * 0.11 = 0.1191832, 0.01 + 0.992574 * (-0.09) = -0.0793317
    # posterior sd = sqrt(factor * se^2) = 0.01 * sqrt(0.992574) = 0.00996280; half-width = 1.96 * that = 0.0195271
    result = shrink([(0.10, 0.01), (-0.10, 0.01), (0.12, 0.01), (-0.08, 0.01)])
    assert [item.tau2 for item in result] == [pytest.approx(401 / 30000)] * 4
    assert [item.factor for item in result] == [pytest.approx(401 / 404)] * 4
    expected = [0.0993317, -0.0991832, 0.1191832, -0.0793317]
    assert [item.shrunk for item in result] == [pytest.approx(value, abs=1e-6) for value in expected]
    first = result[0]
    assert first.low == pytest.approx(0.0993317 - 0.0195271, abs=1e-6)
    assert first.high == pytest.approx(0.0993317 + 0.0195271, abs=1e-6)
    assert all(item.reason is None for item in result)


def test_a_noisy_item_among_precise_ones_is_pulled_strongly_to_the_mean():
    # items (delta, se): (0.01, 0.01), (-0.01, 0.01), (0.30, 0.20); w = 10000, 10000, 25; sum w = 20025 = 89 * 225
    # weighted mean = (100 - 100 + 7.5) / 20025 = 1 / 2670 = 0.000374532
    # Q = sum w d^2 - (sum w d)^2 / sum w = (1 + 1 + 2.25) - 56.25 / 20025 = 4.25 - 1/356 = 378 / 89 = 4.247191; k - 1 = 2
    # Q - (k-1) = 378/89 - 178/89 = 200 / 89
    # denominator = (sum w)^2 / sum w - sum w^2 / sum w = (401000625 - 200000625) / 20025 = 201000000 / 20025
    # tau2 = (200 / 89) * 20025 / 201000000 = 200 * 225 / 201000000 = 3 / 13400 = 0.000223881
    # noisy item: factor = tau2 / (tau2 + 0.04) = 3 / (3 + 536) = 3 / 539 = 0.00556586
    #   shrunk = 1/2670 + (3/539) * (0.30 - 1/2670) = 0.000374532 + 0.00556586 * 0.299625 = 0.00204221
    #   posterior sd = sqrt(0.00556586 * 0.04) = 0.0149208; half-width = 1.96 * that = 0.0292450
    # precise items: factor = 3 / (3 + 1.34) = 3 / 4.34 = 0.691244
    #   first shrunk = 0.000374532 + 0.691244 * (0.01 - 0.000374532) = 0.00702808
    #   second shrunk = 0.000374532 + 0.691244 * (-0.01 - 0.000374532) = -0.00679680
    #   posterior sd = sqrt(0.691244 * 0.0001) = 0.00831412; half-width = 1.96 * that = 0.0162957
    precise_first, precise_second, noisy = shrink([(0.01, 0.01), (-0.01, 0.01), (0.30, 0.20)])
    assert noisy.tau2 == pytest.approx(3 / 13400)
    assert noisy.factor == pytest.approx(3 / 539)
    assert noisy.shrunk == pytest.approx(0.00204221, abs=1e-8)
    assert (noisy.low, noisy.high) == (
        pytest.approx(0.00204221 - 0.0292450, abs=1e-7),
        pytest.approx(0.00204221 + 0.0292450, abs=1e-7),
    )
    assert precise_first.factor == pytest.approx(3 / 4.34)
    assert precise_first.shrunk == pytest.approx(0.00702808, abs=1e-8)
    assert precise_second.shrunk == pytest.approx(-0.00679680, abs=1e-8)
    assert precise_first.high - precise_first.low == pytest.approx(2 * 0.0162957, abs=1e-6)
    # a raw +30 points is a lucky result: after shrinkage it is no longer outstanding
    assert noisy.raw == 0.30 and noisy.shrunk < 0.01
    assert noisy.low < 0 < noisy.high
    assert noisy.reason is None and precise_first.reason is None  # tau2 > 0: shrinkage really applied


def test_two_items_are_not_enough_to_estimate_the_spread():
    # w = 1 / 0.01^2 = 10000 and 1 / 0.02^2 = 2500; sum w = 12500
    # weighted mean = (0.10 * 10000 + 0.0 * 2500) / 12500 = 1000 / 12500 = 0.08
    first, second = shrink([(0.10, 0.01), (0.0, 0.02)])
    for item in (first, second):
        assert item.shrunk == pytest.approx(0.08)
        assert item.tau2 == 0.0 and item.factor == 0.0
        assert item.reason == "fewer than 3 items to estimate the spread"
    assert (first.raw, second.raw) == (0.10, 0.0)


def test_one_item_is_returned_unshrunk_with_the_reason():
    (only,) = shrink([(0.05, 0.01)])
    assert only.shrunk == pytest.approx(0.05) and only.factor == 0.0
    assert only.reason == "fewer than 3 items to estimate the spread"


def test_a_non_positive_standard_error_is_rejected():
    with pytest.raises(ValueError, match="positive"):
        shrink([(0.1, 0.01), (0.0, 0.0), (0.2, 0.01)])
    with pytest.raises(ValueError, match="positive"):
        shrink([(0.1, -0.01)])


def test_shrinkage_is_deterministic_and_does_not_depend_on_input_order():
    items = [(0.01, 0.01), (-0.01, 0.01), (0.30, 0.20)]
    assert shrink(items) == shrink(items)
    reversed_result = shrink(items[::-1])[::-1]
    for same, other in zip(shrink(items), reversed_result):
        assert same.shrunk == pytest.approx(other.shrunk)
        assert same.tau2 == pytest.approx(other.tau2)
