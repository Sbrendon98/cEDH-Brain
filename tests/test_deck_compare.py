import json
import urllib.error
from pathlib import Path

from cedh_brain.cards.resolve import resolve_deck
import cedh_brain.field.deck_compare as deck_compare_module
from cedh_brain.field.deck_compare import compare_decks
from cedh_brain.field.field import build_field
from cedh_brain.field.ratings import rate_deck
from cedh_brain.commanders import commander_set
from cedh_brain.importers.text import parse_decklist
from cedh_brain.combos import CREDIT as COMBO_CREDIT
from cedh_brain.field.presentation import TOP_DECK_CREDIT
from cedh_brain.snapshot import Snapshot, Standing, Tournament
from tests.helpers import card
from tests.test_deck_report import FakeStore, small_store

FIXTURES = Path(__file__).parent / "fixtures"
KINNAN_SAMPLE = FIXTURES / "field" / "kinnan-sample.jsonl.gz"
PAIRS_SAMPLE = FIXTURES / "field" / "pairs-sample.jsonl.gz"
KINNAN_TEXT = "// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n"
FIRST = KINNAN_TEXT + "1 Sol Ring\n1 Counterspell\n1 Basalt Monolith\n2 Forest\n"
SECOND = KINNAN_TEXT + "2 Sol Ring\n1 Beast Within\n1 Forest\n2 Island\n"
NO_OVERLAP_COMMANDER = "// Commander\n1 Thrasios, Triton Hero\n1 Tymna the Weaver\n// Main\n1 Sol Ring\n1 Forest\n"
EMPTY_PAYLOAD = {"results": {"included": [], "almostIncluded": []}}


def variant(combo_id, cards, templates=()):
    return {
        "id": combo_id,
        "uses": [{"card": {"name": name}} for name in cards],
        "requires": [{"template": {"name": name}} for name in templates],
        "produces": [{"feature": {"name": "Infinite mana"}}],
        "description": f"Steps of {combo_id}.",
    }


def payload(*combos):
    return {"results": {"included": list(combos), "almostIncluded": []}}


class Spellbook:
    """Answers the combo request with the payload of the first listed card that the deck's main deck holds."""

    def __init__(self, by_card):
        self.by_card = by_card
        self.calls = 0

    def __call__(self, url, headers, body=None):
        self.calls += 1
        names = {item["card"] for item in json.loads(body)["main"]}
        for card_name, found in self.by_card.items():
            if card_name in names:
                return json.dumps(found).encode()
        return json.dumps(EMPTY_PAYLOAD).encode()


def failing(url, headers, body=None):
    raise urllib.error.URLError("no combos today")


KINNAN = "Kinnan, Bonder Prodigy"


def kinnan_decks(tmp_path, count):
    """An in-memory snapshot of ``count`` Kinnan decks in one tournament, so a field of any size is exact."""
    standings = tuple(Standing(f"p{i}", f"p{i}", 2, 1, 1, (KINNAN,), (("Forest", "0c", 99),)) for i in range(count))
    tournament = Tournament("t1", "Cup", 1_700_000_000, 0, standings, frozenset())
    return Snapshot(tmp_path / "in-memory.jsonl.gz", tournaments=[tournament])


def store():
    return FakeStore(
        [
            *small_store().cards.values(),
            card("Mana Vault", mana_cost="{3}", type_line="Artifact"),
            card("Lotus Petal", mana_cost="{0}", type_line="Artifact", produced_mana=("U", "B", "R", "G")),
            card("Chrome Mox", mana_cost="{0}", type_line="Artifact"),
            card("Llanowar Elves", mana_cost="{G}", type_line="Creature — Elf Druid", produced_mana=("G",)),
            card("Tower Titan", mana_cost="{6}{G}{G}", type_line="Creature — Titan"),
        ]
    )


def resolved(text, the_store=None):
    return resolve_deck(parse_decklist(text), the_store or store())


def empty_snapshot(tmp_path):
    return Snapshot(tmp_path / "none.jsonl.gz")


def compare(first, second, tmp_path, *, snapshot=None, fetch=None, the_store=None, **options):
    return compare_decks(
        resolved(first, the_store),
        resolved(second, the_store),
        snapshot=snapshot or empty_snapshot(tmp_path),
        combo_cache=tmp_path / "combos",
        fetch=fetch or Spellbook({}),
        **options,
    )


def test_cards_only_in_each_deck_and_in_both_are_exact(tmp_path):
    comparison = compare(FIRST, SECOND, tmp_path)
    assert [(diff.name, diff.first, diff.second) for diff in comparison.only_first] == [
        ("Basalt Monolith", 1, 0),
        ("Counterspell", 1, 0),
    ]
    assert [(diff.name, diff.first, diff.second) for diff in comparison.only_second] == [("Beast Within", 0, 1)]
    assert [(diff.name, diff.first, diff.second) for diff in comparison.both] == [("Sol Ring", 1, 2)]


