import dataclasses
import itertools
import json
import shutil
from pathlib import Path

import pytest

from cedh_brain.deck import CardEntry, Deck
from cedh_brain.importers.text import parse_decklist
from cedh_brain.store import decks as store_module
from cedh_brain.store.changes import CardChange, DeckChange, change_between
from cedh_brain.store.decks import (
    DamagedVersion,
    DeckStore,
    DeckStoreError,
    DeleteNotConfirmed,
    StaleBaseVersion,
    UnknownDeck,
    UnknownVersion,
)

KINNAN = Path(__file__).parent / "fixtures" / "spellbook" / "kinnan-decklist.txt"
URL = "https://www.moxfield.com/decks/abc123"


class Clock:
    def __init__(self):
        self.ticks = itertools.count(1)

    def __call__(self) -> str:
        return f"2026-12-11T10:00:{next(self.ticks):02d}+00:00"


@pytest.fixture
def store(tmp_path):
    return DeckStore(tmp_path / "decks", clock=Clock())


def kinnan() -> Deck:
    """The Kinnan decklist as a deck built here: no importer, Kinnan as its commander."""
    deck = parse_decklist(KINNAN.read_text())
    commander = CardEntry("Kinnan, Bonder Prodigy", 1, "commander")
    cards = tuple(card for card in deck.cards if card.name != commander.name)
    return dataclasses.replace(deck, commanders=(commander,), cards=cards, importer=None)


def without(deck: Deck, name: str, *extra: CardEntry) -> Deck:
    cards = tuple(card for card in deck.cards if card.name != name)
    return dataclasses.replace(deck, cards=cards + extra)


def deck_folder(store: DeckStore, deck_id: str) -> Path:
    return store.root / deck_id


def test_create_stores_version_one_under_a_slug_id(store):
    version = store.create("Kinnan Test", kinnan())
    assert version.number == 1
    assert version.deck_id == "kinnan-test-1"
    assert store.load(version.deck_id).deck == kinnan()
    info = store.get(version.deck_id)
    assert (info.name, info.source) == ("Kinnan Test", "built here")


def test_a_store_whose_folder_does_not_exist_yet_creates_it(tmp_path):
    fresh = DeckStore(tmp_path / "data" / "decks", clock=Clock())
    assert fresh.create("Kinnan", kinnan()).deck_id == "kinnan-1"


def test_an_imported_deck_is_saved_with_its_link_as_the_source(store):
    imported = parse_decklist(KINNAN.read_text(), source_url=URL)
    version = store.create("Copy of a comparison deck", imported)
    assert store.get(version.deck_id).source == URL
    assert version.deck == imported


def test_two_decks_with_the_same_name_get_different_ids(store):
    first = store.create("Kinnan", kinnan())
    second = store.create("Kinnan", kinnan())
    assert (first.deck_id, second.deck_id) == ("kinnan-1", "kinnan-2")


def test_a_deleted_deck_id_is_not_reused(store):
    gone = store.create("Kinnan", kinnan())
    store.delete(gone.deck_id, confirm_id=gone.deck_id)
    again = store.create("Kinnan", kinnan())
    assert (gone.deck_id, again.deck_id) == ("kinnan-1", "kinnan-2")


def test_an_id_taken_by_a_leftover_folder_is_skipped(store):
    (store.root / "kinnan-1").mkdir(parents=True)
    assert store.create("Kinnan", kinnan()).deck_id == "kinnan-2"


def test_listing_shows_commander_label_latest_version_and_updated_time(store):
    partners = dataclasses.replace(
        kinnan(),
        commanders=(
            CardEntry("Tymna the Weaver", 1, "commander"),
            CardEntry("Thrasios, Triton Hero", 1, "commander"),
        ),
    )
    older = store.create("Older", kinnan())
    newer = store.create("Newer", partners)
    saved = store.save_version(older.deck_id, without(kinnan(), "Birds of Paradise"), note="cut birds", base_version=1)

    listing = {item.id: item for item in store.list_decks()}
    assert listing[older.deck_id].commanders == "Kinnan, Bonder Prodigy"
    assert listing[older.deck_id].latest_version == 2
    assert listing[older.deck_id].updated_at == saved.created_at
    assert listing[newer.deck_id].commanders == "Thrasios, Triton Hero / Tymna the Weaver"
    assert [item.id for item in store.list_decks()] == [older.deck_id, newer.deck_id]


