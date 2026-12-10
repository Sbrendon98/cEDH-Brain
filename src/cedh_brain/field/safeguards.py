"""Guards against false findings: Benjamini-Hochberg discovery control and a held-out check by tournament.

A family of tests (card pairs, combos, ...) is run twice: once in a discovery half and once in a confirmation
half. The halves are made by ``split_by_tournament``, which places a whole tournament in one half, so decks from
one tournament never straddle the split.

Discovery: p-values are two-sided normal p-values of each candidate's estimate and standard error; Benjamini-
Hochberg at ``q`` rejects the smallest ones (``benjamini_hochberg``), and only those count as passed.
Confirmation: a discovery finding is confirmed only when the same label in the confirmation half meets
``min_decks``, has the same sign, and its one-sided p-value in that direction is at most ``confirm_p``.
The finding reports the confirmation half's numbers (the half that did not choose the test).

Every result states how many tests were run, how many passed discovery and how many were confirmed; a reader must
be able to see how many were tried. Nothing here is randomized: the split is a hash of the tournament id and the
p-values follow from the inputs.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Iterable, Sequence

from cedh_brain.field.estimates import normal_interval

SQRT2 = math.sqrt(2.0)


@dataclass(frozen=True)
class Candidate:
    """One test's label, estimate, standard error and sample size, for one half of the split."""

    label: str
    estimate: float
    se: float
    n_decks: int


@dataclass(frozen=True)
class Finding:
    label: str
    estimate: float
    interval: tuple[float, float]
    p_discovery: float
    p_confirmation: float | None
    passed_discovery: bool
    confirmed: bool
    n_discovery: int
    n_confirmation: int
    reason: str | None = None


@dataclass(frozen=True)
class FamilyResult:
    family: str
    tests_run: int
    passed_discovery: int
    confirmed: int
    findings: tuple[Finding, ...]
    unconfirmed: tuple[Finding, ...]
    skipped: tuple[str, ...]
    wording: str = "associated with"
    rules: str = ""
    details: tuple = ()  # typed rows of the caller's family (pairs, combos); empty for a plain guard
    note: str | None = None  # set by a caller when the family could not be run (e.g. an empty field)


def _check_se(se: float) -> None:
    if not se > 0:
        raise ValueError("every standard error must be positive")


def normal_p_value(estimate: float, se: float) -> float:
    """Two-sided p-value of an estimate against 0 under a normal distribution."""
    _check_se(se)
    return math.erfc(abs(estimate / se) / SQRT2)


def one_sided_p(estimate: float, se: float, direction: int) -> float:
    """P(at least this far in ``direction``) with direction +1 for positive, -1 for negative."""
    _check_se(se)
    if direction not in (1, -1):
        raise ValueError("direction must be 1 or -1")
    return 0.5 * math.erfc(direction * estimate / se / SQRT2)


def benjamini_hochberg(p_values: Sequence[float], q: float = 0.10) -> list[bool]:
    """Reject the ``k`` smallest p-values for the largest k with ``p_(k) <= q * k / m`` (same order as input)."""
    m = len(p_values)
    if not m:
        return []
    ranked = sorted(range(m), key=lambda i: p_values[i])
    largest = 0
    for rank, index in enumerate(ranked, start=1):
        if p_values[index] <= q * rank / m:
            largest = rank
    rejected = [False] * m
    for index in ranked[:largest]:
        rejected[index] = True
    return rejected


def split_by_tournament(tids: Iterable[str]) -> tuple[frozenset[str], frozenset[str]]:
    """(discovery, confirmation): a tournament goes to confirmation when its hash's first byte is below 128."""
    discovery: set[str] = set()
    confirmation: set[str] = set()
    for tid in tids:
        if hashlib.sha256(tid.encode()).digest()[0] < 128:
            confirmation.add(tid)
        else:
            discovery.add(tid)
    return frozenset(discovery), frozenset(confirmation)


def _finding(
    discovered: Candidate,
    *,
    label: str,
    estimate: float,
    interval: tuple[float, float],
    p_discovery: float,
    p_confirmation: float | None,
    confirmed: bool,
    n_confirmation: int,
    reason: str | None = None,
) -> Finding:
    """Every finding passed discovery; the reason is only for the ones that did not confirm."""
    return Finding(
        label=label,
        estimate=estimate,
        interval=interval,
        p_discovery=p_discovery,
        p_confirmation=p_confirmation,
        passed_discovery=True,
        confirmed=confirmed,
        n_discovery=discovered.n_decks,
        n_confirmation=n_confirmation,
        reason=reason,
    )


def _confirm(discovered: Candidate, p_discovery: float, check: Candidate | None, confirm_p: float, min_decks: int) -> Finding:
    if check is None:
        return _finding(
            discovered,
            label=discovered.label,
            estimate=discovered.estimate,
            interval=normal_interval(discovered.estimate, discovered.se),
            p_discovery=p_discovery,
            p_confirmation=None,
            confirmed=False,
            n_confirmation=0,
            reason="no confirmation-half candidate for this label",
        )
    p_confirmation = one_sided_p(check.estimate, check.se, 1 if discovered.estimate > 0 else -1)
    outcome = {
        "label": check.label,
        "estimate": check.estimate,
        "interval": normal_interval(check.estimate, check.se),
        "p_discovery": p_discovery,
        "p_confirmation": p_confirmation,
        "n_confirmation": check.n_decks,
    }
    if check.n_decks < min_decks:
        return _finding(discovered, confirmed=False, reason=f"fewer than {min_decks} decks in the confirmation half", **outcome)
    if (discovered.estimate > 0) != (check.estimate > 0):
        return _finding(discovered, confirmed=False, reason="the confirmation half has the opposite sign", **outcome)
    if p_confirmation > confirm_p:
        return _finding(
            discovered, confirmed=False, reason=f"confirmation p-value {p_confirmation:.3f} above {confirm_p}", **outcome
        )
    return _finding(discovered, confirmed=True, **outcome)


def guard(
    family: str,
    discovery: Sequence[Candidate],
    confirmation: Sequence[Candidate],
    q: float = 0.10,
    confirm_p: float = 0.05,
    min_decks: int = 20,
) -> FamilyResult:
    """Run a family's discovery half through BH at ``q`` and its survivors through the confirmation half."""
    run = [candidate for candidate in discovery if candidate.n_decks >= min_decks]
    skipped = tuple(c.label for c in discovery if c.n_decks < min_decks)
    rejected = benjamini_hochberg([normal_p_value(c.estimate, c.se) for c in run], q)
    checks = {c.label: c for c in confirmation}
    findings, unconfirmed = [], []
    for candidate, passed in zip(run, rejected):
        p_discovery = normal_p_value(candidate.estimate, candidate.se)
        if not passed:
            continue
        finding = _confirm(candidate, p_discovery, checks.get(candidate.label), confirm_p, min_decks)
        (findings if finding.confirmed else unconfirmed).append(finding)
    return FamilyResult(
        family=family,
        tests_run=len(run),
        passed_discovery=sum(rejected),
        confirmed=len(findings),
        findings=tuple(findings),
        unconfirmed=tuple(unconfirmed),
        skipped=skipped,
        rules=(
            f"{len(run)} tests of {family} run in a discovery half; Benjamini-Hochberg at q = {q:.2f}; a finding is "
            f"confirmed when the confirmation half (whole tournaments, chosen by hash) holds the same sign with a "
            f"one-sided p-value of at most {confirm_p:.2f} and at least {min_decks} decks. Findings are 'associated with', "
            "never causes."
        ),
    )
