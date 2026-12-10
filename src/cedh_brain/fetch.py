"""The only module that contacts an external site."""
from __future__ import annotations

import math
import urllib.request

USER_AGENT = "cedh-brain/0.1 (local personal deck tool)"
TIMEOUT_SECONDS = 30
MAX_RETRY_SECONDS = 300.0


def fetch(url: str, headers: dict[str, str], body: bytes | None = None, *, timeout: float = TIMEOUT_SECONDS) -> bytes:
    request = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def retry_delay(headers, fallback: float, floor: float | None = None) -> float:
    """Seconds to wait after a rate limit: its Retry-After, or ``fallback``, bounded.

    A Retry-After shorter than ``floor`` (default: ``fallback``) is raised to it.
    """
    retry_after = headers.get("Retry-After") if headers else None
    try:
        requested = float(retry_after)
    except (TypeError, ValueError):
        requested = fallback
    if not math.isfinite(requested) or requested < 0:
        requested = fallback
    return min(max(requested, fallback if floor is None else floor), MAX_RETRY_SECONDS)
