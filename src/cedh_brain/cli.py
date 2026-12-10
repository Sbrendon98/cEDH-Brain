"""Shared helpers for the command-line scripts: reading a deck source and printing a labelled report."""
from __future__ import annotations

import errno
import os
import stat
import sys
from pathlib import Path

NO_CARDS = "no cards found in the deck list"
_MISSING_ERRNOS = (errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG)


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
    if not source.strip() or "\n" in source:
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


def print_report(report) -> None:
    """Every report prints `== Title [basis] ==`, its lines, a blank line, then its credits."""
    for title, basis, lines in report.sections():
        print(f"== {title} [{basis}] ==")
        for line in lines:
            print(line)
        print()
    for credit in report.credits:
        print(credit)
