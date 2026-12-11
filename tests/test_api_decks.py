"""The deck, edit, version and suggestion endpoints of the local API, against a server on a free port."""
import pytest

from tests.workspace_support import KINNAN_TEXT, PAIR_TEXT


def save(api, text=KINNAN_TEXT, name="My Kinnan"):
    status, deck = api.post("/api/decks", {"source": text, "name": name})
    assert status == 201, deck
    return deck["deck_id"]


def names(deck_detail):
    return [card["name"] for card in deck_detail["version"]["deck"]["cards"]]


# --- listing, creating, previewing ----------------------------------------------------------

def test_no_saved_decks_gives_an_empty_list(api):
    assert api.get("/api/decks") == (200, {"decks": [], "damaged": []})


def test_a_deck_pasted_as_text_is_saved_as_version_one(api):
    status, deck = api.post("/api/decks", {"source": KINNAN_TEXT, "name": "My Kinnan"})
    assert status == 201
    assert (deck["deck_id"], deck["number"], deck["note"]) == ("my-kinnan-1", 1, "created")
    assert deck["legal"] is False and deck["warnings"], "a seven-card deck is saved with its warnings"
    listing = api.get("/api/decks")[1]["decks"]
    assert [(item["id"], item["name"], item["commanders"], item["latest_version"]) for item in listing] == [
        ("my-kinnan-1", "My Kinnan", "Kinnan, Bonder Prodigy", 1)
    ]


def test_a_pair_deck_is_listed_under_both_commanders(api):
    save(api, PAIR_TEXT, "Pair")
    assert api.get("/api/decks")[1]["decks"][0]["commanders"] == "Thrasios, Triton Hero / Tymna the Weaver"


def test_a_preview_is_read_only_and_saves_nothing(api, running):
    status, preview = api.post("/api/decks/preview", {"source": KINNAN_TEXT})
    assert status == 200
    assert preview["token"] and preview["name"] == "Kinnan, Bonder Prodigy"
    assert [card["name"] for card in preview["deck"]["cards"]] == ["Mana Vault", "Sol Ring", "Forest", "Island"]
    assert api.get("/api/decks")[1]["decks"] == []
    assert not (running.data_dir / "decks").exists()


def test_the_same_text_gives_the_same_preview_token(api):
    first = api.post("/api/decks/preview", {"source": KINNAN_TEXT})[1]["token"]
    assert api.post("/api/decks/preview", {"source": KINNAN_TEXT})[1]["token"] == first
    assert api.post("/api/decks/preview", {"source": PAIR_TEXT})[1]["token"] != first


@pytest.mark.parametrize(
    "body, status, error",
    [
        ({}, 400, "bad input"),
        ({"source": "   "}, 400, "bad input"),
        ({"source": 5}, 400, "bad input"),
        ({"source": "https://example.com/deck/1"}, 422, "unloadable deck"),
    ],
)
def test_a_source_that_cannot_be_read_says_why(api, body, status, error):
    got, payload = api.post("/api/decks/preview", body)
    assert (got, payload["error"]) == (status, error)
    assert payload["detail"]


def test_a_blank_paste_is_unloadable_not_an_empty_deck(api):
    status, payload = api.post("/api/decks/preview", {"source": "\n// Main\n"})
    assert (status, payload["error"]) == (422, "unloadable deck")
    assert "no cards" in payload["detail"]


def test_saving_needs_a_name_and_exactly_one_source(api):
    assert api.post("/api/decks", {"source": KINNAN_TEXT, "name": " "})[0] == 400
    assert api.post("/api/decks", {"name": "x"})[0] == 400
    token = api.post("/api/decks/preview", {"source": KINNAN_TEXT})[1]["token"]
    assert api.post("/api/decks", {"source": KINNAN_TEXT, "copy_of": {"token": token}, "name": "x"})[0] == 400


def test_a_preview_becomes_the_owners_deck_by_copying_it(api):
    token = api.post("/api/decks/preview", {"source": KINNAN_TEXT})[1]["token"]
    status, deck = api.post("/api/decks", {"copy_of": {"token": token}, "name": "From preview"})
    assert (status, deck["deck_id"], deck["number"]) == (201, "from-preview-1", 1)
    assert api.post("/api/decks", {"copy_of": {"token": "nope"}, "name": "x"})[0] == 404


# --- reading a deck and its versions -------------------------------------------------------

