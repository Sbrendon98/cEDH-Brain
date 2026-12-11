import dataclasses
from pathlib import Path

import pytest

from cedh_brain.field.field import (
    BASIC_LANDS,
    CommanderField,
    FieldEntry,
    build_field,
    cluster_key,
    entry_of_standing,
    normalise_cards,
)
from cedh_brain.snapshot import DECK_SIZE, Snapshot, Standing, Tournament, front_face

KINNAN = "Kinnan, Bonder Prodigy"
OTHER = "Tymna the Weaver"
THRASIOS = "Thrasios, Triton Hero"
ROGRAKH = "Rograkh, Son of Rohgahh"
KRAUM = "Kraum, Ludevic's Opus"
TAYAM = "Tayam, Luminous Enigma"
SAMPLE = Path(__file__).parent / "fixtures" / "field" / "kinnan-sample.jsonl.gz"
PAIRS = Path(__file__).parent / "fixtures" / "field" / "pairs-sample.jsonl.gz"
PAIR = frozenset({THRASIOS, OTHER})
DAY = 86_400
NOW = 1_800_000_000


def deck(*names, fill="Forest"):
    """A complete 100-card list: the named cards once each, Forest for the rest, plus one commander slot."""
    cards = tuple((name, None, 1) for name in names)
    return cards + ((fill, None, DECK_SIZE - 1 - len(names)),)


def standing(player, commanders=(KINNAN,), record=(1, 0, 2), cards=None):
    wins, draws, losses = record if record is not None else (None, None, None)
    return Standing(player, player, wins, draws, losses, tuple(commanders), cards)


def tournament(tid, standings, *, days_ago=0, top_cut=0, cut=(), cut_known=True):
    return Tournament(tid, tid, NOW - days_ago * DAY, top_cut, tuple(standings), frozenset(cut), cut_known)


def snapshot(*tournaments):
    return Snapshot(Path("unused.jsonl.gz"), tournaments)


def entry_of(field, player):
    (match,) = [entry for entry in field.entries if entry.player_id == player]
    return match


def three_tournaments():
    t1 = tournament(
        "t1",
        [
            standing("a", cards=deck("Sol Ring")),
            standing("b", cards=None),  # no decklist: excluded
            standing("c", cards=(("Sol Ring", None, 1), ("Forest", None, 97))),  # 99 cards with the commander: excluded
            standing("d", (OTHER,), cards=deck("Sol Ring")),  # other commander: excluded
        ],
        top_cut=0,
    )
    t2 = tournament(
        "t2",
        [standing("a", cards=deck("Mana Crypt")), standing("e", cards=deck("Mana Crypt")), standing("f", (OTHER,))],
        top_cut=2,
        cut={"a", "f"},
    )
    t3 = tournament(
        "t3",
        [standing("a", cards=deck("Mana Vault"), record=None), standing("g", cards=deck("Mana Vault"))],
        top_cut=2,
        cut={"g"},
        cut_known=False,
    )
    return snapshot(t1, t2, t3)


def test_only_entries_with_a_complete_deck_of_the_commander_enter_the_field():
    field = build_field(three_tournaments(), {KINNAN})
    assert [(entry.tid, entry.player_id) for entry in field.entries] == [
        ("t1", "a"),
        ("t2", "a"),
        ("t2", "e"),
        ("t3", "a"),
        ("t3", "g"),
    ]
    assert len(field) == 5
    assert field.commanders == (KINNAN,)


def test_a_commander_is_matched_by_its_front_face():
    field = build_field(three_tournaments(), {KINNAN + " // Back Side"})
    assert len(field) == 5
    assert field.commanders == (KINNAN,)


def test_top_cut_zero_gives_no_cut_outcome():
    t1_entries = [entry for entry in build_field(three_tournaments(), {KINNAN}).entries if entry.tid == "t1"]
    assert t1_entries and all(entry.cut is None for entry in t1_entries)


def test_known_cut_marks_players_in_it_true_and_the_rest_false():
    field = build_field(three_tournaments(), {KINNAN})
    by_key = {(entry.tid, entry.player_id): entry.cut for entry in field.entries}
    assert by_key[("t2", "a")] is True
    assert by_key[("t2", "e")] is False


def test_unknown_cut_gives_no_cut_outcome_even_for_a_player_listed_in_it():
    field = build_field(three_tournaments(), {KINNAN})
    by_key = {(entry.tid, entry.player_id): entry.cut for entry in field.entries}
    assert by_key[("t3", "g")] is None  # g is in cut_player_ids, but the tournament's cut is not known
    assert by_key[("t3", "a")] is None


