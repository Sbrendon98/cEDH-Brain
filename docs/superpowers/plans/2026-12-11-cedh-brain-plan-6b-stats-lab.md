# cedh brain, plan 6b: the statistics lab and chart data

> For the implementing agent: test-first (ub-mode). Behaviour is specified; interfaces are yours. Stdlib only. This plan
> adds NEW files only (a `lab` package, a chart-data module and two scripts); it must not change any statistic that
> plans 4 to 6 compute. A lab finding that says a statistic is wrong is reported, not silently fixed.

**Goal.** Two things the owner asked for: (1) a place to check that our statistics do what they claim, by simulation, for
any commander's field; (2) one chart-data layer that turns report results into the numbers a chart needs, so the
workspace page (plan 7) and the omp chat visuals (plan 8) draw the same figures from the same data.

**House rules.** Deterministic (every simulation takes a seed; tests use small fixed seeds and finish in seconds);
never uses the network; labels exact / counted / estimate; unknown is None, never 0; wording "associated with".

---

## Task 1: the simulator

Behaviour:
- `simulate_field(...)`: builds a synthetic `CommanderField` (plan 4's `FieldEntry` list, so every real statistic runs on it
  unchanged) from stated parameters: number of decks, number of players (decks per player drawn so that a few players
  have many decks, like real data: the real Kinnan field had one player with 31 of 3,460), games per deck (a distribution
  like the real one: median 5), a baseline per-game win chance, tournament sizes and top-cut sizes, and a list of planted
  cards, each with a play rate and a true effect on the per-game win chance (in points, can be 0 or negative), plus an
  optional per-player skill spread (each player's chance shifted by a normal draw), which is what makes decks of one
  player correlated.
- Cut outcomes follow wins (a deck cuts when its wins reach a rank among its tournament's entries; or a simple monotone rule
  stated in the docstring), so conversion is related to win rate the way it is in real data.
- The truth is returned with the field: the effect of every planted card as defined (true difference in per-game win chance
  among the simulated population, computed from the parameters, not from the sample).
- Reproducible from the seed; a different seed gives a different field; the real-data summary statistics (decks per
  player, games per deck, play-rate spread) can be printed for the Kinnan 180-day field to show the defaults are in the
  right range (a documented check, not a test oracle).
Acceptance: same seed same field; planted play rates and baseline win chance recovered within tolerance on a large
simulation; with skill spread 0 decks of one player are independent, with spread > 0 the correlation between a player's
decks' win rates is positive; field entries are valid inputs to `field.ratings.card_stats` and `field.package.analyse_package`.

## Task 2: calibration of the interval and the card ratings

Behaviour (each prints a labelled table and returns plain data):
- **Interval coverage.** Over many simulated fields (default 300, seed list), the share of runs in which the 95% interval of
  a card's matching-versus-rest win difference (plan 5 `analyse_package` / plan 4 `card_stats` raw difference) contains the
  true effect, for: no player clustering, strong clustering, few players (5, 10, 30), many decks per player. Reports
  coverage with its own binomial interval, per scenario. Expected near 95%; a scenario well below is a finding.
- **Shrinkage.** For the plan 4 shrunk differences: mean squared error against the true effect versus the raw difference, by
  card sample size, to confirm the shrinkage helps small samples and does not hurt large ones; bias toward the field mean for
  a card with a real large effect.
- **False discoveries.** With cards of zero true effect, how often a card is rated Strong or Suboptimal by plan 4's thresholds,
  and how often an association passes plan 4's BH plus hold-out guard; with cards of real effect (+1, +2, +3 points) the
  share found (power) by number of decks with the card. Reports the smallest effect found 80% of the time at a given size.
- **Few-player rule.** The 5-player rule of plan 5: compare coverage of the interval for sides of 3, 4, 5, 8 players to show
  where the clustered interval becomes trustworthy.
- Runtime budget: the default calibration finishes in a few minutes; a `--quick` mode in seconds for tests.
Acceptance: unit tests on tiny runs (a handful of fields) check the table structure, determinism, and that a planted +3
effect is found more often than a +1 effect; the real calibration is run once by the controller and its numbers recorded.

## Task 3: chart data

Behaviour: pure functions from existing report `to_dict()` data (or result objects) to chart-ready plain data, with a text
table twin for each, so the page draws SVG and the chat draws the same thing:
- `bar_chart(rows)`: labelled values with optional interval and "n/a (reason)" rows kept visible.
- `curve_with_band(deck_curve, field_means, field_middle_half)`: mana curve with the field's middle half band.
- `forest(rows)`: differences with intervals around a zero line (card ratings, package comparison, combos), sorted, with the
  sample size and label of each; rows with no interval are drawn without a whisker and say why.
- `trend(slices)`: the package trend (inclusion, win rates) with the commander average line and empty slices as gaps.
- `composition_bars(own, field)`: deck against the field's middle half per type, plus lands and nonlands.
- Each returns `{kind, title, basis, sample, x, y/series, notes, table}` with `table` as header plus rows of strings, all
  JSON-plain; scales and axis ticks chosen by a tested "nice numbers" helper; no value is ever turned into 0 to fit.
- `to_svg(chart, width, height)`: a small inline-SVG renderer using only stdlib string building, used by the chat visuals and
  tests; the page (plan 7) may draw its own from the same data but reuses the tick helper's output in the JSON.
Acceptance: each function on data from the real reports (Kinnan and pairs fixtures through plan 4-6 report objects),
nice-ticks property tests (covers the range, 3 to 8 ticks, round steps), an n/a row stays an n/a row, the SVG output is
well-formed XML (parse it) and contains the title and every label.

## Task 4: scripts and run

- `scripts/lab_calibrate.py [--quick] [--runs N] [--seed S] [--json]`: runs Task 2's tables.
- `scripts/chart_demo.py` writes an HTML file with the Task 3 SVG charts for a deck report on the real data (to look at
  the charts before the page exists), opened by the owner.
- Controller runs the full calibration once and records the numbers, with findings, in
  `docs/recon/2026-12-09-source-recon.md` under "Plan 6b lab results". Any scenario with interval coverage below 90% or any
  rating false-discovery rate above 10% is listed as a finding for a decision, not changed here.
