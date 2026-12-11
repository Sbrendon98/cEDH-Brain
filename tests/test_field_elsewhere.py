from pathlib import Path

import pytest

from cedh_brain.field import elsewhere as elsewhere_module
from cedh_brain.field.elsewhere import package_elsewhere
from cedh_brain.field.field import build_field
from cedh_brain.field.package import analyse_package
from cedh_brain.snapshot import Snapshot, Standing, Tournament

PAIRS = Path(__file__).parent / "fixtures" / "field" / "pairs-sample.jsonl.gz"
THRASIOS = "Thrasios, Triton Hero"
TYMNA = "Tymna the Weaver"
KRAUM = "Kraum, Ludevic's Opus"
YOSHIMARU = "Yoshimaru, Ever Faithful"
TAYAM = "Tayam, Luminous Enigma"
TITHE = "Smothering Tithe"


@pytest.fixture(scope="module")
def pairs():
    return Snapshot(PAIRS)


def test_the_pair_fixture_lists_the_other_pairs_that_play_the_card_and_not_the_home_pair(pairs):
    result = package_elsewhere(pairs, [TITHE], [], None, None, {THRASIOS, TYMNA})
    labels = [row.label for row in result.rows]
    assert labels == [f"{KRAUM} / {TYMNA}", f"{THRASIOS} / {YOSHIMARU}"]
    assert all(row.label != f"{THRASIOS} / {TYMNA}" for row in result.rows)


def test_the_counts_are_the_matching_and_all_decks_of_each_pair(pairs):
    rows = {row.label: row for row in package_elsewhere(pairs, [TITHE], [], None, None, {THRASIOS, TYMNA}).rows}
    kraum, yoshimaru = rows[f"{KRAUM} / {TYMNA}"], rows[f"{THRASIOS} / {YOSHIMARU}"]
    assert (kraum.decks, kraum.field_decks, kraum.play_rate) == (62, 68, 62 / 68)
    assert (yoshimaru.decks, yoshimaru.field_decks, yoshimaru.play_rate) == (13, 14, 13 / 14)


def test_a_pair_with_no_matching_deck_is_absent(pairs):
    labels = [row.label for row in package_elsewhere(pairs, [TITHE], [], None, None, {THRASIOS, TYMNA}).rows]
    assert all(TAYAM not in label for label in labels)


def test_each_row_is_the_same_comparison_as_the_in_field_package_analysis(pairs):
    row = next(
        r for r in package_elsewhere(pairs, [TITHE], [], None, None, {THRASIOS, TYMNA}).rows if r.label.startswith(KRAUM)
    )
    own = analyse_package(build_field(pairs, {KRAUM, TYMNA}, since_days=None), include=[TITHE])
    assert row.decks == own.decks and row.players == own.players
    assert row.win == own.win and row.conversion == own.conversion
    assert row.evidence == own.evidence


def test_the_reason_no_pooled_average_is_stated_exactly(pairs):
    result = package_elsewhere(pairs, [TITHE], [], None, None, {THRASIOS, TYMNA})
    assert result.reason == (
        "No average over all commanders is given: each commander has its own decks, cut rates and players, so one "
        "pooled number would mix them and say little about any one commander. Each row is compared only with its own "
        "commander's other decks."
    )


def test_a_card_of_the_home_commander_cannot_be_in_the_package(pairs):
    with pytest.raises(ValueError, match="commander"):
        package_elsewhere(pairs, [TYMNA], [], None, None, {THRASIOS, TYMNA})


def test_a_bare_string_home_is_refused(pairs):
    with pytest.raises(TypeError):
        package_elsewhere(pairs, [TITHE], [], None, None, THRASIOS)


NOW = 1_800_000_000
HOME = "Home Commander"
ONE = "Other One"
TWO = "Other Two"


def deck(*names):
    """A complete 100-card list: the named cards once each, Forest for the rest."""
    return tuple((name, None, 1) for name in names) + (("Forest", None, 99 - len(names)),)


def seat(player, commander, *names):
    return Standing(player, player, 1, 0, 2, (commander,), deck(*names))


def event(tid, standings, *, days_ago=0):
    return Tournament(tid, tid, NOW - days_ago * 86_400, 0, tuple(standings), frozenset(), True)


def hand_built(*tournaments):
    return Snapshot(Path("unused.jsonl.gz"), tournaments)


def test_a_set_with_one_player_on_a_side_has_a_point_value_and_no_difference():
    snap = hand_built(
        event(
            "t",
            [
                seat("a", ONE, "Card X"),
                seat("b", ONE, "Card X"),
                seat("c", ONE),
                seat("f", ONE),
                seat("d", TWO, "Card X"),
                seat("e", TWO),
            ],
        )
    )
    rows = {row.label: row for row in package_elsewhere(snap, ["Card X"], [], None, None, {HOME}).rows}
    lone = rows[TWO]
    assert (lone.decks, lone.players, lone.field_decks) == (1, 1, 2)
    assert lone.win.delta is None and lone.conversion.delta is None
    assert lone.win.with_.value is not None and lone.conversion.with_.value is None
    assert rows[ONE].win.delta is None
    assert rows[ONE].win.reason == "needs at least 5 players with a known result on each side"


