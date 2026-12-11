"""A synthetic commander field: the same ``FieldEntry`` shape as a real one, with a known truth.

Model, deck by deck, all from one ``random.Random(seed)``:
- a player is drawn with weight ``exp(player_spread * z)`` (``z`` standard normal); players are numbered heaviest
  first, so a few players hold many decks, like the real fields (player 0 is the most active); each player's skill
  is drawn from N(0, ``skill_sd``) and shifts the per-game win chance of all that player's decks, which is what
  correlates the decks of one player;
- each planted card is in the deck with its ``play_rate``; a card with ``holders=k`` is only in the decks of the k
  most active players (its play rate applies to their decks); ``background`` extra cards with no effect have play
  rates spread evenly over ``background_rates``;
- games are drawn from ``games`` (value, weight); the per-game win chance is ``base_win + skill + sum of the effects
  of the planted cards held``, clamped to [0.001, 0.999]; wins are Binomial(games, chance); there are no draws.

Tournaments: the decks, in the order drawn, are cut into tournaments of a (size, top cut) drawn from
``tournaments``; the top-cut entries with the most wins cut (ties broken by a random key), so conversion is related
to win rate the way it is in real data.

Truth: each planted card's ``effect`` as defined, and its ``latent_difference``: the games-weighted per-game win
chance of the decks holding the card minus that of the rest of this field, computed from the latent chances, never
from the recorded wins. Without skill, holders and other cards it equals the defined effect; with them it is the
difference this field really has, which is the target an interval should cover.

``field_profile`` gives the shape of any field (real or simulated): decks per player, games per deck and the spread
of play rates, for checking that a simulation's defaults are in the range of a real field. The defaults were checked
against the Kinnan 180-day field (3,458 decks): 3,458 decks with 3,500 players and the default spread give about 1,540
players, a top player with 32 decks and about 810 single-deck players (real: 1,546, 31, 867); games per deck have
10th percentile, median and 90th percentile 3, 5 and 6 (real: 3, 5, 6).
"""

from __future__ import annotations

import itertools
import math
import random
from collections import Counter
from dataclasses import dataclass
from statistics import median

from cedh_brain.field.field import CommanderField, FieldEntry

START = 1_700_000_000
DAY = 86_400
CLAMP = (0.001, 0.999)
DEFAULT_COMMANDER = "Simulated Commander"
DEFAULT_GAMES = ((3, 0.15), (4, 0.15), (5, 0.35), (6, 0.35))
DEFAULT_TOURNAMENTS = ((16, 4), (24, 6), (32, 8), (40, 10))


@dataclass(frozen=True)
class PlantedCard:
    name: str
    play_rate: float
    effect: float = 0.0  # change of the per-game win chance when held, a fraction (0.03 is three points)
    holders: int | None = None  # held only by the decks of the k most active players, when set


@dataclass(frozen=True)
class FieldSpec:
    decks: int = 300
    players: int = 100
    base_win: float = 0.22
    skill_sd: float = 0.0
    player_spread: float = 1.2
    cards: tuple[PlantedCard, ...] = ()
    background: int = 0
    background_rates: tuple[float, float] = (0.02, 0.60)
    games: tuple[tuple[int, float], ...] = DEFAULT_GAMES
    tournaments: tuple[tuple[int, int], ...] = DEFAULT_TOURNAMENTS
    commander: str = DEFAULT_COMMANDER
    seed: int = 1


@dataclass(frozen=True)
class CardTruth:
    name: str
    play_rate: float  # as planted
    effect: float  # as planted
    decks: int  # decks holding it in this field
    latent_difference: float | None  # None when the card, or the rest of the field, is empty


@dataclass(frozen=True)
class SimulatedField:
    field: CommanderField
    truth: dict[str, CardTruth]  # the planted cards only, by name
    spec: FieldSpec


@dataclass(frozen=True)
class FieldProfile:
    decks: int
    players: int
    decks_top_player: int
    single_deck_players: int
    games_p10: float | None  # None when no entry has a known record
    games_median: float | None
    games_p90: float | None
    play_rate_median: float | None  # over every card held in the field; None without decks
    cards_at_ten_percent: int  # cards in at least a tenth of the decks


@dataclass(frozen=True)
class _Deck:
    player: int
    holds: frozenset[str]
    games: int
    chance: float
    wins: int


def _check_population(spec: FieldSpec) -> None:
    if spec.decks < 1 or spec.players < 1:
        raise ValueError("decks and players must be at least 1")
    if not 0 < spec.base_win < 1:
        raise ValueError(f"base_win must be between 0 and 1, not {spec.base_win}")
    if spec.skill_sd < 0 or spec.player_spread < 0 or spec.background < 0:
        raise ValueError("skill_sd, player_spread and background cannot be negative")
    low, high = spec.background_rates
    if not 0 <= low <= high <= 1:
        raise ValueError("background_rates must be 0 <= low <= high <= 1")


def _check_cards(spec: FieldSpec) -> None:
    names = [card.name for card in spec.cards]
    if len(set(names)) != len(names):
        raise ValueError("planted card names must be unique")
    for card in spec.cards:
        if not 0 <= card.play_rate <= 1:
            raise ValueError(f"{card.name}: play rate must be between 0 and 1, not {card.play_rate}")
        if card.holders is not None and card.holders < 1:
            raise ValueError(f"{card.name}: holders must be at least 1")


def _check_records(spec: FieldSpec) -> None:
    if not spec.games or any(value < 1 or weight <= 0 for value, weight in spec.games):
        raise ValueError("games need values of at least 1 and positive weights")
    if not spec.tournaments or any(not 1 <= top <= size for size, top in spec.tournaments):
        raise ValueError("a tournament needs a size and a top cut with 1 <= top cut <= size")


