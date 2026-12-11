"""The simulator: a synthetic commander field with planted card effects and a known truth."""

from __future__ import annotations

from collections import defaultdict

import pytest

from cedh_brain.field.field import CommanderField, FieldEntry
from cedh_brain.field.package import analyse_package
from cedh_brain.field.ratings import card_stats
from cedh_brain.lab.simulate import (
    FieldSpec,
    PlantedCard,
    _background_name,
    _background_rates,
    _Deck,
    _held,
    _latent_difference,
    _more,
    field_profile,
    simulate_field,
)


def _spec(**overrides) -> FieldSpec:
    base = dict(
        decks=300,
        players=60,
        base_win=0.22,
        cards=(PlantedCard("Alpha", 0.3, 0.03), PlantedCard("Beta", 0.5, 0.0)),
        seed=4,
    )
    base.update(overrides)
    return FieldSpec(**base)


def _intraclass(entries) -> float:
    """ANOVA intraclass correlation of the per-deck win rate, over players with at least two decks."""
    groups: dict[str, list[float]] = defaultdict(list)
    for entry in entries:
        groups[entry.player_id].append(entry.wins / (entry.wins + entry.losses))
    groups = {player: rates for player, rates in groups.items() if len(rates) >= 2}
    total = sum(len(rates) for rates in groups.values())
    grand = sum(sum(rates) for rates in groups.values()) / total
    between = sum(len(r) * (sum(r) / len(r) - grand) ** 2 for r in groups.values()) / (len(groups) - 1)
    within = sum((x - sum(r) / len(r)) ** 2 for r in groups.values() for x in r) / (total - len(groups))
    n0 = (total - sum(len(r) ** 2 for r in groups.values()) / total) / (len(groups) - 1)
    return (between - within) / (between + (n0 - 1) * within)


def test_same_seed_gives_the_same_field():
    first, second = simulate_field(_spec(seed=9)), simulate_field(_spec(seed=9))
    assert first.field == second.field
    assert first.truth == second.truth


def test_a_different_seed_gives_a_different_field():
    assert simulate_field(_spec(seed=9)).field != simulate_field(_spec(seed=10)).field


def test_every_deck_is_an_entry_with_a_valid_record_and_cut_flag():
    sim = simulate_field(_spec(decks=200))
    assert len(sim.field) == 200
    for entry in sim.field.entries:
        assert entry.draws == 0
        assert entry.wins >= 0 and entry.losses >= 0
        assert entry.wins + entry.losses in {3, 4, 5, 6}
        assert entry.player_id.startswith("sim-p")
        assert isinstance(entry.cut, bool)
        assert 1 <= entry.top_cut <= entry.tournament_size


def test_cuts_go_to_the_most_wins_in_each_tournament():
    sim = simulate_field(_spec(decks=400))
    by_tournament: dict[str, list] = defaultdict(list)
    for entry in sim.field.entries:
        by_tournament[entry.tid].append(entry)
    for entries in by_tournament.values():
        cut = [e.wins for e in entries if e.cut]
        missed = [e.wins for e in entries if not e.cut]
        assert len(cut) == entries[0].top_cut
        if cut and missed:
            assert min(cut) >= max(missed)


def test_planted_play_rate_and_baseline_are_recovered_on_a_large_field():
    spec = FieldSpec(decks=20_000, players=2_000, base_win=0.30, cards=(PlantedCard("Alpha", 0.25),), seed=3)
    sim = simulate_field(spec)
    assert abs(sim.truth["Alpha"].decks / 20_000 - 0.25) < 0.01
    wins = sum(e.wins for e in sim.field.entries)
    games = sum(e.wins + e.losses for e in sim.field.entries)
    assert abs(wins / games - 0.30) < 0.005


def test_the_latent_difference_is_the_planted_effect_when_it_is_the_only_card():
    spec = FieldSpec(decks=20_000, players=2_000, cards=(PlantedCard("Alpha", 0.3, 0.03),), seed=5)
    truth = simulate_field(spec).truth["Alpha"]
    assert truth.effect == 0.03
    assert truth.latent_difference == pytest.approx(0.03, abs=1e-9)


def test_with_no_skill_spread_a_players_decks_are_independent():
    sim = simulate_field(FieldSpec(decks=2_000, players=100, cards=(), seed=6))
    assert abs(_intraclass(sim.field.entries)) < 0.05


