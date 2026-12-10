"""Date windows for bulk downloads."""
from __future__ import annotations

import argparse
import time

DAY_SECONDS = 86400


def unix_days_ago(days: int, now: int | None = None) -> int:
    current = now if now is not None else int(time.time())
    return current - days * DAY_SECONDS


def split(start: int, end: int, days: int = 30) -> list[tuple[int, int]]:
    if days <= 0:
        raise ValueError("window days must be positive")
    size = days * DAY_SECONDS
    windows = []
    cursor = start
    while cursor < end:
        stop = min(cursor + size, end)
        windows.append((cursor, stop))
        cursor = stop
    return windows


def positive_int(text: str) -> int:
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return value
