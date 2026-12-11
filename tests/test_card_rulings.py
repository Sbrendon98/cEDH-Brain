"""Saved Scryfall rulings: fetched from the card's rulings link once, read from disk after, refreshed on request."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from cedh_brain.cards.store import CardDataError, CardStore, _cache_path
from tests.test_card_store import SavedResponses

FIXTURES = Path(__file__).parent / "fixtures" / "scryfall"
KINNAN = json.loads((FIXTURES / "kinnan-bonder-prodigy.json").read_text())
RULINGS = json.loads((FIXTURES / "kinnan-bonder-prodigy-rulings.json").read_text())
RULINGS_URL = KINNAN["rulings_uri"]


def kinnan_responses(rulings=RULINGS):
    return SavedResponses([("cards/named", KINNAN), (RULINGS_URL, rulings)])


def test_rulings_come_from_the_rulings_link_on_the_card_record(tmp_path):
    fetch = kinnan_responses()
    record = CardStore(tmp_path / "cards", fetch).rulings("Kinnan, Bonder Prodigy")
    assert [url for url, _ in fetch.calls] == ["https://api.scryfall.com/cards/named?exact=Kinnan%2C%20Bonder%20Prodigy", RULINGS_URL]
    assert len(record.rulings) == 4
    assert record.rulings[0].comment.startswith("You’re “tapping a permanent for mana”")
    assert record.rulings[0].published_at is None
    assert record.retrieved_at


def test_a_second_read_is_served_from_disk_without_a_request(tmp_path):
    fetch = kinnan_responses()
    store = CardStore(tmp_path / "cards", fetch)
    first = store.rulings("Kinnan, Bonder Prodigy")
    calls = len(fetch.calls)
    assert store.rulings("Kinnan, Bonder Prodigy") == first
    assert len(fetch.calls) == calls


def test_a_card_with_no_rulings_is_an_empty_list_not_an_error(tmp_path):
    empty = {"object": "list", "has_more": False, "data": []}
    record = CardStore(tmp_path / "cards", kinnan_responses(empty)).rulings("Kinnan, Bonder Prodigy")
    assert record.rulings == ()


def test_refresh_asks_again_and_replaces_the_saved_rulings(tmp_path):
    store = CardStore(tmp_path / "cards", kinnan_responses())
    store.rulings("Kinnan, Bonder Prodigy")
    newer = {"object": "list", "has_more": False, "data": RULINGS["data"][:1]}
    refreshed = CardStore(tmp_path / "cards", kinnan_responses(newer)).rulings("Kinnan, Bonder Prodigy", refresh=True)
    assert len(refreshed.rulings) == 1
    assert len(CardStore(tmp_path / "cards", kinnan_responses()).rulings("Kinnan, Bonder Prodigy").rulings) == 1


def test_a_damaged_saved_rulings_file_is_refetched(tmp_path):
    store = CardStore(tmp_path / "cards", kinnan_responses())
    store.rulings("Kinnan, Bonder Prodigy")
    path = _cache_path(tmp_path / "cards" / "rulings", "Kinnan, Bonder Prodigy")
    path.write_text("{not json")
    fetch = kinnan_responses()
    assert len(CardStore(tmp_path / "cards", fetch).rulings("Kinnan, Bonder Prodigy").rulings) == 4
    assert [url for url, _ in fetch.calls if url == RULINGS_URL]


def test_a_failed_rulings_request_says_why(tmp_path):
    fetch = SavedResponses([("cards/named", KINNAN), (RULINGS_URL, 500)])
    with pytest.raises(CardDataError, match="Kinnan, Bonder Prodigy"):
        CardStore(tmp_path / "cards", fetch).rulings("Kinnan, Bonder Prodigy")


def test_a_card_record_without_a_rulings_link_is_refused(tmp_path):
    card = {key: value for key, value in KINNAN.items() if key != "rulings_uri"}
    fetch = SavedResponses([("cards/named", card)])
    with pytest.raises(CardDataError, match="no rulings link"):
        CardStore(tmp_path / "cards", fetch).rulings("Kinnan, Bonder Prodigy")


def test_a_ruling_that_is_not_an_object_is_refused(tmp_path):
    broken = dict(RULINGS, data=["a ruling, not an object"])
    with pytest.raises(CardDataError, match="ruling needs a text comment"):
        CardStore(tmp_path / "cards", kinnan_responses(broken)).rulings("Kinnan, Bonder Prodigy")


def test_a_saved_rulings_file_that_is_not_an_object_is_refetched(tmp_path):
    store = CardStore(tmp_path / "cards", kinnan_responses())
    store.rulings("Kinnan, Bonder Prodigy")
    _cache_path(tmp_path / "cards" / "rulings", "Kinnan, Bonder Prodigy").write_text("[1, 2]")
    fetch = kinnan_responses()
    assert len(CardStore(tmp_path / "cards", fetch).rulings("Kinnan, Bonder Prodigy").rulings) == 4
    assert [url for url, _ in fetch.calls if url == RULINGS_URL]


def test_a_saved_rulings_record_without_a_list_is_refetched(tmp_path):
    store = CardStore(tmp_path / "cards", kinnan_responses())
    store.rulings("Kinnan, Bonder Prodigy")
    _cache_path(tmp_path / "cards" / "rulings", "Kinnan, Bonder Prodigy").write_text('{"name": "K", "rulings": "gone"}')
    fetch = kinnan_responses()
    assert len(CardStore(tmp_path / "cards", fetch).rulings("Kinnan, Bonder Prodigy").rulings) == 4
    assert [url for url, _ in fetch.calls if url == RULINGS_URL]


def test_a_rulings_answer_whose_list_is_not_a_list_says_so(tmp_path):
    broken = dict(RULINGS, data=5)
    with pytest.raises(CardDataError, match="a rulings record needs a rulings list"):
        CardStore(tmp_path / "cards", kinnan_responses(broken)).rulings("Kinnan, Bonder Prodigy")
