"""Chart data: the figures a report gives, as plain JSON-ready data with a text twin of each.

Every builder returns the same dict (the schema the workspace page and the chat visuals both read):
- ``kind``: "bar", "forest", "curve_with_band", "trend" or "composition_bars";
- ``title``, ``basis`` ("exact", "counted" or "estimate", as the report states the figures);
- ``sample``: the decks the figures stand on, or None when there is no single number;
- ``x``: one label per drawn position (forest: the row labels, in the order drawn);
- ``y``: the values (None where unknown: a gap, never 0); ``low`` and ``high``: the interval (or the middle-half band)
  per position, None where unknown; both None when the chart has no such thing;
- ``series``: further lines or markers, each ``{"name", "values"}``; empty for single-series charts;
- ``reference``: a horizontal line ``{"label", "value"}`` (a zero line, a commander average), or None;
- ``ticks``: the value axis ticks from ``ticks.nice_ticks`` over everything drawn;
- ``unit``: "points" (a fraction shown as percentage points), "percent" (a fraction shown as a percent) or "plain";
- ``notes``: why a value is unknown and what a rule means, one sentence each;
- ``table``: a header row, then one row of strings per position: the text twin, unknowns as "n/a (reason)".

Inputs are rows from the reports' ``to_dict()`` (or the plain rows the adapters below build from them). A row with no
value keeps its place as an "n/a (reason)" row. A chart never turns an unknown into 0 to fit the axis; bars start at 0
only because a bar is a length from 0. Every difference a forest draws is "associated with", never a cause.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from cedh_brain.charts.ticks import nice_ticks

UNITS = ("points", "percent", "plain")
DEFAULT_REASON = "reason not given"


def _number(value: float, unit: str) -> str:
    if unit == "points":
        return f"{100 * value:+.2f} points"
    if unit == "percent":
        return f"{100 * value:.1f}%"
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _cell(value: float | None, unit: str, reason: str | None = None) -> str:
    if value is None:
        return f"n/a ({reason or DEFAULT_REASON})"
    return _number(value, unit)


def _span(values: Sequence[float | None], *extra: float | None) -> tuple[float, float]:
    """The low and high of everything drawn; with nothing drawn, the zero-width range at 0."""
    present = [value for value in (*values, *extra) if value is not None]
    return (min(present), max(present)) if present else (0.0, 0.0)


def _check_unit(unit: str) -> None:
    if unit not in UNITS:
        raise ValueError(f"unit must be one of {UNITS}, not {unit!r}")


def _chart(
    kind: str,
    title: str,
    basis: str,
    sample: int | None,
    *,
    x: list[str],
    table: list[list[str]],
    y: list[float | None] | None = None,
    low: list[float | None] | None = None,
    high: list[float | None] | None = None,
    series: list[dict] | None = None,
    reference: dict | None = None,
    ticks: list[float],
    unit: str = "plain",
    notes: list[str] | None = None,
) -> dict:
    return {
        "kind": kind,
        "title": title,
        "basis": basis,
        "sample": sample,
        "x": x,
        "y": y,
        "low": low,
        "high": high,
        "series": series or [],
        "reference": reference,
        "ticks": ticks,
        "unit": unit,
        "notes": notes or [],
        "table": table,
    }


def _interval_values(rows: Sequence[Mapping]) -> list[float]:
    return [row[key] for row in rows for key in ("low", "high") if row.get(key) is not None]


def _interval_notes(rows: Sequence[Mapping]) -> list[str]:
    return [
        f"{row['label']}: no interval, {row.get('reason') or DEFAULT_REASON}"
        for row in rows
        if row.get("value") is not None and row.get("low") is None
    ]


def _row_table(rows: Sequence[Mapping], unit: str, value_header: str) -> list[list[str]]:
    header = ["label", value_header, "low", "high", "sample", "note"]
    body = [
        [
            str(row["label"]),
            _cell(row.get("value"), unit, row.get("reason")),
            _cell(row.get("low"), unit),
            _cell(row.get("high"), unit),
            "" if row.get("sample") is None else str(row["sample"]),
            row.get("reason") or "",
        ]
        for row in rows
    ]
    return [header, *body]


def bar_chart(
    rows: Sequence[Mapping],
    *,
    title: str,
    basis: str = "counted",
    sample: int | None = None,
    unit: str = "plain",
) -> dict:
    """Labelled values as bars from 0, each with its interval when it has one; unknown rows stay as n/a rows."""
    _check_unit(unit)
    values = [row.get("value") for row in rows]
    low, high = _span([*values, *_interval_values(rows)], 0.0)
    return _chart(
        "bar",
        title,
        basis,
        sample,
        x=[str(row["label"]) for row in rows],
        y=values,
        low=[row.get("low") for row in rows],
        high=[row.get("high") for row in rows],
        ticks=list(nice_ticks(low, high)),
        unit=unit,
        notes=_interval_notes(rows),
        table=_row_table(rows, unit, "value"),
    )


def forest(
    rows: Sequence[Mapping],
    *,
    title: str,
    basis: str = "estimate",
    sample: int | None = None,
    unit: str = "points",
) -> dict:
    """Differences with intervals around a zero line, sorted by value, unknown rows last; no whisker without a range."""
    _check_unit(unit)
    known = [row for row in rows if row.get("value") is not None]
    known.sort(key=lambda row: (row["value"], str(row["label"])))
    ordered = [*known, *(row for row in rows if row.get("value") is None)]
    values = [row.get("value") for row in ordered]
    low, high = _span([*values, *_interval_values(ordered)], 0.0)
    return _chart(
        "forest",
        title,
        basis,
        sample,
        x=[str(row["label"]) for row in ordered],
        y=values,
        low=[row.get("low") for row in ordered],
        high=[row.get("high") for row in ordered],
        reference={"label": "no difference", "value": 0.0},
        ticks=list(nice_ticks(low, high)),
        unit=unit,
        notes=_interval_notes(ordered),
        table=_row_table(ordered, unit, "difference"),
    )


def curve_with_band(
    deck_curve: Mapping[str, int | None],
    field_middle_half: Mapping[str, tuple[float | None, float | None] | None],
    field_means: Mapping[str, float | None],
    *,
    title: str = "Mana curve",
    basis: str = "counted",
    sample: int | None = None,
) -> dict:
    """The deck's count per mana value, the field's middle half per value as a band, the field mean as markers."""
    labels = list(deck_curve)
    band = [field_middle_half.get(label) or (None, None) for label in labels]
    lows = [pair[0] for pair in band]
    highs = [pair[1] for pair in band]
    means = [field_means.get(label) for label in labels]
    counts = list(deck_curve.values())
    low, high = _span([*lows, *highs, *means, *counts], 0.0)
    table = [["mana value", "deck", "field middle half", "field mean"]]
    for label, deck, (b_low, b_high), mean in zip(labels, counts, band, means):
        middle = "n/a (no field value)" if b_low is None or b_high is None else f"{_cell(b_low, 'plain')} to {_cell(b_high, 'plain')}"
        table.append([label, _cell(deck, "plain"), middle, _cell(mean, "plain")])
    return _chart(
        "curve_with_band",
        title,
        basis,
        sample,
        x=labels,
        y=counts,
        low=lows,
        high=highs,
        series=[{"name": "field mean", "values": means}],
        ticks=list(nice_ticks(low, high)),
        unit="plain",
        notes=["the band is the field's middle half (25th to 75th percentile) of decks per value"],
        table=table,
    )


def trend(
    slices: Sequence[Mapping],
    *,
    field_average: float | None = None,
    title: str = "Package trend",
    basis: str = "counted",
) -> dict:
    """Inclusion and the two win rates of each time slice, with the commander average; an empty slice is a gap."""
    labels = [f"{item['from']} to {item['to']}" for item in slices]
    inclusion = [(item.get("inclusion") or {}).get("value") for item in slices]
    matching = [(item.get("win_rate_matching") or {}).get("value") for item in slices]
    rest = [(item.get("win_rate_rest") or {}).get("value") for item in slices]
    low, high = _span([*inclusion, *matching, *rest, field_average])
    notes = [f"{label}: no matching decks, so no value" for label, item in zip(labels, slices) if item.get("matching") == 0]
    table = [["slice", "decks", "matching", "inclusion", "win rate, matching", "win rate, rest"]]
    for label, item, share, win, other in zip(labels, slices, inclusion, matching, rest):
        table.append(
            [
                label,
                str(item.get("decks", "")),
                str(item.get("matching", "")),
                _cell(share, "percent"),
                _cell(win, "percent"),
                _cell(other, "percent"),
            ]
        )
    decks = sum(int(item.get("decks") or 0) for item in slices)
    return _chart(
        "trend",
        title,
        basis,
        decks or None,
        x=labels,
        y=inclusion,
        series=[{"name": "win rate, matching", "values": matching}, {"name": "win rate, rest", "values": rest}],
        reference=None if field_average is None else {"label": "commander average", "value": field_average},
        ticks=list(nice_ticks(low, high)),
        unit="percent",
        notes=notes,
        table=table,
    )


def composition_bars(
    rows: Sequence[Mapping],
    *,
    title: str = "Composition against the field",
    basis: str = "counted",
    sample: int | None = None,
) -> dict:
    """The deck's count per type against the field's middle half (the band) and mean (the markers)."""
    labels = [str(row["label"]) for row in rows]
    deck = [row.get("deck") for row in rows]
    lows = [row.get("lower") for row in rows]
    highs = [row.get("upper") for row in rows]
    means = [row.get("mean") for row in rows]
    low, high = _span([*deck, *lows, *highs, *means], 0.0)
    table = [["type", "deck", "field middle half", "field mean", "position"]]
    notes = []
    for label, row in zip(labels, rows):
        reason = row.get("position_reason")
        middle = f"{_cell(row.get('lower'), 'plain')} to {_cell(row.get('upper'), 'plain')}"
        table.append(
            [label, _cell(row.get("deck"), "plain", reason), middle, _cell(row.get("mean"), "plain"), row.get("position") or "n/a"]
        )
        if row.get("deck") is None and reason:
            notes.append(f"{label}: {reason}")
    return _chart(
        "composition_bars",
        title,
        basis,
        sample,
        x=labels,
        y=deck,
        low=lows,
        high=highs,
        series=[{"name": "field mean", "values": means}],
        ticks=list(nice_ticks(low, high)),
        unit="plain",
        notes=notes,
        table=table,
    )


# --- adapters: the plain rows the builders take, from the reports' to_dict() -------------------------------------


def rating_rows(ratings: Sequence[Mapping]) -> list[dict]:
    """Card-rating rows from ``rating_report`` to_dict's ``ratings``: the shrunk win-rate difference and its range."""
    rows = []
    for card in ratings:
        delta = card.get("win_delta")
        reasons = card.get("reasons") or []
        rows.append(
            {
                "label": card["name"],
                "value": None if delta is None else delta["shrunk"],
                "low": None if delta is None else delta["low"],
                "high": None if delta is None else delta["high"],
                "sample": card.get("decks_with"),
                "reason": None if delta is not None else (reasons[0] if reasons else None),
            }
        )
    return rows


def ratings_forest(ratings: Sequence[Mapping], *, title: str = "Card ratings: shrunk win-rate difference") -> dict:
    return forest(rating_rows(ratings), title=title, basis="estimate", unit="points")


def composition_curve(composition: Mapping, *, title: str = "Mana curve against the field") -> dict:
    """The mana curve of a ``rating_report`` composition: the deck against the field's middle half per mana value."""
    curve = {row["label"]: row for row in composition["rows"] if row["label"].startswith("Mana value")}
    deck_curve = {label: row["deck"] for label, row in curve.items()}
    band = {label: (row["lower"], row["upper"]) for label, row in curve.items()}
    means = {label: row["mean"] for label, row in curve.items()}
    return curve_with_band(deck_curve, band, means, title=title, basis="counted", sample=composition["decks"])


def composition_type_bars(composition: Mapping, *, title: str = "Card types and lands against the field") -> dict:
    """Types, lands and nonlands of a composition (the mana-value rows go to ``composition_curve``)."""
    rows = [
        row
        for row in composition["rows"]
        if not row["label"].startswith("Mana value") and row["label"] != "Nonland mana value"
    ]
    return composition_bars(rows, title=title, basis="counted", sample=composition["decks"])