def test_with_skill_spread_a_players_decks_are_positively_correlated():
    sim = simulate_field(FieldSpec(decks=2_000, players=100, skill_sd=0.10, cards=(), seed=6))
    assert _intraclass(sim.field.entries) > 0.12


def test_a_card_with_holders_is_held_only_by_the_most_active_players():
    spec = FieldSpec(decks=600, players=200, cards=(PlantedCard("Few", 0.6, holders=3),), seed=2)
    sim = simulate_field(spec)
    holders = {e.player_id for e in sim.field.entries if "Few" in e.cards}
    assert 1 <= len(holders) <= 3
    assert holders <= {"sim-p0000", "sim-p0001", "sim-p0002"}
    assert sim.truth["Few"].decks > 0


def test_background_cards_are_held_but_are_not_in_the_truth():
    sim = simulate_field(_spec(decks=300, background=3))
    assert set(sim.truth) == {"Alpha", "Beta"}
    assert any("Background 01" in e.cards for e in sim.field.entries)


def test_the_entries_feed_the_real_statistics():
    sim = simulate_field(_spec(decks=300))
    stats = card_stats(sim.field)
    assert set(stats) == {"Alpha", "Beta"}
    assert analyse_package(sim.field, include=["Alpha"]).decks == sim.truth["Alpha"].decks


def test_the_profile_describes_the_field_shape():
    sim = simulate_field(_spec(decks=300, players=60))
    profile = field_profile(sim.field)
    per_player: dict[str, int] = defaultdict(int)
    for entry in sim.field.entries:
        per_player[entry.player_id] += 1
    assert profile.decks == 300
    assert profile.players == len(per_player)
    assert profile.decks_top_player == max(per_player.values())
    assert profile.single_deck_players == sum(count == 1 for count in per_player.values())
    assert profile.games_median == 5.0


@pytest.mark.parametrize(
    "spec",
    [
        FieldSpec(decks=0),
        FieldSpec(base_win=1.0),
        FieldSpec(cards=(PlantedCard("Alpha", 1.5),)),
        FieldSpec(cards=(PlantedCard("Alpha", 0.1), PlantedCard("Alpha", 0.2))),
    ],
)
def test_bad_parameters_are_refused(spec):
    with pytest.raises(ValueError):
        simulate_field(spec)


def test_the_refusals_name_the_guard_that_caught_them():
    with pytest.raises(ValueError, match="decks and players must be at least 1"):
        simulate_field(FieldSpec(decks=0))
    with pytest.raises(ValueError, match="base_win must be between 0 and 1"):
        simulate_field(FieldSpec(base_win=0.0))
    for spec in (
        FieldSpec(skill_sd=-0.1),
        FieldSpec(player_spread=-0.1),
        FieldSpec(background=-1),
        FieldSpec(background_rates=(0.3, 0.2)),
        FieldSpec(cards=(PlantedCard("A", 0.5, holders=0),)),
        FieldSpec(games=((3, 0.0),)),
        FieldSpec(games=((0, 1.0),)),
        FieldSpec(games=()),
        FieldSpec(tournaments=()),
        FieldSpec(tournaments=((32, 0),)),
        FieldSpec(tournaments=((16, 20),)),
    ):
        with pytest.raises(ValueError, match="cannot be negative|background_rates|holders|games|tournament"):
            simulate_field(spec)


def test_valid_boundaries_are_accepted():
    sim = simulate_field(
        FieldSpec(
            decks=1,
            players=1,
            player_spread=0.0,
            background=0,
            background_rates=(0.3, 0.3),
            cards=(
                PlantedCard("A", 0.0),
                PlantedCard("B", 1.0),
                PlantedCard("C", 0.2, holders=1),
            ),
            tournaments=((16, 16),),
            seed=1,
        )
    )
    assert len(sim.field) == 1
    assert sim.truth["A"].decks == 0 and sim.truth["A"].latent_difference is None
    assert sim.truth["B"].decks == 1 and sim.truth["B"].latent_difference is None
    assert sim.field.entries[0].top_cut == 1  # the whole one-deck tournament cut


def test_the_hold_background_and_placement_helpers_at_their_bounds():
    assert _held(0.4, 0.5) and not _held(0.5, 0.5) and not _held(0.6, 0.5)
    assert _background_name(0) == "Background 01"
    assert _background_name(99) == "Background 100"
    spec = FieldSpec(background=3, background_rates=(0.02, 0.6))
    assert _background_rates(spec) == [0.11666666666666667, 0.31, 0.5033333333333333]
    assert _more(0, 1) and not _more(1, 1) and not _more(2, 1)