def test_basic_lands_are_counted_per_deck_not_listed(tmp_path):
    comparison = compare(FIRST, SECOND, tmp_path)
    names = [diff.name for diff in (*comparison.only_first, *comparison.only_second, *comparison.both)]
    assert "Forest" not in names and "Island" not in names
    assert (comparison.basics.first, comparison.basics.second) == (2, 3)


def test_the_mana_value_curves_differ_by_the_exact_counts(tmp_path):
    comparison = compare(FIRST, SECOND, tmp_path)
    assert comparison.first.composition.curve == {1: 1, 2: 1, 3: 1}
    assert comparison.second.composition.curve == {1: 2, 3: 1}
    text = "\n".join(comparison.lines())
    assert "mana value 1: first 1, second 2 (difference +1)" in text
    assert "mana value 2: first 1, second 0 (difference -1)" in text


def test_the_average_mana_value_is_compared(tmp_path):
    comparison = compare(FIRST, SECOND, tmp_path)
    assert comparison.first.composition.average_mana_value == 2.0
    assert comparison.second.composition.average_mana_value == 5 / 3
    assert "average mana value: first 2.00, second 1.67 (difference -0.33)" in "\n".join(comparison.lines())


def test_the_same_deck_twice_gives_no_differences(tmp_path):
    comparison = compare(FIRST, FIRST, tmp_path)
    assert comparison.only_first == () and comparison.only_second == ()
    assert [diff.first for diff in comparison.both] == [diff.second for diff in comparison.both]
    assert comparison.first.composition.curve == comparison.second.composition.curve
    assert comparison.first.composition.types == comparison.second.composition.types
    assert comparison.combos.only_first == () and comparison.combos.only_second == ()
    assert comparison.first_ratings == () and comparison.second_ratings == ()


def test_decks_with_different_commanders_are_said_not_comparable(tmp_path):
    comparison = compare(KINNAN_TEXT + "1 Sol Ring\n", NO_OVERLAP_COMMANDER, tmp_path)
    assert comparison.same_commanders is False
    assert "not comparable with each other" in "\n".join(comparison.lines())


def test_unresolved_cards_are_named_and_counted_as_missing(tmp_path):
    the_store = FakeStore([card for card in store().cards.values() if card.name != "Beast Within"])
    comparison = compare(FIRST, SECOND, tmp_path, the_store=the_store)
    assert comparison.second.composition.missing == ("Beast Within",)
    assert comparison.second.mana.missing == ("Beast Within",)
    assert "second unresolved cards: Beast Within" in "\n".join(comparison.lines())


def test_combos_are_compared_by_id_with_templates_noted(tmp_path):
    shared = variant("200", ["Sol Ring", "Basalt Monolith"], ["any creature"])
    fetch = Spellbook(
        {
            "Counterspell": payload(variant("100", ["Kinnan, Bonder Prodigy", "Sol Ring"]), shared),
            "Beast Within": payload(shared, variant("300", ["Beast Within", "Kinnan, Bonder Prodigy"])),
        }
    )
    comparison = compare(FIRST, SECOND, tmp_path, fetch=fetch)
    assert comparison.combos.both == ("200",)
    assert comparison.combos.only_first == ("100",)
    assert comparison.combos.only_second == ("300",)
    text = "\n".join(comparison.lines())
    assert "200: Sol Ring + Basalt Monolith" in text
    assert "also needs: any creature" in text
    assert "https://commanderspellbook.com/combo/200" in text


def test_a_deck_without_a_commander_gets_no_combos_and_says_why(tmp_path):
    comparison = compare("// Main\n1 Sol Ring\n", SECOND, tmp_path)
    assert comparison.combos is None
    assert "combos not compared: no commander was found in the deck list" in "\n".join(comparison.lines())


def test_a_combo_failure_does_not_stop_the_comparison(tmp_path):
    comparison = compare(FIRST, SECOND, tmp_path, fetch=failing)
    assert comparison.combos is None
    text = "\n".join(comparison.lines())
    assert "combos not compared: Commander Spellbook could not load combos" in text
    assert [diff.name for diff in comparison.only_first] == ["Basalt Monolith", "Counterspell"]


