"""Combo speed and a play-style label: estimates that print their rule and reasons."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from cedh_brain.cards.resolve import ResolvedDeck
from cedh_brain.combos import Combo, ComboReport
from cedh_brain.deckstats.composition import Composition, mana_value
from cedh_brain.deckstats.tags import COUNTERSPELL, DRAW, RAMP, REMOVAL, TagSummary

ESTIMATE = "estimate"
LOW_CONFIDENCE_BELOW = 20
FAST_COMBO_MIN_COMBOS = 3
FAST_COMBO_MIN_FAST_MANA = 6
FAST_COMBO_MAX_AVERAGE = 2.0
BACKUP_MIN_COMBOS = 1
BACKUP_MIN_INTERACTION = 8
CONTROL_MIN_INTERACTION = 12
FAST_MANA_MAX_VALUE = 2

FAST_COMBO = "fast combo"
COMBO_WITH_BACKUP = "combo with backup"
CONTROL = "control"
MIDRANGE = "midrange"

SPEED_ASSUMPTION = (
    "mana value of the pieces is a stand-in for how fast the combo comes together; "
    "tutors, ramp and prerequisites are not modelled"
)
PLAY_STYLE_RULES = (
    "Play style, first matching row wins:\n"
    "- fast combo: 3 or more two-card combos, 6 or more fast-mana cards "
    "(mana value 0 to 2 with produced mana) and an average mana value of 2.0 or less\n"
    "- combo with backup: 1 or more two-card combos and 8 or more interaction cards "
    "(counterspells plus removal)\n"
    "- control: 12 or more interaction cards and no two-card combos\n"
    "- midrange: none of the above\n"
    "These thresholds are working numbers: thresholds are this tool's rule of thumb, "
    "not an official definition."
)


@dataclass(frozen=True)
class ProfileFacts:
    fast_mana: int
    ramp: int
    draw: int
    interaction: int
    free_interaction: int
    two_card_combos: int
    average_mana_value: float | None
    land_count: int
    nonland_count: int
    basis: str = "counted"


@dataclass(frozen=True)
class ComboSpeed:
    fastest: str | None
    cheapest_value: int | None
    two_card_count: int
    included_count: int
    reasons: tuple[str, ...]
    basis: str = ESTIMATE
    confidence: str = "low"


@dataclass(frozen=True)
class PlayStyle:
    label: str
    reasons: tuple[str, ...]
    basis: str = ESTIMATE
    confidence: str = "low"


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _deck_names(deck: ResolvedDeck) -> frozenset[str]:
    return frozenset(resolved.entry.name for resolved in deck.commanders + deck.cards)


def _two_card_count(report: ComboReport, deck: ResolvedDeck) -> int:
    present = _deck_names(deck)
    return sum(
        1
        for combo in report.included
        if len(combo.cards) == 2 and all(name in present for name in combo.cards)
    )


def _values_by_name(deck: ResolvedDeck) -> dict[str, int]:
    values: dict[str, int] = {}
    for resolved in deck.commanders + deck.cards:
        data = resolved.data
        if data is not None:
            values[resolved.entry.name] = mana_value(data.front_mana_cost)
    return values


def _combo_value(combo: Combo, values: dict[str, int]) -> int | None:
    if any(name not in values for name in combo.cards):
        return None
    return sum(values[name] for name in combo.cards)


def _speed_reasons(
    included: int, two_card: int, skipped: int, best: tuple[str, int] | None
) -> tuple[str, ...]:
    if included == 0:
        return (SPEED_ASSUMPTION, "no combos were found")
    reasons = [SPEED_ASSUMPTION, f"{included} included combos, {two_card} with two cards"]
    if skipped:
        reasons.append(
            f"{_plural(skipped, 'included combo')} skipped because a card is not in the deck"
        )
    if best is not None:
        reasons.append(f"cheapest is {best[0]} at total mana value {best[1]}")
    return tuple(reasons)


def combo_speed(report: ComboReport, deck: ResolvedDeck) -> ComboSpeed:
    """The cheapest included combo by total mana value of its cards, as an estimate."""
    values = _values_by_name(deck)
    best: tuple[str, int] | None = None
    skipped = 0
    for combo in report.included:
        value = _combo_value(combo, values)
        if value is None:
            skipped += 1
        elif best is None or value < best[1]:
            best = (combo.id, value)
    included = len(report.included)
    two_card = _two_card_count(report, deck)
    return ComboSpeed(
        fastest=best[0] if best else None,
        cheapest_value=best[1] if best else None,
        two_card_count=two_card,
        included_count=included,
        reasons=_speed_reasons(included, two_card, skipped, best),
    )


def _average_text(average: float | None) -> str:
    return "unknown" if average is None else f"{average:.2f}"


def _fast_combo_rows(facts: ProfileFacts) -> tuple[str, ...] | None:
    average = facts.average_mana_value
    if (
        facts.two_card_combos < FAST_COMBO_MIN_COMBOS
        or facts.fast_mana < FAST_COMBO_MIN_FAST_MANA
        or average is None
        or average > FAST_COMBO_MAX_AVERAGE
    ):
        return None
    return (
        f"{_plural(facts.two_card_combos, 'two-card combo')} (rule: 3 or more)",
        f"{_plural(facts.fast_mana, 'fast-mana card')} (rule: 6 or more)",
        f"average mana value {average:.2f} (rule: 2.0 or less)",
    )


def _backup_rows(facts: ProfileFacts) -> tuple[str, ...] | None:
    if facts.two_card_combos < BACKUP_MIN_COMBOS or facts.interaction < BACKUP_MIN_INTERACTION:
        return None
    return (
        f"{_plural(facts.two_card_combos, 'two-card combo')} (rule: 1 or more)",
        f"{_plural(facts.interaction, 'interaction card')} (rule: 8 or more)",
    )


def _control_rows(facts: ProfileFacts) -> tuple[str, ...] | None:
    if facts.interaction < CONTROL_MIN_INTERACTION or facts.two_card_combos != 0:
        return None
    return (
        f"{_plural(facts.interaction, 'interaction card')} (rule: 12 or more)",
        f"{_plural(facts.two_card_combos, 'two-card combo')} (rule: none)",
    )


def _midrange_rows(facts: ProfileFacts) -> tuple[str, ...]:
    return (
        f"no other row matched: {_plural(facts.two_card_combos, 'two-card combo')}, "
        f"{_plural(facts.fast_mana, 'fast-mana card')}, "
        f"average mana value {_average_text(facts.average_mana_value)}, "
        f"{_plural(facts.interaction, 'interaction card')}",
    )


_ROWS: tuple[tuple[str, Callable[[ProfileFacts], tuple[str, ...] | None]], ...] = (
    (FAST_COMBO, _fast_combo_rows),
    (COMBO_WITH_BACKUP, _backup_rows),
    (CONTROL, _control_rows),
)


def _caveats(facts: ProfileFacts) -> tuple[str, ...]:
    notes: list[str] = []
    if facts.average_mana_value is None:
        notes.append("average mana value unknown, so the fast combo rule cannot be met")
    if facts.nonland_count < LOW_CONFIDENCE_BELOW:
        notes.append(
            f"only {facts.nonland_count} nonland cards are known (fewer than {LOW_CONFIDENCE_BELOW})"
        )
    return tuple(notes)


def play_style(facts: ProfileFacts) -> PlayStyle:
    """The first matching row of PLAY_STYLE_RULES, with the measured values behind it."""
    label, reasons = MIDRANGE, _midrange_rows(facts)
    for row_label, matches in _ROWS:
        matched = matches(facts)
        if matched is not None:
            label, reasons = row_label, matched
            break
    return PlayStyle(
        label=label,
        reasons=reasons + _caveats(facts),
        confidence="low" if facts.nonland_count < LOW_CONFIDENCE_BELOW else "medium",
    )


def _copies(deck: ResolvedDeck) -> dict[str, int]:
    copies: dict[str, int] = {}
    for resolved in deck.cards:
        copies[resolved.entry.name] = copies.get(resolved.entry.name, 0) + resolved.entry.quantity
    return copies


def _fast_mana(deck: ResolvedDeck) -> int:
    return sum(
        resolved.entry.quantity
        for resolved in deck.cards
        if resolved.data is not None
        and not resolved.data.is_land
        and resolved.data.produced_mana
        and mana_value(resolved.data.front_mana_cost) <= FAST_MANA_MAX_VALUE
    )


def profile_facts(
    deck: ResolvedDeck, tags: TagSummary, combos: ComboReport, composition: Composition
) -> ProfileFacts:
    """Measured deck facts the play-style rule reads; each is a count, not a guess."""
    copies = _copies(deck)
    interactive = set(tags.cards.get(COUNTERSPELL, ())) | set(tags.cards.get(REMOVAL, ()))
    free = set(tags.free.get("always", ())) | set(tags.free.get("conditional", ()))
    return ProfileFacts(
        fast_mana=_fast_mana(deck),
        ramp=tags.counts[RAMP],
        draw=tags.counts[DRAW],
        interaction=sum(copies.get(name, 0) for name in interactive),
        free_interaction=sum(copies.get(name, 0) for name in interactive & free),
        two_card_combos=_two_card_count(combos, deck),
        average_mana_value=composition.average_mana_value,
        land_count=composition.lands,
        nonland_count=composition.nonlands,
    )
