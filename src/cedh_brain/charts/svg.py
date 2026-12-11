"""Inline SVG for a chart from ``charts.data``: stdlib string building, well-formed XML, every label written out.

``to_svg(chart, width, height)`` draws the chart's ``x``, ``y``, intervals, series, reference line and ticks. A value
that is None is drawn as an "n/a" text at the baseline and never as a bar of 0; a row with no interval has no whisker.
Every title, label and note is escaped, so the output parses as XML.
"""

from __future__ import annotations

from typing import Mapping
from xml.sax.saxutils import escape

MIN_WIDTH = 240
MIN_HEIGHT = 160
LEFT, RIGHT, TOP, BOTTOM = 56, 16, 44, 72
ROW_LABEL_WIDTH = 190
COLORS = ("#4c78a8", "#e45756", "#72b7b2", "#f58518")
BAND = "#c9d6e8"
ZERO = "#555555"
REFERENCE = "#888888"
WHISKER = "#333333"


def _tick_text(value: float, unit: str) -> str:
    if unit == "points":
        return f"{100 * value:g} pt"
    if unit == "percent":
        return f"{100 * value:g}%"
    return f"{value:g}"


def _text(x: float, y: float, content: str, *, anchor: str = "middle", size: int = 11, weight: str = "normal") -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" '
        f'font-family="sans-serif">{escape(content)}</text>'
    )


def _line(x1: float, y1: float, x2: float, y2: float, color: str, *, width: float = 1.0, dash: str = "") -> str:
    extra = f' stroke-dasharray="{dash}"' if dash else ""
    return (
        f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" '
        f'stroke-width="{width}"{extra}/>'
    )


def _scale(ticks: list[float], start: float, end: float):
    """A map from a value to a position between ``start`` and ``end`` along the axis, over the ticks' range."""
    low, high = ticks[0], ticks[-1]
    span = high - low
    return lambda value: start + (value - low) / span * (end - start)


def _at(values, index: int):
    return None if values is None else values[index]


def _header(chart: Mapping, width: int, height: int) -> str:
    basis = f"{chart['basis']}" + ("" if chart.get("sample") is None else f", {chart['sample']} decks")
    return _text(LEFT, 20, chart["title"], anchor="start", size=15, weight="bold") + _text(
        width - RIGHT, height - 8, basis, anchor="end", size=10
    )


def _notes(chart: Mapping, height: int) -> list[str]:
    return [
        _text(LEFT, height - 40 + 12 * index, note, anchor="start", size=9)
        for index, note in enumerate(chart["notes"][:3])
    ]


def _legend(chart: Mapping) -> list[str]:
    names = (["inclusion"] if chart["kind"] == "trend" else []) + [series["name"] for series in chart["series"]]
    parts = []
    for index, name in enumerate(names):
        x = LEFT + 150 * index
        color = COLORS[index % len(COLORS)] if chart["kind"] == "trend" else COLORS[(index + 1) % len(COLORS)]
        parts.append(f'<rect x="{x}" y="28" width="10" height="10" fill="{color}"/>')
        parts.append(_text(x + 14, 37, name, anchor="start", size=10))
    return parts


def _reference(chart: Mapping, x0: float, x1: float, to_y) -> list[str]:
    if chart.get("reference") is None:
        return []
    y = to_y(chart["reference"]["value"])
    return [
        _line(x0, y, x1, y, REFERENCE, dash="5,4"),
        _text(x1 - 4, y - 4, chart["reference"]["label"], anchor="end", size=10),
    ]


def _column(chart: Mapping, index: int, centre: float, width: float, to_y, zero: float) -> list[str]:
    """One position of a column chart: its band, its bar (or its n/a text) and its whisker."""
    value = chart["y"][index]
    low, high = _at(chart.get("low"), index), _at(chart.get("high"), index)
    parts = []
    has_interval = low is not None and high is not None
    if has_interval and chart["kind"] != "bar":
        parts.append(
            f'<rect x="{centre - width / 2:.1f}" y="{to_y(high):.1f}" width="{width:.1f}" '
            f'height="{max(to_y(low) - to_y(high), 0):.1f}" fill="{BAND}" opacity="0.7"/>'
        )
    if value is None:
        return parts + [_text(centre, zero - 4, "n/a", size=10)]
    top, bottom = sorted((to_y(value), zero))
    parts.append(
        f'<rect x="{centre - width / 2:.1f}" y="{top:.1f}" width="{width:.1f}" height="{bottom - top:.1f}" '
        f'fill="{COLORS[0]}"/>'
    )
    if chart["kind"] == "bar" and has_interval:
        parts.append(_line(centre, to_y(low), centre, to_y(high), WHISKER, width=1.5))
    return parts


def _markers(values: list[float | None], color: str, centres: list[float], to_y) -> list[str]:
    return [
        f'<circle cx="{centre:.1f}" cy="{to_y(value):.1f}" r="3.5" fill="{color}"/>'
        for centre, value in zip(centres, values)
        if value is not None
    ]


