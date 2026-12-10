"""Hand-built fields shared by the field-statistics tests (ratings, insights, ...)."""
from __future__ import annotations

import dataclasses
import random

from cedh_brain.field.field import CommanderField, FieldEntry

KINNAN = "Kinnan, Bonder Prodigy"
NOW = 1_800_000_000
NOISE = ("B", "C", "E", "F")


def entry(i, cards, wins, games, *, cut=None, player=None, record=True, tid=None):
    losses = games - wins
    return FieldEntry(
        f"t{i}" if tid is None else tid,
        f"p{i}" if player is None else player,
        frozenset(cards),
        wins if record else None,
        0 if record else None,
        losses if record else None,
        cut,
        NOW,
        16,
        4 if cut is not None else 0,
    )


def field_of(entries):
    return CommanderField((KINNAN,), tuple(entries), 180, (NOW - 86_400, NOW))


def planted_entries(seed=7, n=400):
    """400 decks of 5 games: A adds 10 points to the per-game win chance, D takes 8 off, B C E F are noise.

    Every deck holds `Staple`; twelve random decks hold `Rare`; 35 more decks hold `Unlucky` (1 game each, 16 wins:
    46% against about 33% elsewhere, a lucky +12 points on only 35 games).
    """
    rng = random.Random(seed)
    entries = []
    for i in range(n):
        has = {"A": rng.random() < 0.5, "D": rng.random() < 0.4}
        has.update({name: rng.random() < 0.5 for name in NOISE})
        chance = 0.30 + 0.10 * has["A"] - 0.08 * has["D"]
        wins = sum(rng.random() < chance for _ in range(5))
        cards = {name for name, held in has.items() if held} | {"Staple"}
        entries.append(entry(i, cards, wins, 5, cut=wins >= 3))
    for i in rng.sample(range(n), 12):
        entries[i] = dataclasses.replace(entries[i], cards=entries[i].cards | {"Rare"})
    for j in range(35):
        entries.append(entry(n + j, {"Unlucky", "Staple"}, 1 if j < 16 else 0, 1, cut=False))
    return entries


def three_twin_cards(n_cards):
    """Cards T0.. always sit in the same 30 decks: with 3-5 wins in five games, without 0-2: +60 points each."""
    cards = {f"T{k}" for k in range(n_cards)}
    entries = [entry(i, cards, 3 + 2 * (i % 2), 5) for i in range(30)]
    entries += [entry(100 + i, set(), 2 * (i % 2), 5) for i in range(30)]
    return field_of(entries)


def insight_entries(seed=5, n=800, games=40):
    """800 decks of 40 games. Per-game win chance 0.30, plus the effect of each planted card:

    `HP` in 50% of decks +3 points; `GEM` in 40 decks +6 points; `CUT` in 40 decks -4 points; `FEW` in 10 decks, no
    effect; `Miss` in 70% and `Verdant Catacombs` (a non-basic land) in 73% of decks, no effect; `Common` in 90%, no
    effect; `N1`..`N4` in 50% each, no effect.
    """
    rng = random.Random(seed)
    gem, cut, few = (set(rng.sample(range(n), 40)) for _ in range(3))
    few = set(sorted(few)[:10])
    entries = []
    for i in range(n):
        has = {"HP": rng.random() < 0.5, "GEM": i in gem, "CUT": i in cut, "FEW": i in few}
        has.update({"Miss": rng.random() < 0.70, "Verdant Catacombs": rng.random() < 0.73, "Common": rng.random() < 0.9})
        has.update({f"N{k}": rng.random() < 0.5 for k in range(1, 5)})
        chance = 0.30 + 0.03 * has["HP"] + 0.06 * has["GEM"] - 0.04 * has["CUT"]
        wins = sum(rng.random() < chance for _ in range(games))
        entries.append(entry(i, {name for name, held in has.items() if held}, wins, games, cut=wins >= 14))
    return entries
