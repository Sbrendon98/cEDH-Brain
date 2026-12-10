"""One entry point: a link or pasted text becomes a deck."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.importers.edhtop16 import import_decklist_page
from cedh_brain.importers.spellbook import ImportFailed, import_deck_url
from cedh_brain.importers.text import parse_decklist

EDHTOP16_PATH = re.compile(r"^/tournament/[^/]+/decklist/[^/]+/?$")
SPELLBOOK_HOSTS = {"moxfield.com", "archidekt.com"}


def _host(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host.removeprefix("www.")


def load_deck(source: str, fetch=default_fetch):
    text = source.strip()
    if not text.startswith("http"):
        return parse_decklist(source)
    host = _host(text)
    if host == "edhtop16.com" and EDHTOP16_PATH.match(urlparse(text).path):
        return import_decklist_page(text, fetch)
    if host in SPELLBOOK_HOSTS:
        return import_deck_url(text, fetch)
    raise ImportFailed(f"unsupported link: {text}")
