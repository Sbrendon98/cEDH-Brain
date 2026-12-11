import email.message
import http.client
import json
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

from cedh_brain.cards.store import MIN_SECONDS_BETWEEN_REQUESTS, CardData, CardDataError, CardStore, _cache_path
from tests.helpers import card
from tests.scryfall_fakes import COLLECTION_SAMPLE, CollectionFetcher, scryfall_card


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


class FakeTime:
    """A clock and a wait that moves it, so no test sleeps for real."""

    def __init__(self):
        self.now = 1000.0
        self.waits = []

    def clock(self):
        return self.now

    def wait(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


def rate_limited(url, retry_after=None):
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(url, 429, "Too Many Requests", headers, None)


class Answers:
    """A fetcher that gives each request the next scripted answer: bytes, or an exception to raise."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, url, headers, body=None):
        self.calls.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def sol_ring_bytes():
    return json.dumps(scryfall_card()).encode()


def store_with(cache_dir, fetch, time_):
    return CardStore(cache_dir, fetch, wait=time_.wait, clock=time_.clock)


def test_a_first_rate_limit_waits_for_retry_after_and_retries_once(cache_dir):
    time_ = FakeTime()
    fetch = Answers(rate_limited("u", "51"), sol_ring_bytes())
    card = store_with(cache_dir, fetch, time_).get("Sol Ring")
    assert card.name == "Sol Ring"
    assert time_.waits == [51.0]
    assert len(fetch.calls) == 2


def test_a_rate_limit_without_retry_after_waits_sixty_seconds(cache_dir):
    time_ = FakeTime()
    fetch = Answers(rate_limited("u"), sol_ring_bytes())
    store_with(cache_dir, fetch, time_).get("Sol Ring")
    assert time_.waits == [60.0]


def test_a_rate_limit_asking_for_a_very_long_wait_is_capped_at_five_minutes(cache_dir):
    time_ = FakeTime()
    fetch = Answers(rate_limited("u", "100000"), sol_ring_bytes())
    store_with(cache_dir, fetch, time_).get("Sol Ring")
    assert time_.waits == [300.0]


def test_two_rate_limits_in_a_row_stop_with_the_seconds_to_wait_after_one_wait(cache_dir):
    time_ = FakeTime()
    fetch = Answers(rate_limited("u", "51"), rate_limited("u", "77"), sol_ring_bytes())
    with pytest.raises(CardDataError, match="Scryfall is rate-limiting requests; try again after 77 seconds") as raised:
        store_with(cache_dir, fetch, time_).get("Sol Ring")
    assert time_.waits == [51.0]
    assert len(fetch.calls) == 2
    assert isinstance(raised.value.__cause__, urllib.error.HTTPError)
    assert raised.value.__cause__.code == 429
    assert not cache_dir.exists()


def test_a_rate_limit_keeps_the_cards_already_cached(cache_dir):
    time_ = FakeTime()
    fetch = Answers(sol_ring_bytes(), rate_limited("u", "51"), rate_limited("u", "51"))
    store = store_with(cache_dir, fetch, time_)
    store.get("Sol Ring")
    with pytest.raises(CardDataError, match="rate-limiting"):
        store.get("Mana Crypt")
    assert CardStore(cache_dir, SavedResponses([])).get("Sol Ring").name == "Sol Ring"


def test_a_rate_limit_is_not_a_missing_card(cache_dir):
    time_ = FakeTime()
    fetch = Answers(rate_limited("u"), urllib.error.HTTPError("u", 404, "not found", None, None))
    assert store_with(cache_dir, fetch, time_).get("Nope") is None
    assert time_.waits == [60.0]


def test_requests_are_at_least_a_quarter_of_a_second_apart(cache_dir):
    assert MIN_SECONDS_BETWEEN_REQUESTS >= 0.25
    time_ = FakeTime()
    stamps = []

    def fetch(url, headers, body=None):
        stamps.append(time_.now)
        return sol_ring_bytes()

    store = store_with(cache_dir, fetch, time_)
    store.get("Sol Ring")
    store.get("Mana Crypt")
    store.get("Arcane Signet")
    assert stamps[1] - stamps[0] >= 0.25
    assert stamps[2] - stamps[1] >= 0.25


def test_the_first_request_does_not_wait(cache_dir):
    time_ = FakeTime()
    store_with(cache_dir, Answers(sol_ring_bytes()), time_).get("Sol Ring")
    assert time_.waits == []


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


# get_many: Scryfall's collection route, up to 75 cards per request

ESIKA_FULL = "Esika, God of the Tree // The Prismatic Bridge"
ESIKA_FRONT = "Esika, God of the Tree"
SAMPLE_NAMES = [
    "Sol Ring",
    "Kinnan, Bonder Prodigy",
    ESIKA_FULL,
    ESIKA_FRONT,
    "Boseiju, Who Endures",
    "Counterspell",
    "This Card Does Not Exist",
    "Faeburrow Elder",
]


class Saved:
    """Serves the saved collection response as it is, whatever was asked."""

    def __init__(self, payload=COLLECTION_SAMPLE):
        self.payload = payload
        self.calls = []

    def __call__(self, url, headers, body=None):
        self.calls.append((url, headers, body))
        return json.dumps(self.payload).encode() if not isinstance(self.payload, bytes) else self.payload


def sample_pool():
    return COLLECTION_SAMPLE["data"]


def numbered_cards(count):
    return [scryfall_card(f"Card {number:03d}") for number in range(count)]


def test_all_the_names_go_in_one_post_that_sends_front_faces_and_matches_results_back(cache_dir):
    fetch = Saved()
    found = CardStore(cache_dir, fetch).get_many(SAMPLE_NAMES)
    assert len(fetch.calls) == 1
    url, headers, body = fetch.calls[0]
    assert url == "https://api.scryfall.com/cards/collection"
    assert headers["Content-Type"] == "application/json"
    assert headers["User-Agent"].startswith("cedh-brain/")
    assert headers["Accept"] == "application/json"
    sent = [item["name"] for item in json.loads(body)["identifiers"]]
    assert all(set(item) == {"name"} for item in json.loads(body)["identifiers"])
    # Eight requested names, two of them the same card: seven distinct front faces.
    assert sent == [
        "Sol Ring",
        "Kinnan, Bonder Prodigy",
        ESIKA_FRONT,
        "Boseiju, Who Endures",
        "Counterspell",
        "This Card Does Not Exist",
        "Faeburrow Elder",
    ]
    assert list(found) == SAMPLE_NAMES
    assert found["Sol Ring"].name == "Sol Ring"
    assert found["Faeburrow Elder"].name == "Faeburrow Elder"
    assert found["This Card Does Not Exist"] is None


def test_a_double_faced_card_asked_by_full_name_and_by_front_face_is_the_same_card(cache_dir):
    found = CardStore(cache_dir, Saved()).get_many([ESIKA_FULL, ESIKA_FRONT])
    assert found[ESIKA_FULL] is not None
    assert found[ESIKA_FULL].name == ESIKA_FULL
    assert found[ESIKA_FRONT] == found[ESIKA_FULL]


def test_the_front_face_is_matched_without_regard_to_case(cache_dir):
    fetch = CollectionFetcher(sample_pool())
    found = CardStore(cache_dir, fetch).get_many(["sol RING", "ESIKA, god of the tree // the prismatic bridge"])
    assert found["sol RING"].name == "Sol Ring"
    assert found["ESIKA, god of the tree // the prismatic bridge"].name == ESIKA_FULL


def test_a_card_scryfall_does_not_know_is_cached_as_not_found(cache_dir):
    fetch = Saved()
    store = CardStore(cache_dir, fetch)
    assert store.get_many(["This Card Does Not Exist"]) == {"This Card Does Not Exist": None}
    record = json.loads(_cache_path(cache_dir, "This Card Does Not Exist").read_text())
    assert record["found"] is False and record["card"] is None and record["retrieved_at"]
    assert record["name"] == "This Card Does Not Exist"
    assert store.get_many(["This Card Does Not Exist"]) == {"This Card Does Not Exist": None}
    assert store.get("This Card Does Not Exist") is None
    assert len(fetch.calls) == 1


def test_a_warm_cache_makes_no_request_and_get_is_a_cache_hit_afterwards(cache_dir):
    fetch = Saved()
    CardStore(cache_dir, fetch).get_many(SAMPLE_NAMES)
    again = Saved(b"unused")
    fresh = CardStore(cache_dir, again)
    found = fresh.get_many(SAMPLE_NAMES)
    assert again.calls == []
    assert found["Counterspell"].name == "Counterspell"
    assert fresh.get("Counterspell") == found["Counterspell"]
    assert fresh.get(ESIKA_FULL).name == ESIKA_FULL
    assert fresh.retrieved_at("Sol Ring")
    assert again.calls == []


def test_get_after_get_many_makes_no_request(cache_dir):
    fetch = Saved()
    store = CardStore(cache_dir, fetch)
    store.get_many(["Sol Ring"])
    assert store.get("Sol Ring").name == "Sol Ring"
    assert len(fetch.calls) == 1


def test_a_partly_warm_cache_requests_only_the_missing_names(cache_dir):
    CardStore(cache_dir, CollectionFetcher(sample_pool())).get_many(["Sol Ring", "Counterspell"])
    fetch = CollectionFetcher(sample_pool())
    found = CardStore(cache_dir, fetch).get_many(["Sol Ring", "Counterspell", "Boseiju, Who Endures", "Nope"])
    assert len(fetch.calls) == 1
    assert fetch.sent() == ["Boseiju, Who Endures", "Nope"]
    assert found["Sol Ring"].name == "Sol Ring"
    assert found["Boseiju, Who Endures"].name == "Boseiju, Who Endures"
    assert found["Nope"] is None


def test_repeated_and_no_names_ask_once_and_nothing(cache_dir):
    fetch = CollectionFetcher(sample_pool())
    store = CardStore(cache_dir, fetch)
    assert store.get_many([]) == {}
    assert store.get_many(iter(["Sol Ring", "Sol Ring", "Sol Ring"])) == {"Sol Ring": store.get("Sol Ring")}
    assert fetch.sent() == ["Sol Ring"]
    assert len(fetch.calls) == 1


def test_seventy_six_names_make_two_posts_of_seventy_five_and_one(cache_dir):
    cards = numbered_cards(76)
    fetch = CollectionFetcher(cards)
    names = [card["name"] for card in cards]
    found = CardStore(cache_dir, fetch).get_many(names)
    assert [len(fetch.sent(call)) for call in range(len(fetch.calls))] == [75, 1]
    assert fetch.sent(0) == names[:75] and fetch.sent(1) == names[75:]
    assert [found[name].name for name in names] == names


def test_seventy_five_names_are_one_post(cache_dir):
    cards = numbered_cards(75)
    fetch = CollectionFetcher(cards)
    CardStore(cache_dir, fetch).get_many([card["name"] for card in cards])
    assert len(fetch.calls) == 1


def test_two_names_with_one_front_face_count_once_toward_the_limit(cache_dir):
    cards = numbered_cards(75)
    fetch = CollectionFetcher(cards)
    names = [card["name"] for card in cards] + [cards[0]["name"] + " // Back"]
    found = CardStore(cache_dir, fetch).get_many(names)
    assert len(fetch.calls) == 1
    assert found[names[-1]].name == "Card 000"


def test_results_are_matched_back_when_the_response_order_differs(cache_dir):
    fetch = CollectionFetcher(sample_pool(), reverse=True)
    names = ["Sol Ring", "Kinnan, Bonder Prodigy", "Counterspell", "Faeburrow Elder"]
    found = CardStore(cache_dir, fetch).get_many(names)
    assert {name: found[name].name for name in names} == {name: name for name in names}
    assert list(found) == names


def test_the_saved_response_in_a_shuffled_order_still_matches(cache_dir):
    shuffled = dict(COLLECTION_SAMPLE, data=COLLECTION_SAMPLE["data"][::-1])
    found = CardStore(cache_dir, Saved(shuffled)).get_many(SAMPLE_NAMES)
    assert found["Sol Ring"].name == "Sol Ring"
    assert found[ESIKA_FRONT].name == ESIKA_FULL
    assert found["Faeburrow Elder"].name == "Faeburrow Elder"


class BulkAndSingle:
    """Answers the collection POST from one payload and each single-route GET by name: a card, a status, or an error."""

    def __init__(self, bulk, single):
        self.bulk = bulk
        self.single = single
        self.calls = []

    def __call__(self, url, headers, body=None):
        self.calls.append(url)
        if body is not None:
            return json.dumps(self.bulk).encode()
        answer = self.single[urllib.parse.unquote(url.split("exact=")[1])]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            raise urllib.error.HTTPError(url, answer, "refused", None, None)
        return json.dumps(answer).encode()


SOL_RING_ONLY = {"object": "list", "not_found": [], "data": [scryfall_card("Sol Ring")]}


def test_a_name_in_neither_list_is_asked_on_the_single_route_and_a_404_is_cached_as_not_found(cache_dir):
    fetch = BulkAndSingle(SOL_RING_ONLY, {"Mana Crypt": 404})
    store = CardStore(cache_dir, fetch)
    found = store.get_many(["Sol Ring", "Mana Crypt"])
    assert found["Sol Ring"].name == "Sol Ring" and found["Mana Crypt"] is None
    assert len(fetch.calls) == 2
    assert fetch.calls[1] == "https://api.scryfall.com/cards/named?exact=Mana%20Crypt"
    record = json.loads(_cache_path(cache_dir, "Mana Crypt").read_text())
    assert record["found"] is False and record["card"] is None and record["retrieved_at"]
    assert store.get_many(["Sol Ring", "Mana Crypt"]) == found
    assert store.get("Mana Crypt") is None
    assert CardStore(cache_dir, BulkAndSingle({}, {})).get("Sol Ring").name == "Sol Ring"
    assert len(fetch.calls) == 2


def test_a_name_in_neither_list_that_the_single_route_finds_is_cached_as_found(cache_dir):
    fetch = BulkAndSingle(SOL_RING_ONLY, {"Séance": scryfall_card("Seance")})
    store = CardStore(cache_dir, fetch)
    found = store.get_many(["Sol Ring", "Séance"])
    assert found["Séance"].name == "Seance"
    record = json.loads(_cache_path(cache_dir, "Séance").read_text())
    assert record["found"] is True and record["name"] == "Séance"
    assert store.get("Séance").name == "Seance"
    assert len(fetch.calls) == 2


def test_names_the_bulk_answer_covers_cost_no_single_request(cache_dir):
    bulk = {"object": "list", "not_found": [{"name": "Nope"}], "data": [scryfall_card("Sol Ring")]}
    fetch = BulkAndSingle(bulk, {})
    found = CardStore(cache_dir, fetch).get_many(["Sol Ring", "Nope"])
    assert found["Nope"] is None
    assert len(fetch.calls) == 1


def test_a_rate_limit_on_the_fallback_request_waits_retry_after_once_and_says_so(cache_dir):
    time_ = FakeTime()
    notes = []
    fetch = Answers(json.dumps(SOL_RING_ONLY).encode(), rate_limited("u", "51"), json.dumps(scryfall_card("Mana Crypt")).encode())
    store = CardStore(cache_dir, fetch, wait=time_.wait, clock=time_.clock, notify=notes.append)
    found = store.get_many(["Sol Ring", "Mana Crypt"])
    assert found["Mana Crypt"].name == "Mana Crypt"
    assert 51.0 in time_.waits and len(fetch.calls) == 3
    assert notes == ["Scryfall asked us to wait 51 seconds; waiting"]


def test_two_rate_limits_on_the_fallback_stop_but_keep_what_the_bulk_answer_gave(cache_dir):
    time_ = FakeTime()
    fetch = Answers(json.dumps(SOL_RING_ONLY).encode(), rate_limited("u", "51"), rate_limited("u", "77"))
    store = CardStore(cache_dir, fetch, wait=time_.wait, clock=time_.clock, notify=lambda message: None)
    with pytest.raises(CardDataError, match="try again after 77 seconds"):
        store.get_many(["Sol Ring", "Mana Crypt"])
    assert CardStore(cache_dir, Answers()).get("Sol Ring").name == "Sol Ring"
    assert not _cache_path(cache_dir, "Mana Crypt").exists()


def test_a_failed_fallback_request_is_a_card_data_error_naming_the_card(cache_dir):
    fetch = BulkAndSingle(SOL_RING_ONLY, {"Mana Crypt": 500})
    with pytest.raises(CardDataError, match="Scryfall request for Mana Crypt failed"):
        CardStore(cache_dir, fetch).get_many(["Sol Ring", "Mana Crypt"])


def test_a_rate_limit_wait_is_announced_on_stderr_by_default(cache_dir, capsys):
    time_ = FakeTime()
    fetch = Answers(rate_limited("u", "51"), sol_ring_bytes())
    store_with(cache_dir, fetch, time_).get("Sol Ring")
    assert capsys.readouterr().err == "Scryfall asked us to wait 51 seconds; waiting\n"


def test_a_rate_limit_wait_is_announced_before_it_starts(cache_dir):
    time_ = FakeTime()
    events = []
    fetch = Answers(rate_limited("u", "51"), sol_ring_bytes())

    def wait(seconds):
        events.append(("wait", seconds))
        time_.wait(seconds)

    store = CardStore(cache_dir, fetch, wait=wait, clock=time_.clock, notify=lambda message: events.append(("note", message)))
    store.get("Sol Ring")
    assert events == [("note", "Scryfall asked us to wait 51 seconds; waiting"), ("wait", 51.0)]


def test_a_cache_file_is_written_whole_or_not_at_all(cache_dir, monkeypatch):
    real = Path.write_text

    def half(self, data, *args, **kwargs):
        real(self, data[: len(data) // 2], *args, **kwargs)
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_text", half)
    with pytest.raises(CardDataError, match="cannot be written"):
        CardStore(cache_dir, SavedResponses([("cards/named", scryfall_card())])).get("Sol Ring")
    assert list(cache_dir.iterdir()) == []


def test_a_cache_file_that_cannot_be_moved_into_place_leaves_nothing_behind(cache_dir, monkeypatch):
    def refuse(self, target):
        raise OSError("cross-device")

    monkeypatch.setattr(Path, "replace", refuse)
    with pytest.raises(CardDataError, match="cannot be written"):
        CardStore(cache_dir, SavedResponses([("cards/named", scryfall_card())])).get("Sol Ring")
    assert list(cache_dir.iterdir()) == []


def test_a_saved_card_is_one_file_with_no_temporary_left(cache_dir):
    CardStore(cache_dir, SavedResponses([("cards/named", scryfall_card())])).get("Sol Ring")
    assert [file.name for file in cache_dir.iterdir()] == [_cache_path(cache_dir, "Sol Ring").name]


@pytest.mark.parametrize(
    "content",
    ["{not json", b"\xff\xfe", "[1]", "{}", '{"found": true, "card": {}, "retrieved_at": "x"}', '{"found": false}'],
    ids=["corrupt", "not utf-8", "list", "empty object", "card without a name", "no retrieval date"],
)
def test_a_damaged_cache_record_is_a_miss_that_a_fresh_fetch_replaces(cache_dir, content):
    path = write_cache(cache_dir, content)
    fetch = SavedResponses([("cards/named", scryfall_card())])
    assert CardStore(cache_dir, fetch).get("Sol Ring").name == "Sol Ring"
    assert len(fetch.calls) == 1
    assert json.loads(path.read_text())["found"] is True
    assert CardStore(cache_dir, SavedResponses([])).get("Sol Ring").name == "Sol Ring"


def test_a_damaged_cache_record_is_replaced_by_get_many_too(cache_dir):
    path = write_cache(cache_dir, "{not json")
    found = CardStore(cache_dir, CollectionFetcher([scryfall_card()])).get_many(["Sol Ring"])
    assert found["Sol Ring"].name == "Sol Ring"
    assert json.loads(path.read_text())["found"] is True


def test_a_damaged_record_has_no_retrieval_date(cache_dir):
    write_cache(cache_dir, "{not json")
    assert CardStore(cache_dir, SavedResponses([])).retrieved_at("Sol Ring") is None


@pytest.mark.parametrize("method", ["get", "get_many"])
def test_a_truncated_scryfall_response_is_a_card_data_error_that_keeps_its_cause(cache_dir, method):
    def truncated(url, headers, body=None):
        raise http.client.IncompleteRead(b"{")

    store = CardStore(cache_dir, truncated)
    with pytest.raises(CardDataError, match="Scryfall request for Sol Ring failed") as raised:
        store.get("Sol Ring") if method == "get" else store.get_many(["Sol Ring"])
    assert isinstance(raised.value.__cause__, http.client.IncompleteRead)
    assert not cache_dir.exists()


@pytest.mark.parametrize(
    "payload",
    [
        b"<html>",
        b"[1]",
        {},
        {"data": []},
        {"not_found": []},
        {"data": {}, "not_found": []},
        {"data": [], "not_found": {}},
        {"data": [{"object": "card"}], "not_found": [{"name": "Mana Crypt"}]},
        {"data": [scryfall_card("Sol Ring")], "not_found": [{"nom": "Mana Crypt"}]},
        {"data": [scryfall_card("Sol Ring"), 7], "not_found": [{"name": "Mana Crypt"}]},
    ],
    ids=["not json", "a list", "empty", "no not_found", "no data", "data not a list", "not_found not a list", "card without a name", "not_found without a name", "card not an object"],
)
def test_an_answer_of_the_wrong_shape_is_a_card_data_error_and_caches_nothing(cache_dir, payload):
    with pytest.raises(CardDataError, match="Scryfall request for 2 cards failed"):
        CardStore(cache_dir, Saved(payload)).get_many(["Sol Ring", "Mana Crypt"])
    assert not cache_dir.exists()


def test_an_unreachable_scryfall_is_a_card_data_error_that_keeps_its_cause(cache_dir):
    with pytest.raises(CardDataError, match="Scryfall request for Sol Ring failed") as raised:
        CardStore(cache_dir, offline).get_many(["Sol Ring"])
    assert isinstance(raised.value.__cause__, urllib.error.URLError)
    assert not cache_dir.exists()


def test_a_cache_directory_that_cannot_be_written_is_a_card_data_error_for_get_many(tmp_path):
    blocker = tmp_path / "cache"
    blocker.write_text("a file, not a directory")
    with pytest.raises(CardDataError, match="cannot be written"):
        CardStore(blocker, CollectionFetcher(sample_pool())).get_many(["Sol Ring"])


def collection_bytes(*names):
    return json.dumps({"object": "list", "not_found": [], "data": [scryfall_card(name) for name in names]}).encode()


def test_a_rate_limit_on_the_post_waits_retry_after_once_and_retries_the_same_body(cache_dir):
    time_ = FakeTime()
    bodies = []

    def fetch(url, headers, body=None):
        bodies.append(body)
        if len(bodies) == 1:
            raise rate_limited(url, "51")
        return collection_bytes("Sol Ring")

    found = store_with(cache_dir, fetch, time_).get_many(["Sol Ring"])
    assert found["Sol Ring"].name == "Sol Ring"
    assert time_.waits == [51.0]
    assert len(bodies) == 2 and bodies[0] == bodies[1] and bodies[0] is not None


def test_two_rate_limits_on_the_post_stop_with_the_seconds_to_wait_and_cache_nothing(cache_dir):
    time_ = FakeTime()
    fetch = Answers(rate_limited("u", "51"), rate_limited("u", "77"), collection_bytes("Sol Ring"))
    with pytest.raises(CardDataError, match="Scryfall is rate-limiting requests; try again after 77 seconds") as raised:
        store_with(cache_dir, fetch, time_).get_many(["Sol Ring"])
    assert time_.waits == [51.0]
    assert len(fetch.calls) == 2
    assert raised.value.__cause__.code == 429
    assert not cache_dir.exists()


def test_a_rate_limit_in_a_later_chunk_keeps_the_chunks_already_cached(cache_dir):
    time_ = FakeTime()
    cards = numbered_cards(76)
    names = [card["name"] for card in cards]
    inner = CollectionFetcher(cards)

    def fetch(url, headers, body=None):
        if inner.calls:
            raise rate_limited(url)
        return inner(url, headers, body)

    with pytest.raises(CardDataError, match="rate-limiting"):
        store_with(cache_dir, fetch, time_).get_many(names)
    warm = CardStore(cache_dir, Answers())
    assert [warm.get(name).name for name in names[:75]] == names[:75]
    assert not _cache_path(cache_dir, names[75]).exists()


def test_chunks_are_at_least_a_quarter_of_a_second_apart(cache_dir):
    time_ = FakeTime()
    cards = numbered_cards(151)
    stamps = []
    inner = CollectionFetcher(cards)

    def fetch(url, headers, body=None):
        stamps.append(time_.now)
        return inner(url, headers, body)

    store_with(cache_dir, fetch, time_).get_many([card["name"] for card in cards])
    assert len(stamps) == 3
    assert stamps[1] - stamps[0] >= 0.25 and stamps[2] - stamps[1] >= 0.25


def test_the_single_route_is_still_get_named_and_has_no_body(cache_dir):
    seen = []

    def fetch(url, headers, body=None):
        seen.append((url, body))
        return json.dumps(scryfall_card()).encode()

    CardStore(cache_dir, fetch).get("Sol Ring")
    assert seen == [("https://api.scryfall.com/cards/named?exact=Sol%20Ring", None)]


def test_a_card_without_a_mana_value_has_zero():
    assert CardData.from_scryfall({"name": "Mystery"}).cmc == 0


def test_a_gap_of_exactly_the_minimum_does_not_wait_and_a_shorter_one_waits_the_rest(cache_dir):
    time_ = FakeTime()
    store = store_with(cache_dir, Answers(*[sol_ring_bytes()] * 3), time_)
    store.get("A")
    time_.now += MIN_SECONDS_BETWEEN_REQUESTS
    store.get("B")
    assert time_.waits == []
    time_.now += MIN_SECONDS_BETWEEN_REQUESTS / 2
    store.get("C")
    assert time_.waits == [MIN_SECONDS_BETWEEN_REQUESTS / 2]


@pytest.mark.parametrize("retry_after, expected", [("0", 0.0), ("0.5", 0.5)])
def test_a_short_retry_after_is_waited_as_asked(cache_dir, retry_after, expected):
    time_ = FakeTime()
    fetch = Answers(rate_limited("u", retry_after), sol_ring_bytes())
    store_with(cache_dir, fetch, time_).get("Sol Ring")
    assert time_.waits[0] == expected
    assert len(fetch.calls) == 2


def test_refreshing_a_card_that_was_never_cached_just_fetches_it(cache_dir):
    fetch = SavedResponses([("cards/named", scryfall_card())])
    store = CardStore(cache_dir, fetch)
    store.refresh("Sol Ring")
    assert len(fetch.calls) == 1
    assert store.get("Sol Ring").name == "Sol Ring"
    assert len(fetch.calls) == 1


def test_a_single_faced_card_keeps_its_oracle_text(cache_dir):
    fetch = SavedResponses([("cards/named", {**scryfall_card(), "oracle_text": "{T}: Add two colorless."})])
    card = CardStore(cache_dir, fetch).get("Sol Ring")
    assert card.oracle_text == "{T}: Add two colorless."


def test_known_names_reads_an_existing_cache_and_an_absent_one_is_empty(cache_dir):
    store = CardStore(cache_dir, SavedResponses([("Sol", scryfall_card()), ("Fire", scryfall_card("Fire // Ice"))]))
    store.get("Sol Ring")
    store.get("Fire // Ice")
    assert CardStore(cache_dir, SavedResponses([])).known_names() == ["Fire", "Sol Ring"]
    assert CardStore(cache_dir.parent / "missing", SavedResponses([])).known_names() == []


def test_known_names_skips_damaged_and_not_found_records(cache_dir):
    store = CardStore(cache_dir, SavedResponses([("cards/named", scryfall_card()), ("cards/named", 404)]))
    store.get("Sol Ring")
    store.get("Vanisher")
    (cache_dir / "broken.json").write_text("{not json")
    names = CardStore(cache_dir, SavedResponses([])).known_names()
    assert names == ["Sol Ring"]


def test_a_card_is_saved_into_a_cache_folder_that_already_exists(cache_dir):
    cache_dir.mkdir()
    fetch = SavedResponses([("cards/named", scryfall_card())])
    card = CardStore(cache_dir, fetch).get("Sol Ring")
    assert card.name == "Sol Ring"
    assert len(list(cache_dir.glob("*.json"))) == 1


def test_a_card_store_creates_its_cache_folder_on_first_save(tmp_path):
    deep = tmp_path / "data" / "cards"
    fetch = SavedResponses([("cards/named", scryfall_card())])
    card = CardStore(deep, fetch).get("Sol Ring")
    assert card.name == "Sol Ring"
    assert len(list(deep.glob("*.json"))) == 1


def test_the_scryfall_page_uri_is_kept_when_the_record_has_one(cache_dir):
    payload = scryfall_card()
    payload["scryfall_uri"] = "https://scryfall.test/card/sol-ring"
    card = CardStore(cache_dir, SavedResponses([("cards/named", payload)])).get("Sol Ring")
    assert card.scryfall_uri == "https://scryfall.test/card/sol-ring"


def test_a_record_without_a_page_uri_reads_as_none(cache_dir):
    card = CardStore(cache_dir, SavedResponses([("cards/named", scryfall_card())])).get("Sol Ring")
    assert card.scryfall_uri is None