def test_a_deck_is_read_at_its_latest_or_a_named_version(api):
    deck_id = save(api)
    api.post(f"/api/decks/{deck_id}/edit", {"operation": {"kind": "remove", "name": "Mana Vault"}, "base_version": 1})
    latest = api.get(f"/api/decks/{deck_id}")[1]
    first = api.get(f"/api/decks/{deck_id}?version=1")[1]
    assert latest["version"]["number"] == 2 and "Mana Vault" not in names(latest)
    assert first["version"]["number"] == 1 and "Mana Vault" in names(first)
    assert latest["deck"]["name"] == "My Kinnan"


def test_an_unknown_deck_or_version_is_404_and_a_bad_version_400(api):
    deck_id = save(api)
    assert api.get("/api/decks/nope-1")[0] == 404
    assert api.get(f"/api/decks/{deck_id}?version=9")[0] == 404
    assert api.get(f"/api/decks/{deck_id}?version=two")[0] == 400
    assert api.get(f"/api/decks/{deck_id}?version=0")[0] == 400


def test_an_unsaved_preview_cannot_be_edited_or_renamed(api):
    token = api.post("/api/decks/preview", {"source": KINNAN_TEXT})[1]["token"]
    operation = {"kind": "remove", "name": "Sol Ring"}
    assert api.post(f"/api/decks/preview:{token}/edit", {"operation": operation, "base_version": 1})[0] == 404
    assert api.post(f"/api/decks/preview:{token}/rename", {"name": "x"})[0] == 404
    assert api.get("/api/decks")[1]["decks"] == []


def test_a_deck_id_cannot_walk_out_of_the_decks_folder(api, running):
    save(api)
    for path in ("/api/decks/..%2F..%2Fsecrets", "/api/decks/%2e%2e", "/api/decks/..%2Fsuggestions/versions"):
        assert api.get(path)[0] == 404


def test_the_version_list_shows_each_change(api):
    deck_id = save(api)
    api.post(f"/api/decks/{deck_id}/edit", {"operation": {"kind": "add", "name": "Counterspell"}, "base_version": 1})
    versions = api.get(f"/api/decks/{deck_id}/versions")[1]["versions"]
    assert [(item["number"], item["note"]) for item in versions] == [(1, "created"), (2, "added Counterspell")]
    assert versions[1]["change"]["added"] == [{"name": "Counterspell", "board": "main", "quantity": 1}]
    assert api.get("/api/decks/nope-1/versions")[0] == 404


# --- edits --------------------------------------------------------------------------------

def test_an_edit_saves_a_new_version_and_warns_without_blocking(api):
    deck_id = save(api)
    status, saved = api.post(
        f"/api/decks/{deck_id}/edit",
        {"operation": {"kind": "add", "name": "Counterspell"}, "base_version": 1, "note": "more blue"},
    )
    assert (status, saved["number"], saved["note"]) == (200, 2, "more blue")
    assert saved["legal"] is False
    assert "Counterspell" in names(api.get(f"/api/decks/{deck_id}")[1])


def test_each_edit_kind_works(api):
    deck_id = save(api)
    edits = [
        {"kind": "add", "name": "Counterspell", "quantity": 1},
        {"kind": "remove", "name": "Mana Vault"},
        {"kind": "swap", "out": "Counterspell", "in": "Brainstorm"},
        {"kind": "set_quantity", "name": "Forest", "quantity": 3},
        {"kind": "move_to_board", "name": "Island", "board": "Considering"},
    ]
    for number, operation in enumerate(edits, 1):
        status, saved = api.post(f"/api/decks/{deck_id}/edit", {"operation": operation, "base_version": number})
        assert (status, saved["number"]) == (200, number + 1), saved
    final = api.get(f"/api/decks/{deck_id}")[1]["version"]["deck"]
    assert [(card["name"], card["quantity"]) for card in final["cards"]] == [
        ("Sol Ring", 1), ("Forest", 3), ("Brainstorm", 1)
    ]
    assert final["extra_boards"]["Considering"][0]["name"] == "Island"


def test_an_edit_on_a_stale_base_version_is_409_and_saves_nothing(api):
    deck_id = save(api)
    api.post(f"/api/decks/{deck_id}/edit", {"operation": {"kind": "remove", "name": "Mana Vault"}, "base_version": 1})
    status, payload = api.post(
        f"/api/decks/{deck_id}/edit", {"operation": {"kind": "remove", "name": "Sol Ring"}, "base_version": 1}
    )
    assert (status, payload["error"]) == (409, "conflict")
    assert "version 1" in payload["detail"]
    assert api.get(f"/api/decks/{deck_id}/versions")[1]["versions"][-1]["number"] == 2


