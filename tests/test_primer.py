"""The mock primer: fingerprints, narrative sections kept and marked stale, calculated sections always fresh."""
from __future__ import annotations

import pytest

from cedh_brain.importers.text import parse_decklist
from cedh_brain.primer import (
    NarrativeFileError,
    NarrativeSection,
    Primer,
    deck_fingerprint,
    is_current,
    read_narrative,
    render,
    write_narrative,
)

KINNAN = "// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n1 Sol Ring\n1 Arcane Signet\n1 Forest\n"


def deck(text: str):
    return parse_decklist(text)


def primer_for(text: str, narrative=(), version=None) -> Primer:
    d = deck(text)
    return Primer(
        title="Kinnan, Bonder Prodigy",
        source="pasted text",
        fingerprint=deck_fingerprint(d),
        version=version,
        generated_at="2026-12-11T10:00:00+00:00",
        sections=(("Legality", "exact", ("Warnings: 0",)), ("Card ratings", "estimate", ("Sol Ring: Strong",))),
        credits=("Card data from Scryfall",),
        narrative=tuple(narrative),
    )


def section(text: str, fingerprint: str, version: int | None = None) -> NarrativeSection:
    return NarrativeSection("Play style", text, fingerprint, version, "2026-12-11T10:05:00+00:00")


def test_the_fingerprint_ignores_line_order_and_printings_but_not_quantities():
    reordered = "// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n1 Forest\n1 Arcane Signet\n1 Sol Ring\n"
    assert deck_fingerprint(deck(KINNAN)) == deck_fingerprint(deck(reordered))
    more = KINNAN.replace("1 Forest", "2 Forest")
    assert deck_fingerprint(deck(KINNAN)) != deck_fingerprint(deck(more))


def test_the_fingerprint_changes_when_a_card_is_added_or_moved_to_another_board():
    base = deck_fingerprint(deck(KINNAN))
    assert deck_fingerprint(deck(KINNAN + "1 Mana Crypt\n")) != base
    moved = KINNAN.replace("1 Forest", "1 Forest\n// Considering\n1 Island")
    assert deck_fingerprint(deck(moved)) != base


def test_a_missing_narrative_file_has_no_sections(tmp_path):
    assert read_narrative(tmp_path / "primer.json") == []


def test_writing_a_section_twice_replaces_it_and_keeps_the_others(tmp_path):
    path = tmp_path / "primer.json"
    write_narrative(path, section("first", "abc"))
    write_narrative(path, NarrativeSection("Mulligans", "keep 7", "abc", None, "t"))
    write_narrative(path, section("second", "abc", version=2))
    sections = read_narrative(path)
    assert [(item.title, item.text, item.version) for item in sections] == [
        ("Mulligans", "keep 7", None),
        ("Play style", "second", 2),
    ]


def test_a_damaged_narrative_file_is_refused_by_name(tmp_path):
    path = tmp_path / "primer.json"
    path.write_text("{not json")
    with pytest.raises(NarrativeFileError, match=str(path)):
        read_narrative(path)


def test_a_narrative_written_for_this_deck_is_current():
    fingerprint = deck_fingerprint(deck(KINNAN))
    assert is_current(section("text", fingerprint), fingerprint)


def test_the_render_has_a_header_the_calculated_sections_and_the_narrative():
    text = render(primer_for(KINNAN, narrative=[section("Plays fast.", deck_fingerprint(deck(KINNAN)))]))
    assert "# Mock primer: Kinnan, Bonder Prodigy" in text
    assert "- Deck fingerprint: " in text and "(not saved)" in text
    assert "## Legality [exact]\n- Warnings: 0" in text
    assert "## Card ratings [estimate]\n- Sol Ring: Strong" in text
    assert "### Play style (current: written for this deck)\nPlays fast." in text
    assert "draft written by the builder agent" in text


def test_a_changed_deck_marks_the_narrative_stale_and_keeps_its_text():
    old = deck_fingerprint(deck(KINNAN))
    text = render(primer_for(KINNAN.replace("1 Forest", "2 Forest"), narrative=[section("Plays fast.", old)]))
    assert "STALE: written for fingerprint" in text
    assert "Plays fast." in text


def test_a_narrative_from_a_saved_version_names_the_version_when_stale():
    text = render(primer_for(KINNAN + "1 Mana Crypt\n", narrative=[section("Old text.", "abc", version=3)], version=4))
    assert "STALE: written for version 3" in text
    assert "saved as version 4" in text


def test_no_narrative_is_said_plainly():
    assert "No narrative sections yet." in render(primer_for(KINNAN))


def test_a_section_is_written_into_a_folder_that_does_not_exist_yet(tmp_path):
    path = tmp_path / "primers" / "kinnan" / "narrative.json"
    write_narrative(path, section("first", "abc"))
    assert [item.text for item in read_narrative(path)] == ["first"]


def test_the_narrative_file_keeps_readable_characters(tmp_path):
    path = tmp_path / "narrative.json"
    write_narrative(path, section("Kinnan’s flip", "abc"))
    assert "Kinnan’s flip" in path.read_text(encoding="utf-8")
