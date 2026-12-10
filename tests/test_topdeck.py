import json
import urllib.error

import pytest

from cedh_brain.sources.topdeck import TopDeckClient


class SavedResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status
        self.calls = []

    def __call__(self, url, headers, body=None):
        self.calls.append((url, headers, json.loads(body)))
        if self.status != 200:
            raise urllib.error.HTTPError(url, self.status, "refused", None, None)
        return json.dumps(self.payload).encode()


def test_search_posts_the_filters_with_the_key():
    fetch = SavedResponse([])
    TopDeckClient("abc123", fetch).search_tournaments(format="EDH", days=30, participant_min=50)
    url, headers, body = fetch.calls[0]
    assert url == "https://topdeck.gg/api/v2/tournaments"
    assert headers["Authorization"] == "abc123"
    assert body == {
        "game": "Magic: The Gathering",
        "format": "EDH",
        "last": 30,
        "participantMin": 50,
        "columns": ["name", "decklist", "wins", "draws", "losses"],
    }


def test_search_returns_the_tournament_records():
    tournaments = [{"TID": "t1", "tournamentName": "Weekly", "standings": []}]
    assert TopDeckClient("abc123", SavedResponse(tournaments)).search_tournaments() == tournaments


def test_a_refused_request_is_not_hidden():
    with pytest.raises(urllib.error.HTTPError):
        TopDeckClient("abc123", SavedResponse([], status=401)).search_tournaments()
