"""Facts for a rules answer: a card's Oracle text, legality and Scryfall rulings, and rule text from a saved copy.

Every fact carries the date of the saved data it came from. A card or rule that cannot be read is kept, with the
reason, so an answer never silently drops one.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from cedh_brain.cards.store import CardDataError, CardStore, Ruling
from cedh_brain.rules.comprehensive import InvalidRuleNumber, RulesCopy, RulesCopyMissing, RuleLine, load_rules

CARD_CREDIT = "Card data and rulings from Scryfall"
NOT_FOUND = "not found as a Scryfall card name: check the spelling"
NO_LEGALITY = "Scryfall reports no Commander legality for this card"
NO_RULE = "no rule with that number in the saved copy"
PUBLISHED_UNKNOWN = "date not saved"


@dataclass(frozen=True)
class CardFacts:
    name: str
    found: bool
    mana_cost: str | None = None
    type_line: str | None = None
    oracle_text: str | None = None
    commander_legality: str | None = None
    card_retrieved_at: str | None = None
    rulings: tuple[Ruling, ...] | None = None
    rulings_retrieved_at: str | None = None
    rulings_reason: str | None = None


@dataclass(frozen=True)
class RuleFacts:
    number: str
    lines: tuple[RuleLine, ...] = ()
    reason: str | None = None


@dataclass(frozen=True)
class CardRulesReport:
    cards: tuple[CardFacts, ...]
    rules: tuple[RuleFacts, ...]
    rules_effective: str | None
    rules_reason: str | None

    @property
    def credits(self) -> tuple[str, ...]:
        if self.rules_effective is not None:
            rules = f"Comprehensive Rules: saved copy, effective {self.rules_effective}"
        else:
            rules = f"Comprehensive Rules: n/a ({self.rules_reason})"
        return (CARD_CREDIT, rules) if self.rules else (CARD_CREDIT,)

    def to_dict(self) -> dict:
        return {**asdict(self), "credits": list(self.credits)}

    def sections(self) -> list[tuple[str, str, list[str]]]:
        sections = [(card.name, "exact" if card.found else "n/a", _card_lines(card)) for card in self.cards]
        if self.rules:
            sections.append(("Comprehensive Rules", "exact", _rule_lines(self)))
        return sections


def _rulings(name: str, store: CardStore, refresh: bool) -> dict:
    try:
        record = store.rulings(name, refresh=refresh)
    except CardDataError as error:
        return {"rulings": None, "rulings_retrieved_at": None, "rulings_reason": str(error)}
    return {"rulings": record.rulings, "rulings_retrieved_at": record.retrieved_at, "rulings_reason": None}


def _card_facts(name: str, store: CardStore, refresh: bool) -> CardFacts:
    card = store.get(name)
    if card is None:
        return CardFacts(name=name, found=False)
    return CardFacts(
        name=card.name,
        found=True,
        mana_cost=card.mana_cost,
        type_line=card.type_line,
        oracle_text=card.oracle_text,
        commander_legality=card.legalities.get("commander"),
        card_retrieved_at=store.retrieved_at(name),
        **_rulings(name, store, refresh),
    )


def _rules_copy(path: Path) -> tuple[RulesCopy | None, str | None]:
    try:
        return load_rules(path), None
    except RulesCopyMissing as error:
        return None, str(error)


def _rule_facts(number: str, copy: RulesCopy | None, missing: str | None) -> RuleFacts:
    if copy is None:
        return RuleFacts(number=number, reason=missing)
    try:
        lines = copy.lookup(number)
    except InvalidRuleNumber as error:
        return RuleFacts(number=number, reason=str(error))
    return RuleFacts(number=number, lines=lines, reason=None if lines else NO_RULE)


def card_rules_report(
    names: Iterable[str],
    store: CardStore,
    rules_path: Path,
    rule_numbers: Iterable[str] = (),
    refresh: bool = False,
) -> CardRulesReport:
    """The facts for the named cards and the numbered rules, each with its saved-data date."""
    copy, missing = _rules_copy(rules_path)
    return CardRulesReport(
        cards=tuple(_card_facts(name, store, refresh) for name in names),
        rules=tuple(_rule_facts(number, copy, missing) for number in rule_numbers),
        rules_effective=copy.effective if copy else None,
        rules_reason=missing,
    )


def _card_lines(card: CardFacts) -> list[str]:
    if not card.found:
        return [NOT_FOUND]
    lines = [
        f"Mana cost {card.mana_cost or 'none'}; type {card.type_line}",
        f"Commander legality: {card.commander_legality or f'n/a ({NO_LEGALITY})'}",
        f"Card data saved {card.card_retrieved_at}",
        "Oracle text:",
        *(f"  {line}" for line in (card.oracle_text or "").splitlines()),
    ]
    return lines + _rulings_lines(card)


def _rulings_lines(card: CardFacts) -> list[str]:
    if card.rulings is None:
        return [f"Rulings: n/a ({card.rulings_reason})"]
    if not card.rulings:
        return [f"Rulings: none listed by Scryfall (saved {card.rulings_retrieved_at})"]
    lines = [f"Rulings (saved {card.rulings_retrieved_at}): {len(card.rulings)}"]
    lines += [f"- {ruling.published_at or PUBLISHED_UNKNOWN}: {ruling.comment}" for ruling in card.rulings]
    return lines


def _rule_lines(report: CardRulesReport) -> list[str]:
    head = (
        f"Saved copy effective {report.rules_effective}"
        if report.rules_effective is not None
        else f"n/a ({report.rules_reason})"
    )
    lines = [head]
    for rule in report.rules:
        if rule.reason is not None:
            lines.append(f"{rule.number}: n/a ({rule.reason})")
        lines += [f"{line.number}: {line.text}" for line in rule.lines]
    return lines
