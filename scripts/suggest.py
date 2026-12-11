"""The builder agent's pending suggestions for a saved deck: add, list and show, through the suggestion store.

Creating a suggestion changes nothing about the deck. The owner applies or dismisses one on the page.
"""
from __future__ import annotations

import argparse
import sys

from cedh_brain.config import data_dir
from cedh_brain.store.decks import DeckStore, DeckStoreError
from cedh_brain.store.suggestions import Suggestion, SuggestionStore, SuggestionStoreError

DEFAULT_AUTHOR = "builder"


def deck_store() -> DeckStore:
    return DeckStore(data_dir() / "decks")


def suggestion_store() -> SuggestionStore:
    return SuggestionStore(data_dir() / "suggestions", decks=deck_store())


def _line(suggestion: Suggestion) -> str:
    out = suggestion.card_out or "(nothing out)"
    into = suggestion.card_in or "(nothing in)"
    return (
        f"{suggestion.id} {suggestion.status}, base version {suggestion.base_version}: "
        f"out {out}, in {into} (author {suggestion.author}, opinion) — {suggestion.reason}"
    )


def _add(args: argparse.Namespace) -> int:
    decks = deck_store()
    base = decks.load(args.deck_id).number
    store = SuggestionStore(data_dir() / "suggestions", decks=decks)
    suggestion = store.create(
        args.deck_id, base, args.out, args.in_, reason=args.reason or "", author=args.author or DEFAULT_AUTHOR
    )
    print(_line(suggestion))
    return 0


def _list(args: argparse.Namespace) -> int:
    listing = suggestion_store().list_suggestions(args.deck_id, args.status)
    for suggestion in listing.suggestions:
        print(_line(suggestion))
    for name in listing.damaged:
        print(f"damaged suggestion file skipped: {name}", file=sys.stderr)
    return 0


def _show(args: argparse.Namespace) -> int:
    suggestion = suggestion_store().get(args.deck_id, args.suggestion_id)
    print(_line(suggestion))
    print(f"created {suggestion.created_at}")
    if suggestion.note is not None:
        print(f"note: {suggestion.note}")
    if suggestion.applied_version is not None:
        print(f"applied as version {suggestion.applied_version}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="store one pending suggestion")
    add.add_argument("deck_id")
    add.add_argument("--out", metavar="CARD", help="the card to take out")
    add.add_argument("--in", dest="in_", metavar="CARD", help="the card to put in")
    add.add_argument("--reason", help="why, in one sentence")
    add.add_argument("--author", metavar="NAME", help=f"who suggests it (default: {DEFAULT_AUTHOR})")
    listing = commands.add_parser("list", help="list a deck's suggestions")
    listing.add_argument("deck_id")
    listing.add_argument("--status", choices=("pending", "applied", "dismissed", "stale"))
    show = commands.add_parser("show", help="show one suggestion")
    show.add_argument("deck_id")
    show.add_argument("suggestion_id")
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            return _add(args)
        if args.command == "list":
            return _list(args)
        return _show(args)
    except (DeckStoreError, SuggestionStoreError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
