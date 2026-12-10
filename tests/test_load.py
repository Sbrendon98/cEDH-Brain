import json
from pathlib import Path
from urllib.parse import unquote

import pytest

from cedh_brain.importers.load import load_deck
from cedh_brain.importers.spellbook import ImportFailed

FIXTURE = Path(__file__).parent / "fixtures" / "edhtop16" / "decklist-sisay.html"

EDHTOP16 = "https://edhtop16.com/tournament/mana-masters-winter-2026/decklist/1N4T28IVAAM7AP2SFVI1ceizYt73"
MOXFIELD = "https://moxfield.com/decks/Mi4yPy0jFUGPx6pI5x3OVw"
ARCHIDEKT = "https://archidekt.com/decks/28932326/cedh_artifact_kinnan_deck"


class Recorder:
    """Records every request; answers an EDHTop16 page or an empty spellbook deck."""

    def __init__(self):
        self.calls = []

    def __call__(self, url, headers, body=None):
        self.calls.append((url, headers, body))
        if "edhtop16.com" in url:
            return FIXTURE.read_bytes()
        return json.dumps({"commanders": [], "main": []}).encode()


def test_an_edhtop16_link_goes_to_the_edhtop16_importer():
    fetch = Recorder()
    deck = load_deck(EDHTOP16, fetch)
    assert deck.importer == "edhtop16"
    assert deck.source_url == EDHTOP16
    assert [url for url, headers, body in fetch.calls] == [EDHTOP16]


def test_a_moxfield_link_goes_to_the_spellbook_importer():
    fetch = Recorder()
    deck = load_deck(MOXFIELD, fetch)
    assert deck.importer == "spellbook"
    assert deck.source_url == MOXFIELD
    url, headers, body = fetch.calls[0]
    assert "backend.commanderspellbook.com" in url
    assert MOXFIELD in unquote(url)


def test_an_archidekt_link_goes_to_the_spellbook_importer():
    deck = load_deck(ARCHIDEKT, Recorder())
    assert deck.importer == "spellbook"
    assert deck.source_url == ARCHIDEKT


def test_a_www_host_routes_the_same():
    deck = load_deck("https://www.moxfield.com/decks/abc", Recorder())
    assert deck.importer == "spellbook"


def test_another_link_raises_unsupported():
    with pytest.raises(ImportFailed, match="unsupported link"):
        load_deck("https://api.scryfall.com/cards/named?exact=Sol+Ring", Recorder())


def test_plain_text_parses_without_any_request():
    def refusing(url, headers, body=None):
        raise AssertionError(f"text must not fetch anything, asked {url}")

    deck = load_deck("1 Sol Ring\n1 Island\n// Commander\n1 Kinnan, Bonder Prodigy", refusing)
    assert deck.importer == "text"
    assert deck.card_count() == 3


def test_an_edhtop16_link_that_is_not_a_decklist_page_is_unsupported():
    fetch = Recorder()
    for link in (
        "https://edhtop16.com/tournament/mana-masters-winter-2026",
        "https://edhtop16.com/commander/Sisay",
    ):
        with pytest.raises(ImportFailed, match="unsupported link"):
            load_deck(link, fetch)
    assert fetch.calls == []


def test_a_decklist_shaped_path_on_another_host_is_not_read_as_edhtop16():
    fetch = Recorder()
    with pytest.raises(ImportFailed, match="unsupported link"):
        load_deck("https://example.com/tournament/abc/decklist/def", fetch)
    assert fetch.calls == []
    deck = load_deck("https://moxfield.com/tournament/abc/decklist/def", fetch)
    assert deck.importer == "spellbook"
    assert all("edhtop16" not in url for url, headers, body in fetch.calls)
