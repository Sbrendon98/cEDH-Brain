"""Unit pins for the workspace's request-side pieces: references, preview tokens and edit operations.

Each test here pins one behaviour a mutation run survived; together they hold the request boundary shut.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from cedh_brain.deck import CardEntry, Deck
from cedh_brain.workspace.errors import ApiError
from cedh_brain.workspace.preview import apply_edit_operation, describe_edit
from cedh_brain.workspace.refs import DeckRef, Previews, Query, ref_from, ref_from_body


def deck(commanders=("Kinnan, Bonder Prodigy",), extra=None) -> Deck:
    cards = tuple(CardEntry(name, 1, "main") for name in ("Sol Ring", "Forest"))
    return Deck(
        tuple(CardEntry(name, 1, "commander") for name in commanders),
        cards,
        extra_boards={board: tuple(CardEntry(name, 1, board) for name in names) for board, names in (extra or {}).items()},
    )


class Store:
    """A card store that knows nothing: every edit's card is unknown, warned about and still applied."""

    def get_many(self, names):
        return {name: None for name in names}


# --- deck references --------------------------------------------------------------------------


def test_a_body_version_must_be_a_whole_number():
    assert ref_from_body({"deck_id": "a"}) == DeckRef("a", None, None)
    with pytest.raises(ApiError, match="whole number"):
        ref_from_body({"deck_id": "a", "version": "2"})
    with pytest.raises(ApiError, match="whole number"):
        ref_from_body({"deck_id": "a", "version": True})


def test_a_body_reference_names_exactly_one_deck():
    with pytest.raises(ApiError, match="exactly one"):
        ref_from_body({})
    with pytest.raises(ApiError, match="exactly one"):
        ref_from_body({"deck_id": "a", "token": "t"})
    assert ref_from_body({"token": "t"}) == DeckRef(None, None, "t")


def test_a_reference_from_the_query_takes_a_version_for_its_own_name():
    query = Query("first=kraum-tymna&first_version=3&second=preview%3Aabc")
    assert ref_from(query, "first") == DeckRef("kraum-tymna", 3, None)
    assert ref_from(query, "second") == DeckRef(None, None, "abc")


# --- preview tokens ----------------------------------------------------------------------------


def test_a_preview_token_is_twelve_hex_characters_and_equal_for_equal_decks():
    previews = Previews()
    first = previews.remember(deck())
    second = previews.remember(deck())
    assert first == second
    assert len(first) == 12
    int(first, 16)


def test_equal_decks_get_one_token_whatever_order_their_boards_were_built_in():
    """The digest sorts keys, so the insertion order of equal boards cannot make two equal decks differ."""
    first = deck(extra={"Consider": ("Counterspell",), "Sideboard": ("Force of Will",)})
    second = deck(extra={"Sideboard": ("Force of Will",), "Consider": ("Counterspell",)})
    assert Previews().remember(first) == Previews().remember(second)


def test_different_decks_get_different_tokens():
    previews = Previews()
    assert previews.remember(deck()) != previews.remember(deck(commanders=("Tymna the Weaver",)))


def test_previews_evict_the_oldest_beyond_the_limit_and_keep_exactly_the_limit():
    previews = Previews(limit=2)
    first = previews.remember(deck(("Kinnan, Bonder Prodigy",)))
    second = previews.remember(deck(("Tymna the Weaver",)))
    assert previews.deck(first) is not None and previews.deck(second) is not None
    third = previews.remember(deck(("Kraum, Ludevic's Opus",)))
    with pytest.raises(ApiError, match="unknown preview token"):
        previews.deck(first)
    assert previews.deck(second) is not None and previews.deck(third) is not None


STORE = Store()


# --- edit operations ---------------------------------------------------------------------------


def test_a_board_must_be_a_non_blank_name():
    working = deck()
    for board in ("   ", "", 3, None):
        with pytest.raises(ApiError, match=r"^bad input: board must be a board name$"):
            apply_edit_operation(
                working, STORE, {"kind": "move_to_board", "name": "Sol Ring", "board": board}
            )


