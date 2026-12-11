"""One labelled report for a deck: every number printed with its sample or rule."""
from __future__ import annotations

from dataclasses import asdict, dataclass, is_dataclass
from pathlib import Path
from urllib.parse import urlparse

from cedh_brain.cards.resolve import ResolvedDeck, resolve_deck
from cedh_brain.deck import Deck
from cedh_brain.cards.store import CardStore
from cedh_brain.combos import CREDIT as COMBO_CREDIT
from cedh_brain.combos import Combo, ComboReport, UnexpectedComboResponse, find_combos
from cedh_brain.deckstats.composition import Composition, composition
from cedh_brain.deckstats.hands import (
    COLOR_RULE,
    COLOR_SYMBOLS,
    ColorAccess,
    HandOdds,
    color_access,
    hand_odds,
)
from cedh_brain.deckstats.mana import COLORS, ManaAnalysis, mana_analysis
from cedh_brain.deckstats.profile import (
    FAST_MANA_MAX_VALUE,
    PLAY_STYLE_RULES,
    ComboSpeed,
    PlayStyle,
    ProfileFacts,
    combo_speed,
    play_style,
    profile_facts,
)
from cedh_brain.deckstats.tags import (
    COUNTERSPELL,
    DRAW,
    FREE,
    RAMP,
    REMOVAL,
    TagSummary,
    tag_summary,
)
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.importers.load import load_deck
from cedh_brain.importers.spellbook import ImportFailed
from cedh_brain.legality import LegalityWarning, legality_warnings

CARD_CREDIT = "Card data from Scryfall"
EDHTOP16_CREDIT = "Deck list from EDHTop16"
MOXFIELD_CREDIT = "Deck list from Moxfield (through Commander Spellbook)"
ARCHIDEKT_CREDIT = "Deck list from Archidekt (through Commander Spellbook)"
NO_MAIN_DECK = "n/a (no cards in the main deck)"
NO_COMMANDER = (
    "no commander was found in the deck list (put it under a Commander heading or on its own line), "
    "so Commander Spellbook was not asked"
)
ACCESS_TURNS = (1, 2, 3)
_MISSING_TAIL = "left out of the exact counts, but counted in the hand-odds library"
ALMOST_LISTED = 10
NO_COMBOS = ComboReport(included=(), almost_included=(), retrieved_at="")
_COUNTED_CATEGORIES = (
    (COUNTERSPELL, "Counterspells"),
    (REMOVAL, "Removal"),
    (RAMP, "Ramp"),
    (DRAW, "Card draw"),
)
CURVE_RULE = (
    "Mana value is the sum of the mana symbols of the front face, X counts as 0, "
    "and values of the overflow number or more share one bar."
)


@dataclass(frozen=True)
class DeckReport:
    resolved: ResolvedDeck
    warnings: tuple[LegalityWarning, ...]
    composition: Composition
    mana: ManaAnalysis
    hands: HandOdds
    color_access: tuple[ColorAccess, ...]
    tags: TagSummary
    combos: ComboReport | None
    combos_unavailable: str | None
    facts: ProfileFacts
    speed: ComboSpeed | None
    style: PlayStyle | None
    credits: tuple[str, ...]

    @property
    def deck(self):
        return self.resolved.deck

    @property
    def missing(self) -> tuple[str, ...]:
        return self.resolved.missing

    @property
    def missing_copies(self) -> dict[str, int]:
        """Copies in the deck list of each card the store did not know, in deck order."""
        copies = {name: 0 for name in self.missing}
        for resolved in self.resolved.commanders + self.resolved.cards:
            if resolved.data is None:
                copies[resolved.entry.name] += resolved.entry.quantity
        return copies

    def sections(self) -> list[tuple[str, str, list[str]]]:
        return [(title, basis, build(self)) for title, basis, build in _SECTIONS]

    def to_dict(self) -> dict:
        return _to_dict(self)


def _plural(count: int, noun: str, many: str | None = None) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {many or noun + 's'}"


def percent(value: float | None) -> str:
    """A chance as text that never rounds a possible event to 0% or a miss to 100%."""
    if value is None:
        return "n/a"
    if value == 0:
        return "0.0%"
    if value >= 1:
        return "100.0%"
    if value >= 0.9995:
        return "99.9%+"
    if value < 0.0005:
        return "<0.1%"
    return f"{100 * value:.1f}%"


