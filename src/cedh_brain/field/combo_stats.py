"""Combo statistics of one field: every combo of its Spellbook report, with the decks of the field that run it.

A deck runs a combo when it holds every card the combo names. A commander of the field is held by every deck, so it is
never missing. A basic land is not tracked by a field (``BASIC_LANDS``), so a combo naming one is counted on its other
cards and says so. A template ("any creature") cannot be matched against a card list, so a combo with templates is
counted on its named cards only and says so too. The play rate is the decks running a combo over the field's decks.
The win-rate and conversion comparisons are plan 5's package comparison (``analyse_roles``): the same numbers a package
analysis of the same cards gives, with its five-player rule and evidence word. Combos run by no deck are listed apart
with their count. Wording is "associated with", never causal. Combos are credited to Commander Spellbook.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from cedh_brain.cards.store import Fetcher
from cedh_brain.combos import Combo, ComboReport, UnexpectedComboResponse
from cedh_brain.commanders import commander_label
from cedh_brain.fetch import fetch as default_fetch
from cedh_brain.field.field import BASIC_LANDS, CommanderField
from cedh_brain.field.package import (
    EVIDENCE_RULE,
    Comparison,
    FieldCards,
    PackageResult,
    analyse_roles,
    field_cards,
    package_roles,
)
from cedh_brain.field.package_report import (
    SCORE,
    WIN,
    comparison_dict,
    count_text,
    difference_text,
    percent_or,
    players_text,
)
from cedh_brain.field.pool import field_combos
from cedh_brain.field.presentation import COMBO_CREDIT, WORDING, round_value
from cedh_brain.importers.spellbook import ImportFailed
from cedh_brain.snapshot import front_face

BASIS = "counted for the deck and player counts, estimate for the play rates, win rates, scores and differences"
READING = (
    "Decks that run a combo (hold every card it names) are compared with the rest of the field, as a package is; a "
    "difference is associated with the combo, not caused by it."
)
NO_REPORT = "no Commander Spellbook combo data for this field"
NO_COMBOS = "Commander Spellbook lists no combos for this field's pool"
NO_DECKS = "the field has no decks, so no combo has a play rate"
COUNTED_ON_NAMED = "field count uses the named cards only"
UNTRACKED = "only the commander and basic lands, not tracked"
LISTED = 20  # most ids printed inline; the data keeps them all


@dataclass(frozen=True)
class ComboRow:
    """A combo run by at least the minimum number of decks, with its field figures."""

    combo: Combo
    decks: int  # decks of the field running the combo
    field_decks: int
    play_rate: float | None  # decks / field_decks
    players: int  # players among the decks running it
    win: Comparison  # matching versus rest, win rate
    conversion: Comparison  # matching versus rest; scores: 100 means as many cuts as expected
    evidence: str | None
    untracked: tuple[str, ...]  # basic lands the combo names: not tracked by a field, so not counted
    note: str | None  # the counting rule, when templates or untracked lands mean only the named cards are counted

    def to_dict(self) -> dict:
        return {
            "combo_id": self.combo.id,
            "cards": list(self.combo.cards),
            "templates": list(self.combo.templates),
            "produces": list(self.combo.produces),
            "steps": self.combo.steps,
            "prerequisites": self.combo.prerequisites,
            "matching_decks": self.decks,
            "field_decks": self.field_decks,
            "play_rate": round_value(self.play_rate),
            "players": self.players,
            "evidence": self.evidence,
            "untracked": list(self.untracked),
            "note": self.note,
            "win_rate": comparison_dict(self.win),
            "conversion_score": comparison_dict(self.conversion),
        }


@dataclass(frozen=True)
class FieldComboStats:
    """The combos of one field. ``combos`` counts every combo of the report; the other counts partition it."""

    commanders: tuple[str, ...]
    field_decks: int
    combos: int
    uncounted: int  # combos naming no card at all: not counted
    played: int  # combos run by at least ``min_decks`` decks, before the top-N cut
    below_minimum: int  # combos run by fewer than ``min_decks`` decks, but at least one
    unplayed: tuple[Combo, ...]  # combos run by no deck, by id
    untracked_combos: tuple[Combo, ...]  # combos naming only the commander and basic lands: no play rate, by id
    rows: tuple[ComboRow, ...]  # the shown rows: play rate high to low, ties by combo id
    top: int | None
    min_decks: int
    reason: str | None  # why there are no combo figures; None when the field has combo data and decks
    retrieved_at: str | None
    evidence_rule: str = EVIDENCE_RULE
    reading: str = READING
    basis: str = BASIS

    def to_dict(self) -> dict:
        return {
            "commander": commander_label(self.commanders),
            "commanders": list(self.commanders),
            "field_decks": self.field_decks,
            "top": self.top,
            "min_decks": self.min_decks,
            "counts": {
                "combos": self.combos,
                "uncounted": self.uncounted,
                "played": self.played,
                "below_minimum": self.below_minimum,
                "unplayed": len(self.unplayed),
                "untracked": len(self.untracked_combos),
            },
            "rows": [row.to_dict() for row in self.rows],
            "unplayed": [combo.id for combo in self.unplayed],
            "untracked": [combo.id for combo in self.untracked_combos],
            "reason": self.reason,
            "retrieved_at": self.retrieved_at,
            "credit": COMBO_CREDIT,
            "evidence_rule": self.evidence_rule,
            "reading": self.reading,
            "basis": self.basis,
            "wording": WORDING,
        }


def _note(combo: Combo, untracked: tuple[str, ...]) -> str | None:
    if not combo.templates and not untracked:
        return None
    if not untracked:
        return COUNTED_ON_NAMED
    return f"{COUNTED_ON_NAMED} (basic lands not tracked: {', '.join(untracked)})"


def _row(combo: Combo, result: PackageResult, untracked: tuple[str, ...]) -> ComboRow:
    return ComboRow(
        combo=combo,
        decks=result.decks,
        field_decks=result.field_decks,
        play_rate=result.share,
        players=result.players,
        win=result.win,
        conversion=result.conversion,
        evidence=result.evidence,
        untracked=untracked,
        note=_note(combo, untracked),
    )


def _reason(field: CommanderField, combos: ComboReport | None, reason: str | None) -> str | None:
    if combos is None:
        return reason or NO_REPORT
    if not combos.included:
        return NO_COMBOS
    if not field.entries:
        return NO_DECKS
    return None


def _check_options(top: int | None, min_decks: int) -> None:
    if top is not None and top < 1:
        raise ValueError("top must be at least 1, or None to show every combo")
    if min_decks < 1:
        raise ValueError("min_decks must be at least 1: a combo run by no deck is listed apart, never as a row")


def _count(field: CommanderField, combo: Combo) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """The cards a deck must hold for the combo, and its basic lands; None when it names no card."""
    names = tuple(dict.fromkeys(front_face(card) for card in combo.cards))
    if not names:
        return None
    commanders = frozenset(field.commanders)
    held = tuple(name for name in names if name not in commanders and name not in BASIC_LANDS)
    basics = tuple(name for name in names if name in BASIC_LANDS)
    return held, basics


def running_decks(field: CommanderField, combo: Combo) -> frozenset[int]:
    """The indices (into ``field.entries``) of the decks running ``combo``, counted as the combo rows count them.

    Empty when the combo names no card a field tracks: no card at all, or only the commander and basic lands.
    """
    counted = _count(field, combo)
    if counted is None or not counted[0]:
        return frozenset()
    roles = package_roles(field.commanders, include=counted[0])
    return frozenset(index for index, entry in enumerate(field.entries) if roles.matches(entry))


@dataclass
class _Partition:
    """The combos of one field, each in exactly one group."""

    rows: list[ComboRow]
    unplayed: list[Combo]
    untracked: list[Combo]
    uncounted: int
    below: int


def _partition(
    field: CommanderField, included: tuple[Combo, ...], min_decks: int, shared: FieldCards
) -> _Partition:
    """Each combo is a row, run by no deck, untracked, uncounted, or below the minimum."""
    part = _Partition([], [], [], 0, 0)
    for combo in included:
        counted = _count(field, combo)
        if counted is None:
            part.uncounted += 1
            continue
        held, basics = counted
        if not held:
            part.untracked.append(combo)
            continue
        roles = package_roles(field.commanders, include=held)
        if not any(roles.matches(entry) for entry in field.entries):
            part.unplayed.append(combo)
            continue
        result = analyse_roles(field, roles, shared)
        if result.decks < min_decks:
            part.below += 1
        else:
            part.rows.append(_row(combo, result, basics))
    return part


def field_combo_stats(
    field: CommanderField,
    combos: ComboReport | None,
    *,
    top: int | None = None,
    min_decks: int = 1,
    reason: str | None = None,
) -> FieldComboStats:
    """Every combo of ``combos`` run by the decks of ``field``, with its play rate and comparisons.

    ``combos`` None means Spellbook gave no data: no rows, and ``reason`` (or a default) says why. ``top`` keeps the
    first N rows; ``min_decks`` hides combos run by fewer decks (counted, not listed). Both are stated by the result.
    """
    _check_options(top, min_decks)
    included = combos.included if combos is not None else ()
    shared = field_cards(field)
    part = _partition(field, included, min_decks, shared)
    part.rows.sort(key=lambda row: (-row.decks, row.combo.id))
    part.unplayed.sort(key=lambda combo: combo.id)
    part.untracked.sort(key=lambda combo: combo.id)
    rows = part.rows
    return FieldComboStats(
        commanders=field.commanders,
        field_decks=len(field.entries),
        combos=len(included),
        uncounted=part.uncounted,
        played=len(rows),
        below_minimum=part.below,
        unplayed=tuple(part.unplayed),
        untracked_combos=tuple(part.untracked),
        rows=tuple(rows if top is None else rows[:top]),
        top=top,
        min_decks=min_decks,
        reason=_reason(field, combos, reason),
        retrieved_at=combos.retrieved_at if combos is not None else None,
    )


def fetch_field_combo_stats(
    field: CommanderField,
    cache_dir: Path,
    fetch: Fetcher = default_fetch,
    refresh: bool = False,
    *,
    top: int | None = None,
    min_decks: int = 1,
) -> FieldComboStats:
    """The field's combo statistics from its cached Spellbook request; a failed request gives no rows and its reason."""
    try:
        report = field_combos(field, cache_dir, fetch, refresh)
    except (ImportFailed, UnexpectedComboResponse) as error:
        return field_combo_stats(field, None, top=top, min_decks=min_decks, reason=str(error))
    return field_combo_stats(field, report, top=top, min_decks=min_decks)


