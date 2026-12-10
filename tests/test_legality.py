import json
from pathlib import Path

from cedh_brain.cards.resolve import resolve_deck
from cedh_brain.cards.store import CardData, CardStore
from cedh_brain.deck import CardEntry, Deck
from cedh_brain.legality import legality_warnings
from tests.scryfall_fakes import CollectionFetcher, scryfall_card

FIXTURES = Path(__file__).parent / "fixtures" / "scryfall"


def saved_card(slug):
    return CardData.from_scryfall(json.loads((FIXTURES / f"{slug}.json").read_text()))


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

    def get_many(self, names):
        return {name: self.cards.get(name) for name in names}


KINNAN = card("Kinnan, Bonder Prodigy", ("G", "U"), "Legendary Creature — Human Artificer")
FOREST = card("Forest", (), "Basic Land — Forest")
ELF = card("Llanowar Elves")
THRASIOS = saved_card("thrasios-triton-hero")
WILSON = saved_card("wilson-refined-grizzly")
FOLK_HERO = saved_card("folk-hero")
SEVEN_DWARVES = saved_card("seven-dwarves")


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


def test_seven_dwarves_allows_seven_copies():
    warnings = legality_warnings(deck([("Seven Dwarves", 7)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Seven Dwarves": SEVEN_DWARVES}))
    assert "copies" not in kinds(warnings)


def test_a_single_copy_of_a_card_with_an_unlisted_number_word_is_not_a_copies_warning():
    odd = card("Odd Horde", ("G",), "Creature — Elf", "A deck can have up to thirty cards named Odd Horde.")
    warnings = legality_warnings(deck([("Odd Horde", 1)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Odd Horde": odd}))
    assert "copies" not in kinds(warnings)


def test_eight_dwarves_is_a_copies_warning():
    warnings = legality_warnings(deck([("Seven Dwarves", 8)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Seven Dwarves": SEVEN_DWARVES}))
    assert "copies" in kinds(warnings)


def test_a_card_outside_the_commanders_colors_is_warned():
    rats = card("Relentless Rats", ("B",), "Creature — Rat")
    warnings = legality_warnings(deck([("Relentless Rats", 1)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Relentless Rats": rats}))
    assert [w.card for w in warnings if w.kind == "color_identity"] == ["Relentless Rats"]


def test_an_unknown_card_is_warned_and_does_not_stop_the_other_checks():
    warnings = legality_warnings(deck([("Made Up Card", 1), ("Llanowar Elves", 2)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Llanowar Elves": ELF}))
    assert kinds(warnings) == ["card_total", "copies", "unknown_card"]


def test_an_unknown_commander_does_not_produce_color_identity_warnings():
    rats = card("Relentless Rats", ("B",), "Creature — Rat")
    warnings = legality_warnings(deck([("Relentless Rats", 1)], commanders=(("Off-List Commander", None),)), SavedCards({"Relentless Rats": rats}))
    assert "unknown_card" in kinds(warnings)
    assert "color_identity" not in kinds(warnings)


def test_a_deck_with_no_commanders_does_not_produce_color_identity_warnings():
    rats = card("Relentless Rats", ("B",), "Creature — Rat")
    warnings = legality_warnings(deck([("Relentless Rats", 1)], commanders=()), SavedCards({"Relentless Rats": rats}))
    assert "color_identity" not in kinds(warnings)


def test_a_deck_with_no_commander_is_warned_that_the_commander_rules_were_not_checked():
    rats = card("Relentless Rats", ("B",), "Creature — Rat")
    warnings = legality_warnings(deck([("Relentless Rats", 1)], commanders=()), SavedCards({"Relentless Rats": rats}))
    assert [w.kind for w in warnings if w.kind == "no_commander"] == ["no_commander"]


def test_a_deck_with_a_commander_has_no_no_commander_warning():
    warnings = legality_warnings(deck([], commanders=(("Kinnan, Bonder Prodigy", KINNAN),)), SavedCards({"Kinnan, Bonder Prodigy": KINNAN}))
    assert "no_commander" not in kinds(warnings)


def test_a_banned_card_is_warned():
    banned = card("Jeweled Lotus", ("C",), "Artifact", commander_legal="banned")
    warnings = legality_warnings(deck([("Jeweled Lotus", 1)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Jeweled Lotus": banned}))
    assert "banned" in kinds(warnings)


def test_a_non_legendary_creature_cannot_command():
    warnings = legality_warnings(deck([], commanders=(("Llanowar Elves", ELF),)), SavedCards({"Llanowar Elves": ELF}))
    assert "commander" in kinds(warnings)


def test_a_card_that_says_can_be_your_commander_is_accepted():
    teferi = card("Teferi, Temporal Archmage", ("U",), "Legendary Planeswalker — Teferi", "Teferi, Temporal Archmage can be your commander.")
    warnings = legality_warnings(deck([], commanders=(("Teferi, Temporal Archmage", teferi),)), SavedCards({"Teferi, Temporal Archmage": teferi}))
    assert "commander" not in kinds(warnings)


def test_two_commanders_without_a_pairing_rule_are_warned():
    warnings = legality_warnings(deck([], commanders=(("Kinnan, Bonder Prodigy", KINNAN), ("Thrasios, Triton Hero", THRASIOS))), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Thrasios, Triton Hero": THRASIOS}))
    assert "pairing" in kinds(warnings)


def test_two_partner_commanders_pair():
    vial_smasher = card("Vial Smasher the Fierce", ("B", "R"), "Legendary Creature — Goblin Berserker", "Partner (You can have two commanders if both have partner.)")
    warnings = legality_warnings(deck([], commanders=(("Thrasios, Triton Hero", THRASIOS), ("Vial Smasher the Fierce", vial_smasher))), SavedCards({"Thrasios, Triton Hero": THRASIOS, "Vial Smasher the Fierce": vial_smasher}))
    assert "pairing" not in kinds(warnings)


def test_two_friends_forever_commanders_pair():
    a = card("Commander A", ("G",), "Legendary Creature — Human Warrior", "Friends forever (You can have two commanders if both have friends forever.)")
    b = card("Commander B", ("U",), "Legendary Creature — Human Wizard", "Friends forever (You can have two commanders if both have friends forever.)")
    warnings = legality_warnings(deck([], commanders=(("Commander A", a), ("Commander B", b))), SavedCards({"Commander A": a, "Commander B": b}))
    assert "pairing" not in kinds(warnings)


def test_two_doctor_companions_pair():
    a = card("Commander A", ("G",), "Legendary Creature — Time Lord Doctor", "Doctor's companion (You can have two commanders if the other is the Doctor.)")
    b = card("Commander B", ("U",), "Legendary Creature — Time Lord Doctor", "Doctor's companion (You can have two commanders if the other is the Doctor.)")
    warnings = legality_warnings(deck([], commanders=(("Commander A", a), ("Commander B", b))), SavedCards({"Commander A": a, "Commander B": b}))
    assert "pairing" not in kinds(warnings)


def test_a_commander_and_a_background_pair_with_no_commander_warning():
    warnings = legality_warnings(deck([], commanders=(("Wilson, Refined Grizzly", WILSON), ("Folk Hero", FOLK_HERO))), SavedCards({"Wilson, Refined Grizzly": WILSON, "Folk Hero": FOLK_HERO}))
    assert [kind for kind in kinds(warnings) if kind in ("commander", "pairing")] == []


def test_a_background_cannot_command_alone():
    warnings = legality_warnings(deck([], commanders=(("Folk Hero", FOLK_HERO),)), SavedCards({"Folk Hero": FOLK_HERO}))
    assert "commander" in kinds(warnings)


def test_a_named_partner_needs_its_named_partner():
    a = card("Commander A", ("G",), "Legendary Creature — Human Warrior", "Partner with Commander B")
    c = card("Commander C", ("U",), "Legendary Creature — Human Wizard", "Partner")
    warnings = legality_warnings(deck([], commanders=(("Commander A", a), ("Commander C", c))), SavedCards({"Commander A": a, "Commander C": c}))
    assert "pairing" in kinds(warnings)


def test_two_named_partners_pair_when_either_names_the_other():
    a = card("Commander A", ("G",), "Legendary Creature — Human Warrior", "Partner with Commander B")
    b = card("Commander B", ("U",), "Legendary Creature — Human Wizard", "Flying")
    for first, second in ((("Commander A", a), ("Commander B", b)), (("Commander B", b), ("Commander A", a))):
        warnings = legality_warnings(deck([], commanders=(first, second)), SavedCards({"Commander A": a, "Commander B": b}))
        assert "pairing" not in kinds(warnings)


def test_a_friends_forever_commander_does_not_pair_with_one_that_lacks_the_keyword():
    a = card("Commander A", ("G",), "Legendary Creature — Human Warrior", "Friends forever (You can have two commanders if both have friends forever.)")
    b = card("Commander B", ("U",), "Legendary Creature — Human Wizard", "Flying")
    warnings = legality_warnings(deck([], commanders=(("Commander A", a), ("Commander B", b))), SavedCards({"Commander A": a, "Commander B": b}))
    assert "pairing" in kinds(warnings)


def test_a_total_other_than_100_is_warned_with_the_count():
    warnings = legality_warnings(deck([("Forest", 5)]), SavedCards({"Kinnan, Bonder Prodigy": KINNAN, "Forest": FOREST}))
    total = [w for w in warnings if w.kind == "card_total"]
    assert len(total) == 1 and "6" in total[0].detail


def test_warnings_are_never_an_exception_for_a_draft():
    draft = deck([("Made Up Card", 2)])
    assert legality_warnings(draft, SavedCards({"Kinnan, Bonder Prodigy": KINNAN})) is not None


def test_legality_warnings_ask_scryfall_once_for_the_whole_deck_and_not_again_after_a_resolve(tmp_path):
    names = [("Sol Ring", 1), ("Forest", 1), ("Counterspell", 1)]
    pool = [scryfall_card("Kinnan, Bonder Prodigy"), *(scryfall_card(name) for name, _ in names)]
    fetch = CollectionFetcher(pool)
    store = CardStore(tmp_path / "cards", fetch)
    the_deck = deck(names)
    legality_warnings(the_deck, store)
    assert len(fetch.calls) == 1
    assert fetch.sent() == ["Kinnan, Bonder Prodigy", "Sol Ring", "Forest", "Counterspell"]
    resolve_deck(the_deck, store)
    legality_warnings(the_deck, store)
    assert len(fetch.calls) == 1


def test_legality_warnings_after_resolve_deck_make_no_request(tmp_path):
    names = [("Sol Ring", 1), ("Nope", 1)]
    fetch = CollectionFetcher([scryfall_card("Kinnan, Bonder Prodigy"), scryfall_card("Sol Ring")])
    store = CardStore(tmp_path / "cards", fetch)
    the_deck = deck(names)
    resolve_deck(the_deck, store)
    assert len(fetch.calls) == 1
    legality_warnings(the_deck, store)
    assert len(fetch.calls) == 1
