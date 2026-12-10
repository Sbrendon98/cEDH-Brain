"""Ratio estimates with a player-clustered variance, and the difference of two groups.

For a group of entries with a quantity ``y`` and an exposure ``x`` each (win rate: wins and games; conversion: cut
made, 1), ``p = sum(y) / sum(x)``. Entries of one cluster (one player) are not independent, so the variance is
built from cluster totals: ``u_j = sum over the cluster of (y - p x)`` and
``V(p) = m / (m - 1) * sum(u_j ^ 2) / (sum x) ^ 2`` with ``m`` clusters. With fewer than two clusters or no exposure
there is no estimate. The difference of two groups treats them as independent, so ``se = sqrt(V_with + V_without)``;
a player present in both groups makes that slightly conservative.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Mapping

Item = tuple[str, float, float]


@dataclass(frozen=True)
class Ratio:
    value: float | None
    variance: float | None
    numerator: float
    denominator: float
    clusters: int


@dataclass(frozen=True)
class Difference:
    delta: float | None
    se: float | None
    with_: Ratio
    without: Ratio


def _totals_by_cluster(items: Iterable[Item]) -> dict[str, tuple[float, float]]:
    totals: dict[str, tuple[float, float]] = {}
    for cluster, y, x in items:
        sum_y, sum_x = totals.get(cluster, (0.0, 0.0))
        totals[cluster] = (sum_y + y, sum_x + x)
    return totals


def ratio_from_cluster_sums(sums: Mapping[str, tuple[float, float]]) -> Ratio:
    """The one implementation of the clustered ratio: ``sums`` maps a cluster to its ``(sum y, sum x)``."""
    numerator = sum(y for y, _ in sums.values())
    denominator = sum(x for _, x in sums.values())
    clusters = len(sums)
    if denominator == 0 or clusters < 2:
        return Ratio(None, None, numerator, denominator, clusters)
    value = numerator / denominator
    squares = sum((y - value * x) ** 2 for y, x in sums.values())
    variance = clusters / (clusters - 1) * squares / denominator**2
    return Ratio(value, variance, numerator, denominator, clusters)


def ratio_estimate(items: Iterable[Item]) -> Ratio:
    """Items are ``(cluster, y, x)``; value and variance are None without exposure or with under two clusters."""
    return ratio_from_cluster_sums(_totals_by_cluster(items))


def combine_ratios(with_: Ratio, without: Ratio) -> Difference:
    if with_.value is None or without.value is None:
        return Difference(None, None, with_, without)
    return Difference(with_.value - without.value, math.sqrt(with_.variance + without.variance), with_, without)


def difference(with_items: Iterable[Item], without_items: Iterable[Item]) -> Difference:
    return combine_ratios(ratio_estimate(with_items), ratio_estimate(without_items))


def normal_interval(estimate: float, se: float, z: float = 1.96) -> tuple[float, float]:
    return estimate - z * se, estimate + z * se


def proportion(numerator: float, denominator: float) -> float | None:
    """A plain ratio of two counts (a count, not an estimate, so no interval); None without a denominator."""
    return numerator / denominator if denominator else None
