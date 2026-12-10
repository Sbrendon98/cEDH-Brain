"""One labelled report of a deck's card ratings, insight groups and its commander's field associations.

The field is the deck's commander over ``since_days`` before the newest saved tournament. Ratings and insights come
from ``ratings`` and ``insights``; associations from ``associations`` (card pairs, combos, builds), each family with
the counts of tests run, passed and confirmed. Every number is labelled exact (counts of saved records) or estimate
(modelled, shrunk or tested). A failed combo request is reported and the rest of the report still prints; only the
plan 3 errors are caught, so an internal bug propagates.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from cedh_brain.cards.resolve import resolve_deck
from cedh_brain.cards.store import CardStore
from cedh_brain.combos import UnexpectedComboResponse
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.field.associations import Build, builds, card_pairs, combo_associations, staple_cards
from cedh_brain.field.field import CommanderField, build_field, normalise_cards
from cedh_brain.field.insights import Insights, insights
from cedh_brain.field.pool import field_combos
from cedh_brain.field.ratings import CardStat, RatingRules, card_stats, points, rate_deck, rules_text
from cedh_brain.field.safeguards import FamilyResult
from cedh_brain.importers.load import load_deck
from cedh_brain.importers.spellbook import ImportFailed
from cedh_brain.legality import legality_warnings
from cedh_brain.snapshot import Snapshot, front_face

TOP_DECK_CREDIT = "Data provided by TopDeck.gg"
COMBO_CREDIT = "Combos from Commander Spellbook"
CARD_CREDIT = "Card data from Scryfall"
WEAK_FIELD = 100
NO_RATINGS = 30
WORDING = "associated with, not caused by"
PAIR_LIMIT = 10


def _day(seconds: int | None) -> str | None:
    return None if seconds is None else datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y-%m-%d")


def _round(value: float | None) -> float | None:
    """Four significant figures; None stays a JSON null."""
    return None if value is None else float(f"{value:.4g}")


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{100 * value:.1f}%"


def _jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


@dataclass(frozen=True)
class RatingReport:
    commander: str
    field: CommanderField
    since_days: int
    deck_cards: tuple[str, ...]
    stats: dict[str, CardStat]
    groups: Insights
    pairs: FamilyResult | None
    combos: FamilyResult | None
    builds: tuple[Build, ...]
    warnings: tuple
    combos_unavailable: str | None
    credits: tuple[str, ...]

    # ---- text

    def _field_lines(self) -> list[str]:
        lines = [f"commander: {self.commander}"]
        if self.field.snapshot_span is not None:
            start, end = self.field.snapshot_span
            lines.append(f"window: {_day(start)} to {_day(end)} ({self.since_days} days, exact)")
        if not self.field:
            lines.append(f"no field data for {self.commander} in the last {self.since_days} days (0 decks)")
            return lines
        known = sum(1 for entry in self.field.entries if entry.cut is not None)
        players = len({entry.player_id for entry in self.field.entries if entry.player_id})
        games = sum(
            entry.wins + entry.draws + entry.losses
            for entry in self.field.entries
            if None not in (entry.wins, entry.draws, entry.losses)
        )
        lines += [
            f"decks: {len(self.field)} (exact)",
            f"decks with a known cut: {known} (exact)",
            f"players: {players} (exact)",
            f"games: {games} (exact)",
        ]
        if len(self.field) < NO_RATINGS:
            lines.append(f"no ratings: field too small ({len(self.field)} decks, needs {NO_RATINGS})")
        elif len(self.field) < WEAK_FIELD:
            lines.append(f"rating and association figures are weak below {WEAK_FIELD} decks ({len(self.field)} decks)")
        lines += [f"deck warning: {warning.kind}: {warning.card}: {warning.detail}" for warning in self.warnings]
        return lines

    def _rating_lines(self) -> list[str]:
        if len(self.field) < NO_RATINGS:
            return [f"not enough data ({len(self.field)} decks)"]
        lines = [rules_text(RatingRules())]
        for stat in rate_deck(self.field, self.deck_cards):
            sample = f"{stat.decks_with} with / {stat.decks_without} without"
            if stat.win_delta is None:
                lines.append(f"{stat.name}: not enough data ({sample} decks) - {stat.reasons[0]}")
                continue
            delta = stat.win_delta
            lines.append(
                f"{stat.name}: {stat.rating}; shrunk {points(delta.shrunk)} points "
                f"(likely range {points(delta.low)} to {points(delta.high)}), "
                f"win rate {_percent(stat.win_rate_with)} vs {_percent(stat.win_rate_without)}, "
                f"{sample} decks, play rate {_percent(stat.play_rate)}, {_cut_phrase(stat)} - {stat.reasons[0]}"
            )
        return lines

    def _insight_lines(self) -> list[str]:
        if len(self.field) < NO_RATINGS:
            return [f"not enough data ({len(self.field)} decks)"]
        groups = self.groups
        lines = []
        for key, title in (
            ("high_performers", "High Performers"),
            ("hidden_gems", "Hidden Gems"),
            ("consider_cutting", "Consider Cutting"),
            ("popular_missing", "Popular Cards Missing"),
        ):
            group = getattr(groups, key)
            lines.append(f"{title} ({len(group)} of {groups.totals.get(key, len(group))}): {groups.rules[title]}")
            lines += [f"  {item.name}: {item.reason}" for item in group]
        lines.append(
            f"unrated in this deck: {groups.unrated_in_deck}; no usable difference: {groups.no_usable_difference}"
        )
        return lines

    def _association_lines(self) -> list[str]:
        if len(self.field) < NO_RATINGS:
            return [f"not enough data ({len(self.field)} decks)"]
        lines = [f"wording: {WORDING}."]
        if self.pairs is not None:
            lines.append(_family_count("card pairs", self.pairs))
            deck = set(self.deck_cards)
            relevant = [f for f in self.pairs.findings if deck & set(f.label.split(" + "))]
            relevant.sort(key=lambda finding: -math.exp(finding.estimate))
            lines += [_pair_line(finding) for finding in relevant[:PAIR_LIMIT]]
            if len(relevant) > PAIR_LIMIT:
                lines.append(f"  and {len(relevant) - PAIR_LIMIT} more")
        if self.combos_unavailable is not None:
            lines.append(f"Combos unavailable: {self.combos_unavailable}")
        elif self.combos is not None:
            lines.append(_family_count("combos", self.combos))
            lines += self._combo_lines()
        lines += self._build_lines()
        return lines

    def _combo_lines(self) -> list[str]:
        deck = set(self.deck_cards) | {self.commander}
        known = {detail.combo_id: detail for detail in self.combos.details}
        lines = []
        for finding in self.combos.findings:
            detail = known.get(finding.label.split(": ")[1])
            pieces = " + ".join(detail.pieces) if detail else finding.label
            runs = "this deck runs it" if detail and set(detail.pieces) <= deck else "this deck does not run it"
            lines.append(f"  {pieces}: {finding.estimate:+.3f} - {runs}")
        return lines

    def _build_lines(self) -> list[str]:
        if not self.builds:
            return []
        staples = staple_cards(self.field, 0.60)
        non_staple = frozenset(self.deck_cards) - staples
        led = [build for build in self.builds if build.leader_cards]
        closest = max(led, key=lambda build: _jaccard(non_staple, frozenset(build.leader_cards))) if led else None
        similarity = _jaccard(non_staple, frozenset(closest.leader_cards)) if closest else 0.0
        lines = []
        for build in self.builds:
            mark = f" <- closest to this deck ({similarity:.2f} alike)" if build is closest else ""
            cards = ", ".join(build.defining_cards) or "no defining cards"
            lines.append(f"  {build.label}: {build.decks} decks ({_percent(build.share_of_field)}), {cards}{mark}")
        return lines

    def sections(self) -> list[tuple[str, str, list[str]]]:
        return [
            ("Field", "exact", self._field_lines()),
            ("Card ratings", "estimate", self._rating_lines()),
            ("Insights", "estimate", self._insight_lines()),
            ("Associations", "estimate", self._association_lines()),
        ]

    def to_dict(self) -> dict:
        return _to_dict(self)


def _family_count(name: str, result: FamilyResult) -> str:
    return (
        f"{name}: {result.tests_run} tests run / {result.passed_discovery} passed discovery / "
        f"{result.confirmed} confirmed (estimate)"
    )


def _cut_phrase(stat: CardStat) -> str:
    if stat.cut_delta is None:
        return "top-cut difference not available"
    delta = stat.cut_delta
    return f"top-cut {points(delta.shrunk)} points (likely {points(delta.low)} to {points(delta.high)})"


def _pair_line(finding) -> str:
    lift = math.exp(finding.estimate)
    return f"  {finding.label}: lift {lift:.2f} (likely {finding.interval[0]:.2f} to {finding.interval[1]:.2f})"


def _delta_dict(delta) -> dict | None:
    if delta is None:
        return None
    return {
        "raw": _round(delta.raw),
        "se": _round(delta.se),
        "shrunk": _round(delta.shrunk),
        "low": _round(delta.low),
        "high": _round(delta.high),
        "tau2": _round(delta.tau2),
        "factor": _round(delta.factor),
        "reason": delta.reason,
    }


def _finding_dict(finding) -> dict:
    return {
        "label": finding.label,
        "estimate": _round(finding.estimate),
        "interval": [_round(finding.interval[0]), _round(finding.interval[1])],
        "p_discovery": _round(finding.p_discovery),
        "p_confirmation": _round(finding.p_confirmation),
        "passed_discovery": finding.passed_discovery,
        "confirmed": finding.confirmed,
        "n_discovery": finding.n_discovery,
        "n_confirmation": finding.n_confirmation,
        "reason": finding.reason,
    }


def _family_dict(result: FamilyResult | None) -> dict | None:
    if result is None:
        return None
    return {
        "family": result.family,
        "tests_run": result.tests_run,
        "passed_discovery": result.passed_discovery,
        "confirmed": result.confirmed,
        "findings": [_finding_dict(finding) for finding in result.findings],
        "skipped": list(result.skipped),
        "note": result.note,
        "wording": result.wording,
    }


def _insight_dict(item) -> dict:
    return {
        "name": item.name,
        "play_rate": _round(item.play_rate),
        "decks_with": item.decks_with,
        "win_delta": _delta_dict(item.win_delta),
        "reason": item.reason,
    }


def _build_dict(build: Build) -> dict:
    return {
        "label": build.label,
        "index": build.index,
        "decks": build.decks,
        "share_of_field": _round(build.share_of_field),
        "defining_cards": list(build.defining_cards),
        "win_rate": _round(build.win_rate.value),
        "win_interval": [_round(value) for value in build.win_interval] if build.win_interval else None,
        "conversion_rate": _round(build.conversion_rate.value),
        "conversion_interval": [_round(value) for value in build.conversion_interval]
        if build.conversion_interval
        else None,
        "games": build.games,
        "entries_with_cut_outcome": build.entries_with_cut_outcome,
        "basis": build.basis,
        "note": build.note,
    }


def _to_dict(report: RatingReport) -> dict:
    field = report.field
    start, end = field.snapshot_span if field.snapshot_span else (None, None)
    groups = report.groups
    return {
        "commander": report.commander,
        "since_days": report.since_days,
        "window": {"start": _day(start), "end": _day(end)},
        "field": {
            "decks": len(field),
            "decks_with_known_cut": sum(1 for entry in field.entries if entry.cut is not None),
            "players": len({entry.player_id for entry in field.entries if entry.player_id}),
            "games": sum(
                entry.wins + entry.draws + entry.losses
                for entry in field.entries
                if None not in (entry.wins, entry.draws, entry.losses)
            ),
            "too_small": len(field) < NO_RATINGS,
        },
        "ratings": [
            {
                "name": stat.name,
                "decks_with": stat.decks_with,
                "decks_without": stat.decks_without,
                "play_rate": _round(stat.play_rate),
                "games_with": stat.games_with,
                "games_without": stat.games_without,
                "win_rate_with": _round(stat.win_rate_with),
                "win_rate_without": _round(stat.win_rate_without),
                "cut_with": _round(stat.cut_with),
                "cut_without": _round(stat.cut_without),
                "win_delta": _delta_dict(stat.win_delta),
                "cut_delta": _delta_dict(stat.cut_delta),
                "rating": stat.rating,
                "reasons": list(stat.reasons),
                "basis": stat.basis,
            }
            for stat in report.stats.values()
        ],
        "insights": {
            "high_performers": [_insight_dict(item) for item in groups.high_performers],
            "hidden_gems": [_insight_dict(item) for item in groups.hidden_gems],
            "consider_cutting": [_insight_dict(item) for item in groups.consider_cutting],
            "popular_missing": [_insight_dict(item) for item in groups.popular_missing],
            "totals": dict(groups.totals),
            "unrated_in_deck": groups.unrated_in_deck,
            "no_usable_difference": groups.no_usable_difference,
            "rules": dict(groups.rules),
            "note": groups.note,
        },
        "associations": {
            "pairs": _family_dict(report.pairs),
            "combos": _family_dict(report.combos),
            "combos_unavailable": report.combos_unavailable,
            "builds": [_build_dict(build) for build in report.builds],
        },
        "credits": list(report.credits),
    }


def _no_commander() -> ImportFailed:
    return ImportFailed("the deck names no commander")


def rating_report(
    source: str,
    snapshot: Snapshot,
    store: CardStore,
    combo_cache: Path,
    fetch=default_fetch,
    since_days: int = 180,
    refresh_combos: bool = False,
) -> RatingReport:
    """Load a deck, build its commander's field, and rate its cards; a combo failure does not stop the report."""
    deck = load_deck(source, fetch)
    if not deck.commanders:
        raise _no_commander()
    commander = front_face(deck.commanders[0].name)
    field = build_field(snapshot, commander, since_days=since_days)
    normalised = normalise_cards((entry.name for entry in deck.cards), commander)
    stats = card_stats(field, normalised) if field else {}
    groups = insights(field, normalised)
    pairs: FamilyResult | None = None
    combos: FamilyResult | None = None
    group_builds: tuple[Build, ...] = ()
    combos_unavailable: str | None = None
    used_combos = False
    if len(field) >= NO_RATINGS:
        pairs = card_pairs(field)
        group_builds = builds(field)
        try:
            combos_report = field_combos(field, combo_cache, fetch, refresh_combos)
        except (ImportFailed, UnexpectedComboResponse) as error:
            combos_unavailable = str(error)
        else:
            used_combos = True
            combos = combo_associations(field, combos_report)
    resolve_deck(deck, store)  # every deck name looked up in one call, as plan 3 does
    warnings = tuple(legality_warnings(deck, store))
    credits = [TOP_DECK_CREDIT]
    if used_combos:
        credits.append(COMBO_CREDIT)
    credits.append(CARD_CREDIT)
    return RatingReport(
        commander=commander,
        field=field,
        since_days=since_days,
        deck_cards=tuple(sorted(normalised)),
        stats=stats,
        groups=groups,
        pairs=pairs,
        combos=combos,
        builds=group_builds,
        warnings=warnings,
        combos_unavailable=combos_unavailable,
        credits=tuple(credits),
    )
