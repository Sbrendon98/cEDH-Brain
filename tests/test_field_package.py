from collections import Counter
from pathlib import Path

import pytest

from cedh_brain.field.field import build_field
from cedh_brain.field.package import analyse_package, evidence_word
from cedh_brain.field.ratings import RatingRules, card_stats
from cedh_brain.snapshot import Snapshot
from tests.helpers_field import entry, field_of

PAIRS = Path(__file__).parent / "fixtures" / "field" / "pairs-sample.jsonl.gz"
THRASIOS = "Thrasios, Triton Hero"
TYMNA = "Tymna the Weaver"


@pytest.fixture(scope="module")
def pair_field():
    return build_field(Snapshot(PAIRS), {THRASIOS, TYMNA}, since_days=None)


def test_a_card_in_every_pair_deck_matches_all_and_has_no_difference(pair_field):
    held = Counter(name for e in pair_field.entries for name in e.cards)
    everywhere = sorted(name for name, n in held.items() if n == len(pair_field))
    assert everywhere
    result = analyse_package(pair_field, include=[everywhere[0]])
    assert result.decks == 22 and result.field_decks == 22 and result.share == 1.0
    assert result.win.delta is None and result.conversion.delta is None
    assert result.win.rest.value is None
    assert analyse_package(pair_field, exclude=[everywhere[0]]).decks == 0


def test_include_a_exclude_b_is_exactly_the_decks_with_a_without_b(pair_field):
    names = sorted({name for e in pair_field.entries for name in e.cards})
    a, b = next(
        (a, b)
        for a in names
        for b in names
        if 0 < sum(a in e.cards and b not in e.cards for e in pair_field.entries) < 22 and a != b
    )
    expected = sum(a in e.cards and b not in e.cards for e in pair_field.entries)
    result = analyse_package(pair_field, include=[a], exclude=[b])
    assert result.decks == expected
    assert result.decks == analyse_package(pair_field, include=[a], exclude=[b], any_=[b + "x"]).decks


def test_any_cards_never_change_the_count_and_are_counted_in_the_matching_decks():
    field = field_of([entry(0, {"A", "X"}, 3, 5, player="p0"), entry(1, {"A"}, 1, 5, player="p1"), entry(2, {"B"}, 1, 5, player="p2")])
    result = analyse_package(field, include=["A"], any_=["X", "Y"])
    assert result.decks == 2
    assert result.any_decks == {"X": 1, "Y": 0}
    assert result.never_seen == ("Y",)


def test_no_include_and_no_exclude_match_the_whole_field():
    field = field_of([entry(0, {"A"}, 3, 5, player="p0"), entry(1, {"B"}, 1, 5, player="p1")])
    result = analyse_package(field, any_=["A"])
    assert result.decks == 2 and result.share == 1.0


def test_an_include_never_seen_gives_zero_decks_and_is_named():
    field = field_of([entry(0, {"A"}, 3, 5, player="p0"), entry(1, {"B"}, 1, 5, player="p1")])
    result = analyse_package(field, include=["Ghost"])
    assert result.decks == 0 and result.never_seen == ("Ghost",)
    assert result.win.with_.value is None and result.win.delta is None and result.share == 0.0
    assert result.evidence is None
    assert any("never seen in this field" in note for note in result.notes)


def test_two_decks_of_one_player_count_as_one_cluster_and_one_player_has_no_interval():
    field = field_of(
        [
            entry(0, {"A"}, 3, 5, player="a"),
            entry(1, {"A"}, 2, 5, player="a"),
            entry(2, set(), 1, 5, player="b"),
            entry(3, set(), 4, 5, player="c"),
        ]
    )
    result = analyse_package(field, include=["A"])
    assert result.decks == 2 and result.players == 1 and result.games == 10
    assert result.win.with_.value == pytest.approx(0.5)
    assert result.win.with_.low is None
    assert result.win.delta is None and result.win.low is None
    assert result.win.rest.players == 2 and result.field_win.players == 3


