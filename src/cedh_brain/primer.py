"""The mock primer: calculated sections regenerated on every run, narrative sections kept with the deck they were written for.

A narrative section records the deck fingerprint it was written against. When the deck changes, the section is still
shown, marked stale, until someone writes it again; nothing here ever rewrites a narrative section.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from cedh_brain.deck import Deck

NARRATIVE_NOTE = "A draft written by the builder agent; it may not reflect the deck's real play style."
NO_NARRATIVE = "No narrative sections yet."
FINGERPRINT_LENGTH = 12


class NarrativeFileError(Exception):
    """The narrative file exists but is not a readable narrative file; the message names it."""


@dataclass(frozen=True)
class NarrativeSection:
    title: str
    text: str
    fingerprint: str
    version: int | None
    written_at: str


@dataclass(frozen=True)
class Primer:
    title: str
    source: str
    fingerprint: str
    version: int | None
    generated_at: str
    sections: tuple[tuple[str, str, tuple[str, ...]], ...]
    credits: tuple[str, ...]
    narrative: tuple[NarrativeSection, ...]


def deck_fingerprint(deck: Deck) -> str:
    """A short hash of the deck's commanders, boards and card quantities; printings and tags are left out."""

    def rows(entries) -> list[list]:
        return sorted([entry.name.casefold(), entry.board, entry.quantity] for entry in entries)

    payload = {
        "commanders": [entry.name.casefold() for entry in deck.commanders],
        "cards": rows(deck.cards),
        "extra": {board: rows(entries) for board, entries in sorted(deck.extra_boards.items())},
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return digest[:FINGERPRINT_LENGTH]


def read_narrative(path: Path) -> list[NarrativeSection]:
    """The narrative sections in the file; a missing file has none, a damaged one is refused by name."""
    if not path.exists():
        return []
    try:
        records = json.loads(path.read_text(encoding="utf-8"))["sections"]
        return [NarrativeSection(**record) for record in records]
    except (ValueError, KeyError, TypeError) as error:
        raise NarrativeFileError(f"the narrative file {path} cannot be read: {error}") from error


def write_narrative(path: Path, section: NarrativeSection) -> None:
    """Save one section, replacing an earlier section with the same title; the file is replaced atomically."""
    kept = [existing for existing in read_narrative(path) if existing.title != section.title]
    records = [asdict(item) for item in [*kept, section]]
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(json.dumps({"sections": records}, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def is_current(section: NarrativeSection, fingerprint: str) -> bool:
    return section.fingerprint == fingerprint


def _narrative_heading(section: NarrativeSection, fingerprint: str) -> str:
    if is_current(section, fingerprint):
        return f"### {section.title} (current: written for this deck)"
    written = f"version {section.version}" if section.version is not None else f"fingerprint {section.fingerprint}"
    return f"### {section.title} STALE: written for {written}; the deck has changed since (now {fingerprint})"


def _narrative_lines(primer: Primer) -> list[str]:
    if not primer.narrative:
        return [NO_NARRATIVE]
    lines: list[str] = []
    for section in primer.narrative:
        lines += [_narrative_heading(section, primer.fingerprint), section.text, ""]
    return lines


def _calculated_lines(primer: Primer) -> list[str]:
    lines: list[str] = []
    for title, basis, rows in primer.sections:
        lines += [f"## {title} [{basis}]", *(f"- {row}" for row in rows), ""]
    return lines


def render(primer: Primer) -> str:
    version = f"saved as version {primer.version}" if primer.version is not None else "not saved"
    header = [
        f"# Mock primer: {primer.title}",
        "",
        f"- Deck: {primer.source}",
        f"- Deck fingerprint: {primer.fingerprint} ({version})",
        f"- Generated: {primer.generated_at}",
        *(f"- {credit}" for credit in primer.credits),
        "",
    ]
    narrative = ["## Narrative (draft)", NARRATIVE_NOTE, "", *_narrative_lines(primer)]
    return "\n".join([*header, *_calculated_lines(primer), *narrative]).rstrip() + "\n"
