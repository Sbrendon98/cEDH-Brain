"""Print one labelled report for a deck from a link, a text file or text on standard input."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cedh_brain.cards.store import CardStore
from cedh_brain.config import data_dir
from cedh_brain.deckstats.report import DeckReport, deck_report
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.importers.spellbook import ImportFailed

FETCH = default_fetch


def make_store() -> CardStore:
    return CardStore(data_dir() / "cards", FETCH)


def read_source(source: str) -> str:
    """Text on standard input for '-', a file's text for an existing path, else the link itself."""
    if source == "-":
        return sys.stdin.read()
    path = Path(source)
    return path.read_text() if path.is_file() else source


def print_report(report: DeckReport) -> None:
    for title, basis, lines in report.sections():
        print(f"== {title} [{basis}] ==")
        for line in lines:
            print(line)
        print()
    for credit in report.credits:
        print(credit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="a deck link, a path to a text file, or - for text on standard input")
    parser.add_argument("--refresh-combos", action="store_true", help="ask Commander Spellbook again")
    args = parser.parse_args(argv)
    try:
        report = deck_report(
            read_source(args.source), make_store(), data_dir() / "combos", FETCH, args.refresh_combos
        )
    except (ImportFailed, OSError) as error:
        print(f"cannot load the deck: {error}", file=sys.stderr)
        return 1
    print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
