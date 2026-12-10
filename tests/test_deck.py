from cedh_brain.deck import CardEntry, Deck


def test_card_count_includes_the_commander():
    deck = Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander"),),
        cards=(CardEntry("Island", 2, "main"), CardEntry("Birds of Paradise", 1, "main")),
    )
    assert deck.card_count() == 4


def test_quantities_add_up_entries_with_the_same_name():
    deck = Deck(commanders=(), cards=(CardEntry("Forest", 2, "main"), CardEntry("Forest", 1, "sideboard")))
    assert deck.quantities() == {"Forest": 3}


def test_fields_an_importer_cannot_supply_stay_none():
    entry = CardEntry("Sol Ring", 1, "main")
    assert entry.printing is None
    assert entry.set_code is None
    assert entry.tags == ()


def test_a_draft_with_99_cards_is_still_a_deck():
    deck = Deck(commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander"),), cards=())
    assert deck.card_count() == 1