def test_the_most_recently_updated_deck_is_listed_first_whatever_its_name(store):
    alpha = store.create("Alpha", kinnan())
    store.create("Zeta", kinnan())
    store.save_version(alpha.deck_id, without(kinnan(), "Birds of Paradise"), note="cut birds", base_version=1)
    assert [item.name for item in store.list_decks()] == ["Alpha", "Zeta"]


def test_a_deck_without_commanders_is_listed_as_such(store):
    draft = store.create("Draft", dataclasses.replace(kinnan(), commanders=()))
    assert store.list_decks()[0].commanders == "no commander"
    assert store.get(draft.deck_id).name == "Draft"


def test_an_empty_store_lists_nothing(store):
    assert store.list_decks() == ()


def test_saving_a_version_numbers_it_and_records_the_change(store):
    version = store.create("Kinnan", kinnan())
    saved = store.save_version(
        version.deck_id,
        without(kinnan(), "Birds of Paradise", CardEntry("Mana Crypt", 1, "main")),
        note="swap birds for mana crypt",
        base_version=1,
    )
    assert saved.number == 2
    assert saved.note == "swap birds for mana crypt"
    assert saved.change.removed == (CardChange("Birds of Paradise", "main", 1),)
    assert saved.change.added == (CardChange("Mana Crypt", "main", 1),)


def test_a_quantity_change_records_only_the_difference(store):
    version = store.create(
        "Lands",
        Deck(commanders=(), cards=(CardEntry("Forest", 2, "main"), CardEntry("Island", 3, "main"))),
    )
    saved = store.save_version(
        version.deck_id,
        Deck(commanders=(), cards=(CardEntry("Forest", 3, "main"), CardEntry("Island", 1, "main"))),
        note="retune lands",
        base_version=1,
    )
    assert saved.change.added == (CardChange("Forest", "main", 1),)
    assert saved.change.removed == (CardChange("Island", "main", 2),)


def test_moving_a_card_to_another_board_is_a_removal_and_an_addition(store):
    version = store.create("Kinnan", kinnan())
    deck = kinnan()
    moved = dataclasses.replace(
        deck,
        cards=tuple(card for card in deck.cards if card.name != "Sol Ring"),
        extra_boards={"considering": (CardEntry("Sol Ring", 1, "considering"),)},
    )
    saved = store.save_version(version.deck_id, moved, note="consider sol ring", base_version=1)
    assert saved.change.removed == (CardChange("Sol Ring", "main", 1),)
    assert saved.change.added == (CardChange("Sol Ring", "considering", 1),)


def test_earlier_versions_are_kept_unchanged(store):
    version = store.create("Kinnan", kinnan())
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut", base_version=1)
    history = store.history(version.deck_id)
    assert [item.number for item in history.versions] == [1, 2]
    assert store.load(version.deck_id, 1).deck == kinnan()


def test_load_returns_the_latest_version_by_default(store):
    version = store.create("Kinnan", kinnan())
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut", base_version=1)
    assert store.load(version.deck_id).number == 2


def test_a_change_note_is_required_and_kept_on_one_line(store):
    version = store.create("Kinnan", kinnan())
    with pytest.raises(ValueError, match="note"):
        store.save_version(version.deck_id, kinnan(), note="   ", base_version=1)
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut\nbirds", base_version=1)
    assert store.load(version.deck_id).note == "cut birds"


def test_a_stale_base_is_refused_and_nothing_is_written(store):
    version = store.create("Kinnan", kinnan())
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut", base_version=1)
    with pytest.raises(StaleBaseVersion, match="changed since version 1"):
        store.save_version(version.deck_id, kinnan(), note="late save", base_version=1)
    assert [item.number for item in store.history(version.deck_id).versions] == [1, 2]
    assert store.load(version.deck_id).note == "cut"


def test_a_writer_that_loses_the_race_for_the_next_number_is_refused(store, monkeypatch):
    version = store.create("Kinnan", kinnan())
    (deck_folder(store, version.deck_id) / "v0002.json").write_text("{}")
    monkeypatch.setattr(DeckStore, "_numbers", lambda self, deck_id: (1,))
    with pytest.raises(StaleBaseVersion) as refused:
        store.save_version(version.deck_id, kinnan(), note="race", base_version=1)
    assert refused.value.base_version == 1
    assert (deck_folder(store, version.deck_id) / "v0002.json").read_text() == "{}"


