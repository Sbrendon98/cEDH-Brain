import json
import urllib.error
from urllib.parse import unquote

from cedh_brain.cards.resolve import ResolvedCard, ResolvedDeck, resolve_deck
from cedh_brain.cards.store import CardData, CardStore
from cedh_brain.deck import CardEntry, Deck
from tests.scryfall_fakes import COLLECTION_SAMPLE, CollectionFetcher


def card_data(name="Sol Ring"):
    return CardData(
        name=name,
        mana_cost="{1}",
        cmc=1.0,
        type_line="Artifact",
        oracle_text="{T}: Add {C}{C}.",
        color_identity=("C",),
        legalities={},
        image_uri=None,
        produced_mana=("C", "C"),
        layout="normal",
        front_type_line="Artifact",
        front_mana_cost="{1}",
    )


class FakeStore:
    """A CardStore double: answers from a dict and records what was asked."""

    def __init__(self, cards):
        self.cards = cards
        self.asked = []

    def get_many(self, names):
        names = list(dict.fromkeys(names))
        self.asked.append(names)
        return {name: self.cards.get(name) for name in names}


def test_resolve_deck_attaches_data_and_records_every_name():
    data = card_data()
    deck = Deck(
        commanders=(CardEntry("Thrasios, Triton Hero", 1, "commander", tags=None),),
        cards=(CardEntry("Sol Ring", 1, "main", tags=None),),
    )
    resolved = resolve_deck(deck, FakeStore({"Sol Ring": data}))
    assert isinstance(resolved, ResolvedDeck)
    assert resolved.deck is deck
    assert resolved.commanders[0].entry.name == "Thrasios, Triton Hero"
    assert resolved.commanders[0].data is None
    assert resolved.cards[0] == ResolvedCard(deck.cards[0], data)
    assert resolved.missing == ("Thrasios, Triton Hero",)


def test_unknown_cards_are_listed_once_in_order():
    deck = Deck(
        commanders=(),
        cards=(
            CardEntry("Mystery Card", 2, "main", tags=None),
            CardEntry("Sol Ring", 1, "main", tags=None),
            CardEntry("Mystery Card", 1, "main", tags=None),
        ),
    )
    resolved = resolve_deck(deck, FakeStore({"Sol Ring": card_data()}))
    assert resolved.missing == ("Mystery Card",)
    assert resolved.cards[0].data is None
    assert resolved.cards[1].data is not None


def test_a_known_commander_is_not_missing():
    deck = Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander", tags=None),),
        cards=(),
    )
    resolved = resolve_deck(deck, FakeStore({"Kinnan, Bonder Prodigy": card_data()}))
    assert resolved.missing == ()


def test_every_name_of_a_deck_is_asked_of_the_store_in_one_call():
    deck = Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander", tags=None),),
        cards=(
            CardEntry("Sol Ring", 1, "main", tags=None),
            CardEntry("Counterspell", 1, "main", tags=None),
            CardEntry("Sol Ring", 1, "main", tags=None),
        ),
    )
    store = FakeStore({})
    resolve_deck(deck, store)
    assert store.asked == [["Kinnan, Bonder Prodigy", "Sol Ring", "Counterspell"]]


def test_a_three_card_deck_costs_one_post_and_resolves_as_it_did_with_single_lookups(tmp_path):
    deck = Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander", tags=None),),
        cards=(CardEntry("Sol Ring", 1, "main", tags=None), CardEntry("This Card Does Not Exist", 1, "main", tags=None)),
    )
    fetch = CollectionFetcher(COLLECTION_SAMPLE["data"])
    resolved = resolve_deck(deck, CardStore(tmp_path / "bulk", fetch))
    assert len(fetch.calls) == 1
    assert fetch.sent() == ["Kinnan, Bonder Prodigy", "Sol Ring", "This Card Does Not Exist"]

    def one_by_one(url, headers, body=None):
        name = unquote(url.split("exact=")[1])
        for card in COLLECTION_SAMPLE["data"]:
            if card["name"] == name:
                return json.dumps(card).encode()
        raise urllib.error.HTTPError(url, 404, "not found", None, None)

    single = CardStore(tmp_path / "single", one_by_one)
    expected = ResolvedDeck(
        deck=deck,
        commanders=(ResolvedCard(deck.commanders[0], single.get("Kinnan, Bonder Prodigy")),),
        cards=(ResolvedCard(deck.cards[0], single.get("Sol Ring")), ResolvedCard(deck.cards[1], None)),
    )
    assert resolved == expected
    assert resolved.missing == ("This Card Does Not Exist",)
