"""The report script: argument handling and exit codes, with every fetch faked."""
import io
import json
import urllib.error

import pytest

from cedh_brain.cards.store import CardDataError, CardStore, _cache_path
from scripts import deck_report as script
from tests.test_deck_report import COMBOS, SISAY_PAGE, SISAY_URL, TEXT, FakeStore, small_store

COMBO_URL = "commanderspellbook"
SCRYFALL_SOL_RING = {
    "name": "Sol Ring",
    "mana_cost": "{1}",
    "type_line": "Artifact",
    "oracle_text": "{T}: Add {C}{C}.",
    "cmc": 1,
    "produced_mana": ["C"],
    "legalities": {"commander": "banned"},
}


def fake_fetch(url, headers, body=None):
    if "edhtop16.com" in url:
        return SISAY_PAGE
    if "api.scryfall.com/cards/collection" in url:
        names = [item["name"] for item in json.loads(body)["identifiers"]]
        data = [SCRYFALL_SOL_RING] if "Sol Ring" in names else []
        return json.dumps({"object": "list", "data": data, "not_found": [{"name": n} for n in names if n != "Sol Ring"]}).encode()
    assert COMBO_URL in url, f"unexpected request: {url}"
    return COMBOS


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("CEDH_BRAIN_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(script, "FETCH", fake_fetch)


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(script, "make_store", lambda: small_store())


@pytest.fixture
def deck_file(tmp_path):
    path = tmp_path / "deck.txt"
    path.write_text(TEXT)
    return path


def test_a_text_file_is_read_and_reported(small, deck_file, capsys):
    assert script.main([str(deck_file)]) == 0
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


def test_the_combo_cache_is_written_under_the_data_dir_combos_folder(small, deck_file, tmp_path):
    script.main([str(deck_file)])
    assert any((tmp_path / "data" / "combos").iterdir())


def test_the_real_store_caches_cards_under_the_data_dir_cards_folder(tmp_path, capsys):
    path = tmp_path / "one.txt"
    path.write_text("1 Sol Ring\n")
    assert script.main([str(path)]) == 0
    cached = list((tmp_path / "data" / "cards").iterdir())
    assert [file.name for file in cached] == [_cache_path(tmp_path / "data" / "cards", "Sol Ring").name]
    assert "banned: Sol Ring - Banned in Commander." in capsys.readouterr().out


def test_a_dash_reads_the_deck_from_standard_input(small, monkeypatch, capsys):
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


def test_an_unsupported_link_returns_one_with_a_message_on_stderr(small, capsys):
    assert script.main(["https://example.com/deck"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unsupported link: https://example.com/deck" in captured.err


def test_refresh_combos_asks_spellbook_again(small, deck_file, monkeypatch):
    calls = []

    def counting(url, headers, body=None):
        calls.append(url)
        return fake_fetch(url, headers, body)

    monkeypatch.setattr(script, "FETCH", counting)
    script.main([str(deck_file)])
    script.main([str(deck_file)])
    assert len(calls) == 1
    script.main([str(deck_file), "--refresh-combos"])
    assert len(calls) == 2


def fails(capsys, argv, message):
    assert script.main(argv) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert message in captured.err


def test_a_mistyped_path_is_a_missing_file(small, tmp_path, capsys):
    missing = str(tmp_path / "nope.txt")
    fails(capsys, [missing], f"no such file: {missing}")


def test_a_single_line_longer_than_a_file_name_is_a_missing_file_not_a_crash(small, capsys):
    line = "1 Sol Ring " * 30
    assert len(line) > 300
    fails(capsys, [line], "no such file: ")


def test_a_directory_is_not_a_file(small, tmp_path, capsys):
    fails(capsys, [str(tmp_path)], f"not a file: {tmp_path}")


def test_pasted_multi_line_text_longer_than_a_file_name_works(small, capsys):
    text = "// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n" + "1 Sol Ring\n" * 40
    assert len(text.encode()) > 255
    assert script.main([text]) == 0
    assert "== Legality [exact] ==" in capsys.readouterr().out


def test_an_empty_file_has_no_cards(small, tmp_path, capsys):
    path = tmp_path / "empty.txt"
    path.write_text("")
    fails(capsys, [str(path)], "no cards found in the deck list")


def test_whitespace_on_standard_input_has_no_cards(small, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("  \n\n "))
    fails(capsys, ["-"], "no cards found in the deck list")


def test_an_empty_argument_has_no_cards(small, capsys):
    fails(capsys, [""], "no cards found in the deck list")


def test_a_file_that_is_not_utf8_is_a_clean_error(small, tmp_path, capsys):
    path = tmp_path / "latin.txt"
    path.write_bytes("1 Lim-D\u00fbl's Vault\n".encode("latin-1"))
    fails(capsys, [str(path)], f"cannot read {path} as UTF-8:")


def test_a_utf8_file_with_an_accented_name_is_read(small, tmp_path, capsys):
    path = tmp_path / "utf8.txt"
    path.write_text("1 Lim-D\u00fbl's Vault\n", encoding="utf-8")
    assert script.main([str(path)]) == 0


def one_card_file(tmp_path):
    path = tmp_path / "one.txt"
    path.write_text("1 Sol Ring\n")
    return path


def cache_card(tmp_path, saved):
    cards = tmp_path / "data" / "cards"
    cards.mkdir(parents=True)
    _cache_path(cards, "Sol Ring").write_text(saved)


def test_a_card_store_that_cannot_read_card_data_is_reported(monkeypatch, deck_file, capsys):
    class Broken:
        def get_many(self, names):
            raise CardDataError("disk full")

    monkeypatch.setattr(script, "make_store", lambda: Broken())
    fails(capsys, [str(deck_file)], "cannot read card data: disk full")


@pytest.mark.parametrize("bug", [KeyError("bug"), ValueError("bug"), OSError("bug")])
def test_a_bug_in_the_store_or_the_analysis_is_not_reported_as_card_data(monkeypatch, deck_file, bug):
    class Buggy:
        def get_many(self, names):
            raise bug

    monkeypatch.setattr(script, "make_store", lambda: Buggy())
    with pytest.raises(type(bug)):
        script.main([str(deck_file)])


@pytest.mark.parametrize("saved", ["{not json", "[1]", "{}", '{"found": true, "card": {}}'])
def test_a_damaged_card_cache_is_refetched_and_the_report_prints(tmp_path, capsys, saved):
    cache_card(tmp_path, saved)
    assert script.main([str(one_card_file(tmp_path))]) == 0
    assert "banned: Sol Ring" in capsys.readouterr().out
    assert json.loads(_cache_path(tmp_path / "data" / "cards", "Sol Ring").read_text())["found"] is True


def test_a_failed_scryfall_request_is_reported_as_card_data(tmp_path, monkeypatch, capsys):
    def offline(url, headers, body=None):
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(script, "FETCH", offline)
    fails(capsys, [str(one_card_file(tmp_path))], "cannot read card data: Scryfall request for Sol Ring failed")


def test_a_trailing_newline_makes_the_argument_pasted_text(small, capsys):
    assert script.main(["1 Sol Ring\n"]) == 0
    assert "== Legality [exact] ==" in capsys.readouterr().out


def test_a_whitespace_argument_with_a_newline_has_no_cards(small, capsys):
    fails(capsys, ["  \n"], "no cards found in the deck list")


def test_two_rate_limits_print_how_long_to_wait_and_exit_one(tmp_path, monkeypatch, capsys):
    waits = []
    now = [0.0]

    def wait(seconds):
        waits.append(seconds)
        now[0] += seconds

    def limited(url, headers, body=None):
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": "51"}, None)

    monkeypatch.setattr(script, "FETCH", limited)
    monkeypatch.setattr(script, "make_store", lambda: CardStore(tmp_path / "cards", limited, wait=wait, clock=lambda: now[0]))
    fails(capsys, [str(one_card_file(tmp_path))], "cannot read card data: Scryfall is rate-limiting requests; try again after 51 seconds")
    assert waits == [51.0]


def test_json_carries_the_same_sections_as_the_text_report(small, deck_file, capsys):
    assert script.main([str(deck_file)]) == 0
    text_titles = [line for line in capsys.readouterr().out.splitlines() if line.startswith("== ")]
    assert script.main([str(deck_file), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    json_titles = [f"== {section['title']} [{section['basis']}] ==" for section in data["sections"]]
    assert json_titles == text_titles


def test_json_numbers_are_the_text_numbers(small, deck_file, capsys):
    assert script.main([str(deck_file), "--json"]) == 0
    lines = [line for section in json.loads(capsys.readouterr().out)["sections"] for line in section["lines"]]
    assert "Mana curve: 0:0 1:2 2:1 3:2 4:0 5:0 6:0 7+:0 (5 nonland cards, exact)" in lines