@pytest.mark.parametrize(
    "operation",
    [
        {"kind": "remove", "name": "Black Lotus"},
        {"kind": "add", "name": ""},
        {"kind": "fly"},
        {"kind": "set_quantity", "name": "Forest", "quantity": 0},
        {"kind": "swap", "out": "Sol Ring"},
        "remove",
    ],
)
def test_an_edit_the_deck_cannot_take_is_400_and_names_the_card(api, operation):
    deck_id = save(api)
    status, payload = api.post(f"/api/decks/{deck_id}/edit", {"operation": operation, "base_version": 1})
    assert (status, payload["error"]) == (400, "bad input")
    assert payload["detail"]
    assert len(api.get(f"/api/decks/{deck_id}/versions")[1]["versions"]) == 1


def test_a_second_copy_is_applied_with_a_warning_never_blocked(api):
    deck_id = save(api)
    status, saved = api.post(f"/api/decks/{deck_id}/edit", {"operation": {"kind": "add", "name": "Sol Ring"}, "base_version": 1})
    assert status == 200 and saved["legal"] is False
    assert ("copies", "Sol Ring") in [(w["kind"], w["card"]) for w in saved["warnings"]]
    cards = api.get(f"/api/decks/{deck_id}")[1]["version"]["deck"]["cards"]
    assert [card["quantity"] for card in cards if card["name"] == "Sol Ring"] == [2]


def test_an_edit_needs_a_whole_base_version_and_a_known_deck(api):
    deck_id = save(api)
    operation = {"kind": "remove", "name": "Sol Ring"}
    assert api.post(f"/api/decks/{deck_id}/edit", {"operation": operation})[0] == 400
    assert api.post(f"/api/decks/{deck_id}/edit", {"operation": operation, "base_version": "1"})[0] == 400
    assert api.post("/api/decks/nope-1/edit", {"operation": operation, "base_version": 1})[0] == 404


def test_the_working_copy_is_saved_as_the_next_version(api):
    deck_id = save(api)
    working = api.get(f"/api/decks/{deck_id}")[1]["version"]["deck"]
    working["cards"] = [card for card in working["cards"] if card["name"] != "Sol Ring"]
    status, saved = api.post(
        f"/api/decks/{deck_id}/versions", {"deck": working, "base_version": 1, "note": "dropped the ring"}
    )
    assert (status, saved["number"], saved["note"]) == (201, 2, "dropped the ring")
    assert "Sol Ring" not in names(api.get(f"/api/decks/{deck_id}")[1])
    assert api.post(f"/api/decks/{deck_id}/versions", {"deck": working, "base_version": 1, "note": "again"})[0] == 409
    assert api.post(f"/api/decks/{deck_id}/versions", {"deck": working, "base_version": 2, "note": " "})[0] == 400
    assert api.post(f"/api/decks/{deck_id}/versions", {"deck": [], "base_version": 2, "note": "x"})[0] == 400
    assert api.post(f"/api/decks/{deck_id}/versions", {"deck": {"cards": 5}, "base_version": 2, "note": "x"})[0] == 400


def test_an_edit_can_be_previewed_with_its_warnings_and_nothing_is_saved(api):
    deck_id = save(api)
    working = api.get(f"/api/decks/{deck_id}")[1]["version"]["deck"]
    status, result = api.post("/api/edit-preview", {"deck": working, "operation": {"kind": "add", "name": "Counterspell"}})
    assert status == 200
    assert "Counterspell" in [card["name"] for card in result["deck"]["cards"]]
    assert result["legal"] is False and result["warnings"]
    assert len(api.get(f"/api/decks/{deck_id}/versions")[1]["versions"]) == 1
    assert api.post("/api/edit-preview", {"deck": working, "operation": {"kind": "remove", "name": "Nope"}})[0] == 400


# --- revert, rename, delete, copy -----------------------------------------------------------

def test_reverting_is_a_new_version_with_the_old_cards(api):
    deck_id = save(api)
    api.post(f"/api/decks/{deck_id}/edit", {"operation": {"kind": "remove", "name": "Mana Vault"}, "base_version": 1})
    status, saved = api.post(f"/api/decks/{deck_id}/revert", {"to_version": 1, "base_version": 2})
    assert (status, saved["number"], saved["note"]) == (200, 3, "returns to version 1")
    assert "Mana Vault" in names(api.get(f"/api/decks/{deck_id}")[1])
    assert [item["number"] for item in api.get(f"/api/decks/{deck_id}/versions")[1]["versions"]] == [1, 2, 3]


