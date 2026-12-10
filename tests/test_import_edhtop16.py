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


def test_a_card_without_a_count_is_one_copy():
    deck = parse_decklist_page(synth_page([{"card": {"name": "Sol Ring"}}], SISAY), URL)
    assert [(card.name, card.quantity) for card in deck.cards] == [("Sol Ring", 1)]


def test_page_data_that_starts_at_the_very_first_character_is_found():
    page = (
        '"decklistItems": '
        + json.dumps([one_item("Sol Ring")])
        + ', "commander": '
        + json.dumps(SISAY)
    )
    deck = parse_decklist_page(page, URL)
    assert [card.name for card in deck.cards] == ["Sol Ring"]
    assert [card.name for card in deck.commanders] == ["Sisay, Weatherlight Captain"]


@pytest.mark.parametrize("ending", ['"decklistItems":', '"decklistItems":  \n'])
def test_a_page_cut_off_right_after_the_marker_is_an_import_error_not_a_crash(ending):
    with pytest.raises(ImportFailed, match="holds no decklist"):
        parse_decklist_page("<html>" + ending, URL)


def test_brackets_and_braces_inside_strings_do_not_end_the_value():
    items = [one_item("Odd ] } name"), one_item("Odd [ { name")]
    deck = parse_decklist_page(synth_page(items, SISAY), URL)
    assert [card.name for card in deck.cards] == ["Odd ] } name", "Odd [ { name"]


def test_an_escaped_quote_does_not_end_a_string():
    items = [one_item('Say "stop] now'), one_item("Plain")]
    deck = parse_decklist_page(synth_page(items, SISAY), URL)
    assert [card.name for card in deck.cards] == ['Say "stop] now', "Plain"]


def test_an_escaped_backslash_before_a_quote_does_end_the_string():
    items = [one_item("Ends with a backslash\\"), one_item("Next ] card")]
    deck = parse_decklist_page(synth_page(items, SISAY), URL)
    assert [card.name for card in deck.cards] == ["Ends with a backslash\\", "Next ] card"]


def test_an_empty_string_as_the_first_string_of_the_value_is_understood():
    items = [{"": "", **one_item("Sol Ring")}, one_item("Odd ] name")]
    deck = parse_decklist_page(synth_page(items, SISAY), URL)
    assert [card.name for card in deck.cards] == ["Sol Ring", "Odd ] name"]
