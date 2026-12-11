"""Calibration of the statistics: how often they do what they claim, on simulated fields with a known truth.

Every table runs the real statistics (``analyse_package``, ``card_stats``, ``card_pairs``, the clustered difference)
on ``simulate_field`` fields with seeds ``seed .. seed + runs - 1`` and compares them with the simulated truth. A
share is "counted" (runs, cards, tests); its 95% interval is its own Wilson binomial interval. Unknown is None,
printed as "n/a", never 0, and each table says why.

Tables:
- ``coverage``: the share of 95% intervals of a card's matching-versus-rest win difference (``analyse_package``)
  that contain the latent difference of the field, by clustering scenario, with the mean width in points. An
  interval exists only with 5 players a side (plan 5), so a run without one is counted as not scored.
- ``shrinkage_rmse`` and ``shrinkage_bias``: the root mean squared error of the raw and the shrunk card difference
  against the truth, by decks with the card, and the mean error of both for a card with a real +6 point effect.
- ``false_ratings`` and ``false_pairs``: how often a zero-effect card is rated Strong or Sub-optimal (plan 4), and
  how often a zero-effect card pair passes the card-pair family (Benjamini-Hochberg plus the held-out check).
- ``power``: the share of runs in which a card of +1, +2 or +3 points is rated Strong, by decks with the card, and
  the smallest effect found in at least 80% of runs.
- ``power_population``: the same power for a fixed 240 decks with the card, against the number of other cards in the
  field, which shows how much rating power depends on the field's card population.
- ``few_players``: coverage of the clustered interval of a card held by 3, 4, 5 or 8 players, computed without the
  5-player minimum so that every side size has an interval, once with the strong skill spread and once with none; it
  shows where the 5-player rule is justified.

``run_all`` returns the tables; ``render`` prints one as text, ``Table.to_dict`` gives plain JSON data.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import mean
from typing import Callable, Iterable

from cedh_brain.field.associations import card_pairs
from cedh_brain.field.estimates import normal_interval
from cedh_brain.field.field import CommanderField
from cedh_brain.field.package import analyse_package, field_cards
from cedh_brain.field.ratings import card_stats, cluster_sums, compare_sums
from cedh_brain.lab.simulate import FieldProfile, FieldSpec, PlantedCard, SimulatedField, field_profile, simulate_field

Z = 1.96
DEFAULT_RUNS = 300
QUICK_RUNS = 5
DECKS = 400
STRONG = "Strong"
SUB_OPTIMAL = "Sub-optimal"
POWER_EFFECTS = (0.01, 0.02, 0.03)
POWER_SIZES = (20, 30, 60, 120, 240)
POPULATION_EFFECTS = (0.03, 0.06)
POPULATION_COUNTS = (11, 100)
POPULATION_DECKS_WITH = 240
POPULATION_RUNS = 150  # the population table caps the runs: its wide fields are the slow ones
FEW_SIDES = (3, 4, 5, 8)
FEW_PLAYERS = 100
FEW_SKILLS = (0.08, 0.0)  # the clustered case, then the no-spread control with the same few holders
BIG_EFFECT = 0.04
SHRINK_BINS = ((30, 99), (100, 199), (200, None))  # decks with the card, lower and upper bound (None: no upper)
REAL_PLAYERS = 3500


@dataclass(frozen=True)
class Scenario:
    name: str
    players: int
    skill_sd: float


NO_CLUSTERING = Scenario("no clustering (400 players)", 400, 0.0)
STRONG_CLUSTERING = Scenario("strong clustering (100 players)", 100, 0.08)
SCENARIOS = (
    NO_CLUSTERING,
    STRONG_CLUSTERING,
    Scenario("30 players", 30, 0.08),
    Scenario("10 players", 10, 0.08),
    Scenario("5 players", 5, 0.08),
    Scenario("20 players, no skill spread", 20, 0.0),
)
POWER_SCENARIOS = (NO_CLUSTERING, STRONG_CLUSTERING)
COVERAGE_CARDS = (PlantedCard("Null card", 0.20), PlantedCard("Up card", 0.35, 0.02), PlantedCard("Down card", 0.50, -0.02))


def _nulls(count: int) -> tuple[PlantedCard, ...]:
    """Zero-effect cards with play rates spread over 0.15 to 0.60; 11 of them are the standard field."""
    if count < 2:
        raise ValueError("a null-card population needs at least 2 cards")
    return tuple(PlantedCard(f"Null {k:02d}", round(0.15 + 0.45 * k / (count - 1), 3)) for k in range(count))


NULL_CARDS = _nulls(11)
SHRINK_CARDS = NULL_CARDS + (PlantedCard("Big card", 0.30, 0.06),)


@dataclass(frozen=True)
class Table:
    key: str
    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple[object, ...], ...]
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "title": self.title,
            "columns": list(self.columns),
            "rows": [list(row) for row in self.rows],
            "notes": list(self.notes),
        }


def _seeds(runs: int, seed: int) -> range:
    return range(seed, seed + runs)


def _covers(low: float | None, high: float | None, truth: float) -> bool:
    """Whether the interval ``[low, high]`` contains ``truth``, endpoints included."""
    return low is not None and low <= truth <= high


def _field(scenario: Scenario, decks: int, seed: int, cards: tuple[PlantedCard, ...]) -> SimulatedField:
    spec = FieldSpec(decks=decks, players=scenario.players, skill_sd=scenario.skill_sd, cards=cards, seed=seed)
    return simulate_field(spec)


def wilson(successes: int, trials: int) -> tuple[float, float] | None:
    """The 95% Wilson interval of a share; None without trials."""
    if trials == 0:
        return None
    p = successes / trials
    z2 = Z * Z
    centre = (p + z2 / (2 * trials)) / (1 + z2 / trials)
    half = Z * math.sqrt(p * (1 - p) / trials + z2 / (4 * trials * trials)) / (1 + z2 / trials)
    return centre - half, centre + half


def _share(successes: int, trials: int) -> float | None:
    return None if trials == 0 else successes / trials


def _bounds(successes: int, trials: int) -> tuple[float | None, float | None]:
    return wilson(successes, trials) or (None, None)


def _by_scenario(row: Callable[[Scenario], tuple], scenarios: Iterable[Scenario]) -> tuple[tuple, ...]:
    return tuple(row(scenario) for scenario in scenarios)


# --- coverage ---------------------------------------------------------------------------------------------------

COVERAGE_COLUMNS = (
    "scenario",
    "players",
    "card runs",
    "scored",
    "covered",
    "coverage",
    "95% low",
    "95% high",
    "mean width (points)",
    "not scored",
)


def _coverage_row(scenario: Scenario, runs: int, seed: int, decks: int) -> tuple:
    scored = covered = card_runs = 0
    widths: list[float] = []
    for s in _seeds(runs, seed):
        sim = _field(scenario, decks, s, COVERAGE_CARDS)
        for card in COVERAGE_CARDS:
            card_runs += 1
            interval = analyse_package(sim.field, include=[card.name]).win
            truth = sim.truth[card.name].latent_difference
            if interval.low is None or truth is None:
                continue
            scored += 1
            covered += int(_covers(interval.low, interval.high, truth))
            widths.append(100 * (interval.high - interval.low))
    width = mean(widths) if widths else None
    return (
        scenario.name,
        scenario.players,
        card_runs,
        scored,
        covered,
        _share(covered, scored),
        *_bounds(covered, scored),
        width,
        card_runs - scored,
    )


def coverage_table(
    *, runs: int, seed: int, decks: int = DECKS, scenarios: tuple[Scenario, ...] = SCENARIOS
) -> Table:
    rows = _by_scenario(lambda scenario: _coverage_row(scenario, runs, seed, decks), scenarios)
    return Table(
        "coverage",
        "Interval coverage: matching versus the rest, by clustering",
        COVERAGE_COLUMNS,
        rows,
        (
            "Coverage is the share of 95% intervals of the win-rate difference (analyse_package, clustered by player) "
            "that contain the latent difference of the simulated field, with its 95% Wilson interval.",
            "n/a: a side with fewer than 5 players prints no interval (plan 5), so those card runs are not scored.",
        ),
    )


# --- shrinkage --------------------------------------------------------------------------------------------------


def _bin(decks_with: int) -> int | None:
    for index, (low, high) in enumerate(SHRINK_BINS):
        if decks_with >= low and (high is None or decks_with <= high):
            return index
    return None


def _bin_label(index: int) -> str:
    low, high = SHRINK_BINS[index]
    return f"{low}+ decks" if high is None else f"{low} to {high} decks"


def _shrink_records(runs: int, seed: int, decks: int) -> list[tuple[int, float, float, float]]:
    """(bin, latent truth, raw difference, shrunk difference) of every rated card of every run.

    Every card of the shrinkage population has 30 or more decks with it, so its bin and win delta always exist; a
    latent difference of None (a card in every deck or none) would poison the means, so it surfaces as a TypeError.
    """
    records = []
    for s in _seeds(runs, seed):
        sim = _field(STRONG_CLUSTERING, decks, s, SHRINK_CARDS)
        for name, stat in card_stats(sim.field).items():
            index = _bin(stat.decks_with)
            if index is None:
                continue
            records.append((index, sim.truth[name].latent_difference, stat.win_delta.raw, stat.win_delta.shrunk))
    return records


def _root_mean_square(errors: list[float]) -> float | None:
    return math.sqrt(mean(e * e for e in errors)) * 100 if errors else None


def _closer(raw: float | None, shrunk: float) -> str | None:
    """Whether the shrunk difference beat the raw one; equal is not closer; None without a raw value."""
    if raw is None:
        return None
    return "yes" if shrunk < raw else "no"


def _is_big(latent: float) -> bool:
    """Whether a latent truth is the big card's effect (at least BIG_EFFECT)."""
    return latent >= BIG_EFFECT


