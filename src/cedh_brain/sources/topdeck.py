"""Tournament data from TopDeck.gg's documented API."""
from __future__ import annotations

import json
import time
import urllib.error

from cedh_brain.cards.store import Fetcher
from cedh_brain.fetch import USER_AGENT
from cedh_brain.fetch import fetch as default_fetch

TOURNAMENTS_URL = "https://topdeck.gg/api/v2/tournaments"
GAME = "Magic: The Gathering"
COLUMNS = ("name", "decklist", "wins", "draws", "losses")
ROUNDS_TABLES = ("table", "players", "winner", "status")
SECONDS_BETWEEN_REQUESTS = 13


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
        return self._query(body)

    def wait(self, seconds: float) -> None:
        time.sleep(seconds)

    @staticmethod
    def _retry_delay(headers) -> float:
        retry_after = headers.get("Retry-After") if headers else None
        try:
            requested = float(retry_after)
        except (TypeError, ValueError):
            requested = SECONDS_BETWEEN_REQUESTS
        return max(requested, SECONDS_BETWEEN_REQUESTS)

    def tournaments_between(self, start: int, end: int, *, with_rounds: bool = False) -> list[dict]:
        body: dict = {"game": GAME, "format": "EDH", "start": start, "end": end, "columns": list(COLUMNS)}
        if with_rounds:
            body.update(rounds=["round", "tables"], tables=list(ROUNDS_TABLES), players=["name", "id"])
        return self._query(body)

    def _query(self, body: dict) -> list[dict]:
        headers = {"Authorization": self.api_key, "Content-Type": "application/json", "User-Agent": USER_AGENT}
        payload = json.dumps(body).encode()
        try:
            data = json.loads(self.fetch(TOURNAMENTS_URL, headers, payload))
        except urllib.error.HTTPError as error:
            if error.code != 429:
                raise
            self.wait(self._retry_delay(error.headers))
            data = json.loads(self.fetch(TOURNAMENTS_URL, headers, payload))
        if not isinstance(data, list):
            raise ValueError("TopDeck.gg returned something other than a list of tournaments.")
        return data