def _by_color(counts: dict, shares: bool = False) -> str:
    return " ".join(f"{color}:{percent(counts[color]) if shares else counts[color]}" for color in COLORS)


def _named(names) -> str:
    return ", ".join(names)


def _flat(text: str) -> str:
    return " ".join(text.split())


# Legality


def _warning_line(warning: LegalityWarning) -> str:
    if warning.card:
        return f"{warning.kind}: {warning.card} - {warning.detail}"
    return f"{warning.kind}: {warning.detail}"


def _legality_lines(report: DeckReport) -> list[str]:
    lines = [
        f"Warnings: {len(report.warnings)} ({_plural(report.deck.card_count(), 'card')} "
        "checked against Scryfall legalities and the Commander deck rules, exact)"
    ]
    lines.extend(_warning_line(warning) for warning in report.warnings)
    lines.extend(f"Import note: {note}" for note in report.deck.warnings)
    return lines


# Composition


def _missing_text(report: DeckReport) -> str:
    names = report.missing
    copies = sum(report.missing_copies.values())
    return f"{_plural(len(names), 'card')} ({_plural(copies, 'copy', 'copies')}; {_named(names)})"


def _missing_line(report: DeckReport) -> str:
    return f"Missing card data: {_missing_text(report)}; {_MISSING_TAIL}"


def _curve_text(comp: Composition) -> str:
    top = comp.curve_overflow_from
    parts = (f"{value}{'+' if value == top else ''}:{comp.curve.get(value, 0)}" for value in range(top + 1))
    return " ".join(parts)


def _types_text(comp: Composition) -> str:
    if not comp.types:
        return "none"
    ordered = sorted(comp.types.items(), key=lambda item: (-item[1], item[0]))
    return " ".join(f"{name}:{count}" for name, count in ordered)


def _average_line(comp: Composition) -> str:
    if comp.average_mana_value is None:
        return "Average mana value: unknown (no nonland cards with card data, exact)"
    sample = _plural(comp.nonlands, "nonland card")
    return f"Average mana value: {comp.average_mana_value:.2f} ({sample}, lands left out, exact)"


def _composition_lines(report: DeckReport) -> list[str]:
    comp = report.composition
    main = sum(resolved.entry.quantity for resolved in report.resolved.cards)
    known = comp.lands + comp.nonlands
    lines = [_missing_line(report)] if report.missing else []
    lines.extend(
        [
            f"Main deck: {_plural(main, 'card')}, {_plural(comp.lands, 'land')} and "
            f"{_plural(comp.nonlands, 'nonland')} ({known} with card data, exact)",
            f"Card types: {_types_text(comp)} ({_plural(known, 'card')} with card data; "
            "a card with two types counts once in each, exact)",
            f"Mana curve: {_curve_text(comp)} ({_plural(comp.nonlands, 'nonland card')}, exact)",
            _average_line(comp),
        ]
    )
    if comp.commander_values:
        values = ", ".join(f"{name} {value}" for name, value in comp.commander_values.items())
        lines.append(f"Commander mana value: {values} (front-face cost, exact)")
    lines.append(f"Curve rule: {CURVE_RULE}")
    return lines


# Mana


def _optional_pip_lines(report: DeckReport) -> list[str]:
    mana = report.mana
    lines = []
    if any(mana.commander_pips.values()):
        lines.append(f"Commander pips: {_by_color(mana.commander_pips)} (front-face cost of each commander, exact)")
    if mana.hybrid_cards:
        lines.append(f"Hybrid cards: {_named(mana.hybrid_cards)} (each hybrid symbol counts once per color it names)")
    if mana.lands_without_production:
        lines.append(
            f"Lands without produced-mana data: {_named(mana.lands_without_production)} "
            "(counted as lands, not as a source of any color)"
        )
    if mana.free_spell_pips:
        pips = " ".join(f"{color}:{count}" for color, count in mana.free_spell_pips.items())
        lines.append(f"Pips on free spells: {pips} (cards tagged free by the Counted rules, exact)")
    return lines


