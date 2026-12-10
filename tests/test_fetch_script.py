import pytest

from cedh_brain.sources.topdeck import SECONDS_BETWEEN_REQUESTS, TopDeckClient
from scripts.topdeck_fetch import fetch_snapshot


class RecordingClient:
    def __init__(self):
        self.events = []
        self.waits = []

    def tournaments_between(self, start, end, *, with_rounds=False):
        self.events.append("query")
        return []

    def wait(self, seconds):
        self.events.append("wait")
        self.waits.append(seconds)


def test_fetch_waits_before_every_request_except_the_first(tmp_path):
    client = RecordingClient()
    fetch_snapshot(client, tmp_path / "snap.jsonl.gz", days=2, window_days=1, now=1_700_200_000)
    assert client.waits == [SECONDS_BETWEEN_REQUESTS] * 3
    assert client.events == ["query"] + ["wait", "query"] * 3


def test_fetch_rejects_zero_days_without_contacting_the_api(tmp_path):
    def unreachable(url, headers, body=None):
        raise AssertionError("no request should be made")

    client = TopDeckClient("abc123", unreachable)
    with pytest.raises(ValueError):
        fetch_snapshot(client, tmp_path / "snap.jsonl.gz", days=0, window_days=30)
