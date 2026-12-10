"""Interaction, ramp, card draw and free spells, counted by written text rules."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from cedh_brain.cards.resolve import ResolvedDeck
from cedh_brain.cards.store import CardData

COUNTERSPELL = "counterspell"
REMOVAL = "removal"
RAMP = "ramp"
DRAW = "draw"
FREE = "free"
CATEGORIES = (COUNTERSPELL, REMOVAL, RAMP, DRAW, FREE)
FREE_SETS = ("always", "conditional")

RULES = {
    COUNTERSPELL: (
        "oracle text contains 'counter target', 'counter that spell', "
        "'counter all' or 'counter it'"
    ),
    REMOVAL: (
        "oracle text contains 'destroy target', 'exile target', "
        "'return target ... to its owner's hand', 'target creature gets -X/-X', "
        "'deals ... damage to target', 'destroy all' or 'exile all'; a card "
        "whose only target says 'you control' is not removal; mass removal is "
        "marked 'affects all'"
    ),
    RAMP: (
        "a nonland card with non-empty produced mana, or oracle text containing "
        "'search your library for a basic land', 'search your library for a "
        "land', 'put ... land ... onto the battlefield' or 'add {'; lands are "
        "never ramp"
    ),
    DRAW: (
        "oracle text contains 'draw a card', 'draw two cards', 'draw three "
        "cards', 'draw x cards' or 'draws a card'; a clause saying 'target "
        "player draws' or 'target opponent draws' is not counted"
    ),
    FREE: (
        "a nonland, non-token card with mana cost '{0}' or an empty cost is "
        "always free; oracle text containing 'without paying its mana cost', "
        "'rather than pay this spell's mana cost' or 'rather than pay its mana "
        "cost' is conditionally free and shows the full sentence as the "
        "condition"
    ),
}


@dataclass(frozen=True)
class Tag:
    category: str
    evidence: str
    condition: str | None = None


@dataclass(frozen=True)
class TagSummary:
    counts: dict[str, int]
    cards: dict[str, tuple[str, ...]]
    free: dict[str, tuple[str, ...]]
    conditions: dict[str, str]
    rules: dict[str, str] = field(default_factory=lambda: dict(RULES))
    missing: tuple[str, ...] = ()
    basis: str = "counted"


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _clauses(text: str):
    """Oracle sentences, one per yielding: text rules quote a whole one."""
    for line in text.splitlines():
        for piece in _SENTENCE_SPLIT.split(line):
            piece = piece.strip()
            if piece:
                yield piece


def _lower(text: str) -> str:
    return text.replace("\u2019", "'").lower()


def _first_clause_with(text: str, phrases: tuple[str, ...]) -> str | None:
    for clause in _clauses(text):
        low = _lower(clause)
        if any(phrase in low for phrase in phrases):
            return clause
    return None


def _counterspell_tag(card: CardData) -> Tag | None:
    clause = _first_clause_with(
        card.oracle_text,
        ("counter target", "counter that spell", "counter all", "counter it"),
    )
    return None if clause is None else Tag(COUNTERSPELL, clause)


_REMOVAL = re.compile(
    r"destroy target|exile target|return target .*? to its owner's hand|"
    r"target creature gets -|deals .*? damage to target|destroy all|exile all"
)
_SWEEPER = re.compile(r"\b(?:destroy|exile) all\b")
_OPPONENT_TARGET = re.compile(r"target[^.]*\b(?:opponent|you don't control)\b")


def _targets_only_you_control(clause: str) -> bool:
    low = _lower(clause)
    return "you control" in low and not _OPPONENT_TARGET.search(low)


def _removal_tag(card: CardData) -> Tag | None:
    evidence: str | None = None
    sweeper = False
    for clause in _clauses(card.oracle_text):
        if not _REMOVAL.search(_lower(clause)):
            continue
        if _targets_only_you_control(clause):
            continue
        if evidence is None:
            evidence = clause
        if _SWEEPER.search(_lower(clause)):
            evidence = clause
            sweeper = True
            break
    if evidence is None:
        return None
    return Tag(REMOVAL, evidence, "affects all" if sweeper else None)


_RAMP_PHRASES = (
    "search your library for a basic land",
    "search your library for a land",
    "add {",
)
_RAMP_LAND = re.compile(r"put .*?land.*? onto the battlefield")


def _ramp_clause(text: str) -> str | None:
    for clause in _clauses(text):
        low = _lower(clause)
        if any(phrase in low for phrase in _RAMP_PHRASES) or _RAMP_LAND.search(low):
            return clause
    return None


def _ramp_tag(card: CardData) -> Tag | None:
    if card.is_land:
        return None
    clause = _ramp_clause(card.oracle_text)
    if clause is not None:
        return Tag(RAMP, clause)
    if card.produced_mana:
        return Tag(RAMP, "produces " + ", ".join(card.produced_mana))
    return None


_DRAW_PHRASES = (
    "draw a card",
    "draw two cards",
    "draw three cards",
    "draw x cards",
    "draws a card",
)
_OPPONENT_DRAW = ("target player draws", "target opponent draws")


def _draw_tag(card: CardData) -> Tag | None:
    for clause in _clauses(card.oracle_text):
        low = _lower(clause)
        if not any(phrase in low for phrase in _DRAW_PHRASES):
            continue
        if any(phrase in low for phrase in _OPPONENT_DRAW):
            continue
        return Tag(DRAW, clause)
    return None


_FREE_PHRASES = (
    "without paying its mana cost",
    "rather than pay this spell's mana cost",
    "rather than pay its mana cost",
)


def _free_sentence(card: CardData) -> str | None:
    return _first_clause_with(card.oracle_text, _FREE_PHRASES)


def _upkeep_note(card: CardData) -> str | None:
    """Pact-style payment written on the card, shown beside its free cost."""
    for line in card.oracle_text.splitlines():
        low = _lower(line)
        if "next upkeep" in low and "pay" in low:
            return line.strip()
    return None


def _free_by_cost_tag(card: CardData) -> Tag | None:
    if card.is_land or "token" in _lower(card.front_type_line):
        return None
    cost = card.front_mana_cost.strip()
    if cost not in ("{0}", ""):
        return None
    return Tag(FREE, cost or "empty mana cost", _upkeep_note(card))


def _free_conditional_tag(card: CardData) -> Tag | None:
    sentence = _free_sentence(card)
    return None if sentence is None else Tag(FREE, sentence, sentence)


_TEXT_RULES = (_counterspell_tag, _removal_tag, _ramp_tag, _draw_tag)
_FREE_RULES = (_free_by_cost_tag, _free_conditional_tag)


def tag_card(card: CardData) -> tuple[Tag, ...]:
    """Every written rule this card's text fires, in rule order."""
    tags = [tag for rule in _TEXT_RULES if (tag := rule(card)) is not None]
    tags.extend(tag for rule in _FREE_RULES if (tag := rule(card)) is not None)
    return tuple(tags)


