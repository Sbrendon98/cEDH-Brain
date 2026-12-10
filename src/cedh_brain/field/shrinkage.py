"""Empirical-Bayes shrinkage of many differences toward their precision-weighted mean (normal-normal model).

With ``w_i = 1 / se_i ^ 2`` and ``k`` items:
- weighted mean ``m = sum(w_i d_i) / sum(w)``;
- heterogeneity ``Q = sum(w_i (d_i - m) ^ 2)``;
- DerSimonian-Laird spread of the true differences ``tau2 = max(0, (Q - (k - 1)) / (sum(w) - sum(w ^ 2) / sum(w)))``;
- per item ``factor = tau2 / (tau2 + se ^ 2)``, ``shrunk = m + factor (d - m)``, posterior variance ``factor se ^ 2``,
  interval ``shrunk +- 1.96 sqrt(factor se ^ 2)``.

With fewer than 3 items, or ``tau2 == 0``, the factor is 0 and every shrunk value is ``m``; ``reason`` says which.
The posterior variance is then 0 too: the interval takes ``m`` as known, so a caller must read ``reason`` before
treating such an interval as evidence.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

Z = 1.96
MIN_ITEMS = 3
REASON_FEW_ITEMS = "fewer than 3 items to estimate the spread"
REASON_NO_SPREAD = "no spread beyond sampling noise (tau2 = 0)"


@dataclass(frozen=True)
class Shrunk:
    raw: float
    se: float
    shrunk: float
    low: float
    high: float
    tau2: float
    factor: float
    reason: str | None = None


def _weights(differences: Sequence[tuple[float, float]]) -> list[float]:
    if any(not se > 0 for _, se in differences):
        raise ValueError("every standard error must be positive")
    return [1 / se**2 for _, se in differences]


def _spread(differences: Sequence[tuple[float, float]], weights: list[float], mean: float) -> float:
    total = sum(weights)
    q = sum(w * (delta - mean) ** 2 for w, (delta, _) in zip(weights, differences))
    denominator = total - sum(w * w for w in weights) / total
    return max(0.0, (q - (len(differences) - 1)) / denominator)


def _item(delta: float, se: float, mean: float, tau2: float, reason: str | None) -> Shrunk:
    # tau2 comes from max(0, ...) and se is positive, so the division is always defined and tau2 == 0 gives 0.0
    factor = tau2 / (tau2 + se**2)
    shrunk = mean + factor * (delta - mean)
    half = Z * math.sqrt(factor * se**2)
    return Shrunk(delta, se, shrunk, shrunk - half, shrunk + half, tau2, factor, reason)


def shrink(differences: Sequence[tuple[float, float]]) -> list[Shrunk]:
    """Shrink ``(delta, se)`` pairs toward their weighted mean; the result keeps the input order."""
    if not differences:
        return []
    weights = _weights(differences)
    mean = sum(w * delta for w, (delta, _) in zip(weights, differences)) / sum(weights)
    tau2 = _spread(differences, weights, mean) if len(differences) >= MIN_ITEMS else 0.0
    if len(differences) < MIN_ITEMS:
        reason = REASON_FEW_ITEMS
    else:
        reason = REASON_NO_SPREAD if tau2 == 0 else None
    return [_item(delta, se, mean, tau2, reason) for delta, se in differences]
