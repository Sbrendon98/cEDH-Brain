"""The report script: argument handling and exit codes, with every fetch faked."""
import io

import pytest

from scripts import deck_report as script
from tests.test_deck_report import COMBOS, SISAY_PAGE, SISAY_URL, TEXT, FakeStore, small_store

COMBO_URL = "commanderspellbook"


def fake_fetch(url, headers, body=None):
    if "edhtop16.com" in url:
        return SISAY_PAGE
    assert COMBO_URL in url, f"unexpected request: {url}"
    return COMBOS


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("CEDH_BRAIN_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(script, "FETCH", fake_fetch)
    monkeypatch.setattr(script, "make_store", lambda: small_store())


def test_a_text_file_is_read_and_reported(tmp_path, capsys):
    path = tmp_path / "deck.txt"
    path.write_text(TEXT)
    assert script.main([str(path)]) == 0
    out = capsys.readouterr().out
    headers = [line for line in out.splitlines() if line.startswith("== ")]
    assert headers == [
        "== Legality [exact] ==",
        "== Composition [exact] ==",
        "== Mana [exact] ==",
        "== Opening hands [exact] ==",
        "== Counted [counted] ==",
        "== Combos [exact] ==",
        "== Profile [estimate] ==",
    ]
    assert "Mana curve: 0:0 1:2 2:1 3:2 4:0 5:0 6:0 7+:0 (5 nonland cards, exact)" in out
    assert "Card data from Scryfall" in out and "Combos from Commander Spellbook" in out
    assert "EDHTop16" not in out


def test_the_report_is_saved_where_the_data_dir_says(tmp_path, capsys):
    path = tmp_path / "deck.txt"
    path.write_text(TEXT)
    script.main([str(path)])
    assert any((tmp_path / "data" / "combos").iterdir())


def test_a_dash_reads_the_deck_from_standard_input(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO(TEXT))
    assert script.main(["-"]) == 0
    assert "== Legality [exact] ==" in capsys.readouterr().out


def test_an_edhtop16_link_prints_all_three_credits(monkeypatch, capsys):
    monkeypatch.setattr(script, "make_store", lambda: FakeStore([]))
    assert script.main([SISAY_URL]) == 0
    out = capsys.readouterr().out
    assert "Missing card data: 100 cards" in out
    for credit in ("Card data from Scryfall", "Combos from Commander Spellbook", "Deck list from EDHTop16"):
        assert credit in out


def test_an_unsupported_link_returns_one_with_a_message_on_stderr(capsys):
    assert script.main(["https://example.com/deck"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unsupported link: https://example.com/deck" in captured.err


def test_refresh_combos_asks_spellbook_again(tmp_path, monkeypatch):
    calls = []

    def counting(url, headers, body=None):
        calls.append(url)
        return fake_fetch(url, headers, body)

    monkeypatch.setattr(script, "FETCH", counting)
    path = tmp_path / "deck.txt"
    path.write_text(TEXT)
    script.main([str(path)])
    script.main([str(path)])
    assert len(calls) == 1
    script.main([str(path), "--refresh-combos"])
    assert len(calls) == 2
