"""Print one labelled report for a deck from a link, a text file or text on standard input."""
from __future__ import annotations

import argparse
import errno
import os
import stat
import sys
from pathlib import Path

from cedh_brain.cards.store import CardStore
from cedh_brain.config import data_dir
from cedh_brain.deckstats.report import DeckReport, deck_report
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.importers.spellbook import ImportFailed

FETCH = default_fetch
NO_CARDS = "no cards found in the deck list"
_MISSING_ERRNOS = (errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG)
# URLError and HTTPError are OSErrors, corrupt cache JSON raises JSONDecodeError (a ValueError),
# and valid JSON of the wrong shape raises KeyError or TypeError.
_CARD_DATA_ERRORS = (OSError, ValueError, KeyError, TypeError)


def make_store() -> CardStore:
    return CardStore(data_dir() / "cards", FETCH)


class SourceError(Exception):
    """The deck source cannot be read; the message says why."""


def _is_link(source: str) -> bool:
    return source.strip().startswith(("http://", "https://"))


def _file_mode(source: str) -> int:
    try:
        return os.stat(source).st_mode
    except (OSError, ValueError) as error:
        if isinstance(error, ValueError) or error.errno in _MISSING_ERRNOS:
            raise SourceError(f"no such file: {source}") from error
        raise SourceError(f"cannot read {source}: {error.strerror or error}") from error


def _read_file(source: str) -> str:
    mode = _file_mode(source)
    if not stat.S_ISREG(mode):
        raise SourceError(f"not a file: {source}")
    try:
        return Path(source).read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise SourceError(f"cannot read {source} as UTF-8: {error}") from error
    except OSError as error:
        raise SourceError(f"cannot read {source}: {error.strerror or error}") from error


def _text_or_file(source: str) -> str:
    if not source.strip() or "\n" in source.strip():
        return source
    return _read_file(source)


def read_source(source: str) -> str:
    """Standard input for '-', the link itself, pasted multi-line text, or the text of an existing file."""
    if source == "-":
        text = sys.stdin.read()
    elif _is_link(source):
        return source
    else:
        text = _text_or_file(source)
    if not text.strip():
        raise SourceError(NO_CARDS)
    return text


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
        source = read_source(args.source)
    except SourceError as error:
        print(error, file=sys.stderr)
        return 1
    try:
        report = deck_report(source, make_store(), data_dir() / "combos", FETCH, args.refresh_combos)
    except ImportFailed as error:
        print(f"cannot load the deck: {error}", file=sys.stderr)
        return 1
    except _CARD_DATA_ERRORS as error:
        print(f"cannot read card data: {error}", file=sys.stderr)
        return 1
    print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