def test_an_empty_player_id_in_a_known_cut_is_unknown_not_a_miss():
    t = tournament(
        "t1",
        [standing("", cards=deck("Sol Ring")), standing("a", cards=deck("Sol Ring"))],
        top_cut=2,
        cut={"a"},
    )
    by_player = {entry.player_id: entry.cut for entry in build_field(snapshot(t), {KINNAN}).entries}
    assert by_player == {"": None, "a": True}


def test_entries_with_empty_ids_are_their_own_clusters_and_equal_ids_share_one():
    def entry(player):
        return FieldEntry("t1", player, frozenset(), None, None, None, None, None, 4)

    assert cluster_key(0, entry("")) != cluster_key(1, entry(""))  # two empty ids in one tournament
    assert cluster_key(0, entry("p")) == cluster_key(7, entry("p")) == "p"
    assert cluster_key(3, entry("")) == cluster_key(3, entry(""))  # the same entry always gets the same key
    assert cluster_key(3, entry("")) != cluster_key(3, FieldEntry("t2", "", frozenset(), None, None, None, None, None, 4))
    assert cluster_key(0, entry("")) != "p"


def test_the_record_start_time_and_tournament_size_are_carried():
    field = build_field(three_tournaments(), {KINNAN})
    first, third = field.entries[0], field.entries[4]
    assert (first.wins, first.draws, first.losses) == (1, 0, 2)
    assert first.started_at == NOW
    assert first.tournament_size == 4  # all four standings of t1, whatever their decks
    assert entry_of(field, "e").tournament_size == 3
    last = [e for e in field.entries if (e.tid, e.player_id) == ("t3", "a")][0]
    assert (last.wins, last.draws, last.losses) == (None, None, None)
    assert third.tournament_size == 2


def test_cards_are_front_faces_without_basics_or_the_commander():
    snap = snapshot(tournament("t1", [standing("a", cards=deck("Sol Ring", fill="Island"))]))
    (entry,) = build_field(snap, {KINNAN}).entries
    assert entry.cards == frozenset({"Sol Ring"})


def test_basics_count_every_basic_land_by_quantity_and_are_unknown_without_a_list():
    cards = (
        ("Sol Ring", None, 1),
        ("Forest", None, 40),
        ("Snow-Covered Island", None, 20),
        ("Wastes", None, 5),
        ("Great Forest Druid", None, 1),
        ("Reliquary Tower", None, 32),
    )
    (entry,) = build_field(snapshot(tournament("t1", [standing("a", cards=cards)])), {KINNAN}).entries
    assert entry.basics == 65
    unlisted = entry_of_standing(tournament("t2", []), standing("b", cards=None), frozenset({KINNAN}))
    assert unlisted.basics is None


def test_a_non_basic_card_held_more_than_once_is_a_duplicate_with_its_count_and_basics_are_not():
    cards = (
        ("Sol Ring", None, 1),
        ("Counterspell", None, 2),
        ("Forest", None, 40),
    )
    entry = entry_of_standing(tournament("t1", []), standing("a", cards=cards), frozenset({KINNAN}))
    assert entry.duplicates == (("Counterspell", 2),)
    assert entry.cards == frozenset({"Sol Ring", "Counterspell"})
    assert entry.basics == 40


def test_since_days_keeps_only_the_window_before_the_newest_tournament():
    snap = snapshot(
        tournament("old", [standing("a", cards=deck("Sol Ring"))], days_ago=200),
        tournament("mid", [standing("b", cards=deck("Sol Ring"))], days_ago=100),
        tournament("new", [standing("c", cards=deck("Sol Ring"))], days_ago=0),
    )
    field = build_field(snap, {KINNAN}, since_days=180)
    assert [entry.tid for entry in field.entries] == ["mid", "new"]
    assert field.window_days == 180
    assert field.snapshot_span == (NOW - 100 * DAY, NOW)
    wide = build_field(snap, {KINNAN}, since_days=None)
    assert [entry.tid for entry in wide.entries] == ["old", "mid", "new"]
    assert wide.window_days is None
    assert wide.snapshot_span == (NOW - 200 * DAY, NOW)


def test_default_window_is_180_days():
    snap = snapshot(
        tournament("old", [standing("a", cards=deck("Sol Ring"))], days_ago=181),
        tournament("new", [standing("b", cards=deck("Sol Ring"))], days_ago=0),
    )
    field = build_field(snap, {KINNAN})
    assert [entry.tid for entry in field.entries] == ["new"]
    assert field.window_days == 180


def test_a_commander_nobody_played_gives_an_empty_field_not_an_error():
    field = build_field(three_tournaments(), {"Nobody the Unplayed"})
    assert field.entries == ()
    assert len(field) == 0
    assert field.snapshot_span is not None
    assert build_field(snapshot(), {KINNAN}).snapshot_span is None


