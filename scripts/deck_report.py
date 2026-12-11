"""Print one labelled report for a deck from a link, a text file or text on standard input."""
from __future__ import annotations

import argparse
import json
import sys

from cedh_brain.cards.store import CardDataError, CardStore
from cedh_brain.cli import SourceError, print_report, read_source
from cedh_brain.config import data_dir
from cedh_brain.deckstats.report import deck_report
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.importers.spellbook import ImportFailed

FETCH = default_fetch


def make_store() -> CardStore:
    return CardStore(data_dir() / "cards", FETCH)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="a deck link, a path to a text file, or - for text on standard input")
    parser.add_argument("--refresh-combos", action="store_true", help="ask Commander Spellbook again")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    try:
        source = read_source(args.source)
    except SourceError as error:
        print(error, file=sys.stderr)
        return 1
    try:
        report = deck_report(source, make_store(), data_dir() / "combos", FETCH, args.refresh_combos)
    except ImportFailed as error:
        print(f"cannot load the deck: {error}", file=sys.stderr)
        return 1
    except CardDataError as error:
        print(f"cannot read card data: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