def _check(spec: FieldSpec) -> None:
    _check_population(spec)
    _check_cards(spec)
    _check_records(spec)


def _player_weights(rng: random.Random, spec: FieldSpec) -> list[float]:
    """Cumulative player weights, heaviest player first."""
    weights = sorted((math.exp(spec.player_spread * rng.gauss(0, 1)) for _ in range(spec.players)), reverse=True)
    return list(itertools.accumulate(weights))


def _held(u: float, rate: float) -> bool:
    """Whether one uniform draw ``u`` holds at ``rate`` (the draw must be strictly below the rate)."""
    return u < rate


def _background_name(k: int) -> str:
    """The name of the k-th background card, counting from one."""
    return f"Background {k + 1:02d}"


def _background_rates(spec: FieldSpec) -> list[float]:
    low, high = spec.background_rates
    count = spec.background
    return [low + (high - low) * (k + 0.5) / count for k in range(count)]


def _deck(spec: FieldSpec, rng: random.Random, player: int, skill: float, games_cum: list[float], rates: list[float]) -> _Deck:
    holds: set[str] = set()
    chance = spec.base_win + skill
    for card in spec.cards:
        drawn = _held(rng.random(), card.play_rate)
        if drawn and (card.holders is None or player < card.holders):
            holds.add(card.name)
            chance += card.effect
    for k, rate in enumerate(rates):
        if _held(rng.random(), rate):
            holds.add(_background_name(k))
    games = rng.choices([value for value, _ in spec.games], cum_weights=games_cum)[0]
    chance = min(max(chance, CLAMP[0]), CLAMP[1])
    wins = sum(_held(rng.random(), chance) for _ in range(games))
    return _Deck(player, frozenset(holds), games, chance, wins)


def _more(position: int, total: int) -> bool:
    """Whether deck ``position`` (0-based) still has a deck to place into a tournament."""
    return position < total


def _entries(spec: FieldSpec, rng: random.Random, decks: list[_Deck]) -> list[FieldEntry]:
    entries: list[FieldEntry] = []
    position = 0
    tournament = 0
    while _more(position, len(decks)):
        size, top_cut = rng.choice(spec.tournaments)
        group = decks[position : position + size]
        position += size
        keys = [rng.random() for _ in group]
        order = sorted(range(len(group)), key=lambda i: (-group[i].wins, keys[i]))
        cut = set(order[: min(top_cut, len(group))])
        for index, deck in enumerate(group):
            entries.append(
                FieldEntry(
                    tid=f"sim-t{tournament:04d}",
                    player_id=f"sim-p{deck.player:04d}",
                    cards=deck.holds,
                    wins=deck.wins,
                    draws=0,
                    losses=deck.games - deck.wins,
                    cut=index in cut,
                    started_at=START + tournament * DAY,
                    tournament_size=len(group),
                    top_cut=min(top_cut, len(group)),
                    tournament_name=f"Simulated tournament {tournament}",
                    player_name=f"Simulated player {deck.player}",
                )
            )
        tournament += 1
    return entries


def _games_weighted_chance(decks: list[_Deck]) -> float:
    total = sum(deck.games for deck in decks)
    return sum(deck.games * deck.chance for deck in decks) / total


def _latent_difference(decks: list[_Deck], name: str) -> float | None:
    holding = [deck for deck in decks if name in deck.holds]
    rest = [deck for deck in decks if name not in deck.holds]
    if not holding or not rest:
        return None
    return _games_weighted_chance(holding) - _games_weighted_chance(rest)


def _truth(spec: FieldSpec, decks: list[_Deck]) -> dict[str, CardTruth]:
    return {
        card.name: CardTruth(
            card.name,
            card.play_rate,
            card.effect,
            sum(card.name in deck.holds for deck in decks),
            _latent_difference(decks, card.name),
        )
        for card in spec.cards
    }


def simulate_field(spec: FieldSpec) -> SimulatedField:
    """The synthetic field of ``spec``: the same spec and seed always give the same field and truth."""
    _check(spec)
    rng = random.Random(spec.seed)
    players_cum = _player_weights(rng, spec)
    skills = [rng.gauss(0, spec.skill_sd) for _ in range(spec.players)]
    player_draws = rng.choices(range(spec.players), cum_weights=players_cum, k=spec.decks)
    games_cum = list(itertools.accumulate(weight for _, weight in spec.games))
    rates = _background_rates(spec)
    decks = [_deck(spec, rng, player, skills[player], games_cum, rates) for player in player_draws]
    entries = _entries(spec, rng, decks)
    span = (START, max(entry.started_at for entry in entries))
    field = CommanderField((spec.commander,), tuple(entries), None, span)
    return SimulatedField(field, _truth(spec, decks), spec)


def field_profile(field: CommanderField) -> FieldProfile:
    """The shape of a field: players and decks per player, games per deck, and how widely play rates are spread."""
    per_player = Counter(entry.player_id or f"~{entry.tid}" for entry in field.entries)
    games = sorted(entry.wins + entry.losses + entry.draws for entry in field.entries if entry.wins is not None)
    per_card = Counter(name for entry in field.entries for name in entry.cards)
    rates = sorted(count / len(field.entries) for count in per_card.values())
    return FieldProfile(
        decks=len(field.entries),
        players=len(per_player),
        decks_top_player=max(per_player.values(), default=0),
        single_deck_players=sum(count == 1 for count in per_player.values()),
        games_p10=games[len(games) // 10] if games else None,
        games_median=float(median(games)) if games else None,
        games_p90=games[9 * len(games) // 10] if games else None,
        play_rate_median=median(rates) if rates else None,
        cards_at_ten_percent=sum(rate >= 0.10 for rate in rates),
    )
