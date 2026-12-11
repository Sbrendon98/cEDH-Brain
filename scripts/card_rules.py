"""Print the facts a rules answer needs: each card's Oracle text, legality and Scryfall rulings, and numbered rules.

Every fact shows the date of the saved data it came from. Rules come from the saved copy of the Comprehensive Rules
(data/rules/comprehensive-rules.txt unless --rules says otherwise); a card or rule that cannot be read says why.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cedh_brain.cards.store import CardDataError, CardStore
from cedh_brain.cli import print_report
from cedh_brain.config import data_dir
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.rules import default_rules_path
from cedh_brain.rules.card_rules import card_rules_report

FETCH = default_fetch


def make_store() -> CardStore:
    return CardStore(data_dir() / "cards", FETCH)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cards", nargs="*", metavar="CARD", help="a card name, as Scryfall spells it")
    parser.add_argument(
        "--rule", action="append", default=[], metavar="NUMBER", help="a rule number such as 704.5k or 704.5 (repeatable)"
    )
    parser.add_argument(
        "--rules", type=Path, metavar="PATH", help="the saved Comprehensive Rules (default: data/rules/)"
    )
    parser.add_argument("--refresh", action="store_true", help="ask Scryfall again for these cards' rulings")
    parser.add_argument("--json", action="store_true", help="print the facts as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not args.cards and not args.rule:
        parser.error("name at least one card or --rule")
    try:
        report = card_rules_report(
            args.cards, make_store(), args.rules or default_rules_path(), args.rule, args.refresh
        )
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
