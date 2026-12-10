import dataclasses
import json
import math
import random

import pytest

from cedh_brain.field.safeguards import (
    Candidate,
    FamilyResult,
    Finding,
    benjamini_hochberg,
    guard,
    normal_p_value,
    one_sided_p,
    split_by_tournament,
)

# The textbook list: with m = 10 and q = 0.05 the thresholds are q*k/m = 0.005, 0.010, 0.015, ..., 0.050.
#   k=1: 0.001 <= 0.005 yes   k=2: 0.008 <= 0.010 yes   k=3: 0.039 <= 0.015 no
# so the largest k that passes is 2 and only the two smallest p-values are rejected.
TEXTBOOK = [0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205, 0.212, 0.216]


def test_benjamini_hochberg_rejects_the_two_smallest_of_the_textbook_list():
    assert benjamini_hochberg(TEXTBOOK, 0.05) == [True, True] + [False] * 8


def test_benjamini_hochberg_keeps_the_input_order():
    shuffled = [0.216, 0.008, 0.001]
    assert benjamini_hochberg(shuffled, 0.05) == [False, True, True]  # 0.001 and 0.008 pass, 0.216 does not


def test_benjamini_hochberg_edge_lists():
    assert benjamini_hochberg([], 0.1) == []
    # m = 4, q = 0.1: thresholds 0.025, 0.05, 0.075, 0.1; 0.5 clears none of them
    assert benjamini_hochberg([0.5] * 4, 0.1) == [False] * 4
    # 0.01 clears every threshold (0.025 upwards), so all four are rejected
    assert benjamini_hochberg([0.01] * 4, 0.1) == [True] * 4
    # m = 2, q = 0.1: thresholds 0.05, 0.1; 0.06 clears only the second
    assert benjamini_hochberg([0.06, 0.01], 0.1) == [True, True]


def test_the_split_is_stable_order_independent_and_partitions_its_input():
    ids = [f"t{i}" for i in range(1000)]
    discovery, confirmation = split_by_tournament(ids)
    assert discovery | confirmation == frozenset(ids)
    assert not discovery & confirmation
    assert split_by_tournament(reversed(ids)) == (discovery, confirmation)
    assert split_by_tournament(ids) == (discovery, confirmation)
    assert 0.4 <= len(discovery) / 1000 <= 0.6
    assert 0.4 <= len(confirmation) / 1000 <= 0.6


def test_the_split_follows_the_stated_hash_rule():
    import hashlib

    for tid in ("t0", "t500", "abc"):
        to_confirmation = hashlib.sha256(tid.encode()).digest()[0] < 128
        discovery, confirmation = split_by_tournament([tid])
        assert (tid in confirmation) is to_confirmation
        assert (tid in discovery) is not to_confirmation


def test_the_split_keeps_whole_tournaments_so_a_tid_never_straddles():
    ids = [f"t{i}" for i in range(200)]
    discovery, confirmation = split_by_tournament(ids + ids)  # duplicates: still one side each
    for tid in ids:
        assert (tid in discovery) + (tid in confirmation) == 1


def test_two_sided_p_value_from_erfc():
    assert normal_p_value(1.96, 1.0) == pytest.approx(0.05, abs=0.001)  # 0.0499958
    assert normal_p_value(0.0, 1.0) == 1.0
    assert normal_p_value(-1.96, 1.0) == pytest.approx(0.05, abs=0.001)
    assert normal_p_value(0.0, 0.5) == 1.0
    assert normal_p_value(2.0, 2.0) == pytest.approx(0.3173105, abs=1e-6)  # z = 1: 2 * (1 - 0.8413447)
    assert math.isclose(normal_p_value(10.0, 1.0), 0.0, abs_tol=1e-20)


def test_one_sided_p_value_follows_the_direction():
    assert one_sided_p(1.96, 1.0, 1) == pytest.approx(0.0249979, abs=1e-6)
    assert one_sided_p(-1.96, 1.0, -1) == pytest.approx(0.0249979, abs=1e-6)
    assert one_sided_p(1.96, 1.0, -1) == pytest.approx(0.9750021, abs=1e-6)
    assert one_sided_p(0.0, 1.0, 1) == pytest.approx(0.5)