def combo_row_line(row: ComboRow) -> str:
    """One combo row as labelled text: every page and script that prints a combo prints it this way."""
    play = percent_or(row.play_rate, "the field has no decks")
    parts = [
        f"  {' + '.join(row.combo.cards)} [{row.combo.id}]: {row.decks} of {row.field_decks} decks "
        f"(counted; play rate {play})",
        f"{players_text(row.players)} (counted); evidence {row.evidence or 'none'}",
        f"win rate difference {difference_text(row.win, WIN)}",
        f"conversion score difference {difference_text(row.conversion, SCORE)}",
        f"produces: {', '.join(row.combo.produces) or 'n/a (none listed)'}",
    ]
    if row.combo.templates:
        parts.append(f"also needs: {'; '.join(row.combo.templates)}")
    if row.note:
        parts.append(row.note)
    return "; ".join(parts)


def _listed(combos: tuple[Combo, ...]) -> str:
    """The ids of ``combos``, at most ``LISTED`` inline and the rest counted; the data keeps every id."""
    ids = [combo.id for combo in combos]
    shown = ", ".join(ids[:LISTED])
    more = len(ids) - LISTED
    return f"{shown} and {more} more" if more > 0 else shown


def combo_stats_lines(stats: FieldComboStats) -> list[str]:
    """The header of a combo section: what was counted, what is shown (top N, minimum decks), and why it is empty."""
    shown = (
        f"top {stats.top} of {stats.played}"
        if stats.top is not None and stats.top < stats.played
        else f"all {stats.played}"
    )
    counted = f"combos: {stats.combos} in the Spellbook report for this field's pool (counted)"
    if stats.uncounted:
        counted += f"; {count_text(stats.uncounted, 'combo')} name no card, not counted"
    lines = [
        counted,
        f"rows: {shown} combos run by at least {count_text(stats.min_decks, 'deck')} (counted)",
    ]
    if stats.below_minimum:
        lines.append(f"run by fewer decks, not shown: {count_text(stats.below_minimum, 'combo')} (counted)")
    if stats.unplayed:
        apart = count_text(len(stats.unplayed), "combo")
        lines.append(f"run by no deck, listed apart: {apart} (counted): {_listed(stats.unplayed)}")
    else:
        lines.append("run by no deck, listed apart: none")
    if stats.untracked_combos:
        named = count_text(len(stats.untracked_combos), "combo")
        lines.append(f"{UNTRACKED}: {named} (counted): {_listed(stats.untracked_combos)}")
    if stats.reason:
        lines.append(f"no combo rows: {stats.reason}")
    lines.append(COMBO_CREDIT)
    return lines
