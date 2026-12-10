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
_FREE_KEYS = (("free_always", "always"), ("free_conditional", "conditional"))

LIMITS = (
    "Tutors, rituals' timing, wheel timing and effects the text rules do not "
    "recognise are not categorised; counts show the cards behind them so a miss "
    "can be seen."
)

RULES = {
    COUNTERSPELL: (
        "oracle text, with reminder text removed, contains 'counter target', "
        "'counter that spell', 'counter all' or 'counter it'"
    ),
    REMOVAL: (
        "oracle text, with reminder text removed, contains 'destroy target', "
        "'exile target' or 'exile up to N other target', 'return target ... to "
        "its owner's hand', 'target creature gets -X/-X', 'deals ... damage to "
        "any target', 'deals ... damage to target', 'deals ... damage divided as "
        "you choose among ... target', 'destroy all' or 'exile all'; a match is "
        "ignored when its own target phrase says 'you control'; mass removal is "
        "marked 'affects all'"
    ),
    RAMP: (
        "production from Scryfall produced_mana on a nonland card, or oracle "
        "text containing 'search your library for a basic land', 'search your "
        "library for a land', 'put ... land ... onto the battlefield' or 'add "
        "{', with reminder text removed; lands are never ramp"
    ),
    DRAW: (
        "draw/draws followed by 'a card', 'an additional card' or one/two/"
        "three/four/five/six/seven/x/that many/N and 'cards', with reminder "
        "text removed; not counted when an opponent, each opponent, target "
        "opponent, opponents or target player draws, or the text says can't "
        "draw/don't draw"
    ),
    FREE: (
        "only an explicit '{0}' mana cost on a nonland, non-token card is "
        "always free; an empty cost gets no free tag (uncastable from hand, such "
        "as a suspend card or a back face); oracle text, with reminder text "
        "removed, containing 'without paying its mana cost', 'rather than pay "
        "this spell's mana cost', 'rather than pay its mana cost' or an "
        "'Evoke—Exile a <color> card from your hand' line is conditionally free "
        "and shows the full sentence; the sets are disjoint"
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
    limits: str = LIMITS
    missing: tuple[str, ...] = ()
    basis: str = "counted"


_REMINDER = re.compile(r"\([^()]*\)")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _rules_text(text: str) -> str:
    """Oracle text with parenthesised reminder text removed."""
    return _REMINDER.sub("", text)


def _clauses(text: str):
    """Oracle sentences, one per yield, without reminder text or leading bullets."""
    for line in _rules_text(text).splitlines():
        for piece in _SENTENCE_SPLIT.split(line):
            piece = piece.strip().lstrip("•").strip()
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
    r"destroy target|"
    r"exile (?:up to [a-z]+ other )?target|"
    r"return target .*? to its owner's hand|"
    r"target creature gets -|"
    r"deals .*? damage (?:to (?:any )?target|divided as you choose among .*? target)|"
    r"destroy all|exile all"
)
_SWEEPER = re.compile(r"\b(?:destroy|exile) all\b")
_TARGET_WORD = re.compile(r"\btarget\b")


def _target_phrase(clause: str, match: re.Match) -> str:
    """The text from the match's first 'target' word to the end of the clause."""
    tail = _lower(clause)[match.start():]
    target = _TARGET_WORD.search(tail)
    return "" if target is None else tail[target.start():]


def _targets_you_control(clause: str, match: re.Match) -> bool:
    return "you control" in _target_phrase(clause, match)


def _removal_tag(card: CardData) -> Tag | None:
    evidence: str | None = None
    sweeper = False
    for clause in _clauses(card.oracle_text):
        low = _lower(clause)
        match = _REMOVAL.search(low)
        if match is None or _targets_you_control(clause, match):
            continue
        if evidence is None:
            evidence = clause
        if _SWEEPER.search(low):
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
    if card.produced_mana and not card.back_is_land:
        return Tag(RAMP, "produces " + ", ".join(card.produced_mana))
    return None


_DRAW = re.compile(
    r"\bdraw(?:s)? (?:a card|an additional card|"
    r"(?:\d+|one|two|three|four|five|six|seven|x|that many) cards)\b"
)
_NEGATED_DRAW = re.compile(r"(?:can't|don't|doesn't)\s*$")
_OPPONENT_SUBJECT = re.compile(r"\bopponents?\s*$")
_TARGET_PLAYER_SUBJECT = re.compile(r"\btarget player\s*$")


def _draw_is_excluded(low: str, match: re.Match) -> bool:
    prefix = low[:match.start()].rstrip()
    return bool(
        _NEGATED_DRAW.search(prefix)
        or _OPPONENT_SUBJECT.search(prefix)
        or _TARGET_PLAYER_SUBJECT.search(prefix)
    )


def _draw_tag(card: CardData) -> Tag | None:
    for clause in _clauses(card.oracle_text):
        low = _lower(clause)
        for match in _DRAW.finditer(low):
            if _draw_is_excluded(low, match):
                continue
            return Tag(DRAW, clause)
    return None


_FREE_PHRASES = (
    "without paying its mana cost",
    "rather than pay this spell's mana cost",
    "rather than pay its mana cost",
)
_EVOKE = re.compile(r"\bevoke\s*[—–-]\s*exile a [^.]*? card from your hand", re.I)


def _free_sentence(card: CardData) -> str | None:
    sentence = _first_clause_with(card.oracle_text, _FREE_PHRASES)
    if sentence is not None:
        return sentence
    for clause in _clauses(card.oracle_text):
        if _EVOKE.search(_lower(clause)):
            return clause
    return None


def _upkeep_note(card: CardData) -> str | None:
    """Pact-style payment written on the card, shown beside its free cost."""
    for line in _rules_text(card.oracle_text).splitlines():
        low = _lower(line)
        if "next upkeep" in low and "pay" in low:
            return line.strip()
    return None


def _free_by_cost_tag(card: CardData) -> Tag | None:
    if card.is_land or "token" in _lower(card.front_type_line):
        return None
    if card.front_mana_cost.strip() != "{0}":
        return None
    return Tag(FREE, "{0}", _upkeep_note(card))


def _free_conditional_tag(card: CardData) -> Tag | None:
    sentence = _free_sentence(card)
    return None if sentence is None else Tag(FREE, sentence, sentence)


def _free_tags(card: CardData) -> tuple[Tag, ...]:
    """The free sets are disjoint: an explicit {0} wins over any text phrase."""
    always = _free_by_cost_tag(card)
    if always is not None:
        return (always,)
    conditional = _free_conditional_tag(card)
    return () if conditional is None else (conditional,)


_TEXT_RULES = (_counterspell_tag, _removal_tag, _ramp_tag, _draw_tag)


def tag_card(card: CardData) -> tuple[Tag, ...]:
    """Every written rule this card's text fires, in rule order."""
    tags = [tag for rule in _TEXT_RULES if (tag := rule(card)) is not None]
    tags.extend(_free_tags(card))
    return tuple(tags)


def is_free(card: CardData) -> bool:
    """True when either free rule fires, the always set or the conditional set."""
    return any(tag.category == FREE for tag in tag_card(card))


def _empty_counts() -> dict[str, int]:
    counts = {category: 0 for category in CATEGORIES}
    counts["free_always"] = 0
    counts["free_conditional"] = 0
    return counts


def _free_split(card: CardData) -> tuple[Tag | None, Tag | None]:
    """The disjoint always and conditional free tags; at most one is present."""
    always = _free_by_cost_tag(card)
    conditional = None if always is not None else _free_conditional_tag(card)
    return always, conditional


def _condition_note(tags: tuple[Tag, ...]) -> str | None:
    notes = [tag.condition for tag in tags if tag.category == FREE and tag.condition]
    return " ".join(dict.fromkeys(notes)) if notes else None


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
        for (count_key, set_name), tag in zip(_FREE_KEYS, _free_split(data)):
            if tag is None:
                continue
            counts[count_key] += quantity
            if name not in free[set_name]:
                free[set_name].append(name)
        note = _condition_note(tags)
        if note is not None:
            conditions[name] = note
    return TagSummary(
        counts=counts,
        cards={category: tuple(names) for category, names in found.items()},
        free={key: tuple(names) for key, names in free.items()},
        conditions=conditions,
        rules=dict(RULES),
        missing=deck.missing,
    )

