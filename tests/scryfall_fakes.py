"""A stand-in for Scryfall's collection route, so no test touches a network."""
from __future__ import annotations

import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "scryfall"
COLLECTION_URL = "https://api.scryfall.com/cards/collection"
COLLECTION_SAMPLE = json.loads((FIXTURES / "collection-sample.json").read_text())


def scryfall_card(name="Sol Ring", identity=("C",), legalities=None):
    return {
        "name": name,
        "mana_cost": "{1}",
        "cmc": 1,
        "type_line": "Artifact",
        "oracle_text": "{T}: Add {C}{C}.",
        "color_identity": list(identity),
        "legalities": legalities or {"commander": "legal"},
        "image_uris": {"normal": "https://example.test/sol-ring.jpg"},
    }


def front(name: str) -> str:
    return name.split(" // ")[0].strip().casefold()


class CollectionFetcher:
    """Answers POST /cards/collection from a pool of Scryfall cards, as Scryfall does.

    A card is found when an identifier names its front face; any other identifier is
    echoed back in ``not_found``. Each call is recorded as ``(url, headers, body)``.
    """

    def __init__(self, pool, reverse=False):
        self.pool = {front(card["name"]): card for card in pool}
        self.reverse = reverse
        self.calls = []

    def __call__(self, url, headers, body=None):
        self.calls.append((url, headers, body))
        assert url == COLLECTION_URL and body is not None, f"unexpected request {url}"
        identifiers = json.loads(body)["identifiers"]
        data = [self.pool[front(item["name"])] for item in identifiers if front(item["name"]) in self.pool]
        not_found = [item for item in identifiers if front(item["name"]) not in self.pool]
        if self.reverse:
            data.reverse()
        return json.dumps({"object": "list", "not_found": not_found, "data": data}).encode()

    def sent(self, call=0):
        """The names sent in one call, in order."""
        return [item["name"] for item in json.loads(self.calls[call][2])["identifiers"]]
