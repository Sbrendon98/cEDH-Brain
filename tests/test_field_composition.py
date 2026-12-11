"""The deck's composition against the field: its counts, the field's middle halves, and where the deck sits."""
from __future__ import annotations

from dataclasses import replace

import pytest

from cedh_brain.deckstats.composition import composition
from cedh_brain.field.composition import deck_composition, field_composition
from cedh_brain.field.field import CommanderField, FieldEntry, entry_of_standing
from cedh_brain.snapshot import Standing, Tournament
from tests.helpers import card, resolved_card, resolved_deck

KINNAN = "Kinnan, Bonder Prodigy"
SOL_RING = "Sol Ring"
FOREST = card("Forest", type_line="Basic Land — Forest")


def creature(name, cost="{2}"):
    return card(name, mana_cost=cost, type_line="Creature — Elf")


class Library:
    """Stands in for CardStore.get_many: names it holds answer with their data, every other name answers None."""

    def __init__(self, cards):
        self.cards = cards
        self.calls = []

    def __call__(self, names):
        names = list(names)
        self.calls.append(names)
        return {name: self.cards.get(name) for name in names}


def library_of(*extra):
    cards = {SOL_RING: card(SOL_RING, mana_cost="{1}", type_line="Artifact")}
    cards.update({data.name: data for data in extra})
    return Library(cards)


def field_entry(tid, cards, basics):
    return FieldEntry(tid, f"p{tid}", frozenset(cards), None, None, None, None, None, 16, basics=basics)


def field_of(*entries):
    return CommanderField((KINNAN,), tuple(entries), 180, None)


def rows_by_label(result):
    return {row.label: row for row in result.rows}


def deck_with_lands(count):
    return composition(resolved_deck(cards=(resolved_card("Forest", count, data=FOREST),)))


# A field of five decks: deck i holds i creatures costing {2} and Sol Ring, with 30, 34, 35, 36 and 40 basics.
FIVE_DECKS = [(30, 1), (34, 2), (35, 3), (36, 4), (40, 5)]


def five_deck_field():
    entries = []
    cards = []
    for i, (basics, creatures) in enumerate(FIVE_DECKS):
        names = [f"Creature {i}.{j}" for j in range(creatures)]
        cards += [creature(name) for name in names]
        entries.append(field_entry(f"t{i}", [SOL_RING, *names], basics))
    return field_of(*entries), library_of(*cards)


def test_field_means_and_middle_halves_are_exact_on_known_decks():
    field, library = five_deck_field()

    result = field_composition(field, composition(resolved_deck()), library)

    rows = rows_by_label(result)
    assert (result.decks, result.compared, result.unresolved, result.reason) == (5, 5, (), None)
    assert len(library.calls) == 1
    assert (rows["Lands"].mean, rows["Lands"].lower, rows["Lands"].upper) == (35, 34, 36)
    assert rows["Lands"].decks == 5
    assert (rows["Nonlands"].mean, rows["Nonlands"].lower, rows["Nonlands"].upper) == (4, 3, 5)
    assert (rows["Creature"].mean, rows["Creature"].lower, rows["Creature"].upper) == (3, 2, 4)
    assert (rows["Artifact"].mean, rows["Artifact"].lower, rows["Artifact"].upper) == (1, 1, 1)
    assert (rows["Mana value 0"].mean, rows["Mana value 1"].mean) == (0, 1)
    assert (rows["Mana value 2"].mean, rows["Mana value 2"].lower, rows["Mana value 2"].upper) == (3, 2, 4)
    assert rows["Mana value 7+"].mean == 0
    assert (rows["Sorcery"].mean, rows["Sorcery"].lower, rows["Sorcery"].upper, rows["Sorcery"].deck) == (0, 0, 0, 0)
    assert (rows["Mana value 4"].mean, rows["Mana value 4"].deck, rows["Mana value 4"].position) == (0, 0, "inside")
    assert rows["Nonland mana value"].mean == pytest.approx(1.71)
    assert rows["Nonland mana value"].lower == pytest.approx(5 / 3)
    assert rows["Nonland mana value"].upper == pytest.approx(1.8)


