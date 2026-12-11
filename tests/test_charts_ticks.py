"""Nice ticks: the ticks cover the range, number 3 to 8, and are round, evenly spaced steps."""

from __future__ import annotations

import math
import random

import pytest

from cedh_brain.charts.ticks import nice_ticks


def _is_round(step: float) -> bool:
    exponent = math.floor(math.log10(step))
    mantissa = round(step / 10.0**exponent, 9)
    return mantissa in (1.0, 2.0, 5.0)


def test_zero_to_one_hundred_is_twenties():
    assert nice_ticks(0, 100) == (0, 20, 40, 60, 80, 100)


def test_a_fraction_range_is_tenths_of_a_step_of_two_tenths():
    assert nice_ticks(0.1, 0.9) == (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)


def test_a_range_across_zero_covers_both_ends():
    ticks = nice_ticks(-3, 2)
    assert ticks[0] <= -3 and ticks[-1] >= 2
    assert ticks == (-3, -2, -1, 0, 1, 2)


def test_a_degenerate_range_is_widened_and_still_contains_the_value():
    ticks = nice_ticks(5, 5)
    assert ticks[0] <= 5 <= ticks[-1]
    assert 3 <= len(ticks) <= 8


def test_an_exact_eight_tick_range_keeps_its_finest_step():
    assert nice_ticks(0, 0.7) == (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7)


def test_a_low_above_zero_gains_no_tick_below_it():
    assert nice_ticks(0.3, 0.7) == (0.3, 0.4, 0.5, 0.6, 0.7)


@pytest.mark.parametrize("low, high", [(math.nan, 1), (0, math.inf), (2, 1)])
def test_bad_bounds_are_refused(low, high):
    with pytest.raises(ValueError):
        nice_ticks(low, high)


def test_random_ranges_are_covered_with_three_to_eight_round_even_steps():
    rng = random.Random(7)
    for _ in range(400):
        scale = 10.0 ** rng.randint(-4, 6)
        low = rng.uniform(-3, 3) * scale
        high = low + rng.uniform(0.001, 5) * scale
        ticks = nice_ticks(low, high)
        assert ticks[0] <= low and ticks[-1] >= high, (low, high)
        assert 3 <= len(ticks) <= 8, (low, high, ticks)
        steps = {round(b - a, 9) for a, b in zip(ticks, ticks[1:])}
        assert len(steps) == 1, (low, high, ticks)
        assert _is_round(steps.pop()), (low, high, ticks)
