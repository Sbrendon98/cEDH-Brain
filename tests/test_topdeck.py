import json
import urllib.error

import pytest

from cedh_brain import fetch as fetch_module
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


def test_a_refused_request_is_not_hidden():
    with pytest.raises(urllib.error.HTTPError):
        TopDeckClient("abc123", SavedResponse([], status=401)).tournaments_between(1, 2)


def test_window_query_posts_start_and_end():
    fetch = SavedResponse([])
    TopDeckClient("abc123", fetch).tournaments_between(1_700_000_000, 1_700_259_200)
    body = fetch.calls[0][2]
    assert body["start"] == 1_700_000_000
    assert body["end"] == 1_700_259_200
    assert "last" not in body
    assert "rounds" not in body


def test_standings_ask_for_the_player_id_so_cut_players_can_be_matched():
    fetch = SavedResponse([])
    TopDeckClient("abc123", fetch).tournaments_between(1, 2)
    assert "id" in fetch.calls[0][2]["columns"]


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


class Response:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b"[]"


def fake_urlopen(seen):
    def call(request, timeout):
        seen["timeout"] = timeout
        return Response()

    return call


def test_the_shared_fetch_times_out_after_30_seconds(monkeypatch):
    seen = {}
    monkeypatch.setattr(fetch_module.urllib.request, "urlopen", fake_urlopen(seen))
    assert fetch_module.fetch("https://example.test", {}) == b"[]"
    assert seen["timeout"] == 30


def test_the_topdeck_client_default_times_out_after_120_seconds(monkeypatch):
    seen = {}
    monkeypatch.setattr(fetch_module.urllib.request, "urlopen", fake_urlopen(seen))
    assert TopDeckClient("abc123").tournaments_between(1, 2) == []
    assert seen["timeout"] == 120


@pytest.mark.parametrize("code", [502, 503, 504])
def test_a_gateway_error_waits_and_is_retried_once(code, capsys):
    calls = []

    def flaky(url, headers, body=None):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, code, "bad gateway", None, None)
        return b"[]"

    client = TopDeckClient("abc123", flaky)
    client.wait = lambda seconds: print(f"waited {seconds}")
    assert client.tournaments_between(1, 2) == []
    assert len(calls) == 2
    assert "waited 13" in capsys.readouterr().out


def test_a_second_gateway_error_is_not_hidden():
    def always(url, headers, body=None):
        raise urllib.error.HTTPError(url, 502, "bad gateway", None, None)

    client = TopDeckClient("abc123", always)
    client.wait = lambda seconds: None
    with pytest.raises(urllib.error.HTTPError):
        client.tournaments_between(1, 2)


@pytest.mark.parametrize(("retry_after", "expected"), [("inf", "13"), ("nan", "13"), ("-5", "13"), ("100000", "300")])
def test_an_unusable_or_huge_retry_after_falls_back_within_the_cap(capsys, retry_after, expected):
    calls = []

    def limited(url, headers, body=None):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 429, "slow down", {"Retry-After": retry_after}, None)
        return b"[]"

    client = TopDeckClient("abc123", limited)
    client.wait = lambda seconds: print(f"waited {seconds:g}")
    client.tournaments_between(1, 2)
    assert f"waited {expected}" in capsys.readouterr().out

