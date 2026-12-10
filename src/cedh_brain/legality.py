"""Legality warnings. Warnings only: a draft is never blocked."""
from __future__ import annotations

import re
from dataclasses import dataclass

from cedh_brain.cards.store import CardData, CardStore
from cedh_brain.deck import Deck

COMMANDER_COUNT = 100
_ANY_NUMBER = "a deck can have any number of cards named"
_UP_TO = re.compile(r"a deck can have up to (\w+) cards named", re.IGNORECASE)
_NUMBER_WORDS = {
    word: value
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
}
_PARTNER_KEYWORDS = ("Friends forever", "Doctor's companion")
_PLAIN_PARTNER = re.compile(r"^Partner\b(?! with)", re.IGNORECASE | re.MULTILINE)
_CHOOSE_BACKGROUND = re.compile(r"^Choose a Background\b", re.IGNORECASE | re.MULTILINE)
_NAMED_PARTNER = re.compile(r"^Partner with (.+?)(?: \(.*\))?$", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class LegalityWarning:
    kind: str
    card: str
    detail: str


def allowed_copies(card: CardData) -> int | None:
    """None means any number of copies is allowed."""
    if _ANY_NUMBER in card.oracle_text.lower():
        return None
    up_to = _UP_TO.search(card.oracle_text)
    if up_to:
        word = up_to.group(1).lower()
        return int(word) if word.isdigit() else _NUMBER_WORDS.get(word, 1)
    if "Basic" in card.type_line:
        return None
    return 1


def _has_keyword_line(card: CardData, keyword: str) -> bool:
    return re.search(rf"^{re.escape(keyword)}\b", card.oracle_text, re.IGNORECASE | re.MULTILINE) is not None


def is_commander(card: CardData) -> bool:
    """A legendary creature, a background, or a card that says it can command."""
    if "Legendary" in card.type_line and "Creature" in card.type_line:
        return True
    if "Background" in card.type_line:
        return True
    return "can be your commander" in card.oracle_text.lower()


def _has_choose_background(card: CardData) -> bool:
    return _CHOOSE_BACKGROUND.search(card.oracle_text) is not None


def _names_partner(card: CardData, other_name: str) -> bool:
    """True when the card reads 'Partner with <other_name>'."""
    match = _NAMED_PARTNER.search(card.oracle_text)
    return match is not None and match.group(1).strip().lower() == other_name.lower()


def _share_partner_keyword(first: CardData, second: CardData) -> bool:
    """True when both cards carry the same pairing keyword."""
    for keyword in _PARTNER_KEYWORDS:
        if _has_keyword_line(first, keyword) and _has_keyword_line(second, keyword):
            return True
    return _PLAIN_PARTNER.search(first.oracle_text) is not None and _PLAIN_PARTNER.search(second.oracle_text) is not None


def _can_pair(first: CardData, second: CardData) -> bool:
    first_is_background = "Background" in first.type_line
    second_is_background = "Background" in second.type_line
    if first_is_background or second_is_background:
        other = second if first_is_background else first
        return _has_choose_background(other)
    if _share_partner_keyword(first, second):
        return True
    return _names_partner(first, second.name) or _names_partner(second, first.name)


def _card_warnings(entry, card: CardData | None, commander_colors: frozenset[str] | None) -> list[LegalityWarning]:
    if card is None:
        return [LegalityWarning("unknown_card", entry.name, "This card is not in Scryfall, so it cannot be checked.")]
    warnings = []
    if card.legalities.get("commander") == "banned":
        warnings.append(LegalityWarning("banned", entry.name, "Banned in Commander."))
    if commander_colors is not None:
        outside = set(card.color_identity) - commander_colors
        if outside:
            warnings.append(LegalityWarning("color_identity", entry.name, f"Outside the commanders' colors: {''.join(sorted(outside))}."))
    return warnings


def _commander_colors(deck: Deck, known: dict[str, CardData | None]) -> frozenset[str] | None:
    commanders = [known[entry.name] for entry in deck.commanders]
    if not deck.commanders or any(card is None for card in commanders):
        return None
    return frozenset(color for card in commanders for color in card.color_identity)


def _card_issues(deck: Deck, known: dict[str, CardData | None], commander_colors: frozenset[str] | None) -> list[LegalityWarning]:
    warnings: list[LegalityWarning] = []
    for entry in deck.all_entries():
        warnings.extend(_card_warnings(entry, known[entry.name], commander_colors))
    return warnings


def _copy_warnings(deck: Deck, known: dict[str, CardData | None], counts: dict[str, int]) -> list[LegalityWarning]:
    warnings: list[LegalityWarning] = []
    for entry in deck.all_entries():
        card = known[entry.name]
        if card is None:
            continue
        allowed = allowed_copies(card)
        if allowed is not None and counts[entry.name] > allowed:
            warnings.append(LegalityWarning("copies", entry.name, "More copies than the card allows."))
    return warnings


def legality_warnings(deck: Deck, store: CardStore) -> list[LegalityWarning]:
    known = store.get_many(entry.name for entry in deck.all_entries())
    counts = deck.quantities()
    warnings = _card_issues(deck, known, _commander_colors(deck, known))
    warnings.extend(_copy_warnings(deck, known, counts))
    warnings.extend(_commander_warnings(deck, known))
    if not deck.commanders:
        warnings.append(LegalityWarning("no_commander", "", "No commander is set, so the commander rules were not checked."))
    total = deck.card_count()
    if total != COMMANDER_COUNT:
        warnings.append(LegalityWarning("card_total", "", f"{total} cards; a Commander deck has 100."))
    return warnings


def _commander_card_warnings(deck: Deck, known: dict[str, CardData | None]) -> list[LegalityWarning]:
    warnings = []
    for entry in deck.commanders:
        card = known[entry.name]
        if card is not None and not is_commander(card):
            warnings.append(LegalityWarning("commander", entry.name, "A commander must be a legendary creature."))
    return warnings


def _commander_pairing_warnings(deck: Deck, known: dict[str, CardData | None]) -> list[LegalityWarning]:
    warnings = []
    if len(deck.commanders) > 2:
        warnings.append(LegalityWarning("pairing", "", "More than two commanders."))
    if len(deck.commanders) == 1:
        only = known[deck.commanders[0].name]
        if only is not None and "Background" in only.type_line:
            warnings.append(LegalityWarning("commander", only.name, "A background is played only with a commander that says 'Choose a background'."))
    if len(deck.commanders) == 2 and all(known[e.name] for e in deck.commanders):
        first, second = (known[e.name] for e in deck.commanders)
        if not _can_pair(first, second):
            warnings.append(LegalityWarning("pairing", " / ".join(e.name for e in deck.commanders), "These commanders have no rule that lets them be played together."))
    return warnings


def _commander_warnings(deck: Deck, known: dict[str, CardData | None]) -> list[LegalityWarning]:
    warnings = _commander_card_warnings(deck, known)
    warnings.extend(_commander_pairing_warnings(deck, known))
    return warnings
