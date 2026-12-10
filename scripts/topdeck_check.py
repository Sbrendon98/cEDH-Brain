"""First live check of TopDeck.gg tournament data. Run by hand, a few times at most."""
from __future__ import annotations

import argparse
from collections import Counter

from cedh_brain.config import load_secret
from cedh_brain.sources.topdeck import TopDeckClient

KINNAN = "Kinnan, Bonder Prodigy"


def summarize(tournaments: list[dict]) -> dict:
    entries = [row for tournament in tournaments for row in tournament.get("standings", [])]
    leaders = Counter(row.get("leader", "") for row in entries)
    return {
        "tournaments": len(tournaments),
        "entries": len(entries),
        "entries_with_decklist": sum(1 for row in entries if row.get("decklist")),
        "entries_with_leader": sum(1 for row in entries if row.get("leader")),
        "distinct_leaders": len([leader for leader in leaders if leader]),
        "top_leaders": leaders.most_common(10),
        "kinnan_entries": leaders[KINNAN],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--format", default="EDH")
    parser.add_argument("--participant-min", type=int)
    parser.add_argument("--reference-kinnan-entries", type=int, help="Number from a saved cedh.io or EDHTop16 page for the same period.")
    args = parser.parse_args()
    client = TopDeckClient(load_secret("TOPDECK_API_KEY"))
    summary = summarize(client.search_tournaments(format=args.format, days=args.days, participant_min=args.participant_min))
    for name, value in summary.items():
        print(f"{name}: {value}")
    if args.reference_kinnan_entries is not None:
        ours = summary["kinnan_entries"]
        difference = ours - args.reference_kinnan_entries
        print(f"reference: {args.reference_kinnan_entries}; difference: {difference:+d}")


if __name__ == "__main__":
    main()
