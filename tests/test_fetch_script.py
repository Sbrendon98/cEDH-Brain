import io
from contextlib import redirect_stdout

import pytest

from cedh_brain.sources.topdeck import SECONDS_BETWEEN_REQUESTS, TopDeckClient
from scripts.topdeck_fetch import fetch_snapshot, parse_args, print_summary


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


def test_fetch_summary_labels_its_numbers():
    summary = {
        "requests": 2,
        "tournaments received": 4,
        "seconds": 1,
        "bytes on disk": 10,
        "tournaments": 1,
        "entries": 2,
        "entries with a complete deck": 1,
        "coverage share": 0.5,
        "skipped malformed records": 0,
    }
    out = io.StringIO()
    with redirect_stdout(out):
        print_summary(summary)
    text = out.getvalue()
    assert "requests: 2 (2 requests, exact)" in text
    assert "coverage share: 50.0% (1 of 2 entries, exact)" in text
    assert "skipped" not in text
    assert "Data provided by TopDeck.gg" in text


def test_fetch_summary_reports_skipped_records_only_when_any():
    summary = {
        "requests": 1,
        "tournaments received": 1,
        "seconds": 1,
        "bytes on disk": 10,
        "tournaments": 0,
        "entries": 0,
        "entries with a complete deck": 0,
        "coverage share": 0.0,
        "skipped malformed records": 3,
    }
    out = io.StringIO()
    with redirect_stdout(out):
        print_summary(summary)
    assert "skipped malformed records: 3 (3 records, exact)" in out.getvalue()


def test_fetch_counts_malformed_records_it_skips(tmp_path):
    class Malformed(RecordingClient):
        def tournaments_between(self, start, end, *, with_rounds=False):
            self.events.append("query")
            return [{"standings": []}]

    summary = fetch_snapshot(Malformed(), tmp_path / "snap.jsonl.gz", days=1, window_days=1, now=1_700_200_000)
    assert summary["skipped malformed records"] == 1


def test_the_default_window_is_fourteen_days():
    assert parse_args([]).window_days == 14
