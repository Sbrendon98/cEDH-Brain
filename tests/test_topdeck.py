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


def test_window_query_posts_start_and_end():
    fetch = SavedResponse([])
    TopDeckClient("abc123", fetch).tournaments_between(1_700_000_000, 1_700_259_200)
    body = fetch.calls[0][2]
    assert body["start"] == 1_700_000_000
    assert body["end"] == 1_700_259_200
    assert "last" not in body
    assert "rounds" not in body


def test_window_query_can_ask_for_rounds():
    fetch = SavedResponse([])
    TopDeckClient("abc123", fetch).tournaments_between(1, 2, with_rounds=True)
    body = fetch.calls[0][2]
    assert body["rounds"] == ["round", "tables"]
    assert body["tables"] == ["table", "players", "winner", "status"]
    assert body["players"] == ["name", "id"]


def test_a_rate_limited_request_waits_and_is_retried_once(capsys):
    calls = []

    def limited(url, headers, body=None):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 429, "slow down", {"Retry-After": "2"}, None)
        return b"[]"

    client = TopDeckClient("abc123", limited)
    client.wait = lambda seconds: print(f"waited {seconds}")
    assert client.tournaments_between(1, 2) == []
    assert len(calls) == 2
    assert "waited 13" in capsys.readouterr().out


def test_a_retry_after_longer_than_the_gap_is_used(capsys):
    calls = []

    def limited(url, headers, body=None):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 429, "slow down", {"Retry-After": "60"}, None)
        return b"[]"

    client = TopDeckClient("abc123", limited)
    client.wait = lambda seconds: print(f"waited {seconds}")
    client.tournaments_between(1, 2)
    assert "waited 60" in capsys.readouterr().out


def test_a_retry_after_http_date_falls_back_to_the_normal_gap(capsys):
    calls = []

    def limited(url, headers, body=None):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url, 429, "slow down", {"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"}, None
            )
        return b"[]"

    client = TopDeckClient("abc123", limited)
    client.wait = lambda seconds: print(f"waited {seconds}")
    client.tournaments_between(1, 2)
    assert "waited 13" in capsys.readouterr().out
