import json
import urllib.error
from pathlib import Path

import pytest

from cedh_brain.cards.store import CardData, CardDataError, CardStore, _cache_path
from tests.helpers import card


def scryfall_card(name="Sol Ring", identity=("C",), legalities=None):
    return {
        "name": name,
        "mana_cost": "{1}",
        "cmc": 1,
        "type_line": "Artifact",
        "oracle_text": "{T}: Add {C}{C}.",
        "color_identity": list(identity),
        "legalities": legalities or {"commander": "legal"},
        "image_uris": {"normal": "https://example.test/sol-ring.jpg"},
    }


class SavedResponses:
    """Stands in for the network: serves saved copies only."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, url, headers, body=None):
        self.calls.append((url, headers))
        for url_part, payload in self.responses:
            if url_part in url:
                if isinstance(payload, int):
                    raise urllib.error.HTTPError(url, payload, "refused", None, None)
                return json.dumps(payload).encode()
        raise AssertionError(f"unexpected request {url}")


@pytest.fixture
def cache_dir(tmp_path):
    return tmp_path / "cache"


def test_get_returns_card_data_from_a_saved_response(cache_dir):
    fetch = SavedResponses([("cards/named", scryfall_card())])
    card = CardStore(cache_dir, fetch).get("Sol Ring")
    assert card.name == "Sol Ring"
    assert card.color_identity == ("C",)
    assert card.image_uri == "https://example.test/sol-ring.jpg"


def test_a_card_is_fetched_once_and_then_read_from_disk(cache_dir):
    fetch = SavedResponses([("cards/named", scryfall_card())])
    store = CardStore(cache_dir, fetch)
    first = store.get("Sol Ring")
    assert len(fetch.calls) == 1
    assert store.get("Sol Ring") == first
    assert len(fetch.calls) == 1


def test_requests_name_the_tool_and_wait_between_calls(cache_dir):
    fetch = SavedResponses([("cards/named", scryfall_card())])
    CardStore(cache_dir, fetch).get("Sol Ring")
    url, headers = fetch.calls[0]
    assert "cards/named?exact=" in url
    assert headers["User-Agent"].startswith("cedh-brain/")
    assert headers["Accept"] == "application/json"


def test_unknown_card_is_cached_as_not_found(cache_dir):
    fetch = SavedResponses([("cards/named", 404)])
    store = CardStore(cache_dir, fetch)
    assert store.get("Not A Real Card") is None
    assert store.get("Not A Real Card") is None
    assert len(fetch.calls) == 1


def test_retrieved_date_is_recorded_and_refresh_refetches(cache_dir):
    fetch = SavedResponses([("cards/named", scryfall_card())])
    store = CardStore(cache_dir, fetch)
    store.get("Sol Ring")
    assert store.retrieved_at("Sol Ring")
    store.refresh("Sol Ring")
    assert len(fetch.calls) == 2


def test_a_refused_request_is_a_card_data_error_that_keeps_its_cause(cache_dir):
    fetch = SavedResponses([("cards/named", 500)])
    with pytest.raises(CardDataError, match="Scryfall request for Sol Ring failed") as raised:
        CardStore(cache_dir, fetch).get("Sol Ring")
    assert isinstance(raised.value.__cause__, urllib.error.HTTPError)
    assert not cache_dir.exists()


def offline(url, headers, body=None):
    raise urllib.error.URLError("no route to host")


@pytest.mark.parametrize(
    "fetch",
    [offline, lambda url, headers, body=None: b"<html>", lambda url, headers, body=None: b"[1]"],
    ids=["unreachable", "not json", "wrong shape"],
)
def test_an_unusable_scryfall_answer_is_a_card_data_error_and_is_not_cached(cache_dir, fetch):
    with pytest.raises(CardDataError, match="Scryfall request for Sol Ring failed"):
        CardStore(cache_dir, fetch).get("Sol Ring")
    assert not cache_dir.exists()


def write_cache(cache_dir, content):
    cache_dir.mkdir()
    path = _cache_path(cache_dir, "Sol Ring")
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return path


@pytest.mark.parametrize(
    "content",
    ["{not json", b"\xff\xfe", "[1]", "{}", '{"found": true, "card": {}, "retrieved_at": "x"}', '{"found": false}'],
    ids=["corrupt", "not utf-8", "list", "empty object", "card without a name", "no retrieval date"],
)
def test_a_damaged_cache_record_is_a_card_data_error_naming_the_file(cache_dir, content):
    path = write_cache(cache_dir, content)
    with pytest.raises(CardDataError, match=f"card cache file {path} is unusable"):
        CardStore(cache_dir, SavedResponses([])).get("Sol Ring")


def test_a_cache_directory_that_cannot_be_written_is_a_card_data_error(tmp_path):
    blocker = tmp_path / "cache"
    blocker.write_text("a file, not a folder")
    fetch = SavedResponses([("cards/named", scryfall_card())])
    with pytest.raises(CardDataError, match="cannot be written"):
        CardStore(blocker, fetch).get("Sol Ring")


FIXTURES = Path(__file__).parent / "fixtures" / "scryfall"


def test_a_double_faced_card_keeps_both_faces():
    data = json.loads((FIXTURES / "esika-god-of-the-tree.json").read_text())
    card = CardData.from_scryfall(data)
    first, second = data["card_faces"]
    assert card.name == "Esika, God of the Tree // The Prismatic Bridge"
    assert card.type_line == "Legendary Creature — God // Legendary Enchantment"
    assert card.mana_cost == first["mana_cost"]
    assert card.oracle_text == first["oracle_text"] + "\n" + second["oracle_text"]
    assert card.image_uri == first["image_uris"]["normal"]
    assert card.color_identity == ("B", "G", "R", "U", "W")


def test_an_adventure_card_keeps_its_top_level_image():
    data = {
        "name": "Bonecrusher Giant // Stomp",
        "mana_cost": None,
        "cmc": 3,
        "type_line": "Creature — Giant // Instant — Adventure",
        "oracle_text": None,
        "color_identity": ["R"],
        "legalities": {"commander": "legal"},
        "card_faces": [
            {
                "name": "Bonecrusher Giant",
                "mana_cost": "{2}{R}",
                "type_line": "Creature — Giant",
                "oracle_text": "Whenever this creature becomes the target of a spell, it deals 2 damage to that spell's controller.",
            },
            {
                "name": "Stomp",
                "mana_cost": "{1}{R}",
                "type_line": "Instant — Adventure",
                "oracle_text": "Damage can't be prevented this turn. Stomp deals 2 damage to any target.",
            },
        ],
        "image_uris": {"normal": "https://example.test/bonecrusher.jpg"},
    }
    card = CardData.from_scryfall(data)
    assert card.mana_cost == "{2}{R}"
    assert card.image_uri == "https://example.test/bonecrusher.jpg"


def test_a_double_faced_card_reports_front_face_facts_and_all_mana_production():
    data = json.loads((FIXTURES / "esika-god-of-the-tree.json").read_text())
    card = CardData.from_scryfall(data)
    assert card.front_type_line == "Legendary Creature — God"
    assert card.front_mana_cost == "{1}{G}{G}"
    assert card.layout == "modal_dfc"
    assert card.produced_mana == ("B", "G", "R", "U", "W")
    assert not card.is_land


def test_a_land_reports_its_own_production():
    data = json.loads((FIXTURES / "boseiju-who-endures.json").read_text())
    card = CardData.from_scryfall(data)
    assert card.produced_mana == ("G",)
    assert card.layout == "normal"
    assert card.front_type_line == "Legendary Land"
    assert card.front_mana_cost == ""
    assert card.is_land


def test_a_partner_commander_reports_its_scryfall_layout():
    data = json.loads((FIXTURES / "thrasios-triton-hero.json").read_text())
    card = CardData.from_scryfall(data)
    assert card.layout == "normal"
    assert card.produced_mana == ()


def test_a_card_without_produced_mana_reports_an_empty_tuple():
    data = json.loads((FIXTURES / "folk-hero.json").read_text())
    card = CardData.from_scryfall(data)
    assert card.produced_mana == ()
    assert card.front_type_line == "Legendary Enchantment — Background"
    assert card.front_mana_cost == "{1}{W}"


def front_and_back(front, back):
    return {
        "name": f"{front['name']} // {back['name']}",
        "mana_cost": None,
        "cmc": 2,
        "type_line": f"{front['type_line']} // {back['type_line']}",
        "oracle_text": None,
        "color_identity": ["U"],
        "legalities": {"commander": "legal"},
        "layout": "modal_dfc",
        "card_faces": [front, back],
        "image_uris": {"normal": "https://example.test/face.jpg"},
    }


def test_a_land_on_the_back_of_a_modal_card_is_not_a_land():
    front = {"name": "Jwari Disruption", "mana_cost": "{U}", "type_line": "Instant", "oracle_text": "Counter target spell."}
    back = {"name": "Jwari Ruins", "mana_cost": "", "type_line": "Land", "oracle_text": "{T}: Add {C}.", "produced_mana": ["C"]}
    card = CardData.from_scryfall(front_and_back(front, back))
    assert not card.is_land
    assert card.front_type_line == "Instant"
    assert card.front_mana_cost == "{U}"
    assert "C" in card.produced_mana


def test_is_land_follows_the_words_before_the_dash():
    def card(type_line):
        return CardData(
            name="X", mana_cost="", cmc=0, type_line=type_line, oracle_text="",
            color_identity=(), legalities={}, image_uri=None, produced_mana=(),
            layout="normal", front_type_line=type_line, front_mana_cost="",
        )

    assert card("Land").is_land
    assert card("Legendary Land").is_land
    assert card("Land — Swamp Forest").is_land
    assert not card("Artifact Creature").is_land
    assert not card("Instant").is_land


@pytest.mark.parametrize(
    "layout, type_line, front, expected",
    [
        ("modal_dfc", "Sorcery // Land", "Sorcery", True),
        ("modal_dfc", "Sorcery // Land — Forest", "Sorcery", True),
        ("modal_dfc", "Sorcery // Instant", "Sorcery", False),
        ("modal_dfc", "Land // Sorcery", "Land", False),
        ("transform", "Creature — Human // Land", "Creature — Human", False),
        ("normal", "Artifact", "Artifact", False),
    ],
)
def test_back_is_land_only_for_a_modal_card_whose_back_face_is_a_land(layout, type_line, front, expected):
    data = card("X", type_line=type_line, front_type_line=front, layout=layout)

    assert data.back_is_land is expected
