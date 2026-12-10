from cedh_brain.fieldstats import (
    EntryStats,
    commander_entries,
    conversion_rate,
    conversion_score,
    entry_stats,
    is_reliable,
    meta_share,
    play_rate,
    win_rate,
)
from cedh_brain.snapshot import Snapshot, Standing, Tournament

KINNAN = "Kinnan, Bonder Prodigy"
OTHER = "Tymna the Weaver"


def standing(player, commander, wins=0, draws=0, losses=0, cards=(("Forest", "0c", 99),)):
    return Standing(player, player, wins, draws, losses, (commander,), cards)


def tournament(tid, standings, top_cut=0, cut=()):
    return Tournament(tid, tid, 1_700_000_000, top_cut, tuple(standings), frozenset(cut))


def test_entry_stats_add_up_games_and_top_cuts():
    pairs = [
        (tournament("t1", [standing("a", KINNAN), standing("b", KINNAN)], 4, {"a"}), standing("a", KINNAN, 3, 1, 0)),
        (tournament("t2", [standing("a", KINNAN), standing("b", KINNAN)], 4, {"b"}), standing("b", KINNAN, 1, 0, 3)),
    ]
    assert entry_stats(pairs) == EntryStats(entries=2, wins=4, draws=1, losses=3, top_cuts=2, expected_top_cuts=4.0)


def test_expected_top_cuts_count_only_tournaments_with_a_cut():
    field = [standing("a", KINNAN), standing("b", OTHER), standing("c", OTHER), standing("d", OTHER)]
    pairs = [(tournament("t1", field, 2), standing("a", KINNAN))]
    assert entry_stats(pairs).expected_top_cuts == 0.5


def test_win_rate_counts_draws_in_the_denominator():
    assert win_rate(EntryStats(1, 2, 1, 1, 0, 0.0)) == 0.5


def test_rates_are_none_instead_of_dividing_by_zero():
    empty = EntryStats(0, 0, 0, 0, 0, 0.0)
    assert win_rate(empty) is None
    assert conversion_rate(empty) is None
    assert conversion_score(EntryStats(5, 0, 0, 0, 1, 0.0)) is None


def test_rates_use_their_stated_formulas():
    stats = EntryStats(10, 4, 1, 5, 3, 2.5)
    assert conversion_rate(stats) == 0.3
    assert conversion_score(stats) == 120.0


def test_commander_entries_and_play_rate_from_a_snapshot(tmp_path):
    snapshot = Snapshot(tmp_path / "s.jsonl.gz")
    full = standing("a", KINNAN)
    with_card = Standing("b", "b", 0, 0, 0, (KINNAN,), (("Forest", "0c", 98), ("Sol Ring", "id", 1)))
    no_deck = Standing("c", "c", 0, 0, 0, (KINNAN,), None)
    snapshot.merge([tournament("t1", [full, with_card, no_deck, standing("d", OTHER)])])
    assert len(commander_entries(snapshot, KINNAN)) == 3
    assert play_rate(snapshot, KINNAN, "Sol Ring") == (1, 2)
    assert meta_share(snapshot, KINNAN) == 0.75


def test_a_commander_nobody_ran_has_no_entries(tmp_path):
    snapshot = Snapshot(tmp_path / "s.jsonl.gz")
    assert commander_entries(snapshot, KINNAN) == []
    assert entry_stats([]) is None
    assert meta_share(snapshot, KINNAN) == 0.0


def test_reliability_needs_30_entries():
    assert is_reliable(29) is False
    assert is_reliable(30) is True
