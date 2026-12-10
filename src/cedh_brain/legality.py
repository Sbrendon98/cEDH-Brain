"""Legality warnings. Warnings only: a draft is never blocked."""
from __future__ import annotations

import re
from dataclasses import dataclass

from cedh_brain.cards.store import CardData, CardStore
from cedh_brain.deck import Deck

COMMANDER_COUNT = 100
_ANY_NUMBER = "a deck can have any number of cards named"
_PAIRING_KEYWORDS = ("Partner", "Friends forever", "Doctor's companion")


@dataclass(frozen=True)
class LegalityWarning:
    kind: str
    card: str
    detail: str


def allowed_copies(card: CardData) -> int | None:
    """None means any number of copies is allowed."""
    if _ANY_NUMBER in card.oracle_text.lower() or "Basic" in card.type_line:
        return None
    return 1


def _has_line_starting_with(card: CardData, keyword: str) -> bool:
    return re.search(rf"(?m)^{keyword}\b", card.oracle_text) is not None


def is_commander(card: CardData) -> bool:
    """A legendary creature, or a background played as a second commander."""
    if "Legendary" in card.type_line and "Creature" in card.type_line:
        return True
    return "Background" in card.type_line


def _has_keyword_line(card: CardData, keyword: str) -> bool:
    return re.search(rf"(?m)^{re.escape(keyword)}$", card.oracle_text) is not None


def _names_partner(card: CardData, other_name: str) -> bool:
    """True when the card reads 'Partner with <other_name>'."""
    match = re.search(r"(?m)^Partner with (.+?)(?: \(.*\))?$", card.oracle_text)
    return match is not None and match.group(1).strip().lower() == other_name.lower()


def _can_pair(first: CardData, second: CardData) -> bool:
    first_is_background = "Background" in first.type_line
    second_is_background = "Background" in second.type_line
    if first_is_background or second_is_background:
        other = second if first_is_background else first
        return _has_line_starting_with(other, "Choose a background")
    for keyword in _PAIRING_KEYWORDS:
        if _has_keyword_line(first, keyword) and _has_keyword_line(second, keyword):
            return True
    return _names_partner(first, second.name) or _names_partner(second, first.name)


def _card_warnings(entry, card: CardData | None, commander_colors: frozenset[str]) -> list[LegalityWarning]:
    if card is None:
        return [LegalityWarning("unknown_card", entry.name, "This card is not in Scryfall, so it cannot be checked.")]
    warnings = []
    if card.legalities.get("commander") == "banned":
        warnings.append(LegalityWarning("banned", entry.name, "Banned in Commander."))
    outside = set(card.color_identity) - commander_colors
    if outside:
        warnings.append(LegalityWarning("color_identity", entry.name, f"Outside the commanders' colors: {''.join(sorted(outside))}."))
    return warnings


def legality_warnings(deck: Deck, store: CardStore) -> list[LegalityWarning]:
    known = {entry.name: store.get(entry.name) for entry in deck.all_entries()}
    counts = deck.quantities()
    commanders = [known[name] for name in (entry.name for entry in deck.commanders)]
    commander_colors: frozenset[str] = frozenset(
        color for card in commanders if card for color in card.color_identity
    )
    warnings: list[LegalityWarning] = []
    for entry in deck.all_entries():
        warnings.extend(_card_warnings(entry, known[entry.name], commander_colors))
    for entry in deck.all_entries():
        card = known[entry.name]
        if card is not None and counts[entry.name] > 1 and (allowed := allowed_copies(card)) is not None and counts[entry.name] > allowed:
            warnings.append(LegalityWarning("copies", entry.name, "More copies than the card allows."))
    warnings.extend(_commander_warnings(deck, known))
    total = deck.card_count()
    if total != COMMANDER_COUNT:
        warnings.append(LegalityWarning("card_total", "", f"{total} cards; a Commander deck has 100."))
    return warnings


def _commander_warnings(deck: Deck, known: dict[str, CardData | None]) -> list[LegalityWarning]:
    warnings = []
    for entry in deck.commanders:
        card = known[entry.name]
        if card is not None and not is_commander(card):
            warnings.append(LegalityWarning("commander", entry.name, "A commander must be a legendary creature."))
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