def shrinkage_tables(*, runs: int, seed: int, decks: int = DECKS) -> tuple[Table, Table]:
    records = _shrink_records(runs, seed, decks)
    rmse_rows, bias_rows = [], []
    for index in range(len(SHRINK_BINS)):
        rows = [record for record in records if record[0] == index]
        raw_errors = [raw - truth for _, truth, raw, _ in rows]
        shrunk_errors = [shrunk - truth for _, truth, _, shrunk in rows]
        raw, shrunk = _root_mean_square(raw_errors), _root_mean_square(shrunk_errors)
        closer = _closer(raw, shrunk)
        rmse_rows.append((_bin_label(index), len(rows), raw, shrunk, closer))
        big = [record for record in rows if _is_big(record[1])]
        if big:
            bias_rows.append(
                (
                    _bin_label(index),
                    len(big),
                    100 * mean(truth for _, truth, _, _ in big),
                    100 * mean(raw - truth for _, truth, raw, _ in big),
                    100 * mean(shrunk - truth for _, truth, _, shrunk in big),
                )
            )
    rmse = Table(
        "shrinkage_rmse",
        "Shrinkage: root mean squared error against the truth, by decks with the card",
        ("decks with the card", "card runs", "RMSE raw (points)", "RMSE shrunk (points)", "shrunk closer"),
        tuple(rmse_rows),
        ("Cards are rated only with 30 or more decks with and without them (plan 4), so fewer decks have no row.",),
    )
    bias = Table(
        "shrinkage_bias",
        "Shrinkage bias: a card with a real +6 point effect",
        ("decks with the card", "card runs", "latent truth (points)", "raw error (points)", "shrunk error (points)"),
        tuple(bias_rows),
        ("A row is printed only for bins with such a card; the shrunk error is pulled toward the field mean.",),
    )
    return rmse, bias