def test_a_revert_to_an_unknown_version_is_404_and_on_a_stale_base_409(api):
    deck_id = save(api)
    api.post(f"/api/decks/{deck_id}/edit", {"operation": {"kind": "remove", "name": "Mana Vault"}, "base_version": 1})
    assert api.post(f"/api/decks/{deck_id}/revert", {"to_version": 9, "base_version": 2})[0] == 404
    assert api.post(f"/api/decks/{deck_id}/revert", {"to_version": 1, "base_version": 1})[0] == 409
    assert api.post(f"/api/decks/{deck_id}/revert", {"to_version": "1", "base_version": 2})[0] == 400


def test_a_deck_can_be_renamed(api):
    deck_id = save(api)
    status, renamed = api.post(f"/api/decks/{deck_id}/rename", {"name": "Kinnan brew"})
    assert (status, renamed["deck"]["name"]) == (200, "Kinnan brew")
    assert api.get("/api/decks")[1]["decks"][0]["name"] == "Kinnan brew"
    assert api.post(f"/api/decks/{deck_id}/rename", {"name": " "})[0] == 400
    assert api.post("/api/decks/nope-1/rename", {"name": "x"})[0] == 404


def test_deleting_needs_the_id_again_and_removes_the_history(api):
    deck_id = save(api)
    status, payload = api.post(f"/api/decks/{deck_id}/delete", {"confirm_id": "wrong"})
    assert (status, payload["error"]) == (400, "bad input")
    assert api.post(f"/api/decks/{deck_id}/delete", {})[0] == 400
    assert api.post(f"/api/decks/{deck_id}/delete", {"confirm_id": deck_id}) == (200, {"deleted": deck_id})
    assert api.get(f"/api/decks/{deck_id}")[0] == 404
    assert api.post(f"/api/decks/{deck_id}/delete", {"confirm_id": deck_id})[0] == 404


def test_an_editable_copy_of_a_saved_deck_starts_at_version_one(api):
    deck_id = save(api)
    status, copy = api.post("/api/decks", {"copy_of": {"deck_id": deck_id, "version": 1}, "name": "Copy"})
    assert (status, copy["deck_id"], copy["number"]) == (201, "copy-2", 1)
    assert api.get("/api/decks/copy-2")[1]["version"]["deck"] == api.get(f"/api/decks/{deck_id}")[1]["version"]["deck"]
    assert api.get("/api/decks/copy-2")[1]["deck"]["source"] == "copy of My Kinnan version 1"
    assert api.post("/api/decks", {"copy_of": {"deck_id": "nope-1"}, "name": "x"})[0] == 404
    assert api.post("/api/decks", {"copy_of": "nope", "name": "x"})[0] == 400


# --- card search ---------------------------------------------------------------------------

def test_card_search_lists_local_names_prefix_first(api):
    deck_id = save(api)
    api.post("/api/decks/preview", {"source": KINNAN_TEXT})
    status, found = api.get(f"/api/search?deck={deck_id}&q=sol")
    assert status == 200
    assert [hit["name"] for hit in found["hits"]][0] == "Sol Ring"
    assert all(set(hit) == {"name", "play_rate"} for hit in found["hits"])
    assert api.get(f"/api/search?deck={deck_id}&q=")[0] == 400
    assert api.get("/api/search?q=sol")[0] == 400
    assert api.get("/api/search?deck=nope-1&q=sol")[0] == 404


def test_card_search_makes_no_request_to_scryfall(api, running):
    deck_id = save(api)
    before = running.net.count("scryfall")
    api.get(f"/api/search?deck={deck_id}&q=for")
    assert running.net.count("scryfall") == before


# --- suggestions ---------------------------------------------------------------------------

def suggest(api, deck_id, **fields):
    body = {"base_version": 1, "card_out": "Mana Vault", "card_in": "Counterspell", "reason": "blue is better",
            "author": "builder", **fields}
    return api.post(f"/api/decks/{deck_id}/suggestions", body)