def test_a_quantity_must_be_a_whole_number_of_at_least_one():
    working = deck()
    for quantity in (0, -1, True, "2", 1.5, None):
        with pytest.raises(ApiError, match="whole number"):
            apply_edit_operation(working, STORE, {"kind": "add", "name": "Mox Opal", "quantity": quantity})


def test_a_missing_quantity_defaults_to_one_and_a_named_quantity_is_kept():
    result = apply_edit_operation(deck(), STORE, {"kind": "add", "name": "Mox Opal"})
    assert [entry.quantity for entry in result.deck.cards if entry.name == "Mox Opal"] == [1]
    result = apply_edit_operation(deck(), STORE, {"kind": "add", "name": "Mox Opal", "quantity": 2})
    assert [entry.quantity for entry in result.deck.cards if entry.name == "Mox Opal"] == [2]


def test_the_default_note_names_the_move_and_its_board():
    assert describe_edit({"kind": "move_to_board", "name": "Sol Ring"}) == "moved Sol Ring to main"
    assert describe_edit({"kind": "move_to_board", "name": "Sol Ring", "board": "Consider"}) == (
        "moved Sol Ring to Consider"
    )


# --- analyses: provenance, pod and card-name boundaries -----------------------------------------


def snapshot(tmp_path):
    from cedh_brain.snapshot import Snapshot
    from tests.workspace_support import combined_snapshot
    return Snapshot(combined_snapshot(tmp_path / "snapshot.jsonl.gz"))


def test_the_provenance_window_names_its_start_and_end(tmp_path):
    from cedh_brain.field.field import windowed
    from cedh_brain.field.presentation import day_text
    from cedh_brain.workspace.analyses import provenance
    from cedh_brain.workspace.refs import Filters
    source = snapshot(tmp_path)
    window = windowed(source, 30, None).span()
    data = provenance(source, Filters(30), {}, credits=(), field_decks={})
    assert data["window"]["start"] == day_text(window[0])
    assert data["window"]["end"] == day_text(window[1])
    assert data["window"]["start"] != data["window"]["end"]


def test_a_field_at_the_small_sample_threshold_is_not_small_but_one_below_is(tmp_path):
    from cedh_brain.workspace.analyses import SMALL_SAMPLE, provenance
    from cedh_brain.workspace.refs import Filters
    source = snapshot(tmp_path)
    at = provenance(source, Filters(30), {}, credits=(), field_decks={"Kinnan, Bonder Prodigy": SMALL_SAMPLE})
    below = provenance(source, Filters(30), {}, credits=(), field_decks={"Kinnan, Bonder Prodigy": SMALL_SAMPLE - 1})
    assert at["small_sample"] is False
    assert below["small_sample"] is True


def test_a_pod_is_one_to_four_labels_and_none_at_all_is_refused():
    from cedh_brain.workspace.analyses import MAX_COMMANDERS, pod_labels
    assert pod_labels({"commanders": " Kinnan, Bonder Prodigy "}) == ("Kinnan, Bonder Prodigy",)
    four = pod_labels({"commanders": "|".join(f"C{i}" for i in range(MAX_COMMANDERS))})
    assert len(four) == MAX_COMMANDERS
    with pytest.raises(ApiError, match="commanders is required"):
        pod_labels({"commanders": ""})
    with pytest.raises(ApiError, match="commanders is required"):
        pod_labels({})
    with pytest.raises(ApiError, match="at most"):
        pod_labels({"commanders": "|".join(f"C{i}" for i in range(MAX_COMMANDERS + 1))})


def test_a_card_name_is_stripped_and_a_blank_one_is_refused():
    from cedh_brain.workspace.analyses import card_name
    assert card_name({"name": "  Sol Ring  "}) == "Sol Ring"
    with pytest.raises(ApiError, match="name is required"):
        card_name({"name": "   "})
    with pytest.raises(ApiError, match="name is required"):
        card_name({})


# --- the result cache and the snapshot reload ----------------------------------------------------


