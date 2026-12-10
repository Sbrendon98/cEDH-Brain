import json
import math
import random
import time
from pathlib import Path

import pytest

from cedh_brain.combos import Combo, ComboReport, parse_combos
from cedh_brain.field.associations import (
    Build,
    ComboAssociation,
    builds,
    card_pairs,
    combo_associations,
    lift,
    log_odds,
    log_odds_se,
    staple_cards,
)
from cedh_brain.field.field import CommanderField, build_field
from cedh_brain.field.safeguards import split_by_tournament
from cedh_brain.snapshot import Snapshot
from tests.helpers_field import KINNAN, entry, field_of

SAMPLE = Path(__file__).parent / "fixtures" / "field" / "kinnan-sample.jsonl.gz"
COMBOS = Path(__file__).parent / "fixtures" / "spellbook" / "find-my-combos-kinnan-pool.json"


def pair_entries(seed=1, decks=400, games=5):
    """X in half the decks, Y in half, both together in 40% (80% of X's decks hold Y): lift 1.6.

    Six noise cards are independent coin flips. Ten decks share a tournament id, so the hash split puts whole
    tournaments (and about half of every card's decks) on each side.
    """
    rng = random.Random(seed)
    entries = []
    for i in range(decks):
        cards = {"Staple"}
        if i % 2 == 0:
            cards.add("X")
            if rng.random() < 0.8:
                cards.add("Y")
        elif rng.random() < 0.2:
            cards.add("Y")
        cards.update(f"N{k}" for k in range(6) if rng.random() < 0.5)
        wins = sum(rng.random() < 0.3 for _ in range(games))
        entries.append(entry(i, cards, wins, games, cut=wins >= 3, player=f"p{i}", tid=f"t{i // 10}"))
    return field_of(entries)


def test_a_planted_pair_is_confirmed_and_noise_pairs_rarely_are():
    result = card_pairs(pair_entries())
    labels = [finding.label for finding in result.findings]
    assert "X + Y" in labels
    x_y = next(finding for finding in result.findings if finding.label == "X + Y")
    assert x_y.estimate > 0 and x_y.confirmed
    assert "appear together more often than chance" in x_y.reason
    assert len([label for label in labels if label != "X + Y"]) <= 1
    # nine candidate cards (X, Y, Staple, N0..N5), every pair seen in at least 20 decks of the discovery half:
    # 9 choose 2 = 36
    assert result.tests_run == 36
    assert result.passed_discovery >= 1 and result.confirmed == len(result.findings)


def test_a_pair_that_only_exists_in_one_half_is_not_confirmed():
    # 60 decks by one player hold X and Y in tournaments that hash to the confirmation half; 340 decks in the
    # other half hold neither, so the discovery half has no X-Y decks and the pair is not even a candidate there.
    ids = [f"c{k}" for k in range(200)]
    discovery, confirmation = split_by_tournament(ids)
    confirmation_tids = sorted(confirmation)[:6]
    discovery_tids = sorted(discovery)[:34]
    assert set(confirmation_tids) <= confirmation and set(discovery_tids) <= discovery
    entries = [
        entry(index * 10 + j, {"X", "Y"}, 2, 5, tid=tid, player="star")
        for index, tid in enumerate(confirmation_tids)
        for j in range(10)
    ]
    entries += [
        entry(100 + index * 10 + j, set(), 2, 5, tid=tid, player=f"q{index}")
        for index, tid in enumerate(discovery_tids)
        for j in range(10)
    ]
    result = card_pairs(field_of(entries))
    assert "X + Y" not in [finding.label for finding in result.findings]
    assert result.tests_run == 0


def test_cards_are_chosen_within_each_half_so_a_card_rare_in_confirmation_cannot_confirm():
    # X is in 20% of the discovery half but only 6% of the confirmation half (below the 10% play rate there):
    # choosing candidate cards from the whole field would let the confirmation half test a pair it has no
    # standing to test, and X-Y would confirm. Chosen per half, the pair has no confirmation candidate.
    ids = [f"h{k}" for k in range(200)]
    discovery_tids, confirmation_tids = split_by_tournament(ids)
    discovery_tids, confirmation_tids = sorted(discovery_tids), sorted(confirmation_tids)
    entries = []
    for index, tid in enumerate(discovery_tids):
        for j in range(10):
            position = index * 10 + j
            entries.append(entry(position, {"X", "Y"} if position % 5 == 0 else set(), 2, 5, player=f"d{position}", tid=tid))
    for index, tid in enumerate(confirmation_tids):
        for j in range(10):
            position = index * 10 + j
            entries.append(entry(1000 + position, {"X", "Y"} if position % 17 == 0 else set(), 2, 5, player=f"c{position}", tid=tid))
    result = card_pairs(field_of(entries))
    labels = [finding.label for finding in result.findings]
    assert "X + Y" not in labels
    rejected = [finding for finding in result.unconfirmed if finding.label == "X + Y"]
    assert rejected and "no confirmation" in rejected[0].reason


