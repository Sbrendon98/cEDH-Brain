"""Nice axis ticks: round steps (1, 2 or 5 times a power of ten) that cover a range with 3 to 8 ticks.

``nice_ticks(low, high)`` returns the ticks of the finest such step whose covering ticks number at most ``MAX_TICKS``,
so the ticks always reach past both ends of the data (no value is cut to fit an axis) and the axis is as detailed as
it can be while staying readable. A degenerate range (``low == high``) is widened by one unit each way first.
"""

from __future__ import annotations

import math
from typing import Iterator

MAX_TICKS = 8
_MULTIPLIERS = (1.0, 2.0, 5.0)


def _steps(span: float) -> Iterator[float]:
    """Round steps in ascending order, starting from the step one magnitude below the coarsest useful one.

    The start only has to sit below the first fitting step (any step below ``span / MAX_TICKS`` leaves more than
    ``MAX_TICKS`` ticks), so the search always finds the finest fitting step wherever it begins.
    """
    exponent = math.floor(math.log10(span / MAX_TICKS))
    while True:
        for multiplier in _MULTIPLIERS:
            yield multiplier * 10.0**exponent
        exponent += 1


def _covering(low: float, high: float, step: float) -> tuple[float, ...]:
    first = math.floor(low / step + 1e-9)
    last = math.ceil(high / step - 1e-9)
    return tuple(round(index * step, 10) for index in range(first, last + 1))


def nice_ticks(low: float, high: float) -> tuple[float, ...]:
    """The ticks of an axis that covers ``[low, high]``: ascending, evenly spaced, 3 to 8 of them."""
    if not (math.isfinite(low) and math.isfinite(high)):
        raise ValueError("the axis bounds must be finite numbers")
    if high < low:
        raise ValueError(f"the axis high {high} is below its low {low}")
    if high == low:
        low, high = low - 1.0, high + 1.0
    candidates = (_covering(low, high, step) for step in _steps(high - low))
    return next(ticks for ticks in candidates if len(ticks) <= MAX_TICKS)
