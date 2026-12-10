"""Load a Moxfield or Archidekt deck through Commander Spellbook's documented API."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse

from cedh_brain.deck import CardEntry, Deck
from cedh_brain.fetch import USER_AGENT
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.cards.store import Fetcher

SPELLBOOK_CARD_LIST = "https://backend.commanderspellbook.com/card-list-from-url"


class ImportFailed(Exception):
    """The deck could not be loaded from its link."""


def import_deck_url(url: str, fetch: Fetcher = default_fetch) -> Deck:
    request_url = SPELLBOOK_CARD_LIST + "?url=" + urllib.parse.quote(url, safe="")
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    try:
        payload = json.loads(fetch(request_url, headers))
    except urllib.error.HTTPError as error:
        raise ImportFailed(f"Commander Spellbook could not load {url}: the site answered {error.code}.") from error
    return Deck(
        commanders=tuple(CardEntry(item["card"], item["quantity"], "commander") for item in payload["commanders"]),
        cards=tuple(CardEntry(item["card"], item["quantity"], "main") for item in payload["main"]),
        source_url=url,
        importer="spellbook",
    )