def test_a_pair_below_the_play_rate_in_discovery_is_not_tested_even_when_the_field_average_clears_it():
    # 2,000 decks; X and Y together in exactly 200: 20 decks in two discovery tournaments and 180 in eighteen
    # confirmation ones. The field play rate is exactly 10%, so a whole-field selection would run the pair;
    # chosen per half, discovery sees only 2% and runs no test at all.
    ids = [f"h{k}" for k in range(200)]
    discovery_tids = sorted(split_by_tournament(ids)[0])
    confirmation_tids = sorted(split_by_tournament(ids)[1])
    entries = []
    for index, tid in enumerate(discovery_tids):
        for j in range(10):
            position = index * 10 + j
            pair = index < 2
            entries.append(entry(position, {"X", "Y"} if pair else set(), 2, 5, player=f"d{position}", tid=tid))
    for index, tid in enumerate(confirmation_tids):
        for j in range(10):
            position = index * 10 + j
            pair = index < 18
            entries.append(entry(1000 + position, {"X", "Y"} if pair else set(), 2, 5, player=f"c{position}", tid=tid))
    field = field_of(entries)
    holding = sum(1 for item in field.entries if {"X", "Y"} <= item.cards)
    assert holding == 200  # exactly 10% of the field
    result = card_pairs(field)
    assert result.tests_run == 0
    assert "X + Y" not in [finding.label for finding in result.findings]


def test_a_strongly_negative_pair_is_reported_as_less_often_with_its_sign():
    # 2,000 decks: X in 40%, Y in 40%, together in 4% -> lift = 80 * 2000 / (800 * 800) = 0.25, log-odds negative
    entries = []
    for i in range(2000):
        if i < 80:
            cards = {"X", "Y"}
        elif i < 800:
            cards = {"X"}
        elif i < 1520:
            cards = {"Y"}
        else:
            cards = set()
        entries.append(entry(i, cards, 2, 5, player=f"p{i}", tid=f"t{i // 10}"))
    result = card_pairs(field_of(entries))
    (finding,) = [item for item in result.findings if item.label == "X + Y"]
    assert finding.estimate < 0 and finding.interval[1] < 1
    assert "appear together less often than chance" in finding.reason
    # the likely range is exp(L +- 1.96 se) on the lift scale, not the log-odds scale
    row = next(item for item in result.details if (item.a, item.b) == ("X", "Y") and item.half == "confirmation")
    low = math.exp(row.log_odds - 1.96 * row.se)
    high = math.exp(row.log_odds + 1.96 * row.se)
    assert finding.interval == (pytest.approx(low), pytest.approx(high))
    assert finding.interval[0] > 0 and low > 0


def combo_entries(seed=2, decks=2000, games=40):
    """Combo Z in one deck in twenty wins 12 points more; combo W in as many is noise; cuts are independent.

    2,000 decks keep Z's 12 points from being dragged into the "without W" group: W's comparison group holds
    100 Z decks out of 1,900, a bias of about -0.006, well inside the noise.
    """
    rng = random.Random(seed)
    entries = []
    for i in range(decks):
        cards = {"Za", "Zb"} if i % 20 == 0 else ({"Wa", "Wb"} if i % 20 == 1 else {"Filler"})
        chance = 0.30 + (0.12 if i % 20 == 0 else 0.0)
        wins = sum(rng.random() < chance for _ in range(games))
        entries.append(entry(i, cards, wins, games, cut=rng.random() < 0.2, player=f"p{i}", tid=f"t{i // 10}"))
    return field_of(entries)


def combos_report():
    return ComboReport(
        included=(Combo("z", ("Za", "Zb")), Combo("w", ("Wa", "Wb")), Combo("gone", ("Za", "No Such Card"))),
        almost_included=(),
        retrieved_at="2026-12-10T00:00:00Z",
    )


