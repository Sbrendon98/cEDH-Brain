"""The suggestion store: pending swap ideas for a saved deck, applied through its version history."""
import dataclasses
import itertools
import json
import threading

import pytest

from cedh_brain.edit import swap as edit_swap
from cedh_brain.store.changes import CardChange
from cedh_brain.store.decks import DeckStore, DeckStoreError, UnknownDeck
from cedh_brain.store.suggestions import (
    DamagedSuggestion,
    NotPendingSuggestion,
    SuggestionStore,
    StaleSuggestion,
    UnknownSuggestion,
    suggestion_from_dict,
)
from tests.test_edit import STORE, make


class Clock:
    def __init__(self):
        self.ticks = itertools.count()

    def __call__(self):
        return f"2026-12-11T10:00:{next(self.ticks):02d}+00:00"


@pytest.fixture
def deck_store(tmp_path):
    return DeckStore(tmp_path / "decks", clock=Clock())


@pytest.fixture
def version(deck_store):
    """A saved Kinnan deck at version 1: Forest 98 and Llanowar Elves 1 behind the commander."""
    return deck_store.create("Kinnan", hundred_cards())


@pytest.fixture
def suggestions(deck_store):
    return SuggestionStore(deck_store.root.parent / "suggestions", decks=deck_store, clock=Clock())


def hundred_cards():
    """A hundred cards with Kinnan leading, legal as built."""
    return make(("Forest", 98), ("Llanowar Elves", 1))


def suggest(suggestions, deck_id, *, base=1, out="Llanowar Elves", incoming="Sol Ring", reason="sol ring ramps harder", author="builder"):
    return suggestions.create(deck_id, base, out, incoming, reason=reason, author=author)


def without(deck, name):
    return dataclasses.replace(deck, cards=tuple(card for card in deck.cards if card.name != name))


def deck_folder(suggestions, deck_id):
    return suggestions.root / deck_id


