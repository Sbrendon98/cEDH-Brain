"""Tournament data from TopDeck.gg's documented API."""
from __future__ import annotations

import json

from cedh_brain.cards.store import Fetcher
from cedh_brain.fetch import USER_AGENT
from cedh_brain.fetch import fetch as default_fetch

TOURNAMENTS_URL = "https://topdeck.gg/api/v2/tournaments"
GAME = "Magic: The Gathering"
COLUMNS = ("name", "decklist", "wins", "draws", "losses")


class TopDeckClient:
    def __init__(self, api_key: str, fetch: Fetcher = default_fetch) -> None:
        self.api_key = api_key
        self.fetch = fetch

    def search_tournaments(
        self, *, format: str = "EDH", days: int = 365, participant_min: int | None = None
    ) -> list[dict]:
        body: dict = {
            "game": GAME,
            "format": format,
            "last": days,
            "columns": list(COLUMNS),
        }
        if participant_min is not None:
            body["participantMin"] = participant_min
        headers = {"Authorization": self.api_key, "Content-Type": "application/json", "User-Agent": USER_AGENT}
        data = json.loads(self.fetch(TOURNAMENTS_URL, headers, json.dumps(body).encode()))
        if not isinstance(data, list):
            raise ValueError("TopDeck.gg returned something other than a list of tournaments.")
        return data