def test_a_planted_combo_is_confirmed_and_its_deck_count_is_hand_counted():
    result = combo_associations(combo_entries(), combos_report())
    labels = [finding.label for finding in result.findings]
    assert "win: z: Za + Zb" in labels
    assert not any("Wb" in label for label in labels)
    z = next(detail for detail in result.details if detail.combo_id == "z")
    assert isinstance(z, ComboAssociation) and z.decks_running == 100 and z.share == pytest.approx(0.05)
    assert z.win_confirmed is True and z.win_difference is not None
    win, interval = z.win_difference
    assert win > 0 and interval[0] > 0
    # two combos x two statistics (win rate and top cut): four tests
    assert result.tests_run == 4


def test_a_combo_with_too_few_decks_not_running_it_is_skipped_with_a_reason():
    # 30 decks: 20 run the combo, 10 do not; running is enough, the comparison group is not
    entries = []
    for i in range(30):
        entries.append(entry(i, {"Za", "Zb"} if i < 20 else {"Filler"}, i % 6, 5, cut=i % 2 == 0,
                              player=f"p{i}", tid=f"t{i}"))
    report = ComboReport(included=(Combo("z", ("Za", "Zb")),), almost_included=(), retrieved_at="x")
    result = combo_associations(field_of(entries), report)
    assert result.tests_run == 0 and result.passed_discovery == 0
    (label,) = result.skipped
    assert "only 20 of 30 decks run it" in label


def test_a_combo_with_a_piece_no_deck_holds_is_skipped_with_a_reason():
    result = combo_associations(combo_entries(), combos_report())
    assert any("No Such Card" in label for label in result.skipped)
    gone = next(detail for detail in result.details if detail.combo_id == "gone")
    assert gone.decks_running == 0 and gone.note is not None and "no deck" in gone.note


def test_a_combo_piece_matches_a_deck_card_on_its_front_face_and_the_commander_counts():
    entries = []
    for i in range(200):
        cards = {"Esika, God of the Tree // The Prismatic Bridge", "A", "B"} if i < 100 else {"C"}
        entries.append(entry(i, cards, i % 6, 5, cut=i % 3 == 0, player=f"p{i}", tid=f"t{i}"))
    report = ComboReport(
        included=(Combo("e", ("Esika, God of the Tree", KINNAN)), Combo("c", ("A", "B", KINNAN))),
        almost_included=(),
        retrieved_at="2026-12-10T00:00:00Z",
    )
    result = combo_associations(field_of(entries), report)
    esika = next(detail for detail in result.details if detail.combo_id == "e")
    assert esika.decks_running == 100  # the double-faced name in the deck counts as its front face
    every = next(detail for detail in result.details if detail.combo_id == "c")
    assert every.decks_running == 100  # A and B in the same 100 decks, Kinnan as the commander
    assert result.tests_run == 4


def build_entries(seed=3):
    """50 decks share A1..A5, 50 share B1..B5; 5 noise decks hold C1..C3; the staple is in 95% of all decks."""
    rng = random.Random(seed)
    entries = []
    for i in range(105):
        if i < 50:
            cards = {f"A{k}" for k in range(1, 6)}
            if i < 30:
                cards.add("D")  # in 30 of the 50 A decks and nowhere else: inside 0.6, in the field 30/105 = 0.286
        elif i < 100:
            cards = {f"B{k}" for k in range(1, 6)}
        else:
            cards = {"C1", "C2", "C3"}
        if rng.random() < 0.95:
            cards.add("Staple")
        entries.append(entry(i, cards, i % 4, 5, cut=i % 2 == 0, player=f"p{i}", tid=f"t{i // 10}"))
    return field_of(entries)


def test_two_card_sets_form_two_builds_and_the_noise_goes_to_other():
    result = builds(build_entries())
    assert [build.label for build in result] == ["Build 1", "Build 2", "other"]
    first, second, other = result
    assert (first.decks, second.decks, other.decks) == (50, 50, 5)
    # A1's field rate is 50/105 = 0.476, inside the build 1.0: a difference of 0.524 >= 0.5
    assert first.defining_cards == ("A1", "A2", "A3", "A4", "A5")
    assert second.defining_cards == ("B1", "B2", "B3", "B4", "B5")
    assert other.defining_cards == ("C1", "C2", "C3")
    assert first.share_of_field == pytest.approx(50 / 105)
    assert first.win_rate.value is not None and first.win_interval is not None
    assert first.conversion_rate.value is not None and first.conversion_interval is not None
    assert first.games == 50 * 5 and first.entries_with_cut_outcome == 50
    # the leader is the build's first deck in (tid, player_id) order: the first A deck holds D too
    assert first.leader_cards == ("A1", "A2", "A3", "A4", "A5", "D")
    assert isinstance(first, Build) and first.basis == "estimate" and "not a named archetype" in first.note