# --- false discoveries ------------------------------------------------------------------------------------------


def _rating_row(scenario: Scenario, runs: int, seed: int, decks: int) -> tuple:
    rated = strong = sub = 0
    for s in _seeds(runs, seed):
        sim = _field(scenario, decks, s, NULL_CARDS)
        for stat in card_stats(sim.field).values():
            if stat.win_delta is None:
                continue
            rated += 1
            strong += stat.rating == STRONG
            sub += stat.rating == SUB_OPTIMAL
    flagged = strong + sub
    return (scenario.name, scenario.players, rated, strong, sub, _share(flagged, rated), *_bounds(flagged, rated))


def _pair_row(scenario: Scenario, runs: int, seed: int, decks: int) -> tuple:
    tests = passed = confirmed = runs_with = 0
    for s in _seeds(runs, seed):
        family = card_pairs(_field(scenario, decks, s, NULL_CARDS).field)
        tests += family.tests_run
        passed += family.passed_discovery
        confirmed += family.confirmed
        runs_with += int(family.confirmed > 0)
    return (
        scenario.name,
        scenario.players,
        tests,
        passed,
        confirmed,
        _share(confirmed, tests),
        _share(runs_with, runs),
        *_bounds(runs_with, runs),
    )


def false_discovery_tables(
    *, runs: int, seed: int, decks: int = DECKS, scenarios: tuple[Scenario, ...] = SCENARIOS
) -> tuple[Table, Table]:
    ratings = Table(
        "false_ratings",
        "False ratings: zero-effect cards rated Strong or Sub-optimal",
        ("scenario", "players", "rated card runs", "Strong", "Sub-optimal", "false rating share", "95% low", "95% high"),
        _by_scenario(lambda scenario: _rating_row(scenario, runs, seed, decks), scenarios),
        ("Every card here has no effect, so each Strong or Sub-optimal rating is a false rating (plan 4 thresholds).",),
    )
    pairs = Table(
        "false_pairs",
        "False associations: zero-effect card pairs passing the card-pair family",
        (
            "scenario",
            "players",
            "pair tests",
            "passed discovery",
            "confirmed",
            "confirmed per test",
            "runs with a confirmed pair",
            "95% low",
            "95% high",
        ),
        _by_scenario(lambda scenario: _pair_row(scenario, runs, seed, decks), scenarios),
        (
            "The cards are independent, so every confirmed pair is false. The last two columns are the share of runs "
            "with at least one confirmed pair and its 95% Wilson interval.",
        ),
    )
    return ratings, pairs