def test_a_non_positive_standard_error_is_rejected():
    for call in (lambda: normal_p_value(0.1, 0.0), lambda: one_sided_p(0.1, 0.0, 1)):
        with pytest.raises(ValueError, match="positive"):
            call()


def candidate(label, estimate, se=0.02, n=100):
    return Candidate(label, estimate, se, n)


def test_a_finding_must_pass_discovery_and_confirmation():
    real = [candidate(f"real{k}", 0.10) for k in range(10)]
    noise = [candidate(f"noise{k}", 0.0) for k in range(40)]
    result = guard("test family", real + noise, real + noise)
    assert isinstance(result, FamilyResult) and isinstance(result.findings[0], Finding)
    assert result.wording == "associated with"
    assert result.tests_run == 50 and result.confirmed == 10
    assert {f.label for f in result.findings} == {f"real{k}" for k in range(10)}


def test_the_reported_numbers_are_the_confirmation_halfs_and_the_constants_are_stated():
    discovery = [candidate("X", 0.10, 0.02)]
    confirmation = [candidate("X", 0.06, 0.03)]
    (finding,) = guard("pairs", discovery, confirmation, q=0.10, confirm_p=0.05, min_decks=20).findings
    assert finding.estimate == 0.06  # the held-out half, not the half that chose the test
    assert finding.interval == (pytest.approx(0.06 - 0.0588), pytest.approx(0.06 + 0.0588))
    assert finding.n_discovery == 100 and finding.n_confirmation == 100
    assert finding.passed_discovery and finding.confirmed
    assert guard("pairs", discovery, confirmation).rules.count("0.10") >= 1


def test_candidates_below_the_minimum_decks_are_not_run_and_are_listed():
    discovery = [candidate("Big", 0.10, n=100), candidate("Small", 0.50, n=19)]
    confirmation = [candidate("Big", 0.10, n=100), candidate("Small", 0.50, n=100)]
    result = guard("pairs", discovery, confirmation, min_decks=20)
    assert result.tests_run == 1 and result.confirmed == 1
    assert result.skipped == ("Small",)


def test_the_lucky_result_must_not_pass_when_confirmation_is_weak():
    discovery = [candidate("Lucky", 6 * 0.02)]  # 6 standard errors
    confirmation = [candidate("Lucky", 0.2 * 0.02)]  # 0.2 standard errors, one-sided p about 0.42
    result = guard("pairs", discovery, confirmation)
    assert result.passed_discovery == 1 and result.confirmed == 0
    (rejected,) = result.unconfirmed
    assert rejected.confirmed is False and "confirmation" in rejected.reason
    assert rejected.p_confirmation == pytest.approx(0.4207, abs=1e-3)


def test_the_lucky_result_must_not_pass_when_confirmation_has_the_opposite_sign():
    result = guard("pairs", [candidate("Flip", 0.10)], [candidate("Flip", -0.10)])
    assert result.confirmed == 0 and "opposite sign" in result.unconfirmed[0].reason


def test_a_finding_below_the_minimum_in_confirmation_is_not_confirmed():
    result = guard("pairs", [candidate("Thin", 0.10, n=100)], [candidate("Thin", 0.10, n=19)], min_decks=20)
    assert result.confirmed == 0 and "fewer than 20 decks" in result.unconfirmed[0].reason
    assert result.tests_run == 1 and result.passed_discovery == 1


def test_a_finding_with_no_confirmation_candidate_is_not_confirmed():
    result = guard("pairs", [candidate("Gone", 0.10)], [candidate("Other", 0.10)])
    assert result.confirmed == 0 and "no confirmation" in result.unconfirmed[0].reason


def test_a_candidate_that_fails_the_false_discovery_control_is_neither_finding_nor_unconfirmed():
    result = guard("pairs", [candidate("Weak", 0.01)], [candidate("Weak", 0.01)])
    assert (result.tests_run, result.passed_discovery, result.confirmed) == (1, 0, 0)
    assert result.findings == () and result.unconfirmed == ()