def test_a_one_card_package_equals_the_card_ratings_raw_difference():
    field = field_of([entry(i, {"A"} if i % 3 else {"B"}, (i * 7) % 6, 5, cut=i % 4 == 0, player=f"p{i % 20}") for i in range(60)])
    stat = card_stats(field, ["A"], RatingRules(min_decks_with=1, min_decks_without=1, min_players=2))["A"]
    result = analyse_package(field, include=["A"])
    assert result.win.delta == pytest.approx(stat.win_delta.raw)
    assert result.win.with_.value == pytest.approx(stat.win_rate_with)
    assert result.win.rest.value == pytest.approx(stat.win_rate_without)
    assert result.games == stat.games_with


def test_the_difference_has_an_interval_and_the_field_average_sits_beside_it():
    field = field_of([entry(i, {"A"} if i % 2 else set(), (i * 7) % 6, 5, cut=i % 4 == 0, player=f"p{i}") for i in range(40)])
    result = analyse_package(field, include=["A"])
    assert result.win.low < result.win.delta < result.win.high
    assert result.field_win.value == pytest.approx(
        (result.win.with_.numerator + result.win.rest.numerator) / (result.games + result.win.rest.denominator)
    )
    assert result.conversion.delta is not None and result.field_conversion.value is not None
    assert "matching versus the rest" in result.reading


@pytest.mark.parametrize(
    ("decks", "word"), [(0, None), (1, "anecdotal"), (9, "anecdotal"), (10, "indicative"), (29, "indicative"), (30, "solid")]
)
def test_evidence_word_thresholds(decks, word):
    assert evidence_word(decks) == word


def test_the_evidence_rule_is_stated_and_basis_is_labelled():
    field = field_of([entry(0, {"A"}, 3, 5, player="p0")])
    result = analyse_package(field, include=["A"])
    assert result.evidence == "anecdotal"
    assert "fewer than 10" in result.evidence_rule and "30 or more" in result.evidence_rule
    assert "counted" in result.basis and "estimate" in result.basis


def test_basic_lands_and_commanders_are_refused():
    field = field_of([entry(0, {"A"}, 3, 5)])
    with pytest.raises(ValueError, match="basic land"):
        analyse_package(field, include=["Forest"])
    with pytest.raises(ValueError, match="commander"):
        analyse_package(field, exclude=["Kinnan, Bonder Prodigy"])


def test_a_package_needs_a_card_and_a_card_has_one_role():
    field = field_of([entry(0, {"A"}, 3, 5)])
    assert analyse_package(field).decks == 1
    with pytest.raises(ValueError, match="more than one"):
        analyse_package(field, include=["A"], exclude=["A"])


def test_names_match_on_the_front_face():
    field = field_of([entry(0, {"Fire"}, 3, 5, player="a"), entry(1, set(), 1, 5, player="b")])
    assert analyse_package(field, include=["Fire // Ice"]).decks == 1


def test_the_conversion_comparison_is_the_scaled_clustered_difference():
    from cedh_brain.field.estimates import difference, normal_interval

    field = field_of([entry(i, {"A"} if i % 2 else set(), 1, 5, cut=i % 4 == 0, player=f"p{i}") for i in range(40)])
    result = analyse_package(field, include=["A"])
    share = 0.25  # top cut 4 of 16 players
    with_ = [(f"p{i}", i % 4 == 0, share) for i in range(40) if i % 2]
    rest = [(f"p{i}", i % 4 == 0, share) for i in range(40) if not i % 2]
    expected = difference([(c, float(y), x) for c, y, x in with_], [(c, float(y), x) for c, y, x in rest])
    low, high = normal_interval(expected.delta, expected.se)
    assert (result.conversion.delta, result.conversion.low, result.conversion.high) == pytest.approx(
        (100 * expected.delta, 100 * low, 100 * high)
    )