def test_the_field_rows_cover_every_card_type_lands_nonlands_and_the_curve_buckets():
    field, library = five_deck_field()

    rows = rows_by_label(field_composition(field, composition(resolved_deck()), library))

    assert {"Creature", "Artifact", "Sorcery", "Lands", "Nonlands", "Nonland mana value"} <= rows.keys()
    curve_labels = [label for label in rows if label.startswith("Mana value")]
    assert curve_labels == [f"Mana value {value}" for value in range(7)] + ["Mana value 7+"]


@pytest.mark.parametrize(
    ("lands", "position"),
    [(38, "above"), (37, "inside"), (36, "inside"), (35, "inside"), (34, "below")],
)
def test_a_deck_is_above_inside_or_below_the_middle_half(lands, position):
    # the field's lands are 33, 35, 36, 37 and 39: the middle half is 35 to 37
    field = field_of(*(field_entry(f"t{basics}", [SOL_RING], basics) for basics in (33, 35, 36, 37, 39)))

    result = field_composition(field, deck_with_lands(lands), library_of())

    lands_row = rows_by_label(result)["Lands"]
    assert (lands_row.lower, lands_row.upper) == (35, 37)
    assert lands_row.deck == lands
    assert lands_row.position == position


def test_a_field_without_nonlands_gives_the_nonland_mana_value_no_spread():
    field = field_of(field_entry("t0", [], 36), field_entry("t1", [], 38))
    row = rows_by_label(field_composition(field, composition(resolved_deck()), library_of()))["Nonland mana value"]
    assert (row.decks, row.mean, row.lower, row.upper, row.position) == (0, None, None, None, None)


def test_a_deck_with_an_unknown_card_is_left_out_and_the_card_is_named():
    field = field_of(
        field_entry("t0", [SOL_RING], 30),
        field_entry("t1", [SOL_RING], 32),
        field_entry("t2", [SOL_RING, "Mystery Card"], 34),
        field_entry("t3", [SOL_RING], 36),
    )

    result = field_composition(field, composition(resolved_deck()), library_of())

    lands_row = rows_by_label(result)["Lands"]
    assert (result.decks, result.compared, result.unresolved) == (4, 3, ("Mystery Card",))
    assert lands_row.decks == 3
    assert lands_row.mean == pytest.approx(98 / 3)
    assert (lands_row.lower, lands_row.upper) == (31, 34)


def test_a_field_with_no_fully_resolved_deck_reports_no_comparison_and_the_reason():
    field = field_of(field_entry("t0", [SOL_RING, "Mystery Card"], 30), field_entry("t1", ["Other Mystery"], 32))

    result = field_composition(field, composition(resolved_deck()), library_of())

    assert (result.decks, result.compared, result.rows) == (2, 0, ())
    assert result.reason == (
        "no deck of the 2 in the field could be compared; unresolved cards: Mystery Card, Other Mystery"
    )


def test_an_empty_field_reports_no_comparison_and_the_reason():
    result = field_composition(field_of(), composition(resolved_deck()), library_of())

    assert (result.decks, result.compared, result.rows) == (0, 0, ())
    assert result.reason == "the field has no decks"


def test_a_field_entry_without_a_list_counts_toward_the_field_but_is_not_compared():
    field = field_of(field_entry("t0", [SOL_RING], 30), field_entry("t1", [SOL_RING, "Unlisted Card"], None))

    library = library_of()
    result = field_composition(field, composition(resolved_deck()), library)

    assert (result.decks, result.compared, result.without_list) == (2, 1, 1)
    assert library.calls == [[SOL_RING]]
    assert rows_by_label(result)["Lands"].mean == 30