def _mana_lines(report: DeckReport) -> list[str]:
    mana, comp = report.mana, report.composition
    nonlands = _plural(comp.nonlands, "nonland card")
    lines = [
        f"Colored pips: {_by_color(mana.pips)} ({nonlands} with card data, front-face costs, "
        "hybrid counts once per color, exact)",
        f"Pip share: {_by_color(mana.pip_share, shares=True)} (of all colored pips in those {nonlands}, exact)",
        f"Land sources: {_by_color(mana.land_sources)} ({_plural(comp.lands, 'land')}, each counted once per color it produces, exact)",
        f"All sources: {_by_color(mana.all_sources)} (lands plus nonland cards that produce mana, exact)",
        f"Source share: {_by_color(mana.source_share, shares=True)} (of all color sources counted above, exact)",
    ]
    return lines + _optional_pip_lines(report)


# Opening hands


def _distribution_text(odds: HandOdds) -> str:
    return " ".join(f"{count}:{percent(chance)}" for count, chance in odds.distribution.items())


def _access_line(color: str, items: list[ColorAccess]) -> str:
    first = items[0]
    turns = ", ".join(
        f"turn {item.turn} {percent(item.land_probability)} lands / {percent(item.any_probability)} any source"
        for item in items
    )
    return (
        f"Access to {color} on the play ({_plural(first.land_sources, 'land source')}, "
        f"{_plural(first.all_sources, 'source')} in {_plural(first.library, 'card')}): {turns} (exact)"
    )


def _access_lines(report: DeckReport) -> list[str]:
    grouped: dict[str, list[ColorAccess]] = {}
    for access in report.color_access:
        grouped.setdefault(access.color, []).append(access)
    lines = [_access_line(color, items) for color, items in grouped.items()]
    return lines + [COLOR_RULE] if lines else lines


def _chance_lines(odds: HandOdds) -> list[str]:
    if odds.distribution is None:
        return [
            f"Lands in a {odds.hand}-card opening hand: {NO_MAIN_DECK}",
            f"Four or more lands: {NO_MAIN_DECK}",
            f"Keepable hand: {NO_MAIN_DECK}",
        ]
    sample = f"{odds.hand}-card hand from {_plural(odds.library, 'card')}"
    return [
        f"Lands in a {odds.hand}-card opening hand: {_distribution_text(odds)} (hypergeometric, {sample}, exact)",
        f"Four or more lands: {percent(odds.four_or_more)} ({sample}, exact)",
        f"Keepable hand: {percent(odds.keepable)} ({sample}; rule: {odds.keepable_rule})",
    ]


def _hands_lines(report: DeckReport) -> list[str]:
    odds = report.hands
    return [
        f"Library: {_plural(odds.library, 'card')}, {_plural(odds.lands, 'land')} and "
        f"{_plural(odds.other_sources, 'other mana source')} (exact)",
        *_chance_lines(odds),
        odds.land_rule,
        *_access_lines(report),
    ]


# Counted


def _category_lines(tags: TagSummary) -> list[str]:
    lines = []
    for category, title in _COUNTED_CATEGORIES:
        lines.append(f"{title}: {_plural(tags.counts[category], 'card')} (by copies; rule: {tags.rules[category]})")
        if tags.cards[category]:
            lines.append(f"{title} (distinct cards): {_named(tags.cards[category])}")
    return lines


def _free_lines(tags: TagSummary) -> list[str]:
    always, conditional = tags.counts["free_always"], tags.counts["free_conditional"]
    lines = [
        f"Free spells: {_plural(always + conditional, 'card')} (by copies; {always} always free, "
        f"{conditional} conditionally free; rule: {tags.rules[FREE]})"
    ]
    for label, key in (("Always free", "always"), ("Conditionally free", "conditional")):
        if tags.free[key]:
            lines.append(f"{label} (distinct cards): {_named(tags.free[key])}")
    free_names = set(tags.free["always"]) | set(tags.free["conditional"])
    lines.extend(f"Free condition, {name}: {text}" for name, text in tags.conditions.items() if name in free_names)
    return lines


def _counted_lines(report: DeckReport) -> list[str]:
    tags = report.tags
    lines = _category_lines(tags)
    lines.append(
        f"Interaction: {_plural(report.facts.interaction, 'card')} "
        "(counterspell or removal, by oracle-text rules)"
    )
    lines.extend(_free_lines(tags))
    if report.missing:
        lines.append(f"Cards without Scryfall data are not categorised: {_missing_text(report)}")
    return lines + [f"Limits: {tags.limits}"]