def test_guard_on_nothing_is_empty():
    result = guard("pairs", [], [])
    assert (result.tests_run, result.passed_discovery, result.confirmed) == (0, 0, 0)
    assert result.findings == () and result.skipped == ()


def seeded_candidates(seed):
    """190 noise candidates and 10 real ones, each half drawn independently.

    Noise: the two halves get separate normal draws with sd = the candidate's own se (so a lucky discovery half
    gets no matching luck in confirmation). Real: +5 standard errors in both halves.
    """
    rng = random.Random(seed)
    sizes = [(rng.uniform(0.01, 0.03), rng.randint(40, 200)) for _ in range(200)]
    labels = [f"noise{k}" for k in range(190)] + [f"real{k}" for k in range(10)]
    discovery, confirmation = [], []
    for label, (se, n) in zip(labels, sizes):
        real = label.startswith("real")
        discovery.append(Candidate(label, 0.10 if real else rng.gauss(0.0, se), se, n))
        confirmation.append(Candidate(label, 0.10 if real else rng.gauss(0.0, se), se, n))
    return discovery, confirmation


def test_over_twenty_seeds_real_findings_are_confirmed_and_noise_rarely_is():
    # 190 noise cards give 190 p-values uniform under the null: BH at q = 0.10 will sometimes let one through,
    # and the confirmation half must reject it. Confirmed noise has to stay at most 1 per seed and 3 in all.
    total_noise = 0
    for seed in range(20):
        discovery, confirmation = seeded_candidates(seed)
        result = guard("card pairs", discovery, confirmation)
        real = [f for f in result.findings if f.label.startswith("real")]
        noise = [f for f in result.findings if f.label.startswith("noise")]
        assert len(real) >= 9, seed
        assert len(noise) <= 1, seed
        total_noise += len(noise)
        assert result.tests_run == 200 and result.confirmed == len(real) + len(noise)
    assert total_noise <= 3


def test_guard_is_pure_and_deterministic():
    discovery, confirmation = seeded_candidates(3)
    first, second = guard("cards", discovery, confirmation), guard("cards", discovery, confirmation)
    assert first == second
    assert guard("cards", discovery, confirmation) == guard("cards", discovery, confirmation)


def test_the_split_boundary_is_below_128_not_at_it():
    import hashlib

    found = {}
    for index in range(100_000):
        tid = f"boundary{index}"
        first = hashlib.sha256(tid.encode()).digest()[0]
        if first in (127, 128) and first not in found:
            found[first] = tid
        if len(found) == 2:
            break
    assert set(found) == {127, 128}
    discovery, confirmation = split_by_tournament(found.values())
    assert found[127] in confirmation and found[128] in discovery


def test_exactly_the_minimum_decks_are_run_on_both_sides():
    # 20 decks is the minimum: such a candidate is run in discovery and accepted in confirmation
    result = guard("pairs", [candidate("Edge", 0.10, 0.02, 20)], [candidate("Edge", 0.10, 0.02, 20)], min_decks=20)
    assert result.tests_run == 1 and result.skipped == () and result.confirmed == 1


def test_a_confirmation_p_value_exactly_at_the_limit_confirms():
    # the limit is "at most", so a p-value equal to confirm_p must confirm (float-for-float, same function)
    check = candidate("Edge", 0.03, 0.02)  # z = 1.5, one-sided p = 0.0668
    limit = one_sided_p(0.03, 0.02, 1)
    result = guard("pairs", [candidate("Edge", 0.10)], [check], confirm_p=limit)
    assert result.confirmed == 1 and result.unconfirmed == ()


# ---- pins on the four rules a mutation gate would otherwise only catch later


def test_a_lone_candidate_is_counted_as_the_whole_family_and_passes():
    # m = 1, threshold 0.10 * 1 / 1 = 0.10; 0.09 clears it. A mutant using m + 1 would use 0.05 and reject it.
    assert benjamini_hochberg([0.09], 0.10) == [True]