def test_the_latent_difference_of_degenerate_holds_is_unknown():
    hold = _Deck(0, frozenset({"X"}), 5, 0.3, 1)
    none = _Deck(0, frozenset(), 5, 0.3, 1)
    other = _Deck(0, frozenset({"Y"}), 5, 0.2, 1)
    assert _latent_difference([hold, hold], "X") is None
    assert _latent_difference([none, none], "X") is None
    assert _latent_difference([hold, other], "X") == pytest.approx(0.1)


def test_the_profile_counts_draws_in_the_games():
    now = 1_800_000_000
    entries = [FieldEntry("t", "p", frozenset({"X"}), 2, 1, 2, None, now, 16) for _ in range(4)]
    entries += [FieldEntry("t", "q", frozenset(), 0, 0, 5, None, now, 16) for _ in range(36)]
    profile = field_profile(CommanderField(("K",), tuple(entries), 180, (now, now)))
    assert profile.games_median == 5.0  # 2 wins + 1 draw + 2 losses, not 2 + 2 - 1
    assert profile.play_rate_median == pytest.approx(0.1)  # X in 4 of 40 decks
    assert profile.cards_at_ten_percent == 1  # exactly a tenth counts


def test_an_empty_field_profiles_to_counts_of_zero_and_unknown_medians():
    now = 1_800_000_000
    profile = field_profile(CommanderField(("K",), (), 180, (now, now)))
    assert profile.decks == 0 and profile.players == 0
    assert profile.decks_top_player == 0
    assert profile.games_median is None and profile.play_rate_median is None


def test_the_seeded_field_is_pinned_where_the_draws_reach():
    sim = simulate_field(FieldSpec(decks=300, players=60, seed=4, cards=()))
    assert field_profile(sim.field).players == 52  # pinned: the player draws of this seed
    entries = sim.field.entries
    second = next(index for index, entry in enumerate(entries) if entry.tid == "sim-t0001")
    assert entries[second].started_at == 1_700_086_400  # pinned: START plus one day for the second tournament


def test_zero_players_are_refused_like_zero_decks():
    with pytest.raises(ValueError, match="decks and players"):
        simulate_field(FieldSpec(players=0))


def test_the_background_rate_bounds_are_inclusive():
    sim = simulate_field(
        FieldSpec(decks=1, players=1, player_spread=0.0, background=1, background_rates=(0.0, 1.0), seed=1)
    )
    assert len(sim.field) == 1


def test_one_game_and_a_top_cut_of_one_are_valid():
    sim = simulate_field(
        FieldSpec(decks=1, players=1, player_spread=0.0, games=((1, 1.0),), tournaments=((16, 1),), seed=1)
    )
    entry = sim.field.entries[0]
    assert entry.wins + entry.losses + entry.draws == 1
    assert entry.top_cut == 1


def test_a_players_skill_raises_the_win_chance_when_positive():
    import itertools
    import random

    from cedh_brain.lab.simulate import CLAMP, _background_rates, _deck

    spec = _spec(players=10, player_spread=0.0, cards=())
    games_cum = list(itertools.accumulate(weight for _, weight in spec.games))
    rates = _background_rates(spec)
    up = _deck(spec, random.Random(1), 0, 0.20, games_cum, rates)
    down = _deck(spec, random.Random(1), 0, -0.20, games_cum, rates)
    assert up.chance - down.chance == pytest.approx(0.4)
    assert up.chance == pytest.approx(min(max(spec.base_win + 0.20, CLAMP[0]), CLAMP[1]))


def test_the_first_tournament_is_numbered_zero():
    from cedh_brain.lab.simulate import START

    sim = simulate_field(_spec(decks=10))
    assert sim.field.entries[0].tid == "sim-t0000"
    assert sim.field.entries[0].started_at == START


def test_the_profile_games_count_wins_losses_and_draws_together():
    now = 1_800_000_000
    entries = [FieldEntry("t", "p", frozenset(), 3, 1, 1, None, now, 16) for _ in range(20)]
    entries += [FieldEntry("t", "q", frozenset(), 0, 0, 5, None, now, 16) for _ in range(20)]
    profile = field_profile(CommanderField(("K",), tuple(entries), 180, (now, now)))
    assert profile.games_median == 5.0
