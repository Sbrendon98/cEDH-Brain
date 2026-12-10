"""The only module that contacts an external site."""
from __future__ import annotations

import urllib.request

USER_AGENT = "cedh-brain/0.1 (local personal deck tool)"


def fetch(url: str, headers: dict[str, str], body: bytes | None = None) -> bytes:
    request = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()