def test_a_suggestion_is_created_listed_and_changes_nothing(api):
    deck_id = save(api)
    status, made = suggest(api, deck_id)
    assert status == 201
    assert (made["id"], made["status"], made["card_out"], made["card_in"], made["author"]) == (
        "s0001", "pending", "Mana Vault", "Counterspell", "builder"
    )
    listed = api.get(f"/api/decks/{deck_id}/suggestions")[1]["suggestions"]
    assert [item["id"] for item in listed] == ["s0001"]
    assert api.get(f"/api/decks/{deck_id}/suggestions?status=applied")[1]["suggestions"] == []
    assert len(api.get(f"/api/decks/{deck_id}/versions")[1]["versions"]) == 1


def test_a_suggestion_with_bad_fields_or_for_an_unknown_deck_is_refused(api):
    deck_id = save(api)
    assert suggest(api, deck_id, reason=" ")[0] == 400
    assert suggest(api, deck_id, card_out=None, card_in=None)[0] == 400
    assert suggest(api, deck_id, card_out=5)[0] == 400
    assert suggest(api, deck_id, base_version="1")[0] == 400
    assert suggest(api, deck_id, base_version=9)[0] == 404
    assert suggest(api, "nope-1")[0] == 404
    assert api.post(f"/api/decks/{deck_id}/suggestions", [])[0] == 400
    assert api.get(f"/api/decks/{deck_id}/suggestions?status=later")[0] == 400


def test_the_author_defaults_to_the_owner(api):
    deck_id = save(api)
    body = {"base_version": 1, "card_out": "Mana Vault", "card_in": None, "reason": "too pricey"}
    assert api.post(f"/api/decks/{deck_id}/suggestions", body)[1]["author"] == "owner"


def test_applying_a_suggestion_saves_one_version_with_its_id_in_the_note(api):
    deck_id = save(api)
    suggest(api, deck_id)
    status, applied = api.post(f"/api/decks/{deck_id}/suggestions/s0001/apply")
    assert (status, applied["status"], applied["applied_version"]) == (200, "applied", 2)
    versions = api.get(f"/api/decks/{deck_id}/versions")[1]["versions"]
    assert [(item["number"], item["note"]) for item in versions] == [(1, "created"), (2, "applies suggestion s0001")]
    latest = names(api.get(f"/api/decks/{deck_id}")[1])
    assert "Counterspell" in latest and "Mana Vault" not in latest


def test_applying_twice_or_applying_a_dismissed_one_is_409(api):
    deck_id = save(api)
    suggest(api, deck_id)
    suggest(api, deck_id, card_out="Sol Ring", card_in="Brainstorm")
    api.post(f"/api/decks/{deck_id}/suggestions/s0001/apply")
    assert api.post(f"/api/decks/{deck_id}/suggestions/s0001/apply")[0] == 409
    assert api.post(f"/api/decks/{deck_id}/suggestions/s0002/dismiss", {"note": "keep the ring"})[1]["status"] == "dismissed"
    status, payload = api.post(f"/api/decks/{deck_id}/suggestions/s0002/apply")
    assert (status, payload["error"]) == (409, "conflict")
    assert len(api.get(f"/api/decks/{deck_id}/versions")[1]["versions"]) == 2


def test_a_suggestion_whose_card_left_the_deck_is_stale_409_and_marked_with_the_reason(api):
    deck_id = save(api)
    suggest(api, deck_id)
    api.post(f"/api/decks/{deck_id}/edit", {"operation": {"kind": "remove", "name": "Mana Vault"}, "base_version": 1})
    status, payload = api.post(f"/api/decks/{deck_id}/suggestions/s0001/apply")
    assert (status, payload["error"]) == (409, "conflict")
    stale = api.get(f"/api/decks/{deck_id}/suggestions?status=stale")[1]["suggestions"]
    assert [item["id"] for item in stale] == ["s0001"] and "Mana Vault" in stale[0]["note"]


def test_suggestion_ids_and_decks_are_checked(api):
    deck_id = save(api)
    suggest(api, deck_id)
    assert api.post(f"/api/decks/{deck_id}/suggestions/s0099/apply")[0] == 404
    assert api.post(f"/api/decks/{deck_id}/suggestions/..%2Fv1/apply")[0] == 404
    assert api.post("/api/decks/nope-1/suggestions/s0001/apply")[0] == 404
    assert api.post("/api/decks/nope-1/suggestions/s0001/dismiss")[0] == 404
    assert api.post(f"/api/decks/{deck_id}/suggestions/s0001/dismiss", {"note": 5})[0] == 400
    assert api.get("/api/decks/nope-1/suggestions")[0] == 404
