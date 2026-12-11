from cedh_brain.cards.store import CardStore
from cedh_brain.deck import CardEntry, Deck
from cedh_brain.edit import NameHit, exact_card, local_candidates, search_candidates, suggest_names
from tests.scryfall_fakes import CollectionFetcher, scryfall_card


def names(hits):
    return [hit.name for hit in hits]


def test_a_prefix_match_comes_before_a_substring_match_whatever_its_play_rate():
    hits = suggest_names("ring", {"Sol Ring": 0.9, "Ring of Ma'Ruul": 0.01})
    assert names(hits) == ["Ring of Ma'Ruul", "Sol Ring"]


def test_a_prefix_match_comes_first_even_when_a_substring_match_sorts_before_it_by_name():
    hits = suggest_names("sol", {"Ancient Solstice": 0.9, "Sol Ring": 0.01})
    assert names(hits) == ["Sol Ring", "Ancient Solstice"]


def test_an_unrated_prefix_match_comes_before_a_rated_substring_match():
    hits = suggest_names("sol", {"Ancient Solstice": 0.3, "Solace": None})
    assert names(hits) == ["Solace", "Ancient Solstice"]


def test_unrated_prefix_matches_come_before_unrated_substring_matches_and_are_ordered_by_name():
    hits = suggest_names("sol", {"Solemn Simulacrum": None, "Ancient Solstice": None, "Solace": None})
    assert names(hits) == ["Solace", "Solemn Simulacrum", "Ancient Solstice"]


def test_within_a_match_kind_the_higher_play_rate_comes_first():
    hits = suggest_names("sol", {"Solemn Simulacrum": 0.2, "Sol Ring": 0.9})
    assert names(hits) == ["Sol Ring", "Solemn Simulacrum"]


def test_names_with_no_play_rate_come_after_names_with_one_of_the_same_kind():
    hits = suggest_names("sol", {"Solemn Simulacrum": None, "Sol Ring": 0.05})
    assert names(hits) == ["Sol Ring", "Solemn Simulacrum"]


def test_equal_play_rates_are_ordered_by_name():
    hits = suggest_names("a", {"Arcane Signet": 0.3, "Ancient Tomb": 0.3})
    assert names(hits) == ["Ancient Tomb", "Arcane Signet"]


def test_matching_ignores_case():
    assert names(suggest_names("SOL", {"Sol Ring": 0.9})) == ["Sol Ring"]


def test_each_hit_carries_its_field_play_rate_or_none():
    hits = suggest_names("sol", {"Sol Ring": 0.9, "Solemn Simulacrum": None})
    assert hits == (NameHit("Sol Ring", 0.9), NameHit("Solemn Simulacrum", None))


def test_an_empty_query_finds_nothing():
    assert suggest_names("   ", {"Sol Ring": 0.9}) == ()


def test_the_limit_caps_the_number_of_hits():
    candidates = {f"Ancient {n}": 0.1 * n for n in range(5)}
    assert len(suggest_names("ancient", candidates, limit=2)) == 2


def test_local_candidates_hold_the_deck_the_field_and_the_cache_each_once_with_their_rates():
    deck = Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander"),),
        cards=(CardEntry("Sol Ring", 1, "main"),),
        extra_boards={"sideboard": (CardEntry("Arcane Signet", 1, "sideboard"),)},
    )
    candidates = local_candidates(deck, {"Sol Ring": 0.8, "Mana Crypt": 0.4}, cached_names=["Sol Ring", "Ancient Tomb"])
    assert candidates == {
        "Kinnan, Bonder Prodigy": None,
        "Sol Ring": 0.8,
        "Arcane Signet": None,
        "Mana Crypt": 0.4,
        "Ancient Tomb": None,
    }


def test_an_exact_lookup_of_a_typed_name_is_one_bulk_request_to_the_store(tmp_path):
    fetch = CollectionFetcher([scryfall_card("Sol Ring")])
    store = CardStore(tmp_path, fetch=fetch, wait=lambda seconds: None, notify=lambda message: None)
    assert exact_card("Sol Ring", store).name == "Sol Ring"
    assert len(fetch.calls) == 1


def test_an_exact_lookup_of_an_unknown_name_is_none(tmp_path):
    fetch = CollectionFetcher([scryfall_card("Sol Ring")])
    store = CardStore(tmp_path, fetch=fetch, wait=lambda seconds: None, notify=lambda message: None)
    assert exact_card("Made Up Card", store) is None


def test_the_names_cached_on_disk_are_the_front_faces_of_the_usable_cards(tmp_path):
    fetch = CollectionFetcher([scryfall_card("Sol Ring"), scryfall_card("Fire // Ice")])
    store = CardStore(tmp_path, fetch=fetch, wait=lambda seconds: None, notify=lambda message: None)
    store.get_many(["Sol Ring", "Fire // Ice", "Made Up Card"])
    (tmp_path / "damaged.json").write_text("{not json")
    assert CardStore(tmp_path).known_names() == ["Fire", "Sol Ring"]


def test_no_names_are_cached_before_a_card_is_fetched(tmp_path):
    assert CardStore(tmp_path / "never-made").known_names() == []


def test_the_add_a_card_box_suggests_the_cards_cached_locally_without_fetching_again(tmp_path):
    fetch = CollectionFetcher([scryfall_card("Sol Ring")])
    store = CardStore(tmp_path, fetch=fetch, wait=lambda seconds: None, notify=lambda message: None)
    store.get_many(["Sol Ring"])
    deck = Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander"),),
        cards=(CardEntry("Forest", 99, "main"),),
        extra_boards={},
    )
    candidates = search_candidates(deck, CardStore(tmp_path, fetch=fetch), {"Mana Crypt": 0.4})
    assert candidates == {"Kinnan, Bonder Prodigy": None, "Forest": None, "Sol Ring": None, "Mana Crypt": 0.4}
    assert len(fetch.calls) == 1


def test_a_fetched_card_keeps_its_oracle_text(tmp_path):
    fetch = CollectionFetcher([scryfall_card("Sol Ring")])
    store = CardStore(tmp_path, fetch=fetch, wait=lambda seconds: None, notify=lambda message: None)
    assert exact_card("Sol Ring", store).oracle_text == "{T}: Add {C}{C}."


def test_the_cache_directory_and_its_parents_are_created_on_the_first_save(tmp_path):
    cache = tmp_path / "cards" / "cache"
    fetch = CollectionFetcher([scryfall_card("Sol Ring")])
    store = CardStore(cache, fetch=fetch, wait=lambda seconds: None, notify=lambda message: None)
    store.get_many(["Sol Ring"])
    assert CardStore(cache).known_names() == ["Sol Ring"]