def test_a_set_with_five_players_on_each_side_has_the_difference_and_its_interval():
    matching = [Standing(f"m{i}", f"m{i}", 1 + i % 3, 0, 3 - i % 3, (ONE,), deck("Card X")) for i in range(5)]
    rest = [Standing(f"r{i}", f"r{i}", i % 2, 0, 2, (ONE,), deck()) for i in range(5)]
    snap = hand_built(event("t", [*matching, *rest, seat("h", HOME, "Card X")]))
    row = package_elsewhere(snap, ["Card X"], [], None, None, {HOME}).rows[0]
    assert row.win.reason is None and row.win.delta is not None and row.win.low < row.win.high


def test_the_home_set_is_left_out_even_when_it_holds_the_package():
    snap = hand_built(event("t", [seat("a", HOME, "Card X"), seat("b", ONE, "Card X"), seat("c", ONE)]))
    result = package_elsewhere(snap, ["Card X"], [], None, None, {HOME})
    assert [row.label for row in result.rows] == [ONE]


def test_a_commander_of_another_set_is_a_card_only_where_a_deck_plays_it_in_its_ninety_nine():
    snap = hand_built(event("t", [seat("a", ONE, TWO), seat("b", ONE), seat("c", TWO), seat("d", TWO)]))
    rows = {row.label: row for row in package_elsewhere(snap, [TWO], [], None, None, {HOME}).rows}
    assert list(rows) == [ONE]
    assert (rows[ONE].decks, rows[ONE].field_decks) == (1, 2)


def test_a_set_whose_only_deck_is_excluded_by_the_package_is_absent():
    snap = hand_built(event("t", [seat("a", ONE, "Card X"), seat("b", ONE, "Card X"), seat("c", TWO)]))
    assert [row.label for row in package_elsewhere(snap, [], ["Card X"], None, None, {HOME}).rows] == [TWO]


def test_min_players_drops_the_small_tournaments_before_any_set_is_counted():
    snap = hand_built(
        event("small", [seat("a", ONE, "Card X"), seat("b", ONE)]),
        event("big", [seat("c", TWO, "Card X"), seat("d", TWO), seat("e", TWO), seat("f", TWO)]),
    )
    rows = package_elsewhere(snap, ["Card X"], [], None, 3, {HOME}).rows
    assert [row.label for row in rows] == [TWO]


def test_the_tournaments_are_listed_once_whatever_the_number_of_commander_sets(monkeypatch, pairs):
    reads = []
    original = Snapshot.tournaments

    def counting(self):
        reads.append(self)
        return original(self)

    monkeypatch.setattr(Snapshot, "tournaments", counting)
    rows = package_elsewhere(pairs, [TITHE], [], None, None, {THRASIOS, TYMNA}).rows
    assert len(rows) == 2
    assert len(reads) == 1


def test_only_a_set_with_a_matching_deck_is_analysed(monkeypatch):
    snap = hand_built(event("t", [seat("a", ONE, "Card X"), seat("b", ONE), seat("c", TWO), seat("d", TWO)]))
    analysed = []
    original = elsewhere_module.analyse_roles

    def counting(field, roles):
        analysed.append(field.commanders)
        return original(field, roles)

    monkeypatch.setattr(elsewhere_module, "analyse_roles", counting)
    rows = package_elsewhere(snap, ["Card X"], [], None, None, {HOME}).rows
    assert [row.label for row in rows] == [ONE]
    assert analysed == [(ONE,)]


def test_since_days_drops_a_set_that_only_played_before_the_window_and_keeps_a_recent_one():
    snap = hand_built(
        event("recent", [seat("a", ONE, "Card X"), seat("b", ONE)]),
        event("old", [seat("c", TWO, "Card X"), seat("d", TWO)], days_ago=200),
    )
    windowed = package_elsewhere(snap, ["Card X"], [], 180, None, {HOME}).rows
    everything = package_elsewhere(snap, ["Card X"], [], None, None, {HOME}).rows
    assert [row.label for row in windowed] == [ONE]
    assert [row.label for row in everything] == [ONE, TWO]


def test_min_players_changes_the_counts_of_a_set_that_is_kept():
    snap = hand_built(
        event("small", [seat("a", ONE, "Card X"), seat("b", ONE)]),
        event("big", [seat("c", ONE, "Card X"), seat("d", ONE), seat("e", ONE), seat("f", TWO)]),
    )
    everything = {row.label: row for row in package_elsewhere(snap, ["Card X"], [], None, None, {HOME}).rows}
    large = {row.label: row for row in package_elsewhere(snap, ["Card X"], [], None, 3, {HOME}).rows}
    assert (everything[ONE].decks, everything[ONE].field_decks) == (2, 5)
    assert (large[ONE].decks, large[ONE].field_decks) == (1, 3)