def test_a_single_player_package_has_no_conversion_score():
    field = field_of([entry(0, {"A"}, 3, 5, cut=True, player="a"), entry(1, set(), 1, 5, cut=False, player="b"),
                      entry(2, set(), 1, 5, cut=False, player="c")])
    result = analyse_package(field, include=["A"])
    assert result.conversion.with_.value is None and result.conversion.delta is None
    assert result.win.with_.value == pytest.approx(0.6)


def test_roles_and_notes_are_reported():
    field = field_of([entry(0, {"A"}, 3, 5, player="a"), entry(1, {"B"}, 1, 5, player="b")])
    result = analyse_package(field, include=["A"], exclude=["B"], any_=["Ghost"])
    assert (result.include, result.exclude, result.any_) == (("A",), ("B",), ("Ghost",))
    assert not any("no deck matches" in note for note in result.notes)
    assert any("no deck matches" in note for note in analyse_package(field, include=["A", "B"]).notes)


def test_a_package_with_no_cards_matches_the_whole_field():
    field = field_of([entry(0, {"A"}, 3, 5, player="a"), entry(1, set(), 1, 5, player="b")])
    result = analyse_package(field)
    assert result.decks == 2 and result.share == 1.0


def test_both_commanders_of_a_pair_field_are_refused(pair_field):
    for name in (THRASIOS, TYMNA):
        with pytest.raises(ValueError, match="commander"):
            analyse_package(pair_field, include=[name])


def _players(matching: int, rest: int):
    """One deck per player: ``matching`` decks hold A, ``rest`` do not; wins and cuts vary (variance is not zero)."""
    held = [entry(i, {"A"}, 2 + i % 3, 5, cut=i % 2 == 0, player=f"w{i}") for i in range(matching)]
    not_held = [entry(matching + j, set(), j % 2, 5, cut=j % 3 == 0, player=f"r{j}") for j in range(rest)]
    return field_of(held + not_held)


@pytest.mark.parametrize(("matching", "rest"), [(4, 5), (5, 4), (4, 4), (1, 9)])
def test_a_side_with_under_five_players_has_no_difference_and_no_interval_and_says_why(matching, rest):
    result = analyse_package(_players(matching, rest), include=["A"])
    for comparison in (result.win, result.conversion):
        assert comparison.delta is None and comparison.low is None and comparison.high is None
        assert comparison.reason == "needs at least 5 players with a known result on each side"
        assert (comparison.with_.low is None) == (matching < 5) and (comparison.rest.low is None) == (rest < 5)
    assert result.win.with_.value is not None and result.win.rest.value is not None


@pytest.mark.parametrize(("matching", "rest"), [(5, 5), (5, 9), (9, 5)])
def test_both_sides_with_five_players_have_the_difference_and_its_interval(matching, rest):
    result = analyse_package(_players(matching, rest), include=["A"])
    assert result.win.reason is None and result.conversion.reason is None
    assert result.win.low < result.win.high and result.win.with_.low is not None and result.win.rest.low is not None
    assert result.win.delta == pytest.approx(result.win.with_.value - result.win.rest.value)


def test_only_players_with_a_known_result_count_toward_the_five_on_each_side():
    matching = [entry(i, {"A"}, 2 + i % 3, 5, cut=True, player=f"w{i}") for i in range(4)]
    unknown = entry(4, {"A"}, 0, 0, record=False, player="w4")
    rest = [entry(10 + j, set(), j % 2, 5, cut=True, player=f"r{j}") for j in range(5)]
    assert analyse_package(field_of(matching + [unknown] + rest), include=["A"]).win.delta is None
    known = entry(4, {"A"}, 3, 5, cut=True, player="w4")
    assert analyse_package(field_of(matching + [known] + rest), include=["A"]).win.delta is not None
    short = [entry(10 + j, set(), j % 2, 5, cut=True, player=f"r{j}") for j in range(4)]
    assert analyse_package(field_of(matching + [known] + short), include=["A"]).win.delta is None
