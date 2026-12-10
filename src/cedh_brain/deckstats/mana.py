"""Colored pips against mana sources, exact from the card list."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from cedh_brain.cards.resolve import ResolvedDeck
from cedh_brain.deckstats.tags import is_free

COLORS = ("W", "U", "B", "R", "G")
_SYMBOL = re.compile(r"\{([^}]*)\}")


def _color_parts(symbol: str) -> tuple[str, ...]:
    return tuple(part for part in symbol.split("/") if part in COLORS)


def pips(mana_cost: str) -> dict[str, int]:
    """Pips per color in a cost; hybrid counts once per color it names."""
    found: dict[str, int] = {}
    for symbol in _SYMBOL.findall(mana_cost):
        for color in _color_parts(symbol):
            found[color] = found.get(color, 0) + 1
    return found


def _zero_counts() -> dict[str, int]:
    return {color: 0 for color in COLORS}


def _add_pips(totals: dict[str, int], mana_cost: str, quantity: int = 1) -> None:
    for color, count in pips(mana_cost).items():
        totals[color] += count * quantity


def _is_hybrid(mana_cost: str) -> bool:
    return any(len(_color_parts(symbol)) > 1 for symbol in _SYMBOL.findall(mana_cost))


def _deck_pips(deck: ResolvedDeck) -> tuple[dict[str, int], tuple[str, ...]]:
    totals = _zero_counts()
    hybrid_cards: list[str] = []
    for resolved in deck.cards:
        data = resolved.data
        if data is None or data.is_land:
            continue
        _add_pips(totals, data.front_mana_cost, resolved.entry.quantity)
        if _is_hybrid(data.front_mana_cost) and resolved.entry.name not in hybrid_cards:
            hybrid_cards.append(resolved.entry.name)
    return totals, tuple(hybrid_cards)


def _commander_pips(deck: ResolvedDeck) -> dict[str, int]:
    totals = _zero_counts()
    for resolved in deck.commanders:
        if resolved.data is not None:
            _add_pips(totals, resolved.data.front_mana_cost)
    return totals


def _colors_of(data) -> tuple[str, ...]:
    return tuple(dict.fromkeys(color for color in data.produced_mana if color in COLORS))


def _sources(deck: ResolvedDeck) -> tuple[dict[str, int], dict[str, int], tuple[str, ...]]:
    lands = _zero_counts()
    others = _zero_counts()
    without_production: list[str] = []
    for resolved in deck.cards:
        data = resolved.data
        if data is None:
            continue
        quantity = resolved.entry.quantity
        if data.is_land:
            if not data.produced_mana and resolved.entry.name not in without_production:
                without_production.append(resolved.entry.name)
            for color in _colors_of(data):
                lands[color] += quantity
        elif not data.back_is_land:
            for color in _colors_of(data):
                others[color] += quantity
    return lands, others, tuple(without_production)


def _share(counts: dict[str, int]) -> dict[str, float | None]:
    total = sum(counts.values())
    return {color: counts[color] / total if total else None for color in COLORS}


def _free_spell_pips(deck: ResolvedDeck) -> dict[str, int]:
    """Pips on main-deck cards tagged free (either set), sparse by color."""
    totals: dict[str, int] = {}
    for resolved in deck.cards:
        data = resolved.data
        if data is None or not is_free(data):
            continue
        for color, count in pips(data.front_mana_cost).items():
            totals[color] = totals.get(color, 0) + count * resolved.entry.quantity
    return totals


@dataclass(frozen=True)
class ManaAnalysis:
    pips: dict[str, int]
    pip_share: dict[str, float | None]
    land_sources: dict[str, int]
    all_sources: dict[str, int]
    source_share: dict[str, float | None]
    commander_pips: dict[str, int] = field(default_factory=dict)
    hybrid_cards: tuple[str, ...] = ()
    lands_without_production: tuple[str, ...] = ()
    free_spell_pips: dict[str, int] = field(default_factory=dict)
    basis: str = "exact"
    missing: tuple[str, ...] = ()


def mana_analysis(deck: ResolvedDeck) -> ManaAnalysis:
    pips_by_color, hybrid_cards = _deck_pips(deck)
    land_sources, other_sources, without_production = _sources(deck)
    all_sources = {
        color: land_sources[color] + other_sources[color] for color in COLORS
    }
    return ManaAnalysis(
        pips=pips_by_color,
        pip_share=_share(pips_by_color),
        land_sources=land_sources,
        all_sources=all_sources,
        source_share=_share(all_sources),
        commander_pips=_commander_pips(deck),
        hybrid_cards=hybrid_cards,
        lands_without_production=without_production,
        free_spell_pips=_free_spell_pips(deck),
        missing=deck.missing,
    )