def is_free(card: CardData) -> bool:
    """True when either free rule fires, the always set or the conditional set."""
    return any(tag.category == FREE for tag in tag_card(card))


def _empty_counts() -> dict[str, int]:
    counts = {category: 0 for category in CATEGORIES}
    counts["free_always"] = 0
    counts["free_conditional"] = 0
    return counts


def tag_summary(deck: ResolvedDeck) -> TagSummary:
    """Count main-deck tags by quantity, naming the cards and free conditions."""
    counts = _empty_counts()
    found: dict[str, list[str]] = {category: [] for category in CATEGORIES}
    free: dict[str, list[str]] = {key: [] for key in FREE_SETS}
    conditions: dict[str, str] = {}
    for resolved in deck.cards:
        data = resolved.data
        if data is None:
            continue
        quantity = resolved.entry.quantity
        name = resolved.entry.name
        tags = tag_card(data)
        for category in {tag.category for tag in tags}:
            counts[category] += quantity
            if name not in found[category]:
                found[category].append(name)
        if _free_by_cost_tag(data) is not None:
            counts["free_always"] += quantity
            if name not in free["always"]:
                free["always"].append(name)
        if _free_conditional_tag(data) is not None:
            counts["free_conditional"] += quantity
            if name not in free["conditional"]:
                free["conditional"].append(name)
        notes = [tag.condition for tag in tags if tag.category == FREE and tag.condition]
        if notes:
            conditions[name] = " ".join(dict.fromkeys(notes))
    return TagSummary(
        counts=counts,
        cards={category: tuple(names) for category, names in found.items()},
        free={key: tuple(names) for key, names in free.items()},
        conditions=conditions,
        rules=dict(RULES),
        missing=deck.missing,
    )