def test_a_failed_write_leaves_the_previous_state_intact(store, monkeypatch):
    version = store.create("Kinnan", kinnan())

    def dump_then_fail(payload, handle, **kwargs):
        handle.write('{"partial"')
        raise OSError("disk full")

    monkeypatch.setattr(store_module.json, "dump", dump_then_fail)
    with pytest.raises(DeckStoreError, match="disk full"):
        store.save_version(version.deck_id, kinnan(), note="never lands", base_version=1)
    monkeypatch.undo()
    assert sorted(path.name for path in deck_folder(store, version.deck_id).iterdir()) == ["v0001.json"]
    assert [item.number for item in store.history(version.deck_id).versions] == [1]


def test_a_failed_index_write_keeps_the_old_name(store, monkeypatch):
    version = store.create("Kinnan", kinnan())

    def refuse(source, target):
        raise OSError("read-only volume")

    monkeypatch.setattr(store_module.os, "replace", refuse)
    with pytest.raises(DeckStoreError, match="read-only volume"):
        store.rename(version.deck_id, "Renamed")
    monkeypatch.undo()
    assert store.get(version.deck_id).name == "Kinnan"


def test_revert_adds_a_version_whose_cards_equal_the_earlier_one(store):
    version = store.create("Kinnan", kinnan())
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut birds", base_version=1)
    reverted = store.revert(version.deck_id, 1, base_version=2)
    assert reverted.number == 3
    assert "version 1" in reverted.note
    assert change_between(store.load(version.deck_id, 1).deck, reverted.deck) == DeckChange()
    assert [item.number for item in store.history(version.deck_id).versions] == [1, 2, 3]
    assert store.load(version.deck_id, 2).note == "cut birds"


def test_revert_is_refused_against_a_stale_base(store):
    version = store.create("Kinnan", kinnan())
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut", base_version=1)
    with pytest.raises(StaleBaseVersion):
        store.revert(version.deck_id, 1, base_version=1)


def test_rename_keeps_the_id_and_the_history(store):
    version = store.create("Kinnan", kinnan())
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut", base_version=1)
    store.rename(version.deck_id, "  Kinnan   Lab  ")
    assert store.get(version.deck_id).name == "Kinnan Lab"
    assert [item.number for item in store.history(version.deck_id).versions] == [1, 2]


def test_delete_needs_the_id_typed_again_and_takes_the_history_with_it(store):
    version = store.create("Kinnan", kinnan())
    with pytest.raises(DeleteNotConfirmed):
        store.delete(version.deck_id, confirm_id="kinnan")
    assert [listing.id for listing in store.list_decks()] == [version.deck_id]

    store.delete(version.deck_id, confirm_id=version.deck_id)
    assert store.list_decks() == ()
    assert not deck_folder(store, version.deck_id).exists()
    with pytest.raises(UnknownDeck):
        store.load(version.deck_id)


def test_a_folder_that_cannot_be_removed_is_reported_by_path(store, monkeypatch):
    version = store.create("Kinnan", kinnan())

    def refuse(path):
        raise OSError("busy")

    monkeypatch.setattr(shutil, "rmtree", refuse)
    with pytest.raises(DeckStoreError, match="cannot remove"):
        store.delete(version.deck_id, confirm_id=version.deck_id)


def test_an_unknown_or_malformed_id_is_an_unknown_deck(store):
    store.create("Kinnan", kinnan())
    for deck_id in ("nope", "../x", ""):
        with pytest.raises(UnknownDeck):
            store.load(deck_id)


def test_an_unknown_version_number_is_refused(store):
    version = store.create("Kinnan", kinnan())
    with pytest.raises(UnknownVersion, match="version 7") as refused:
        store.load(version.deck_id, 7)
    assert isinstance(refused.value, DeckStoreError)


def test_a_damaged_version_is_named_and_skipped_in_listings(store):
    version = store.create("Kinnan", kinnan())
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut", base_version=1)
    (deck_folder(store, version.deck_id) / "v0002.json").write_text("{not json")

    (listing,) = store.list_decks()
    assert listing.damaged == ("v0002.json",)
    assert listing.latest_version == 2
    assert listing.commanders == "Kinnan, Bonder Prodigy"
    assert listing.updated_at == store.load(version.deck_id, 1).created_at

    with pytest.raises(DamagedVersion, match="v0002.json"):
        store.load(version.deck_id, 2)
    history = store.history(version.deck_id)
    assert [item.number for item in history.versions] == [1]
    assert history.damaged == ("v0002.json",)