# Combos


def _combo_line(combo: Combo) -> str:
    details = []
    if combo.produces:
        details.append("produces " + _named(combo.produces))
    if combo.mana_needed:
        details.append(f"mana needed {combo.mana_needed}")
    if combo.steps:
        details.append("steps: " + _flat(combo.steps))
    head = f"{combo.id}: {' + '.join(combo.cards)}"
    return f"{head} ({'; '.join(details)})" if details else head


def _almost_lines(combos: ComboReport) -> list[str]:
    almost = combos.almost_included
    if not almost:
        return []
    lines = [
        f"Almost included: {_plural(len(almost), 'combo')} one card away "
        f"(listed by {combos.source}, not counted as included)"
    ]
    lines.extend(f"{combo.id}: {' + '.join(combo.cards)}" for combo in almost[:ALMOST_LISTED])
    if len(almost) > ALMOST_LISTED:
        lines.append(f"... and {len(almost) - ALMOST_LISTED} more (listed by {combos.source}, not counted as included)")
    return lines


def _combos_lines(report: DeckReport) -> list[str]:
    combos = report.combos
    if combos is None:
        return [f"Combos unavailable: {report.combos_unavailable}"]
    lines = [
        f"Combos: {len(combos.included)} included in this deck (from {combos.source}, "
        f"retrieved {combos.retrieved_at}, exact)"
    ]
    lines.extend(_combo_line(combo) for combo in combos.included)
    return lines + _almost_lines(combos)


# Profile


def _two_card_line(report: DeckReport) -> str:
    if report.combos is None:
        return f"Two-card combos: unavailable ({report.combos_unavailable})"
    return (
        f"Two-card combos: {report.facts.two_card_combos} "
        "(distinct pairs of deck cards among the included combos, counted)"
    )


def _speed_lines(report: DeckReport) -> list[str]:
    speed = report.speed
    if speed is None:
        return []
    tail = f"estimate, {speed.confidence} confidence"
    if speed.fastest is None:
        head = f"Combo speed: no included combo can be priced ({speed.included_count} included; {tail})"
    else:
        head = (
            f"Combo speed: cheapest included combo is {speed.fastest} at total mana value "
            f"{speed.cheapest_value} ({tail})"
        )
    return [head] + [f"Combo speed basis: {reason}" for reason in speed.reasons]


def _style_lines(report: DeckReport) -> list[str]:
    style = report.style
    if style is None:
        head = "Play style: not decided (the rule needs the two-card combo count, which is unavailable)"
        return [head, *PLAY_STYLE_RULES.splitlines()]
    head = (
        f"Play style: {style.label} (estimate, {style.confidence} confidence; rule below, "
        f"measured on {_plural(report.facts.nonland_count, 'nonland card')})"
    )
    return [head, *(f"Because: {reason}" for reason in style.reasons), *PLAY_STYLE_RULES.splitlines()]


def _profile_lines(report: DeckReport) -> list[str]:
    facts = report.facts
    fast_mana = (
        f"Fast mana: {_plural(facts.fast_mana, 'card')} (nonland cards that produce mana "
        f"with mana value 0 to {FAST_MANA_MAX_VALUE}, counted)"
    )
    return [fast_mana, _two_card_line(report), *_speed_lines(report), *_style_lines(report)]


_SECTIONS = (
    ("Legality", "exact", _legality_lines),
    ("Composition", "exact", _composition_lines),
    ("Mana", "exact", _mana_lines),
    ("Opening hands", "exact", _hands_lines),
    ("Counted", "counted", _counted_lines),
    ("Combos", "exact", _combos_lines),
    ("Profile", "estimate", _profile_lines),
)


# Plain data


def _plain(value):
    if is_dataclass(value) and not isinstance(value, type):
        value = asdict(value)
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _deck_summary(report: DeckReport) -> dict:
    deck = report.deck
    return {
        "commanders": [entry.name for entry in deck.commanders],
        "card_count": deck.card_count(),
        "importer": deck.importer,
        "source_url": deck.source_url,
        "import_warnings": list(deck.warnings),
    }


def _dense_curve(comp: Composition) -> dict[str, int]:
    return {str(value): comp.curve.get(value, 0) for value in range(comp.curve_overflow_from + 1)}