def test_same_commander_ratings_rate_only_the_unshared_cards_best_first(tmp_path):
    snapshot = Snapshot(KINNAN_SAMPLE)
    shared = "1 Mana Vault\n1 Sol Ring\n"
    first = (
        KINNAN_TEXT
        + shared
        + "1 Basalt Monolith\n1 Talisman of Curiosity\n1 Chord of Calling\n1 Mox Opal\n2 Forest\n1 Chrome Mox\n"
    )
    second = KINNAN_TEXT + shared + "1 Lotus Petal\n1 Island\n"
    comparison = compare(first, second, tmp_path, snapshot=snapshot, since_days=None)
    assert comparison.same_commanders is True
    field = build_field(snapshot, commander_set("Kinnan, Bonder Prodigy"), since_days=None)
    unshared = ["Basalt Monolith", "Talisman of Curiosity", "Chord of Calling", "Mox Opal", "Chrome Mox"]
    expected = rate_deck(field, unshared)
    assert [stat.name for stat in comparison.first_ratings] == [stat.name for stat in expected]
    measured = [stat.win_delta.shrunk for stat in comparison.first_ratings if stat.win_delta is not None]
    assert len(measured) >= 4
    assert measured == sorted(measured, reverse=True)
    assert {stat.name for stat in comparison.second_ratings} == {"Lotus Petal"}
    assert "Mana Vault" not in {stat.name for stat in comparison.first_ratings}
    assert all(
        stat.decks_with + stat.decks_without == len(field) for stat in comparison.first_ratings if stat.win_delta
    )


def test_different_commanders_rate_each_deck_in_its_own_field(tmp_path):
    snapshot = Snapshot(PAIRS_SAMPLE)
    kraum = "// Commander\n1 Kraum, Ludevic's Opus\n1 Tymna the Weaver\n// Main\n1 Mana Vault\n1 Sol Ring\n"
    comparison = compare(kraum, NO_OVERLAP_COMMANDER, tmp_path, snapshot=snapshot, since_days=None)
    assert comparison.first.field is not None and len(comparison.first.field) == 68
    assert comparison.second.field is not None and len(comparison.second.field) == 22
    [mana_vault] = comparison.first_ratings
    assert mana_vault.name == "Mana Vault"
    assert (mana_vault.decks_with, mana_vault.decks_without) == (68, 0)
    assert mana_vault.win_delta is None
    assert comparison.second_ratings == ()
    text = "\n".join(comparison.lines())
    assert "Mana Vault: n/a (" in text and "68 with / 0 without decks" in text
    assert "no ratings: field too small (22 decks, needs 30)" in text


def test_the_report_credits_each_source_that_gave_data(tmp_path):
    comparison = compare(FIRST, SECOND, tmp_path, snapshot=Snapshot(KINNAN_SAMPLE), since_days=None)
    assert "Card data from Scryfall" in comparison.credits
    assert "Combos from Commander Spellbook" in comparison.credits
    assert "Data provided by TopDeck.gg" in comparison.credits


def test_to_dict_is_json_with_the_same_numbers(tmp_path):
    comparison = compare(FIRST, SECOND, tmp_path)
    data = json.loads(json.dumps(comparison.to_dict()))
    assert data["composition"]["first"]["curve"] == {"1": 1, "2": 1, "3": 1}
    assert [row["name"] for row in data["cards"]["only_first"]] == ["Basalt Monolith", "Counterspell"]
    assert data["cards"]["basic_lands"] == {"first": 2, "second": 3}
    assert data["composition"]["first"]["curve"] == {"1": 1, "2": 1, "3": 1}
    assert data["same_commanders"] is True


def test_the_header_names_a_deck_without_a_commander_and_not_a_different_pair(tmp_path):
    comparison = compare(KINNAN_TEXT + "1 Sol Ring\n", "// Main\n1 Sol Ring\n", tmp_path)
    text = "\n".join(comparison.lines())
    assert "a deck with no commander has no field" in text
    assert "not comparable" not in text


def test_the_basic_land_difference_is_signed(tmp_path):
    text = "\n".join(compare(FIRST, SECOND, tmp_path).lines())
    assert "basic lands: first 2, second 3 (difference +1)" in text


def test_the_curve_shows_filled_buckets_only_and_the_overflow_bucket_last(tmp_path):
    comparison = compare(
        KINNAN_TEXT + "1 Tower Titan\n1 Sol Ring\n", KINNAN_TEXT + "1 Sol Ring\n", tmp_path, the_store=store()
    )
    text = "\n".join(comparison.lines())
    assert "mana value 7+: first 1, second 0 (difference -1)" in text
    assert "mana value 1: first 1, second 1 (difference +0)" in text
    assert "mana value 0:" not in text and "mana value 4:" not in text


def test_a_type_in_one_deck_only_is_counted_as_zero_in_the_other(tmp_path):
    text = "\n".join(
        compare(KINNAN_TEXT + "1 Llanowar Elves\n", KINNAN_TEXT + "1 Sol Ring\n", tmp_path, the_store=store()).lines()
    )
    assert "Creature: first 1, second 0 (difference -1)" in text
    assert "Artifact: first 0, second 1 (difference +1)" in text