# --- power ------------------------------------------------------------------------------------------------------


def power_of(
    effect: float,
    decks_with: int,
    *,
    runs: int,
    seed: int = 1,
    decks: int = DECKS,
    scenario: Scenario = STRONG_CLUSTERING,
    others: int = 11,
) -> float | None:
    """The share of runs in which a planted card of ``effect`` held by ``decks_with`` decks is rated Strong.

    ``others`` is the number of zero-effect cards in the field beside the test card.
    """
    if runs == 0:
        return None
    cards = _nulls(others) + (PlantedCard("Test card", decks_with / decks, effect),)
    found = 0
    for s in _seeds(runs, seed):
        stat = card_stats(_field(scenario, decks, s, cards).field, ["Test card"])["Test card"]
        found += stat.rating == STRONG
    return found / runs


def _smallest_found(powers: dict[float, float | None]) -> str:
    for effect in POWER_EFFECTS:
        power = powers[effect]
        if power is not None and power >= 0.8:
            return f"+{round(effect * 100)} points"
    return f"none up to +{round(POWER_EFFECTS[-1] * 100)} points"


def power_table(*, runs: int, seed: int, decks: int = DECKS) -> Table:
    rows = []
    for scenario in POWER_SCENARIOS:
        for size in POWER_SIZES:
            powers = {
                effect: power_of(effect, size, runs=runs, seed=seed, decks=decks, scenario=scenario)
                for effect in POWER_EFFECTS
            }
            rows.append((scenario.name, size, *powers.values(), _smallest_found(powers)))
    return Table(
        "power",
        "Power: zero-effect field with one card of +1, +2 or +3 points, rated Strong",
        ("scenario", "decks with the card", "found at +1", "found at +2", "found at +3", "smallest found in 80% of runs"),
        tuple(rows),
        (
            "The field also holds 11 zero-effect cards, so the shrinkage has a population to measure the spread from. "
            "A card with fewer than 30 decks with it is never rated (plan 4): its power is 0 by rule, not by chance. "
            "Under strong clustering the shrunk spread is often zero, which sets every card to the average, so no card "
            "is rated Strong: that is the rule working as written, and the table shows its cost.",
        ),
    )


def population_table(*, runs: int, seed: int, decks: int = DECKS) -> Table:
    """Power with a fixed number of decks with the card, against the number of other cards in the field."""
    runs = min(runs, POPULATION_RUNS)
    rows = []
    for scenario in POWER_SCENARIOS:
        for count in POPULATION_COUNTS:
            powers = {
                effect: power_of(
                    effect, POPULATION_DECKS_WITH, runs=runs, seed=seed, decks=decks, scenario=scenario, others=count
                )
                for effect in POPULATION_EFFECTS
            }
            rows.append((scenario.name, count, *powers.values()))
    return Table(
        "power_population",
        "Power against the number of other cards in the field",
        ("scenario", "other cards", "found at +3 (240 decks)", "found at +6 (240 decks)"),
        tuple(rows),
        (
            "With many mostly-null cards the estimated between-card spread is 0, every card is pulled to the average, "
            "and a lone standout is never rated Strong: rating power depends on the field's card population, not only "
            "on the card's own effect. Runs per cell are capped at "
            f"{POPULATION_RUNS}.",
        ),
    )


# --- few players ------------------------------------------------------------------------------------------------