def test_the_result_cache_keeps_exactly_the_limit_and_evicts_the_oldest():
    from cedh_brain.workspace.service import ResultCache

    def boom():
        raise AssertionError("this result should still be cached")

    cache = ResultCache(limit=2)
    assert cache.get_or_compute("a", lambda: 1) == 1
    assert cache.get_or_compute("b", lambda: 2) == 2
    assert cache.get_or_compute("a", boom) == 1 and cache.get_or_compute("b", boom) == 2
    assert cache.get_or_compute("c", lambda: 3) == 3
    assert cache.get_or_compute("b", boom) == 2
    assert cache.get_or_compute("a", lambda: "recomputed") == "recomputed"


def test_the_workspace_reloads_a_changed_snapshot_and_keeps_an_unchanged_one(tmp_path, monkeypatch):
    import os
    from cedh_brain.workspace import service as service_module
    from tests.workspace_support import combined_snapshot
    path = combined_snapshot(tmp_path / "snapshot.jsonl.gz")
    made = []
    real = service_module.Snapshot

    class Counting(real):
        def __init__(self, snapshot_path):
            made.append(Path(snapshot_path).name)
            super().__init__(snapshot_path)

    monkeypatch.setattr(service_module, "Snapshot", Counting)
    workspace = service_module.Workspace(path, tmp_path / "data")
    workspace.snapshot()
    assert made == ["snapshot.jsonl.gz"]
    stat = path.stat()
    os.utime(path, (stat.st_atime, stat.st_mtime))  # the same mtime: no reload
    workspace.snapshot()
    assert made == ["snapshot.jsonl.gz"]
    os.utime(path, (stat.st_atime, stat.st_mtime + 100))  # a changed file: reload
    workspace.snapshot()
    assert made == ["snapshot.jsonl.gz", "snapshot.jsonl.gz"]


def test_play_rates_come_from_the_commanders_field_and_an_empty_deck_has_none(tmp_path):
    from cedh_brain.importers.load import load_deck
    from cedh_brain.workspace.refs import Filters
    from cedh_brain.workspace.service import _play_rates
    from tests.workspace_support import KINNAN_TEXT
    source = snapshot(tmp_path)
    rates = _play_rates(source, load_deck(KINNAN_TEXT), Filters(180))
    assert rates and any(rate is not None for rate in rates.values())
    assert _play_rates(source, load_deck("1 Sol Ring\n"), Filters(180)) == {}


# --- the analyses' own no-refresh default ---------------------------------------------------------


def test_deck_combos_do_not_refresh_the_combo_cache(tmp_path):
    import json as json_module
    from cedh_brain.combos import find_combos
    from cedh_brain.importers.load import load_deck
    from cedh_brain.workspace import analyses
    from cedh_brain.workspace.refs import Filters
    from tests.workspace_support import KINNAN_TEXT

    combos = (Path(__file__).parent / "fixtures" / "spellbook" / "find-my-combos-kinnan.json").read_bytes()

    def spellbook(*args, **kwargs):
        return combos

    def no_fetch(*args, **kwargs):
        raise AssertionError("no network expected: the cache is warm")

    deck = load_deck(KINNAN_TEXT)
    find_combos(deck, tmp_path / "combos", spellbook, refresh=True)
    payload = analyses.deck_combos_payload(
        deck, {"kind": "saved", "deck_id": "d", "version": 1}, snapshot(tmp_path), tmp_path / "combos", no_fetch,
        Filters(180),
    )
    assert json_module.dumps(payload)


def test_a_commander_asked_as_a_card_says_why_it_has_no_usage_row(tmp_path):
    from cedh_brain.importers.load import load_deck
    from cedh_brain.workspace.analyses import card_payload
    from cedh_brain.workspace.refs import Filters
    from tests.workspace_support import KINNAN_TEXT
    deck = load_deck(KINNAN_TEXT)
    payload = card_payload(deck, "Kinnan, Bonder Prodigy", snapshot(tmp_path), Store(), Filters(180))
    assert payload["usage"] is None
    assert payload["provenance"]["fields"] == [{"commander": "Kinnan, Bonder Prodigy", "decks": payload["provenance"]["fields"][0]["decks"]}]
    assert payload["provenance"]["fields"][0]["decks"] > 0
    assert "commander" in payload["usage_reason"]
    assert payload["usage_reason"] != "no field decks for this commander in the window"