def test_the_nonland_mana_value_leaves_out_decks_without_nonlands_and_places_the_deck_among_the_rest():
    # field nonland averages: 2.5 (Sol Ring and a 4-drop) and 2.0 (a 2-drop); the lands-only deck has none
    field = field_of(
        field_entry("t0", [SOL_RING, "Four Drop"], 40),
        field_entry("t1", [], 40),
        field_entry("t2", ["Two Drop"], 40),
    )
    library = library_of(creature("Four Drop", "{4}"), creature("Two Drop", "{2}"))
    deck = composition(resolved_deck(cards=(resolved_card("Two Drop", data=creature("Two Drop", "{2}")),)))

    row = rows_by_label(field_composition(field, deck, library))["Nonland mana value"]

    assert row.decks == 2
    assert (row.mean, row.lower, row.upper) == (pytest.approx(2.25), pytest.approx(2.125), pytest.approx(2.375))
    assert row.deck == 2
    assert row.position == "below"


def test_a_field_deck_numbers_equal_composition_of_the_same_list():
    standing = Standing(
        "a",
        "a",
        1,
        0,
        2,
        (KINNAN,),
        (
            (SOL_RING, None, 1),
            ("Counterspell", None, 2),
            ("Baleful Strix", None, 1),
            ("Big Spell", None, 1),
            ("Dismal Lair", None, 1),
            ("Forest", None, 37),
            ("Snow-Covered Island", None, 2),
        ),
    )
    tournament = Tournament("t1", "t1", 0, 0, (standing,), frozenset(), False)
    entry = entry_of_standing(tournament, standing, frozenset({KINNAN}))
    snow_island = card("Snow-Covered Island", type_line="Basic Snow Land — Island")
    cards = {
        SOL_RING: card(SOL_RING, mana_cost="{1}", type_line="Artifact"),
        "Counterspell": card("Counterspell", mana_cost="{U}{U}", type_line="Instant"),
        "Baleful Strix": card("Baleful Strix", mana_cost="{U}{B}", type_line="Artifact Creature — Bird"),
        "Big Spell": card("Big Spell", mana_cost="{7}{R}", type_line="Sorcery"),
        "Dismal Lair": card("Dismal Lair", type_line="Land"),
    }
    copies = {"Counterspell": 2}
    from_list = composition(
        resolved_deck(
            cards=(
                *(resolved_card(name, copies.get(name, 1), data=data) for name, data in cards.items()),
                resolved_card("Forest", 37, data=FOREST),
                resolved_card("Snow-Covered Island", 2, data=snow_island),
            )
        )
    )

    from_field = deck_composition(entry, cards)

    assert from_field.types == from_list.types
    assert from_field.curve == from_list.curve
    assert (from_field.lands, from_field.nonlands) == (from_list.lands, from_list.nonlands)
    assert from_field.average_mana_value == pytest.approx(from_list.average_mana_value)


def test_an_owner_deck_with_unresolved_cards_has_no_positions_and_names_them():
    field, library = five_deck_field()
    deck = replace(composition(resolved_deck()), missing=("Mystery Card",))

    result = field_composition(field, deck, library)

    assert result.own_missing == ("Mystery Card",)
    assert result.rows
    assert all(row.position is None for row in result.rows)


def test_a_spread_of_one_deck_gives_no_position():
    field = field_of(field_entry("t0", [SOL_RING], 30))

    row = rows_by_label(field_composition(field, deck_with_lands(40), library_of()))["Lands"]

    assert (row.decks, row.mean, row.deck, row.position) == (1, 30, 40, None)


def test_the_rows_have_unique_labels_and_the_land_type_is_not_repeated_beside_the_lands_row():
    field, library = five_deck_field()

    labels = [row.label for row in field_composition(field, composition(resolved_deck()), library).rows]

    assert len(labels) == len(set(labels))
    assert "Land" not in labels