def test_a_listing_with_no_readable_version_says_why(store):
    version = store.create("Kinnan", kinnan())
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut", base_version=1)
    store.save_version(version.deck_id, kinnan(), note="restore", base_version=2)
    folder = deck_folder(store, version.deck_id)
    for name in ("v0001.json", "v0002.json", "v0003.json"):
        (folder / name).write_text("")
    (listing,) = store.list_decks()
    assert listing.commanders == "n/a (no readable version)"
    assert listing.updated_at is None
    assert listing.latest_version == 3
    assert listing.damaged == ("v0001.json", "v0002.json", "v0003.json")


def test_a_hand_edited_version_with_a_wrong_type_is_damaged(store):
    version = store.create("Kinnan", kinnan())
    folder = deck_folder(store, version.deck_id)
    payload = json.loads((folder / "v0001.json").read_text())
    payload["number"] = 2
    payload["deck"]["cards"][0]["quantity"] = "two"
    (folder / "v0002.json").write_text(json.dumps(payload))
    with pytest.raises(DamagedVersion, match="v0002.json"):
        store.load(version.deck_id, 2)


def test_a_version_copied_under_another_number_is_damaged(store):
    version = store.create("Kinnan", kinnan())
    folder = deck_folder(store, version.deck_id)
    (folder / "v0002.json").write_text((folder / "v0001.json").read_text())
    with pytest.raises(DamagedVersion, match="v0002.json"):
        store.load(version.deck_id, 2)


def test_saving_over_a_damaged_latest_version_is_refused(store):
    version = store.create("Kinnan", kinnan())
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut", base_version=1)
    (deck_folder(store, version.deck_id) / "v0002.json").write_text("{not json")
    with pytest.raises(DamagedVersion):
        store.save_version(version.deck_id, kinnan(), note="on top of damage", base_version=2)
    assert not (deck_folder(store, version.deck_id) / "v0003.json").exists()


@pytest.mark.parametrize("index", [
    {"schema": 99, "next_id": 1, "decks": {}},
    {"schema": 1, "next_id": 1, "decks": []},
])
def test_an_index_of_the_wrong_layout_is_reported_by_name(store, index):
    store.create("Kinnan", kinnan())
    (store.root / "index.json").write_text(json.dumps(index))
    with pytest.raises(DeckStoreError, match="index.json"):
        store.list_decks()


def test_a_damaged_index_is_reported_by_name(store):
    store.create("Kinnan", kinnan())
    (store.root / "index.json").write_text("[]")
    with pytest.raises(DeckStoreError, match="index.json"):
        store.list_decks()


def test_the_default_store_lives_under_the_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CEDH_BRAIN_DATA", str(tmp_path))
    assert DeckStore().root == tmp_path / "decks"


def test_a_pasted_deck_without_a_link_is_noted_as_pasted_text(store):
    version = store.create("Pasted", parse_decklist(KINNAN.read_text()))
    assert store.get(version.deck_id).source == "pasted text"


def test_the_caller_can_note_an_imported_copy_as_built_here(store):
    version = store.create("Copy", parse_decklist(KINNAN.read_text()), source="built here")
    assert store.get(version.deck_id).source == "built here"


@pytest.mark.parametrize(
    ("damage", "problem"),
    [
        (lambda entry: entry.pop("name"), "name is missing or not text"),
        (lambda entry: entry.update(name=7), "name is missing or not text"),
        (lambda entry: entry.pop("created_at"), "created_at is missing or not text"),
    ],
)
def test_a_hand_edited_index_entry_is_skipped_by_listings_and_named(store, damage, problem):
    damaged = store.create("Kinnan", kinnan())
    other = store.create("Other", kinnan())
    index_path = store.root / "index.json"
    index = json.loads(index_path.read_text())
    damage(index["decks"][damaged.deck_id])
    index_path.write_text(json.dumps(index))

    assert [listing.id for listing in store.list_decks()] == [other.deck_id]
    assert store.damaged_entries() == (f"index.json: entry {damaged.deck_id!r}: {problem}",)
    with pytest.raises(DeckStoreError, match=problem):
        store.get(damaged.deck_id)