def test_create_stores_a_pending_suggestion_with_its_fields(version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    assert (suggestion.id, suggestion.deck_id, suggestion.base_version) == ("s0001", version.deck_id, 1)
    assert (suggestion.card_out, suggestion.card_in) == ("Llanowar Elves", "Sol Ring")
    assert (suggestion.reason, suggestion.author, suggestion.status) == ("sol ring ramps harder", "builder", "pending")
    assert suggestion.created_at == "2026-12-11T10:00:00+00:00"
    assert (suggestion.note, suggestion.applied_version) == (None, None)


def test_a_suggestion_round_trips_through_its_file(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    record = json.loads((deck_folder(suggestions, version.deck_id) / "s0001.json").read_text())
    assert record["schema"] == 1
    assert suggestion_from_dict(record) == suggestions.get(version.deck_id, suggestion.id) == suggestion


def test_creating_a_suggestion_changes_nothing_about_the_deck(deck_store, version, suggestions):
    suggest(suggestions, version.deck_id)
    assert [item.number for item in deck_store.history(version.deck_id).versions] == [1]
    assert deck_store.load(version.deck_id).deck == version.deck


def test_a_suggestion_needs_an_existing_deck(deck_store, version, suggestions):
    with pytest.raises(UnknownDeck):
        suggest(suggestions, "no-such-deck-1")
    assert not (suggestions.root / "no-such-deck-1").exists()


def test_a_suggestion_needs_a_base_version_that_exists(version, suggestions):
    with pytest.raises(DeckStoreError, match="version 7"):
        suggest(suggestions, version.deck_id, base=7)


@pytest.mark.parametrize("base", ["1", 1.0])
def test_a_base_version_must_be_a_whole_number(version, suggestions, base):
    with pytest.raises(ValueError, match="whole number"):
        suggest(suggestions, version.deck_id, base=base)


def test_a_suggestion_needs_a_card_to_take_out_or_to_put_in(version, suggestions):
    with pytest.raises(ValueError, match="card to take out"):
        suggest(suggestions, version.deck_id, out=None, incoming=None)


def test_a_suggestion_cannot_swap_a_card_for_itself(version, suggestions):
    with pytest.raises(ValueError, match="for itself"):
        suggest(suggestions, version.deck_id, out="Sol Ring", incoming="Sol Ring")
    with pytest.raises(ValueError, match="for itself"):
        suggest(suggestions, version.deck_id, out="Fire // Ice", incoming="Fire")


def test_a_suggestion_needs_a_reason_and_an_author(version, suggestions):
    with pytest.raises(ValueError, match="reason"):
        suggest(suggestions, version.deck_id, reason="   ")
    with pytest.raises(ValueError, match="author"):
        suggest(suggestions, version.deck_id, author="")


def test_a_pure_cut_and_a_pure_add_are_stored(version, suggestions):
    cut = suggest(suggestions, version.deck_id, incoming=None)
    add = suggest(suggestions, version.deck_id, out="", incoming="Arcane Signet")
    assert (cut.card_out, cut.card_in) == ("Llanowar Elves", None)
    assert (add.card_out, add.card_in) == (None, "Arcane Signet")


def test_card_names_and_notes_are_kept_on_one_line(version, suggestions):
    suggestion = suggest(suggestions, version.deck_id, out="Llanowar\nElves", reason="a\nlonger\nreason")
    assert (suggestion.card_out, suggestion.reason) == ("Llanowar Elves", "a longer reason")


def test_two_suggestions_get_different_ids_and_decks_count_separately(deck_store, version, suggestions):
    first = suggest(suggestions, version.deck_id)
    second = suggest(suggestions, version.deck_id, out="Forest", incoming="Island")
    other = deck_store.create("Other", hundred_cards())
    assert (first.id, second.id) == ("s0001", "s0002")
    assert suggest(suggestions, other.deck_id).id == "s0001"


def test_an_empty_deck_listing_is_empty(version, suggestions):
    listing = suggestions.list_suggestions(version.deck_id)
    assert (listing.suggestions, listing.damaged) == ((), ())
    assert listing.to_dict() == {"suggestions": [], "damaged": []}


def test_a_listing_of_an_unknown_deck_is_refused(suggestions):
    with pytest.raises(UnknownDeck):
        suggestions.list_suggestions("no-such-deck-1")


def test_applying_or_dismissing_for_an_unknown_deck_creates_nothing(deck_store, version, suggestions, tmp_path):
    actions = (
        lambda: suggestions.apply("../escape", "s0001", STORE),
        lambda: suggestions.dismiss("no-such-deck-1", "s0001"),
    )
    for action in actions:
        with pytest.raises(UnknownDeck):
            action()
    assert not (tmp_path / "escape").exists()
    assert not (suggestions.root / version.deck_id).exists()


def test_get_returns_a_suggestion_by_id(version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    assert suggestions.get(version.deck_id, suggestion.id) == suggestion


@pytest.mark.parametrize("suggestion_id", ["s0009", "s001", "S0001", "s0001.json", "../v1"])
def test_an_unknown_or_malformed_suggestion_id_is_refused(version, suggestions, suggestion_id):
    with pytest.raises(UnknownSuggestion, match="suggestion"):
        suggestions.get(version.deck_id, suggestion_id)


def test_a_suggestion_of_another_deck_cannot_be_read(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    other = deck_store.create("Other", hundred_cards())
    with pytest.raises(UnknownSuggestion):
        suggestions.get(other.deck_id, suggestion.id)


def test_a_damaged_suggestion_file_is_skipped_and_named_in_listings(deck_store, version, suggestions):
    first = suggest(suggestions, version.deck_id)
    suggest(suggestions, version.deck_id, out="Forest", incoming="Island")
    (deck_folder(suggestions, version.deck_id) / "s0002.json").write_text("{not json")
    listing = suggestions.list_suggestions(version.deck_id)
    assert [item.id for item in listing.suggestions] == [first.id]
    assert listing.damaged == ("s0002.json",)
    with pytest.raises(DamagedSuggestion, match="s0002.json"):
        suggestions.get(version.deck_id, "s0002")


@pytest.mark.parametrize(
    "damage",
    [
        {"schema": 2},
        {"status": "maybe"},
        {"status": "applied"},
        {"applied_version": 2},
        {"id": "s0009"},
        {"deck_id": "other-1"},
        {"card_out": 5},
        {"note": 5},
    ],
)
def test_a_hand_edited_suggestion_of_the_wrong_shape_is_damaged(deck_store, version, suggestions, damage):
    suggest(suggestions, version.deck_id)
    path = deck_folder(suggestions, version.deck_id) / "s0001.json"
    record = json.loads(path.read_text())
    record.update(damage)
    path.write_text(json.dumps(record))
    with pytest.raises(DamagedSuggestion, match="s0001.json"):
        suggestions.get(version.deck_id, "s0001")
    assert suggestions.list_suggestions(version.deck_id).damaged == ("s0001.json",)


def test_a_record_under_a_non_canonical_name_is_not_a_readable_suggestion(deck_store, version, suggestions):
    suggest(suggestions, version.deck_id)
    record = json.loads((deck_folder(suggestions, version.deck_id) / "s0001.json").read_text())
    record["id"] = "s001"
    (deck_folder(suggestions, version.deck_id) / "s001.json").write_text(json.dumps(record))
    (deck_folder(suggestions, version.deck_id) / "s0001.json").unlink()
    assert suggestions.list_suggestions(version.deck_id).to_dict() == {"suggestions": [], "damaged": []}
    with pytest.raises(UnknownSuggestion):
        suggestions.get(version.deck_id, "s001")


def test_list_suggestions_orders_oldest_first_and_filters_by_status(deck_store, version, suggestions):
    pending = suggest(suggestions, version.deck_id)
    applied = suggest(suggestions, version.deck_id, out="Forest", incoming="Island")
    suggestions.apply(version.deck_id, applied.id, STORE)
    stale = suggest(suggestions, version.deck_id, out="Gone Card", incoming="Island")
    with pytest.raises(StaleSuggestion):
        suggestions.apply(version.deck_id, stale.id, STORE)
    suggestions.dismiss(version.deck_id, pending.id, note="kept")
    assert [item.id for item in suggestions.list_suggestions(version.deck_id).suggestions] == ["s0001", "s0002", "s0003"]
    assert [item.id for item in suggestions.list_suggestions(version.deck_id, "pending").suggestions] == []
    assert [item.id for item in suggestions.list_suggestions(version.deck_id, "dismissed").suggestions] == ["s0001"]
    assert [item.id for item in suggestions.list_suggestions(version.deck_id, "applied").suggestions] == ["s0002"]
    assert [item.id for item in suggestions.list_suggestions(version.deck_id, "stale").suggestions] == ["s0003"]


def test_a_status_filter_must_be_a_known_status(version, suggestions):
    with pytest.raises(ValueError, match="status"):
        suggestions.list_suggestions(version.deck_id, "later")


def test_apply_swaps_the_cards_and_saves_one_new_version_with_the_id_in_its_note(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    applied = suggestions.apply(version.deck_id, suggestion.id, STORE)
    saved = deck_store.load(version.deck_id)
    assert (applied.status, applied.applied_version) == ("applied", 2)
    assert (saved.number, saved.note, saved.legal) == (2, "applies suggestion s0001", True)
    assert [entry.name for entry in saved.deck.cards] == ["Forest", "Sol Ring"]
    assert saved.change.added == (CardChange("Sol Ring", "main", 1),)
    assert saved.change.removed == (CardChange("Llanowar Elves", "main", 1),)


def test_an_applied_version_records_the_legality_of_the_edit(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id, incoming="Banned Card")
    applied = suggestions.apply(version.deck_id, suggestion.id, STORE)
    assert (applied.status, deck_store.load(version.deck_id).legal) == ("applied", False)


def test_applying_twice_is_refused_and_leaves_one_new_version(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    suggestions.apply(version.deck_id, suggestion.id, STORE)
    with pytest.raises(NotPendingSuggestion, match="applied"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)
    assert [item.number for item in deck_store.history(version.deck_id).versions] == [1, 2]


def test_a_pure_cut_is_applied_as_a_removal_and_a_pure_add_as_an_addition(deck_store, version, suggestions):
    cut = suggest(suggestions, version.deck_id, incoming=None)
    suggestions.apply(version.deck_id, cut.id, STORE)
    add = suggest(suggestions, version.deck_id, base=2, out=None, incoming="Arcane Signet")
    applied = suggestions.apply(version.deck_id, add.id, STORE)
    latest = deck_store.load(version.deck_id)
    assert [entry.name for entry in latest.deck.cards] == ["Forest", "Arcane Signet"]
    assert (latest.number, applied.applied_version) == (3, 3)


def test_a_suggestion_still_applies_after_the_deck_moved_on_and_the_note_says_so(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    deck_store.save_version(version.deck_id, without(version.deck, "Forest"), note="cut a forest", base_version=1)
    applied = suggestions.apply(version.deck_id, suggestion.id, STORE)
    saved = deck_store.load(version.deck_id)
    assert applied.applied_version == 3
    assert saved.note == "applies suggestion s0001 on top of version 2 (the suggestion was made against version 1)"


def test_a_suggestion_whose_card_got_taken_out_becomes_stale_and_nothing_is_saved(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    deck_store.save_version(version.deck_id, without(version.deck, "Llanowar Elves"), note="cut the elves", base_version=1)
    with pytest.raises(StaleSuggestion, match="Llanowar Elves"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)
    stale = suggestions.get(version.deck_id, suggestion.id)
    assert (stale.status, "not in the deck" in stale.note) == ("stale", True)
    assert [item.number for item in deck_store.history(version.deck_id).versions] == [1, 2]


def test_a_suggestion_to_add_a_card_the_deck_already_holds_becomes_stale(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id, out="Llanowar Elves", incoming="Forest")
    with pytest.raises(StaleSuggestion, match="already in the deck"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)
    assert [item.number for item in deck_store.history(version.deck_id).versions] == [1]


def test_a_pure_add_of_a_held_card_becomes_stale_instead_of_adding_a_copy(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id, out=None, incoming="Forest")
    with pytest.raises(StaleSuggestion, match="already in the deck"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)
    assert [item.number for item in deck_store.history(version.deck_id).versions] == [1]


def test_an_add_of_a_held_card_by_a_different_case_is_stale(version, suggestions):
    suggestion = suggest(suggestions, version.deck_id, out=None, incoming="forest")
    with pytest.raises(StaleSuggestion, match="already in the deck"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)


def test_an_add_of_the_front_face_of_a_held_split_card_is_stale(deck_store, version, suggestions):
    deck_store.save_version(version.deck_id, make(("Fire // Ice", 1), ("Forest", 97)), note="try the split", base_version=1)
    suggestion = suggest(suggestions, version.deck_id, base=2, out=None, incoming="Fire")
    with pytest.raises(StaleSuggestion, match="already in the deck"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)


def test_a_suggestion_to_take_out_the_commander_becomes_stale(version, suggestions):
    suggestion = suggest(suggestions, version.deck_id, out="Kinnan, Bonder Prodigy", incoming="Sol Ring")
    with pytest.raises(StaleSuggestion, match="commander"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)
    assert suggestions.get(version.deck_id, suggestion.id).status == "stale"


def test_a_stale_suggestion_cannot_be_applied_or_dismissed(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id, out="Gone Card", incoming="Island")
    with pytest.raises(StaleSuggestion):
        suggestions.apply(version.deck_id, suggestion.id, STORE)
    with pytest.raises(NotPendingSuggestion, match="stale"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)
    with pytest.raises(NotPendingSuggestion, match="stale"):
        suggestions.dismiss(version.deck_id, suggestion.id)


def test_dismiss_marks_the_suggestion_and_changes_nothing_about_the_deck(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    dismissed = suggestions.dismiss(version.deck_id, suggestion.id, note="we\nkeep the elves")
    assert (dismissed.status, dismissed.note, dismissed.applied_version) == ("dismissed", "we keep the elves", None)
    assert [item.number for item in deck_store.history(version.deck_id).versions] == [1]


def test_a_dismissal_without_a_note_records_none_and_an_empty_note_is_no_note(deck_store, version, suggestions):
    first = suggest(suggestions, version.deck_id)
    assert suggestions.dismiss(version.deck_id, first.id).note is None
    second = suggest(suggestions, version.deck_id, out="Forest", incoming="Island")
    assert suggestions.dismiss(version.deck_id, second.id, note="  ").note is None


def test_a_dismissed_suggestion_cannot_be_dismissed_or_applied_again(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    suggestions.dismiss(version.deck_id, suggestion.id)
    with pytest.raises(NotPendingSuggestion, match="dismissed"):
        suggestions.dismiss(version.deck_id, suggestion.id)
    with pytest.raises(NotPendingSuggestion, match="dismissed"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)
    assert [item.number for item in deck_store.history(version.deck_id).versions] == [1]


def test_an_applied_suggestion_cannot_be_dismissed(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    suggestions.apply(version.deck_id, suggestion.id, STORE)
    with pytest.raises(NotPendingSuggestion, match="applied"):
        suggestions.dismiss(version.deck_id, suggestion.id)


def test_an_apply_that_crashed_after_the_save_is_finished_instead_of_reapplied(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    swapped = edit_swap(version.deck, STORE, "Llanowar Elves", "Sol Ring")
    deck_store.save_version(version.deck_id, swapped.deck, note="applies suggestion s0001", base_version=1)
    with pytest.raises(NotPendingSuggestion, match="applied"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)
    assert suggestions.get(version.deck_id, suggestion.id).applied_version == 2


def test_a_recovered_apply_is_found_even_when_the_deck_had_moved_on(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    swapped = edit_swap(version.deck, STORE, "Llanowar Elves", "Sol Ring")
    deck_store.save_version(version.deck_id, without(version.deck, "Forest"), note="cut a forest", base_version=1)
    deck_store.save_version(
        version.deck_id,
        swapped.deck,
        note="applies suggestion s0001 on top of version 2 (the suggestion was made against version 1)",
        base_version=2,
    )
    with pytest.raises(NotPendingSuggestion, match="applied"):
        suggestions.apply(version.deck_id, suggestion.id, STORE)
    assert suggestions.get(version.deck_id, suggestion.id).applied_version == 3


def test_a_dismissal_refuses_a_suggestion_that_was_saved_but_never_marked_applied(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    swapped = edit_swap(version.deck, STORE, "Llanowar Elves", "Sol Ring")
    deck_store.save_version(version.deck_id, swapped.deck, note="applies suggestion s0001", base_version=1)
    with pytest.raises(NotPendingSuggestion, match="applied"):
        suggestions.dismiss(version.deck_id, suggestion.id)


def test_concurrent_creates_do_not_lose_a_suggestion(deck_store, version, suggestions):
    stores = [SuggestionStore(suggestions.root, decks=deck_store, clock=Clock()) for _ in range(12)]
    ids = []

    def run(store):
        ids.append(store.create(version.deck_id, 1, "Llanowar Elves", "Sol Ring", reason="ramp", author="builder").id)

    threads = [threading.Thread(target=run, args=(store,)) for store in stores]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(set(ids)) == 12
    listing = suggestions.list_suggestions(version.deck_id)
    assert [item.id for item in listing.suggestions] == [f"s{number:04d}" for number in range(1, 13)]


def test_only_one_of_two_racing_applies_wins(deck_store, version, suggestions):
    suggestion = suggest(suggestions, version.deck_id)
    barrier = threading.Barrier(2)
    outcomes = []

    def run():
        barrier.wait()
        try:
            suggestions.apply(version.deck_id, suggestion.id, STORE)
        except NotPendingSuggestion:
            outcomes.append("refused")
        else:
            outcomes.append("applied")

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["applied", "refused"]
    assert [item.number for item in deck_store.history(version.deck_id).versions] == [1, 2]


def test_a_failed_create_write_leaves_no_suggestion_and_the_next_create_takes_the_id(
    deck_store, version, suggestions, monkeypatch
):
    import cedh_brain.store.suggestions as suggestions_module

    def broken(path, payload, *, replace):
        raise DeckStoreError(f"cannot write {path}: test")

    monkeypatch.setattr(suggestions_module, "_write_json", broken)
    with pytest.raises(DeckStoreError, match="cannot write"):
        suggest(suggestions, version.deck_id)
    assert not (deck_folder(suggestions, version.deck_id) / "s0001.json").exists()
    monkeypatch.undo()
    assert suggest(suggestions, version.deck_id).id == "s0001"


def test_the_default_store_lives_under_the_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CEDH_BRAIN_DATA", str(tmp_path))
    assert SuggestionStore().root == tmp_path / "suggestions"