def test_the_comparison_at_the_threshold_is_inclusive():
    # m = 1, threshold 0.5 * 1 / 1 = 0.5; a p-value exactly at the threshold is rejected ("<=", not "<")
    assert benjamini_hochberg([0.5], 0.5) == [True]


def test_the_largest_passing_rank_is_used_not_the_first_failure():
    # m = 2, q = 0.5: thresholds 0.25 and 0.50. Rank 1 (0.3) fails, rank 2 (0.4) passes, so k = 2 and both go.
    assert benjamini_hochberg([0.3, 0.4], 0.5) == [True, True]


def test_q_and_confirm_p_are_told_apart():
    # discovery z = 1.80 (two-sided p = 0.0719) and confirmation z = 1.70 (one-sided p = 0.0446).
    # At the defaults (q = 0.10, confirm_p = 0.05) the discovery p clears 0.10 and the confirmation p clears 0.05.
    # Swapping the two values (q = 0.05, confirm_p = 0.10) must stop it at discovery.
    discovery = [candidate("Swap", 1.80 * 0.02)]
    confirmation = [candidate("Swap", 1.70 * 0.02)]
    assert normal_p_value(1.80 * 0.02, 0.02) == pytest.approx(0.0719, abs=1e-4)
    assert one_sided_p(1.70 * 0.02, 0.02, 1) == pytest.approx(0.0446, abs=1e-4)
    defaults = guard("pairs", discovery, confirmation)
    assert defaults.passed_discovery == 1 and defaults.confirmed == 1
    swapped = guard("pairs", discovery, confirmation, q=0.05, confirm_p=0.10)
    assert swapped.passed_discovery == 0 and swapped.confirmed == 0


def test_a_finding_without_a_confirmation_candidate_has_no_p_value_and_no_nan():
    result = guard("pairs", [candidate("Gone", 0.10)], [candidate("Other", 0.10)])
    (finding,) = result.unconfirmed
    assert finding.p_confirmation is None  # not NaN
    text = json.dumps(dataclasses.asdict(finding))
    assert "NaN" not in text and '"p_confirmation": null' in text


def test_a_confirmed_finding_has_a_finite_confirmation_p_value():
    result = guard("pairs", [candidate("Real", 0.10)], [candidate("Real", 0.10)])
    (finding,) = result.findings
    assert finding.p_confirmation is not None and math.isfinite(finding.p_confirmation)
    assert finding.p_confirmation < 0.05


def test_an_unconfirmed_finding_still_records_that_it_passed_discovery():
    result = guard("pairs", [candidate("Lucky", 6 * 0.02)], [candidate("Lucky", 0.2 * 0.02)])
    (finding,) = result.unconfirmed
    assert finding.passed_discovery is True and finding.confirmed is False
    assert finding.p_confirmation is not None


def test_the_discovery_numbers_of_a_finding_without_confirmation_are_kept():
    result = guard("pairs", [candidate("Gone", 0.10, n=77)], [candidate("Other", 0.10)])
    (finding,) = result.unconfirmed
    assert finding.passed_discovery is True and finding.confirmed is False
    assert (finding.n_discovery, finding.n_confirmation) == (77, 0)


def test_a_confirmed_finding_passed_discovery():
    result = guard("pairs", [candidate("Real", 0.10)], [candidate("Real", 0.10)])
    (finding,) = result.findings
    assert finding.passed_discovery is True and finding.confirmed is True


def test_a_zero_discovery_estimate_takes_its_direction_from_the_confirmation_sign():
    # q = 1 lets an estimate of exactly 0 pass BH; the confirmation estimate is negative, so the sign agrees
    # and the one-sided p-value must use the negative direction
    result = guard("pairs", [candidate("Zero", 0.0)], [candidate("Zero", -0.1)], q=1.0)
    (finding,) = result.findings
    assert finding.confirmed is True and finding.p_confirmation < 0.05


def test_a_zero_confirmation_estimate_is_the_opposite_sign_not_a_confirmation():
    result = guard("pairs", [candidate("Zero", 0.1)], [candidate("Zero", 0.0)], q=1.0)
    (finding,) = result.unconfirmed
    assert finding.reason == "the confirmation half has the opposite sign"