def test_builds_are_deterministic_across_runs_and_input_order():
    field = build_entries()
    reversed_field = CommanderField(field.commanders, tuple(reversed(field.entries)), 180, field.snapshot_span)
    assert builds(field) == builds(field)
    assert builds(reversed_field) == builds(field)


def test_identical_decks_form_one_build():
    entries = [entry(i, {"A1", "A2", "A3", "A4", "A5", "Staple"}, 2, 5, player=f"p{i}") for i in range(30)]
    result = builds(field_of(entries))
    assert len(result) == 1 and result[0].decks == 30


def test_empty_non_staple_sets_have_jaccard_zero_and_do_not_merge():
    entries = [entry(0, {"Staple"}, 2, 5, player="a"), entry(1, {"Staple"}, 2, 5, player="b")]
    result = builds(field_of(entries), min_size=1, similarity=0.5)
    assert len(result) == 2  # Jaccard of two empty sets is 0, below any positive similarity


def test_a_staple_is_not_a_defining_card():
    # A1 is in half the field and in every deck of its build: a 0.5 difference, just enough; Staple is everywhere
    entries = [entry(i, {"A1", "Staple"}, 2, 5, player=f"p{i}") for i in range(30)]
    entries += [entry(30 + i, {"B1", "Staple"}, 2, 5, player=f"q{i}") for i in range(30)]
    first, _ = builds(field_of(entries))
    assert first.defining_cards == ("A1",)


@pytest.fixture(scope="module")
def sample_field():
    return build_field(Snapshot(SAMPLE), KINNAN)


def test_card_pairs_on_the_real_sample_is_fast(sample_field):
    started = time.perf_counter()
    result = card_pairs(sample_field)
    assert time.perf_counter() - started < 20.0
    assert result.tests_run > 0 and result.family == "card pairs"


def test_real_sample_plumbing(sample_field):
    report = parse_combos(json.loads(COMBOS.read_text()), "2026-12-10T00:00:00Z")
    commander = sample_field.commanders[0]
    deck_cards = [frozenset(entry_.cards) | {commander} for entry_ in sample_field.entries]
    discovery_tids, _ = split_by_tournament({entry_.tid for entry_ in sample_field.entries})
    discovery_positions = [i for i, entry_ in enumerate(sample_field.entries) if entry_.tid in discovery_tids]
    pieces = [[piece.split(" // ")[0] for piece in combo.cards] for combo in report.included]
    running = [{i for i, cards in enumerate(deck_cards) if all(piece in cards for piece in group)} for group in pieces]
    # a combo is tested when it has at least 20 decks running and 20 not in the field, and the discovery half
    # has at least 20 decks on each side (the confirmation half is held to the same minimum by guard)
    expected = 0
    for members in running:
        in_half = len(members & set(discovery_positions))
        support = min(in_half, len(discovery_positions) - in_half)
        if len(members) >= 20 and len(deck_cards) - len(members) >= 20 and support >= 20:
            expected += 1
    started = time.perf_counter()
    pairs = card_pairs(sample_field)
    found = combo_associations(sample_field, report)
    groups = builds(sample_field)
    assert time.perf_counter() - started < 60.0  # all three together, on the real 289-deck sample
    assert found.tests_run == 2 * expected  # win rate and top cut per combo
    assert groups


# ---- Task 6 review pins


def test_the_pair_statistic_is_hand_checked_on_one_2x2_table():
    # both 100, only_a 250, only_b 300, neither 350 over N = 1000
    # (100.5 * 350.5) / (250.5 * 300.5) = 35225.25 / 75275.25 = 0.4679527...; ln = -0.7593882405264065
    # se = sqrt(1/100.5 + 1/250.5 + 1/300.5 + 1/350.5) = 0.141855979052661
    # lift = 100 * 1000 / ((100 + 250)(100 + 300)) = 100000 / 140000 = 0.7142857142857143
    assert log_odds(100, 250, 300, 350) == pytest.approx(-0.7593882405264065, abs=1e-12)
    assert log_odds_se(100, 250, 300, 350) == pytest.approx(0.141855979052661, abs=1e-12)
    assert lift(100, 250, 300, 1000) == pytest.approx(0.7142857142857143, abs=1e-12)
    assert log_odds(100, 250, 300, 350) < 0 and lift(100, 250, 300, 1000) < 1