def test_each_colour_prints_on_the_side_that_has_it(tmp_path):
    text = "\n".join(compare(FIRST, SECOND, tmp_path).lines())
    assert "pips U: first 2, second 0" in text
    assert "pips G: first 0, second 1" in text


def test_a_comparison_without_colored_cards_says_so(tmp_path):
    text = "\n".join(compare("// Main\n1 Sol Ring\n", "// Main\n2 Sol Ring\n", tmp_path).lines())
    assert "no colored pips or mana sources in either deck" in text


def test_an_average_with_no_nonland_cards_is_n_a_not_a_difference(tmp_path):
    comparison = compare(KINNAN_TEXT + "2 Forest\n", FIRST, tmp_path)
    assert "average mana value: first n/a (no nonland cards), second 2.00" in "\n".join(comparison.lines())


def test_a_field_is_rated_at_thirty_decks_and_not_below(tmp_path):
    short = "\n".join(
        compare(FIRST, SECOND, tmp_path / "a", snapshot=kinnan_decks(tmp_path, 29), since_days=None).lines()
    )
    assert "no ratings: field too small (29 decks, needs 30)" in short
    enough = "\n".join(
        compare(FIRST, SECOND, tmp_path / "b", snapshot=kinnan_decks(tmp_path, 30), since_days=None).lines()
    )
    assert "no ratings" not in enough
    assert "first (Kinnan, Bonder Prodigy), 30 decks in its field (exact), unshared cards:" in enough


def test_a_deck_with_every_card_in_the_other_says_so_in_a_rated_field(tmp_path):
    comparison = compare(FIRST, FIRST, tmp_path, snapshot=kinnan_decks(tmp_path, 30), since_days=None)
    assert "every card of this deck is in the other deck too" in "\n".join(comparison.lines())


def test_the_combo_cache_is_used_unless_a_refresh_is_asked(tmp_path):
    fetch = Spellbook({})
    compare(FIRST, SECOND, tmp_path, fetch=fetch)
    assert fetch.calls == 2
    compare(FIRST, SECOND, tmp_path, fetch=fetch)
    assert fetch.calls == 2
    compare(FIRST, SECOND, tmp_path, fetch=fetch, refresh_combos=True)
    assert fetch.calls == 4


def test_a_source_that_gave_data_is_credited_even_when_the_other_deck_has_none(tmp_path):
    comparison = compare("// Main\n1 Sol Ring\n", FIRST, tmp_path, snapshot=Snapshot(KINNAN_SAMPLE), since_days=None)
    assert COMBO_CREDIT in comparison.credits
    assert TOP_DECK_CREDIT in comparison.credits


def test_the_same_partner_pair_in_either_order_is_one_commander_set(tmp_path):
    kraum_first = "// Commander\n1 Kraum, Ludevic's Opus\n1 Tymna the Weaver\n// Main\n1 Sol Ring\n1 Mana Vault\n"
    tymna_first = "// Commander\n1 Tymna the Weaver\n1 Kraum, Ludevic's Opus\n// Main\n2 Sol Ring\n1 Forest\n"
    comparison = compare(kraum_first, tymna_first, tmp_path, snapshot=Snapshot(PAIRS_SAMPLE), since_days=None)
    text = "\n".join(comparison.lines())
    assert comparison.same_commanders is True
    assert "not comparable with each other" not in text
    assert "the commanders are the same in both decks" in text
    assert "first (Kraum, Ludevic's Opus / Tymna the Weaver), 68 decks in its field (exact), unshared cards:" in text


def test_the_same_commander_set_builds_one_field_and_different_sets_build_two(tmp_path, monkeypatch):
    built = []
    real = deck_compare_module.build_field

    def counting(snapshot, commanders, **options):
        built.append(commanders)
        return real(snapshot, commanders, **options)

    monkeypatch.setattr(deck_compare_module, "build_field", counting)
    compare(FIRST, SECOND, tmp_path, snapshot=kinnan_decks(tmp_path, 30), since_days=None)
    assert len(built) == 1
    built.clear()
    compare(FIRST, NO_OVERLAP_COMMANDER, tmp_path, snapshot=kinnan_decks(tmp_path, 30), since_days=None)
    assert len(built) == 2


def _keys_are_strings(value) -> bool:
    if isinstance(value, dict):
        return all(isinstance(key, str) and _keys_are_strings(item) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return all(_keys_are_strings(item) for item in value)
    return True


def test_to_dict_has_only_string_keys_before_any_json_round_trip(tmp_path):
    comparison = compare(FIRST, SECOND, tmp_path)
    assert _keys_are_strings(comparison.to_dict())

