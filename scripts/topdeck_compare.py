"""Print field statistics for one commander from the local snapshot and compare with a saved page."""
from __future__ import annotations

import argparse
from pathlib import Path

from cedh_brain.config import data_dir
from cedh_brain.fieldstats import (
    commander_entries,
    conversion_rate,
    conversion_score,
    coverage,
    entry_stats,
    is_reliable,
    meta_share,
    selection_gap,
    win_rate,
)
from cedh_brain.snapshot import Snapshot
from cedh_brain.windows import DAY_SECONDS

ATTRIBUTION = "Data provided by TopDeck.gg"


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{100 * value:.1f}%"


def report(
    path: Path,
    commander: str,
    *,
    reference_entries: int | None = None,
    reference_days: int | None = None,
) -> None:
    snapshot = Snapshot(path)
    span = snapshot.span()
    print(f"snapshot: {len(snapshot.tournaments())} tournaments, from {span[0] if span else 0} to {span[1] if span else 0}")
    print(f"coverage: {100 * coverage(snapshot)['share']:.1f}% of entries have a complete deck")
    print(f"selection gap: {selection_gap(snapshot)}")
    stats = entry_stats(commander_entries(snapshot, commander))
    if stats is None:
        print(f"{commander}: no entries in this snapshot")
    else:
        note = "" if is_reliable(stats.entries) else " (not enough data to be reliable)"
        print(f"entries: {stats.entries}{note}")
        print(f"meta share: {_percent(meta_share(snapshot, commander))}")
        print(f"win rate: {_percent(win_rate(stats))}")
        print(f"conversion rate: {_percent(conversion_rate(stats))}")
        score = conversion_score(stats)
        print(f"conversion score: {'n/a' if score is None else round(score, 1)}")
    if reference_entries is not None and reference_days is not None:
        covered_days = 0 if span is None else (span[1] - span[0]) // DAY_SECONDS
        if covered_days < reference_days:
            print(f"not comparable: the snapshot covers {covered_days} days, the reference {reference_days} days")
        else:
            since = span[1] - reference_days * DAY_SECONDS
            ours = entry_stats([pair for pair in commander_entries(snapshot, commander) if pair[0].started_at >= since])
            print(f"last {reference_days} days: {ours.entries if ours else 0} entries; reference {reference_entries}; difference {(ours.entries if ours else 0) - reference_entries:+d}")
    print(ATTRIBUTION)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commander", required=True)
    parser.add_argument("--snapshot", default=None)
    parser.add_argument("--reference-entries", type=int)
    parser.add_argument("--reference-days", type=int)
    args = parser.parse_args()
    path = Path(args.snapshot) if args.snapshot else data_dir() / "topdeck" / "snapshot.jsonl.gz"
    report(path, args.commander, reference_entries=args.reference_entries, reference_days=args.reference_days)


if __name__ == "__main__":
    main()