def test_a_combo_piece_spelled_with_its_back_face_matches_a_deck_card_without_it():
    entries = []
    for i in range(200):
        cards = {"Esika, God of the Tree"} if i < 100 else {"C"}
        entries.append(entry(i, cards, i % 6, 5, cut=i % 2 == 0, player=f"p{i}", tid=f"t{i}"))
    report = ComboReport(
        included=(Combo("dfc", ("Esika, God of the Tree // The Prismatic Bridge", KINNAN)),),
        almost_included=(),
        retrieved_at="x",
    )
    result = combo_associations(field_of(entries), report)
    (detail,) = result.details
    assert detail.decks_running == 100 and detail.combo_id == "dfc"


def test_a_combo_family_on_an_empty_field_is_empty_with_a_note():
    result = combo_associations(field_of([]), combos_report())
    assert (result.tests_run, result.passed_discovery, result.confirmed) == (0, 0, 0)
    assert result.findings == () and result.skipped == ()
    assert result.note is not None and "no field data" in result.note


def test_the_combo_minimums_come_from_the_parameters():
    result = combo_associations(combo_entries(), combos_report())
    assert result.tests_run == 4  # default 20 running / 20 not
    strict = combo_associations(combo_entries(), combos_report(), min_with=150)
    assert strict.tests_run == 0
    assert any("need 150 running" in label for label in strict.skipped)


def test_the_not_running_minimum_comes_from_the_parameters():
    # 2,000 decks with 100 running: 1,900 do not, so a minimum of 1,901 cannot be met
    result = combo_associations(combo_entries(), combos_report(), min_without=1901)
    assert result.tests_run == 0
    assert any("need 20 running and 1901 not" in label for label in result.skipped)


def test_two_combos_with_the_same_pieces_are_told_apart_by_their_ids():
    report = ComboReport(
        included=(Combo("twin-a", ("Za", "Zb")), Combo("twin-b", ("Za", "Zb"))),
        almost_included=(),
        retrieved_at="x",
    )
    result = combo_associations(combo_entries(), report)
    labels = {finding.label for finding in result.findings}
    assert "win: twin-a: Za + Zb" in labels and "win: twin-b: Za + Zb" in labels
    assert result.tests_run == 4  # two combos counted separately, win rate and top cut


def test_a_card_at_exactly_the_staple_rate_is_a_staple():
    entries = [entry(i, {"S", "X"}, 2, 5, player=f"p{i}") for i in range(60)]
    entries += [entry(60 + i, {"X"}, 2, 5, player=f"q{i}") for i in range(40)]
    field = field_of(entries)
    assert "S" in staple_cards(field, 0.60)  # 60 of 100, inclusive
    assert "S" not in staple_cards(field, 0.61)
    assert "X" in staple_cards(field, 0.60)  # X is in every deck


def test_defining_cards_are_the_eight_strongest_by_difference_sorted_by_name_on_ties():
    # 30 decks hold C0..C9 and 30 hold none: each card is in 1.0 of its build and 0.5 of the field, a 0.5 difference
    entries = [entry(i, {f"C{k}" for k in range(10)}, 2, 5, player=f"p{i}") for i in range(30)]
    entries += [entry(30 + i, set(), 2, 5, player=f"q{i}") for i in range(30)]
    first, _other = builds(field_of(entries))
    assert first.defining_cards == ("C0", "C1", "C2", "C3", "C4", "C5", "C6", "C7")  # ties by name, top eight


def test_build_order_for_equal_keys_follows_the_field_order():
    # all three decks share (tid, player_id): the stable sort keeps the field order, so the leaders are in field order
    entries = [
        entry(0, {"A1"}, 2, 5, player="same", tid="same"),
        entry(1, {"B1"}, 2, 5, player="same", tid="same"),
        entry(2, {"C1"}, 2, 5, player="same", tid="same"),
    ]
    labels = [(build.label, build.defining_cards) for build in builds(field_of(entries), min_size=1)]
    assert labels == [("Build 1", ("A1",)), ("Build 2", ("B1",)), ("Build 3", ("C1",))]


def test_a_confirmed_pairs_reason_quotes_the_confirmation_half_it_reports():
    result = card_pairs(pair_entries())
    x_y = next(finding for finding in result.findings if finding.label == "X + Y")
    row = next(item for item in result.details if (item.a, item.b) == ("X", "Y") and item.half == "confirmation")
    assert f"lift {row.lift:.2f}" in x_y.reason  # 1.55 in confirmation, 1.77 in discovery
    assert f"lift {row.lift:.2f}" != "lift 1.77"