def _clustered_difference(field: CommanderField, name: str) -> tuple[float, float, int] | None:
    """(delta, se, players with the card) of the clustered difference, with no minimum number of players."""
    shared = field_cards(field)
    positions = [i for i, entry in enumerate(field.entries) if name in entry.cards]
    difference = compare_sums(shared.win_totals, cluster_sums(shared.items.keys, shared.items.win, positions))
    # combine_ratios gives both delta and se as None together, so the delta check covers the standard error too
    if difference.delta is None:
        return None
    return difference.delta, difference.se, difference.with_.clusters


def _side_row(side: int, skill_sd: float, runs: int, seed: int, decks: int) -> tuple:
    scored = covered = 0
    clusters: list[int] = []
    for s in _seeds(runs, seed):
        spec = FieldSpec(
            decks=decks,
            players=FEW_PLAYERS,
            skill_sd=skill_sd,
            cards=(PlantedCard("Holder card", 0.9, 0.0, holders=side),),
            seed=s,
        )
        sim = simulate_field(spec)
        estimate = _clustered_difference(sim.field, "Holder card")
        if estimate is None:
            continue
        truth = sim.truth["Holder card"].latent_difference
        delta, se, with_clusters = estimate
        clusters.append(with_clusters)
        low, high = normal_interval(delta, se)
        scored += 1
        covered += int(_covers(low, high, truth))
    return (
        side,
        skill_sd,
        runs,
        mean(clusters) if clusters else None,
        scored,
        covered,
        _share(covered, scored),
        *_bounds(covered, scored),
    )


def few_player_table(*, runs: int, seed: int, decks: int = DECKS) -> Table:
    rows = [_side_row(side, skill, runs, seed, decks) for skill in FEW_SKILLS for side in FEW_SIDES]
    return Table(
        "few_players",
        "Few-player rule: coverage of the clustered interval by the players holding a card",
        (
            "players holding the card",
            "skill spread",
            "card runs",
            "mean players with the card",
            "scored",
            "covered",
            "coverage",
            "95% low",
            "95% high",
        ),
        tuple(rows),
        (
            "The clustered interval without plan 5's 5-player minimum, so every side size has one. analyse_package prints "
            "an interval only from 5 players a side. Skill spread 0.0 is the no-clustering control with the same few "
            "holders. The rule is justified at the smallest side size whose coverage is near 95%; coverage under 90% is "
            "a finding.",
        ),
    )


# --- everything -------------------------------------------------------------------------------------------------


def run_all(*, runs: int, seed: int, quick: bool) -> list[Table]:
    if quick:
        runs = min(runs, QUICK_RUNS)
    rmse, bias = shrinkage_tables(runs=runs, seed=seed)
    ratings, pairs = false_discovery_tables(runs=runs, seed=seed)
    return [
        coverage_table(runs=runs, seed=seed),
        rmse,
        bias,
        ratings,
        pairs,
        power_table(runs=runs, seed=seed),
        population_table(runs=runs, seed=seed),
        few_player_table(runs=runs, seed=seed),
    ]


def profile_table(field: CommanderField, *, seed: int) -> Table:
    """A real field's shape beside the default simulation with the same number of decks."""
    real: FieldProfile = field_profile(field)
    simulated = field_profile(simulate_field(FieldSpec(decks=real.decks, players=REAL_PLAYERS, seed=seed)).field)
    measures = (
        ("decks", real.decks, simulated.decks),
        ("players", real.players, simulated.players),
        ("decks of the top player", real.decks_top_player, simulated.decks_top_player),
        ("single-deck players", real.single_deck_players, simulated.single_deck_players),
        ("games per deck, 10th percentile", real.games_p10, simulated.games_p10),
        ("games per deck, median", real.games_median, simulated.games_median),
        ("games per deck, 90th percentile", real.games_p90, simulated.games_p90),
    )
    return Table(
        "profile",
        "Field profile: the real field beside the simulated default",
        ("measure", "real field", "simulated default"),
        measures,
        ("The simulated default has 3,500 players and the default spread; it is a check of the defaults, not a test.",),
    )


def _cell(value: object) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def render(table: Table) -> str:
    cells = [list(table.columns)] + [[_cell(value) for value in row] for row in table.rows]
    widths = [max(len(line[column]) for line in cells) for column in range(len(table.columns))]
    lines = [table.title, "=" * len(table.title)]
    lines += ["  ".join(text.ljust(width) for text, width in zip(line, widths)).rstrip() for line in cells]
    lines += [f"note: {note}" for note in table.notes]
    return "\n".join(lines)