def test_a_field_holds_only_decks_whose_commander_set_is_exactly_the_one_asked_for():
    pair_cards = (("Sol Ring", None, 1), ("Forest", None, 97))
    t = tournament(
        "t1",
        [
            standing("thrasios", (THRASIOS,), cards=deck("Sol Ring")),
            standing("pair", (THRASIOS, OTHER), cards=pair_cards),
            standing("tymna", (OTHER,), cards=deck("Sol Ring")),
            standing("rog", (ROGRAKH, THRASIOS), cards=pair_cards),
        ],
    )
    snap = snapshot(t)
    assert [entry.player_id for entry in build_field(snap, {THRASIOS}).entries] == ["thrasios"]
    assert [entry.player_id for entry in build_field(snap, {OTHER}).entries] == ["tymna"]
    assert [entry.player_id for entry in build_field(snap, PAIR).entries] == ["pair"]
    assert [entry.player_id for entry in build_field(snap, {ROGRAKH, THRASIOS}).entries] == ["rog"]


def test_the_field_does_not_care_about_commander_order():
    pair_cards = (("Sol Ring", None, 1), ("Forest", None, 97))
    snap = snapshot(tournament("t1", [standing("pair", (OTHER, THRASIOS), cards=pair_cards)]))
    assert len(build_field(snap, PAIR)) == 1
    assert len(build_field(snap, tuple(reversed(sorted(PAIR))))) == 1


def test_commander_sets_are_matched_on_their_front_faces_and_listed_sorted():
    pair_cards = (("Sol Ring", None, 1), ("Forest", None, 97))
    snap = snapshot(
        tournament("t1", [standing("pair", (OTHER + " // Back", THRASIOS + " // Other"), cards=pair_cards)])
    )
    field = build_field(snap, PAIR)
    assert len(field) == 1
    assert field.commanders == (THRASIOS, OTHER)


def test_build_field_refuses_a_bare_string_because_it_is_an_iterable_of_letters():
    with pytest.raises(TypeError, match="set of names"):
        build_field(snapshot(), KINNAN)


def test_normalise_drops_every_commander_of_the_set():
    names = [THRASIOS + " // Whatever", OTHER + " // Back", "Sol Ring"]
    assert normalise_cards(names, commanders=PAIR) == frozenset({"Sol Ring"})
    assert normalise_cards(names) == frozenset({THRASIOS, OTHER, "Sol Ring"})
    with pytest.raises(TypeError, match="set of names"):
        normalise_cards(names, commanders=THRASIOS)



def test_normalise_maps_both_spellings_of_a_card_to_one_name():
    names = ["Esika, God of the Tree // The Prismatic Bridge", "Esika, God of the Tree", "Sol Ring"]
    assert normalise_cards(names) == frozenset({"Esika, God of the Tree", "Sol Ring"})


def test_normalise_drops_every_basic_land_and_keeps_names_that_only_contain_one():
    names = [
        "Forest", "Island", "Swamp", "Mountain", "Plains", "Wastes",
        "Snow-Covered Forest", "Snow-Covered Island", "Snow-Covered Swamp",
        "Snow-Covered Mountain", "Snow-Covered Plains", "Snow-Covered Wastes",
        "Great Forest Druid", "Island of Wak-Wak", "Sol Ring",
    ]  # fmt: skip
    assert normalise_cards(names) == frozenset({"Great Forest Druid", "Island of Wak-Wak", "Sol Ring"})
    assert len(BASIC_LANDS) == 12


def test_normalise_drops_the_commander_on_its_front_face():
    names = [KINNAN + " // Whatever", "Sol Ring"]
    assert normalise_cards(names, commanders={KINNAN}) == frozenset({"Sol Ring"})
    assert normalise_cards(names) == frozenset({KINNAN, "Sol Ring"})


def test_a_card_with_quantity_two_is_one_name():
    assert normalise_cards(["Sol Ring", "Sol Ring"]) == frozenset({"Sol Ring"})


def test_the_field_entry_and_field_are_immutable():
    entry = FieldEntry("t", "p", frozenset(), None, None, None, None, None, 1)
    with pytest.raises(AttributeError):
        entry.wins = 1
    with pytest.raises(AttributeError):
        CommanderField((KINNAN,), (), None, None).window_days = 3


# The saved sample: Snapshot(path) holds 289 real Kinnan entries in 283 tournaments (measured: 289 entries, 283
# tournaments, 257 tournaments with a known top cut, 260 players, 263 entries in those tournaments).
@pytest.fixture(scope="module")
def sample_field():
    return build_field(Snapshot(SAMPLE), {KINNAN}, since_days=None)


