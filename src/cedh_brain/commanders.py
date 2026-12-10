"""Commander identities: a set of front-face names, and the label every report prints.

A commander is the exact set of its commanders' front-face names, so a partner pair is one commander
(``{Thrasios, Tymna}``) and order and `` // `` back faces do not matter. Labels, the form cedh.io and EDHTop16
show, separate the names with `` / ``; that is never the `` // `` of a double-faced card.
"""
from __future__ import annotations

from typing import Iterable

from cedh_brain.snapshot import front_face

SEPARATOR = " / "


def commander_names(names: Iterable[str]) -> frozenset[str]:
    """The front-face names of ``names``; a bare string is a mistake, because it is an iterable of letters."""
    if isinstance(names, str):
        raise TypeError("a commander is a set of names, not a string; parse a label with commander_set")
    return frozenset(front_face(name) for name in names)


def commander_set(label: str) -> frozenset[str]:
    """The names of a label like ``"Thrasios, Triton Hero / Tymna the Weaver"``; `` // `` is not a separator."""
    return commander_names(part for part in label.split(SEPARATOR) if part.strip())


def commander_label(names: Iterable[str]) -> str:
    """The label reports print: the sorted names joined by `` / ``."""
    return SEPARATOR.join(sorted(commander_names(names)))


def commander_identity(names: str | Iterable[str]) -> frozenset[str]:
    """A label or an iterable of names, as a commander set."""
    return commander_set(names) if isinstance(names, str) else commander_names(names)
