"use strict";
/* Inline SVG charts drawn from the API's data, each with the same numbers as a text table beneath it.
   No library, no network: a chart is a figure holding an <svg> and a <details> table. */
const Charts = (() => {
  const NS = "http://www.w3.org/2000/svg";

  function el(name, attrs, text) {
    const node = document.createElementNS(NS, name);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, String(value));
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function html(name, attrs, text) {
    const node = document.createElement(name);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, String(value));
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function table(caption, headers, rows) {
    const t = html("table");
    t.append(html("caption", {}, caption));
    const head = html("tr");
    for (const h of headers) head.append(html("th", { scope: "col" }, h));
    t.append(head);
    for (const row of rows) {
      const tr = html("tr");
      row.forEach((cell, i) => tr.append(html(i === 0 ? "th" : "td", i === 0 ? { scope: "row" } : {}, cell)));
      t.append(tr);
    }
    return t;
  }

  function figure(svg, label, twin) {
    const fig = html("figure", { class: "chart" });
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", label);
    fig.append(svg);
    const details = html("details", { class: "twin", open: "" });
    details.append(html("summary", {}, "The same numbers as a table"), twin);
    fig.append(details);
    return fig;
  }

  const pad = (value, digits) => (value === null || value === undefined ? "n/a" : value.toFixed(digits));

  /* Rows of {label, deck, mean, lower, upper, decks, position}: where the deck sits against the middle half of the field. */
  function bands(rows, caption) {
    const usable = rows.filter(r => r.mean !== null);
    const rowH = 26, left = 150, width = 560, h = Math.max(usable.length, 1) * rowH + 24;
    const svg = el("svg", { viewBox: `0 0 ${left + width + 20} ${h}`, width: left + width + 20, height: h });
    usable.forEach((row, i) => {
      const top = i * rowH + 6;
      const max = Math.max(row.upper, row.deck === null ? 0 : row.deck, row.mean, 1) * 1.15;
      const x = value => left + (value / max) * width;
      svg.append(el("text", { x: 4, y: top + 14 }, row.label));
      svg.append(el("rect", { x: left, y: top + 4, width, height: 10, fill: "#eef1f5" }));
      svg.append(el("rect", { x: x(row.lower), y: top + 4, width: Math.max(x(row.upper) - x(row.lower), 2), height: 10, fill: "#9db8d9" }));
      svg.append(el("line", { x1: x(row.mean), x2: x(row.mean), y1: top + 1, y2: top + 17, stroke: "#1d232b", "stroke-width": 1.5 }));
      if (row.deck !== null) svg.append(el("circle", { cx: x(row.deck), cy: top + 9, r: 5, fill: "#d9731a", stroke: "#fff" }));
    });
    const twin = table(caption, ["", "This deck", "Field mean", "Middle half", "Where the deck sits", "Decks compared"],
      rows.map(r => [r.label, pad(r.deck, 2), pad(r.mean, 2),
        r.lower === null ? "n/a" : `${pad(r.lower, 2)} to ${pad(r.upper, 2)}`,
        r.position || (r.position_reason ? `n/a (${r.position_reason})` : "n/a"), String(r.decks)]));
    return figure(svg, `${caption}: orange dot is this deck, tick is the field mean, shaded bar is the middle half of the field`, twin);
  }

  /* The deck's mana curve: bars by mana value, over the field's middle-half band per value when the field gives one. */
  function curve(deckCurve, bandRows) {
    const keys = Object.keys(deckCurve).map(Number).sort((a, b) => a - b);
    const overflow = keys[keys.length - 1];
    const band = {};
    for (const row of bandRows || []) {
      const m = /^Mana value (\d+)\+?$/.exec(row.label);
      if (m) band[Number(m[1])] = row;
    }
    const peak = Math.max(1, ...keys.map(k => deckCurve[k]), ...Object.values(band).map(b => b.upper || 0)) * 1.1;
    const barW = 44, left = 36, h = 190, base = 160, width = left + keys.length * barW + 10;
    const svg = el("svg", { viewBox: `0 0 ${width} ${h}`, width, height: h });
    const y = value => base - (value / peak) * 130;
    svg.append(el("line", { x1: left, x2: width - 6, y1: base, y2: base, stroke: "#8a97a8" }));
    keys.forEach((k, i) => {
      const x0 = left + i * barW + 6;
      const b = band[k];
      if (b && b.lower !== null) {
        svg.append(el("rect", { x: x0 - 3, y: y(b.upper), width: barW - 6, height: Math.max(y(b.lower) - y(b.upper), 2), fill: "#cfe0f3", stroke: "#7ea3cf" }));
        svg.append(el("line", { x1: x0 - 3, x2: x0 + barW - 9, y1: y(b.mean), y2: y(b.mean), stroke: "#1d232b" }));
      }
      svg.append(el("rect", { x: x0 + 6, y: y(deckCurve[k]), width: barW - 18, height: base - y(deckCurve[k]), fill: "#d9731a" }));
      svg.append(el("text", { x: x0 + (barW - 6) / 2, y: base + 14, "text-anchor": "middle" }, k === overflow ? `${k}+` : String(k)));
      svg.append(el("text", { x: x0 + (barW - 6) / 2, y: y(deckCurve[k]) - 3, "text-anchor": "middle" }, String(deckCurve[k])));
    });
    svg.append(el("text", { x: left, y: h - 4 }, "Mana value of the nonland cards; orange bars are this deck, the shaded block is the middle half of the field"));
    const twin = table("Mana curve of the nonland cards", ["Mana value", "This deck", "Field mean", "Middle half"],
      keys.map(k => [k === overflow ? `${k}+` : String(k), String(deckCurve[k]),
        band[k] ? pad(band[k].mean, 2) : "n/a (no field figure)",
        band[k] && band[k].lower !== null ? `${pad(band[k].lower, 2)} to ${pad(band[k].upper, 2)}` : "n/a"]));
    return figure(svg, "Mana curve of this deck against the middle half of its field", twin);
  }

  /* Horizontal bars of {label, value (0 to 1), note}. */
  function bars(items, caption) {
    const rowH = 22, left = 200, width = 360, h = Math.max(items.length, 1) * rowH + 8;
    const svg = el("svg", { viewBox: `0 0 ${left + width + 90} ${h}`, width: left + width + 90, height: h });
    items.forEach((item, i) => {
      const top = i * rowH + 4;
      svg.append(el("text", { x: 4, y: top + 13 }, item.label.length > 30 ? item.label.slice(0, 29) + "…" : item.label));
      if (item.value !== null) {
        svg.append(el("rect", { x: left, y: top + 2, width: Math.max(item.value * width, 1), height: 13, fill: "#4a82c0" }));
        svg.append(el("text", { x: left + item.value * width + 4, y: top + 13 }, `${(item.value * 100).toFixed(1)}%`));
      } else {
        svg.append(el("text", { x: left, y: top + 13 }, "n/a"));
      }
    });
    const twin = table(caption, ["", "Value", "Note"], items.map(i => [i.label, i.value === null ? "n/a" : `${(i.value * 100).toFixed(1)}%`, i.note || ""]));
    return figure(svg, caption, twin);
  }

  /* Lines over time: slices of {label, series: {name: value|null}}, each value a fraction. Gaps stay gaps. */
  function trend(slices, names, caption) {
    const width = 80 + slices.length * 90, h = 220, left = 40, base = 180;
    const svg = el("svg", { viewBox: `0 0 ${width} ${h}`, width, height: h });
    const colors = ["#1b5fa8", "#d9731a", "#1d6b3a"];
    const y = v => base - v * 150;
    const x = i => left + 40 + i * 90;
    svg.append(el("line", { x1: left, x2: width - 6, y1: base, y2: base, stroke: "#8a97a8" }));
    [0, 0.5, 1].forEach(v => {
      svg.append(el("line", { x1: left, x2: width - 6, y1: y(v), y2: y(v), stroke: "#e1e6ec" }));
      svg.append(el("text", { x: 2, y: y(v) + 4 }, `${v * 100}%`));
    });
    names.forEach((name, n) => {
      let path = "";
      slices.forEach((slice, i) => {
        const v = slice.series[name];
        if (v === null || v === undefined) return;
        path += `${path && slices[i - 1] && slices[i - 1].series[name] != null ? "L" : "M"}${x(i)},${y(v)} `;
        svg.append(el("circle", { cx: x(i), cy: y(v), r: 3.5, fill: colors[n % 3] }));
      });
      if (path) svg.append(el("path", { d: path, fill: "none", stroke: colors[n % 3], "stroke-width": 2 }));
      svg.append(el("text", { x: left + n * 200, y: h - 4, fill: colors[n % 3] }, `● ${name}`));
    });
    slices.forEach((slice, i) => svg.append(el("text", { x: x(i), y: base + 14, "text-anchor": "middle" }, slice.label)));
    const twin = table(caption, ["Slice", ...names], slices.map(s => [s.label, ...names.map(name => {
      const v = s.series[name];
      return v === null || v === undefined ? "n/a" : `${(v * 100).toFixed(1)}%`;
    })]));
    return figure(svg, caption, twin);
  }

  return { bands, curve, bars, trend, table, html };
})();