def test_sample_has_the_measured_number_of_entries_and_tournaments(sample_field):
    assert len(sample_field) == 289
    assert len({entry.tid for entry in sample_field.entries}) == 283
    assert len({entry.player_id for entry in sample_field.entries}) == 260
    assert sum(entry.cut is not None for entry in sample_field.entries) == 263


def test_sample_window_of_180_days_keeps_every_entry():
    assert len(build_field(Snapshot(SAMPLE), {KINNAN})) == 289  # the sample was drawn from exactly that window


def test_sample_cards_never_hold_the_commander_or_a_basic_land(sample_field):
    for entry in sample_field.entries:
        assert KINNAN not in entry.cards
        assert not entry.cards & BASIC_LANDS
        assert "Forest" not in entry.cards


def test_sample_raw_names_do_use_both_spellings_so_the_check_below_means_something():
    raw = {name for t in Snapshot(SAMPLE).tournaments() for s in t.standings for name, _, _ in s.cards or ()}
    assert any(" // " in name for name in raw)
    assert any(front_face(name) in raw for name in raw if " // " in name)


def test_sample_normalised_names_have_no_pair_differing_only_by_a_back_face(sample_field):
    names = {name for entry in sample_field.entries for name in entry.cards}
    assert names
    assert not [name for name in names if " // " in name]
    assert not [name for name in names for other in names if other.startswith(name + " // ")]


def test_sample_deck_sizes_are_plausible(sample_field):
    # 99 main-deck cards minus the basics the deck plays: always under 99, and well above zero
    assert all(30 < len(entry.cards) <= 99 for entry in sample_field.entries)


# ---- a commander is a set of names, on the saved pair fixture (ten whole tournaments, 111 KB)


def reversed_half(snapshot):
    """A copy of the snapshot with every other deck's commander order reversed."""
    index = 0
    tournaments = []
    for tournament_ in snapshot.tournaments():
        standings = []
        for standing_ in tournament_.standings:
            if index % 2 == 0:
                standing_ = dataclasses.replace(standing_, commanders=tuple(reversed(standing_.commanders)))
            standings.append(standing_)
            index += 1
        tournaments.append(dataclasses.replace(tournament_, standings=tuple(standings)))
    return Snapshot(Path("unused.jsonl.gz"), tournaments)


def pair_fixture_field(commanders, **kwargs):
    return build_field(Snapshot(PAIRS), commanders, since_days=None, **kwargs)


def test_the_pair_fixture_holds_exactly_the_decks_of_the_set():
    assert len(pair_fixture_field(PAIR)) == 22
    assert len(pair_fixture_field(tuple(reversed(sorted(PAIR))))) == 22
    assert len(pair_fixture_field({THRASIOS})) == 0
    assert len(pair_fixture_field({KRAUM, OTHER})) == 68
    assert len(pair_fixture_field({TAYAM})) == 12


def test_the_pair_fixture_is_unchanged_when_half_its_decks_reverse_their_commanders():
    assert len(build_field(reversed_half(Snapshot(PAIRS)), PAIR, since_days=None)) == 22


@pytest.mark.parametrize(("min_players", "expected"), [(None, 22), (1, 22), (24, 22), (25, 18), (50, 16), (80, 12), (90, 5)])
def test_a_minimum_tournament_size_keeps_only_the_bigger_events(min_players, expected):
    field = pair_fixture_field(PAIR, min_players=min_players)
    assert len(field) == expected
    assert field.min_players == min_players


def test_a_minimum_size_that_keeps_nothing_gives_an_empty_field():
    field = pair_fixture_field(PAIR, min_players=101)
    assert field.entries == () and len(field) == 0
    assert field.min_players == 101


@pytest.mark.parametrize("bad", [0, -3])
def test_a_minimum_below_one_is_refused_with_a_message_naming_it(bad):
    with pytest.raises(ValueError, match="min_players"):
        build_field(snapshot(), {KINNAN}, min_players=bad)


def test_an_entry_of_a_tournament_without_a_cut_has_top_cut_size_zero():
    entries = build_field(snapshot(tournament("t", [standing("a", cards=deck("X"))])), {KINNAN}, since_days=None).entries
    assert [e.top_cut for e in entries] == [0]
    entries = build_field(
        snapshot(tournament("t", [standing("a", cards=deck("X"))], top_cut=4)), {KINNAN}, since_days=None
    ).entries
    assert [e.top_cut for e in entries] == [4]


def test_an_entry_carries_its_tournament_name_and_player_name():
    snap = snapshot(
        Tournament("t1", "Big Event", NOW, 0, (Standing("Logan Guenther", "id1", 1, 0, 2, (KINNAN,), deck("Sol Ring")),), frozenset(), True)
    )
    (entry,) = build_field(snap, {KINNAN}, since_days=None).entries
    assert (entry.tournament_name, entry.player_name) == ("Big Event", "Logan Guenther")
