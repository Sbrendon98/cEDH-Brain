from cedh_brain.cards.store import CardData
from cedh_brain.deck import CardEntry, Deck
from cedh_brain.legality import legality_warnings


def card(name, identity=("G",), type_line="Creature — Elf Druid", oracle_text="", commander_legal="legal"):
    return CardData(
        name=name,
        mana_cost="{G}",
        cmc=1,
        type_line=type_line,
        oracle_text=oracle_text,
        color_identity=identity,
        legalities={"commander": commander_legal},
        image_uri=None,
    )


class SavedCards:
    def __init__(self, cards):
        self.cards = cards

    def get(self, name):
        return self.cards.get(name)


KINNAN = card("Kinnan, Bonder Prodigy", ("G", "U"), "Legendary Creature — Human Artificer")
FOREST = card("Forest", (), "Basic Land — Forest")
ELF = card("Llanowar Elves")


def deck(cards, commanders=(("Kinnan, Bonder Prodigy", KINNAN),)):
    return Deck(
        commanders=tuple(CardEntry(name, 1, "commander") for name, _ in commanders),
        cards=tuple(CardEntry(name, quantity, "main") for name, quantity in cards),
    )


def kinds(warnings):
    return sorted(warning.kind for warning in warnings)


def test_a_full_legal_list_has_no_warnings():
    cards = [("Forest", 10), ("Llanowar Elves", 1)]
    total = 100 - 1 - sum(quantity for _, quantity in cards)
    warnings = legality_warnings(deck(cards + [("Island", total)], commanders=(("Kinnan, Bonder Prodigy", KINNAN),)), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Forest": FOREST, "Llanowar Elves": ELF, "Island": card("Island", (), "Basic Land — Island")}))
    assert kinds(warnings) == []


def test_basic_land_with_many_copies_is_not_a_copies_warning():
    warnings = legality_warnings(deck([("Forest", 12)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Forest": FOREST}))
    assert "copies" not in kinds(warnings)


def test_a_card_that_allows_any_number_is_not_a_copies_warning():
    rats = card("Relentless Rats", ("B",), "Creature — Rat", "A deck can have any number of cards named Relentless Rats.")
    warnings = legality_warnings(deck([("Relentless Rats", 3)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Relentless Rats": rats}))
    assert "copies" not in kinds(warnings)


def test_two_copies_of_an_ordinary_card_is_a_copies_warning():
    warnings = legality_warnings(deck([("Llanowar Elves", 2)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Llanowar Elves": ELF}))
    assert "copies" in kinds(warnings)


def test_a_card_outside_the_commanders_colors_is_warned():
    rats = card("Relentless Rats", ("B",), "Creature — Rat")
    warnings = legality_warnings(deck([("Relentless Rats", 1)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Relentless Rats": rats}))
    assert [w.card for w in warnings if w.kind == "color_identity"] == ["Relentless Rats"]


def test_an_unknown_card_is_warned_and_does_not_stop_the_other_checks():
    warnings = legality_warnings(deck([("Made Up Card", 1), ("Llanowar Elves", 2)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Llanowar Elves": ELF}))
    assert kinds(warnings) == ["card_total", "copies", "unknown_card"]


def test_a_banned_card_is_warned():
    banned = card("Jeweled Lotus", ("C",), "Artifact", commander_legal="banned")
    warnings = legality_warnings(deck([("Jeweled Lotus", 1)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Jeweled Lotus": banned}))
    assert "banned" in kinds(warnings)


def test_a_non_legendary_creature_cannot_command():
    warnings = legality_warnings(deck([], commanders=(("Llanowar Elves", ELF),)), SavedCards({"Llanowar Elves": ELF}))
    assert "commander" in kinds(warnings)


def test_two_commanders_without_a_pairing_rule_are_warned():
    thrasios = card("Thrasios, Triton Hero", ("G", "U"), "Legendary Creature — Merfolk Wizard", "{4}: Scry 1, then draw a card.")
    warnings = legality_warnings(deck([], commanders=(("Kinnan, Bonder Prodigy", KINNAN), ("Thrasios, Triton Hero", thrasios))), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Thrasios, Triton Hero": thrasios}))
    assert "pairing" in kinds(warnings)


def test_two_partner_commanders_pair():
    a = card("Commander A", ("G",), "Legendary Creature — Human Warrior", "Partner")
    b = card("Commander B", ("U",), "Legendary Creature — Human Wizard", "Partner")
    warnings = legality_warnings(deck([], commanders=(("Commander A", a), ("Commander B", b))), SavedCards({"Commander A": a, "Commander B": b}))
    assert "pairing" not in kinds(warnings)


def test_a_commander_and_a_background_pair_with_no_commander_warning():
    a = card("Commander A", ("G",), "Legendary Creature — Human Warrior", "Choose a background")
    background = card("Folk Hero", ("G",), "Enchantment — Background", "Background")
    warnings = legality_warnings(deck([], commanders=(("Commander A", a), ("Folk Hero", background))), SavedCards({"Commander A": a, "Folk Hero": background}))
    assert [kind for kind in kinds(warnings) if kind in ("commander", "pairing")] == []


def test_a_background_cannot_command_alone():
    background = card("Folk Hero", ("G",), "Enchantment — Background", "Background")
    warnings = legality_warnings(deck([], commanders=(("Folk Hero", background),)), SavedCards({"Folk Hero": background}))
    assert "commander" in kinds(warnings)


def test_a_named_partner_needs_its_named_partner():
    a = card("Commander A", ("G",), "Legendary Creature — Human Warrior", "Partner with Commander B")
    c = card("Commander C", ("U",), "Legendary Creature — Human Wizard", "Partner")
    warnings = legality_warnings(deck([], commanders=(("Commander A", a), ("Commander C", c))), SavedCards({"Commander A": a, "Commander C": c}))
    assert "pairing" in kinds(warnings)


def test_a_total_other_than_100_is_warned_with_the_count():
    warnings = legality_warnings(deck([("Forest", 5)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Forest": FOREST}))
    total = [w for w in warnings if w.kind == "card_total"]
    assert len(total) == 1 and "6" in total[0].detail


def test_warnings_are_never_an_exception_for_a_draft():
    draft = deck([("Made Up Card", 2)])
    assert legality_warnings(draft, SavedCards({"Kinnan, Bonder Prodigy": KINNAN})) is not None
