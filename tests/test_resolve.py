from cedh_brain.cards.resolve import ResolvedCard, ResolvedDeck, resolve_deck
from cedh_brain.cards.store import CardData
from cedh_brain.deck import CardEntry, Deck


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

    def get(self, name):
        self.asked.append(name)
        return self.cards.get(name)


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
