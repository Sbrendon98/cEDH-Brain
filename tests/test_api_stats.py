"""The deck statistics endpoint: the deck report's own plain data, plus each card's type for grouping."""
import json

from cedh_brain.deckstats.report import deck_report
from tests.workspace_support import KINNAN_TEXT, Client, Net, start
from tests.test_api_decks import save


def served(api, deck_id, query=""):
    return api.get(f"/api/analysis/stats?deck={deck_id}{query}")


def test_the_stats_are_the_deck_reports_own_data_with_provenance(api, running):
    deck_id = save(api)
    status, stats = served(api, deck_id)
    assert status == 200
    library = json.loads(json.dumps(deck_report(KINNAN_TEXT, running.workspace.store, running.workspace.combo_cache, Net()).to_dict()))
    for key in library:
        assert stats[key] == library[key], key
    bar = stats["provenance"]
    assert bar["deck"]["deck_id"] == deck_id and bar["deck"]["version"] == 1
    assert "Card data from Scryfall" in bar["credits"]


def test_each_card_comes_with_its_type_line_for_grouping(api):
    deck_id = save(api)
    cards = {card["name"]: card for card in served(api, deck_id)[1]["cards"]}
    assert cards["Sol Ring"] == {
        "name": "Sol Ring", "board": "main", "quantity": 1, "found": True, "type_line": "Artifact", "mana_cost": "{1}",
    }
    assert cards["Kinnan, Bonder Prodigy"]["board"] == "commander"
    assert cards["Forest"]["type_line"] == "Basic Land — Forest" and cards["Forest"]["quantity"] == 2


def test_a_card_the_data_does_not_know_stays_unknown(api):
    token = api.post("/api/decks/preview", {"source": KINNAN_TEXT + "1 Totally Made Up Card\n"})[1]["token"]
    cards = {card["name"]: card for card in served(api, f"preview:{token}")[1]["cards"]}
    assert cards["Totally Made Up Card"] == {
        "name": "Totally Made Up Card", "board": "main", "quantity": 1, "found": False, "type_line": None, "mana_cost": None,
    }


def test_a_spellbook_failure_leaves_the_statistics_with_a_note(tmp_path, snapshot_file):
    running = start(tmp_path, Net(down=("spellbook",)), snapshot_file)
    try:
        api = Client(running.base)
        deck_id = save(api)
        status, stats = served(api, deck_id)
        assert status == 200 and stats["combos"] is None and "spellbook is down" in stats["combos_unavailable"]
        assert [p["part"] for p in stats["provenance"]["problems"]] == ["the deck's own combos"]
    finally:
        running.close()


def test_a_second_identical_request_is_answered_from_the_cache(api, running):
    deck_id = save(api)
    first = served(api, deck_id)[1]
    calls = len(running.net.calls)
    assert served(api, deck_id)[1] == first
    assert len(running.net.calls) == calls


def test_stats_need_a_deck_and_a_commander(api):
    assert api.get("/api/analysis/stats")[0] == 400
    assert api.get("/api/analysis/stats?deck=nope-1")[0] == 404
