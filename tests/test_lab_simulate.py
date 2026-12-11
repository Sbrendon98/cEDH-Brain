"""The simulator: a synthetic commander field with planted card effects and a known truth."""

from __future__ import annotations

from collections import defaultdict

import pytest

from cedh_brain.field.package import analyse_package
from cedh_brain.field.ratings import card_stats
from cedh_brain.lab.simulate import FieldSpec, PlantedCard, field_profile, simulate_field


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
