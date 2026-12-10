import json
import urllib.error
from pathlib import Path

import pytest

from cedh_brain.fetch import USER_AGENT
from cedh_brain.importers.edhtop16 import (
    ImportFailed,
    import_decklist_page,
    parse_decklist_page,
)

FIXTURE = Path(__file__).parent / "fixtures" / "edhtop16" / "decklist-sisay.html"
URL = "https://edhtop16.com/tournament/mana-masters-winter-2026/decklist/1N4T28IVAAM7AP2SFVI1ceizYt73"


class SavedPage:
    """Stands in for the network: returns one saved page or an HTTP error."""

    def __init__(self, body):
        self.body = body
        self.calls = []

    def __call__(self, url, headers, body=None):
        self.calls.append((url, headers))
        if isinstance(self.body, int):
            raise urllib.error.HTTPError(url, self.body, "not found", None, None)
        return self.body


def test_a_real_decklist_page_parses_into_a_deck():
    deck = parse_decklist_page(FIXTURE.read_text(), URL)
    assert [card.name for card in deck.commanders] == ["Sisay, Weatherlight Captain"]
    assert all(card.quantity == 1 and card.board == "commander" for card in deck.commanders)
    assert sum(card.quantity for card in deck.cards) == 99
    assert all(card.board == "main" for card in deck.cards)
    assert all(card.tags is None for card in deck.all_entries())
    assert deck.importer == "edhtop16"
    assert deck.source_url == URL
    assert deck.warnings == ()


def test_a_double_faced_card_keeps_its_full_name():
    deck = parse_decklist_page(FIXTURE.read_text(), URL)
    assert "Esika, God of the Tree // The Prismatic Bridge" in deck.quantities()


def test_a_page_without_decklist_items_raises():
    page = FIXTURE.read_text().replace('"decklistItems":', '"deletedItems":')
    with pytest.raises(ImportFailed):
        parse_decklist_page(page, URL)


def test_a_page_without_a_commander_raises():
    page = FIXTURE.read_text().replace('"commander":', '"leader":')
    with pytest.raises(ImportFailed):
        parse_decklist_page(page, URL)


def synth_page(items, commander):
    """A minimal page shaped like the real one: page data inside a script."""
    data = {"commander": commander, "decklistItems": items}
    return f"<html><script>window.__router_ops = {json.dumps(data)}</script></html>"


def one_item(name, count=1):
    return {
        "count": count,
        "card": {"name": name, "type": "Instant", "manaCost": "{B}", "colors": ["B"]},
    }


SISAY = {"name": "Sisay, Weatherlight Captain", "cards": [{"name": "Sisay, Weatherlight Captain", "type": "Legendary Creature — Human Soldier"}]}


def test_a_short_list_is_kept_with_the_exact_warning():
    items = [one_item(f"Card {number}") for number in range(97)]
    deck = parse_decklist_page(synth_page(items, SISAY), URL)
    assert sum(card.quantity for card in deck.cards) == 97
    assert deck.warnings == ("EDHTop16 list has 98 cards, expected 100",)


def test_a_commander_without_a_cards_list_falls_back_to_the_name():
    commander = {"name": "Kinnan, Bonder Prodigy"}
    deck = parse_decklist_page(synth_page([one_item("Sol Ring")], commander), URL)
    assert [card.name for card in deck.commanders] == ["Kinnan, Bonder Prodigy"]


def test_import_fetches_the_page_once_with_the_project_headers():
    fetch = SavedPage(FIXTURE.read_bytes())
    deck = import_decklist_page(URL, fetch)
    assert deck.commanders[0].name == "Sisay, Weatherlight Captain"
    assert len(fetch.calls) == 1
    url, headers = fetch.calls[0]
    assert url == URL
    assert headers["User-Agent"] == USER_AGENT
    assert headers["Accept"] == "text/html"


def test_a_refused_page_becomes_an_import_error_naming_the_code():
    fetch = SavedPage(404)
    with pytest.raises(ImportFailed, match="404"):
        import_decklist_page(URL, fetch)


def test_an_unreadable_page_becomes_an_import_error():
    fetch = SavedPage(b"\xff\xfe\x00\x00")
    with pytest.raises(ImportFailed, match="EDHTop16"):
        import_decklist_page(URL, fetch)