def _bars(chart: Mapping, x0: float, slot: float, to_y, zero: float) -> list[str]:
    centres = [x0 + (i + 0.5) * slot for i in range(len(chart["x"]))]
    parts = []
    for index, centre in enumerate(centres):
        parts += _column(chart, index, centre, slot * 0.6, to_y, zero)
    for index, series in enumerate(chart["series"]):
        parts += _markers(series["values"], COLORS[(index + 1) % len(COLORS)], centres, to_y)
    return parts


def _polyline(points: list[str], color: str) -> list[str]:
    if len(points) < 2:
        return []
    return [f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="1.5"/>']


def _trend_lines(chart: Mapping, x0: float, slot: float, to_y) -> list[str]:
    """Each line as runs of drawn points; an unknown value breaks the run, so an empty slice is a gap."""
    parts = []
    lines = [("inclusion", chart["y"]), *((series["name"], series["values"]) for series in chart["series"])]
    for index, (_, values) in enumerate(lines):
        color = COLORS[index % len(COLORS)]
        run: list[str] = []
        for i, value in enumerate(values):
            if value is None:
                parts += _polyline(run, color)
                run = []
                continue
            x = x0 + (i + 0.5) * slot
            run.append(f"{x:.1f},{to_y(value):.1f}")
            parts.append(f'<circle cx="{x:.1f}" cy="{to_y(value):.1f}" r="3" fill="{color}"/>')
        parts += _polyline(run, color)
    return parts


def _columns(chart: Mapping, width: int, height: int) -> str:
    x0, x1, y_top, y_bottom = LEFT, width - RIGHT, TOP, height - BOTTOM
    to_y = _scale(chart["ticks"], y_bottom, y_top)
    slot = (x1 - x0) / len(chart["x"])
    # the bar baseline sits at 0 when the axis holds it, else at the axis bottom; clamped, since every builder's
    # span includes 0, a value below the axis cannot come up here
    zero = min(max(to_y(0.0), y_top), y_bottom)
    parts = [_header(chart, width, height)]
    parts += [_line(x0, to_y(t), x1, to_y(t), "#e5e5e5") for t in chart["ticks"]]
    parts += [_text(x0 - 6, to_y(t) + 4, _tick_text(t, chart["unit"]), anchor="end", size=10) for t in chart["ticks"]]
    if chart["kind"] == "trend":
        parts += _trend_lines(chart, x0, slot, to_y)
    else:
        parts += _bars(chart, x0, slot, to_y, zero)
    parts += [_text(x0 + (i + 0.5) * slot, y_bottom + 16, label, size=10) for i, label in enumerate(chart["x"])]
    parts += _reference(chart, x0, x1, to_y)
    parts += _legend(chart)
    parts += _notes(chart, height)
    return "".join(parts)


def _forest_row(chart: Mapping, index: int, to_x, centre: float) -> list[str]:
    value = chart["y"][index]
    if value is None:
        reason = chart["table"][index + 1][5] or "no value"
        return [_text(to_x(chart["ticks"][0]) + 4, centre + 4, f"n/a ({reason})", anchor="start", size=10)]
    parts = []
    low, high = _at(chart.get("low"), index), _at(chart.get("high"), index)
    if low is not None and high is not None:
        parts.append(_line(to_x(low), centre, to_x(high), centre, WHISKER, width=1.5))
        parts += [_line(to_x(end), centre - 4, to_x(end), centre + 4, WHISKER, width=1.5) for end in (low, high)]
    parts.append(f'<circle cx="{to_x(value):.1f}" cy="{centre:.1f}" r="4" fill="{COLORS[0]}"/>')
    return parts


def _forest(chart: Mapping, width: int, height: int) -> str:
    x0, x1 = LEFT + ROW_LABEL_WIDTH, width - RIGHT
    y_top, y_bottom = TOP, height - BOTTOM
    to_x = _scale(chart["ticks"], x0, x1)
    row = (y_bottom - y_top) / len(chart["x"])
    parts = [_header(chart, width, height)]
    parts += [_line(to_x(t), y_top, to_x(t), y_bottom, "#e5e5e5") for t in chart["ticks"]]
    parts += [_text(to_x(t), y_bottom + 16, _tick_text(t, chart["unit"]), size=10) for t in chart["ticks"]]
    parts.append(_line(to_x(0.0), y_top, to_x(0.0), y_bottom, ZERO))
    for index, label in enumerate(chart["x"]):
        centre = y_top + (index + 0.5) * row
        parts.append(_text(x0 - 8, centre + 4, label, anchor="end", size=10))
        parts += _forest_row(chart, index, to_x, centre)
    parts += _notes(chart, height)
    return "".join(parts)


def to_svg(chart: Mapping, width: int = 640, height: int = 360) -> str:
    """The chart as one inline SVG element of ``width`` by ``height`` pixels."""
    if width < MIN_WIDTH or height < MIN_HEIGHT:
        raise ValueError(f"a chart needs at least {MIN_WIDTH} by {MIN_HEIGHT} pixels, not {width} by {height}")
    if not chart["x"]:
        body = _header(chart, width, height) + _text(width / 2, height / 2, "no values to draw", size=12)
    elif chart["kind"] == "forest":
        body = _forest(chart, width, height)
    else:
        body = _columns(chart, width, height)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img">{body}</svg>'
    )