def test_a_damaged_index_entry_is_kept_when_another_deck_is_saved(store):
    damaged = store.create("Kinnan", kinnan())
    index_path = store.root / "index.json"
    index = json.loads(index_path.read_text())
    del index["decks"][damaged.deck_id]["name"]
    index_path.write_text(json.dumps(index))

    store.create("Another", kinnan())
    assert damaged.deck_id in json.loads(index_path.read_text())["decks"]


def test_a_damaged_index_entry_can_still_be_deleted(store):
    damaged = store.create("Kinnan", kinnan())
    index_path = store.root / "index.json"
    index = json.loads(index_path.read_text())
    del index["decks"][damaged.deck_id]["name"]
    index_path.write_text(json.dumps(index))

    store.delete(damaged.deck_id, confirm_id=damaged.deck_id)
    assert json.loads(index_path.read_text())["decks"] == {}


def test_a_version_records_legality_when_the_caller_gives_it(store):
    version = store.create("Kinnan", kinnan(), legal=True)
    assert version.legal is True
    saved = store.save_version(version.deck_id, kinnan(), note="same deck", base_version=1, legal=False)
    assert store.load(version.deck_id).legal is False
    assert saved.to_dict()["legal"] is False


def test_legality_is_unknown_unless_the_caller_gives_it(store):
    version = store.create("Pasted", parse_decklist(KINNAN.read_text()))
    assert version.legal is None
    assert store.load(version.deck_id).legal is None
    assert version.to_dict()["legal"] is None


def test_a_revert_records_unknown_legality_unless_given(store):
    version = store.create("Kinnan", kinnan(), legal=True)
    store.save_version(version.deck_id, without(kinnan(), "Birds of Paradise"), note="cut", base_version=1, legal=True)
    reverted = store.revert(version.deck_id, 1, base_version=2)
    assert reverted.legal is None
    assert store.revert(version.deck_id, 2, base_version=3, legal=False).legal is False


def test_a_version_file_from_before_legality_was_recorded_loads_as_unknown(store):
    version = store.create("Kinnan", kinnan(), legal=True)
    path = store.root / version.deck_id / "v0001.json"
    payload = json.loads(path.read_text())
    del payload["legal"]
    path.write_text(json.dumps(payload))
    assert store.load(version.deck_id).legal is None


def test_a_legality_value_that_is_not_true_false_or_unknown_is_damaged(store):
    version = store.create("Kinnan", kinnan(), legal=True)
    path = store.root / version.deck_id / "v0001.json"
    payload = json.loads(path.read_text())
    payload["legal"] = "yes"
    path.write_text(json.dumps(payload))
    with pytest.raises(DamagedVersion, match="v0001.json"):
        store.load(version.deck_id)


def test_moving_a_card_from_an_extra_board_named_main_into_the_main_board_is_reported(store):
    before = Deck(commanders=(), cards=(), extra_boards={"main": (CardEntry("Mana Crypt", 1, "main"),)})
    after = Deck(commanders=(), cards=(CardEntry("Mana Crypt", 1, "main"),))
    assert change_between(before, after) == DeckChange(
        added=(CardChange("Mana Crypt", "main", 1),),
        removed=(CardChange("Mana Crypt", "main", 1),),
    )


def test_moving_a_commander_into_an_extra_board_named_commander_is_reported(store):
    before = Deck(commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander"),), cards=())
    after = Deck(commanders=(), cards=(), extra_boards={"commander": (CardEntry("Kinnan, Bonder Prodigy", 1, "commander"),)})
    assert change_between(before, after) == DeckChange(
        added=(CardChange("Kinnan, Bonder Prodigy", "commander", 1),),
        removed=(CardChange("Kinnan, Bonder Prodigy", "commander", 1),),
    )


def test_an_index_entry_that_is_not_an_object_is_skipped_and_named(store):
    damaged = store.create("Kinnan", kinnan())
    other = store.create("Other", kinnan())
    index_path = store.root / "index.json"
    index = json.loads(index_path.read_text())
    index["decks"][damaged.deck_id] = "oops"
    index_path.write_text(json.dumps(index))

    assert [listing.id for listing in store.list_decks()] == [other.deck_id]
    assert store.damaged_entries() == (f"index.json: entry {damaged.deck_id!r}: entry is not an object",)
    with pytest.raises(DeckStoreError, match="entry is not an object"):
        store.load(damaged.deck_id)