def _composition_dict(report: DeckReport) -> dict:
    data = _plain(report.composition)
    data["curve"] = _dense_curve(report.composition)
    return data


def _hands_dict(report: DeckReport) -> dict:
    data = _plain(report.hands)
    data["color_access"] = [
        {key: value for key, value in entry.items() if key != "rule"} for entry in _plain(report.color_access)
    ]
    data["color_access_rule"] = COLOR_RULE
    return data


def _missing_list(report: DeckReport) -> list[dict]:
    return [{"name": name, "copies": copies} for name, copies in report.missing_copies.items()]


def _profile_dict(report: DeckReport) -> dict:
    facts = _plain(report.facts)
    if report.combos is None:
        facts["two_card_combos"] = None
    return facts


def _to_dict(report: DeckReport) -> dict:
    return {
        "sections": [
            {"title": title, "basis": basis, "lines": lines} for title, basis, lines in report.sections()
        ],
        "deck": _deck_summary(report),
        "warnings": _plain(report.warnings),
        "missing": _missing_list(report),
        "composition": _composition_dict(report),
        "mana": _plain(report.mana),
        "hands": _hands_dict(report),
        "tags": _plain(report.tags),
        "combos": _plain(report.combos),
        "combos_unavailable": report.combos_unavailable,
        "combo_speed": _plain(report.speed),
        "profile": _profile_dict(report),
        "play_style": _plain(report.style),
        "credits": list(report.credits),
    }


# Assembly


def _load_combos(deck, combo_cache: Path, fetch, refresh: bool) -> tuple[ComboReport | None, str | None]:
    if not deck.commanders:
        return None, NO_COMMANDER
    try:
        return find_combos(deck, combo_cache, fetch, refresh), None
    except (ImportFailed, UnexpectedComboResponse) as error:
        return None, str(error)


def _accesses(resolved: ResolvedDeck) -> tuple[ColorAccess, ...]:
    found = (
        color_access(resolved, color, turn, on_the_play=True)
        for color in COLOR_SYMBOLS
        for turn in ACCESS_TURNS
    )
    return tuple(access for access in found if access.all_sources > 0)


_SPELLBOOK_SITES = (("moxfield.com", MOXFIELD_CREDIT), ("archidekt.com", ARCHIDEKT_CREDIT))


def _site_credit(deck) -> tuple[str, ...]:
    if deck.importer == "edhtop16":
        return (EDHTOP16_CREDIT,)
    if deck.importer != "spellbook":
        return ()
    host = (urlparse(deck.source_url or "").hostname or "").lower()
    return tuple(credit for site, credit in _SPELLBOOK_SITES if host == site or host.endswith("." + site))


def _credits(deck, combos: ComboReport | None) -> tuple[str, ...]:
    """Credit each source that gave data: combos only when a combo report exists."""
    return (CARD_CREDIT, *((COMBO_CREDIT,) if combos is not None else ()), *_site_credit(deck))


def deck_report(
    source: str,
    store: CardStore,
    combo_cache: Path,
    fetch=default_fetch,
    refresh_combos: bool = False,
) -> DeckReport:
    """Load a deck from a link or pasted text and measure it; a combo failure does not stop the report."""
    return deck_report_of(load_deck(source, fetch), store, combo_cache, fetch, refresh_combos)


def deck_report_of(
    deck: Deck,
    store: CardStore,
    combo_cache: Path,
    fetch=default_fetch,
    refresh_combos: bool = False,
) -> DeckReport:
    """Measure a deck already loaded (a saved version, say); a combo failure does not stop the report."""
    resolved = resolve_deck(deck, store)
    comp = composition(resolved)
    tags = tag_summary(resolved)
    combos, unavailable = _load_combos(deck, combo_cache, fetch, refresh_combos)
    facts = profile_facts(resolved, tags, NO_COMBOS if combos is None else combos, comp)
    return DeckReport(
        resolved=resolved,
        warnings=tuple(legality_warnings(deck, store)),
        composition=comp,
        mana=mana_analysis(resolved),
        hands=hand_odds(resolved),
        color_access=_accesses(resolved),
        tags=tags,
        combos=combos,
        combos_unavailable=unavailable,
        facts=facts,
        speed=None if combos is None else combo_speed(combos, resolved),
        style=None if combos is None else play_style(facts),
        credits=_credits(deck, combos),
    )
