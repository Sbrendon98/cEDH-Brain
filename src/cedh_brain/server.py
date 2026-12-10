"""Serve the read-only page and its two JSON endpoints over local HTTP."""
from __future__ import annotations

import json
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cedh_brain.page import ATTRIBUTION, commander_data, summary_data
from cedh_brain.snapshot import Snapshot

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="description" content="cedh brain: local competitive Commander tournament statistics">
<title>cEDH brain</title>
<style>
body { font-family: system-ui, sans-serif; max-width: 52rem; margin: 2rem auto; padding: 0 1rem; }
dt { font-weight: 600; margin-top: .5rem; }
dd { margin: 0 0 .25rem 1rem; }
table { border-collapse: collapse; margin-top: .5rem; }
th, td { border: 1px solid #ccc; padding: .25rem .5rem; text-align: left; }
.small { color: #8a4b00; }
</style></head>
<body>
<h1>cEDH brain</h1>
<p>__ATTRIBUTION__</p>
<h2>Snapshot</h2>
<dl id="summary"></dl>
<h2>Commander</h2>
<form id="form"><input id="commander" placeholder="Commander name"><button>Show</button></form>
<div id="result"></div>
<script>
const summaryEl = document.getElementById("summary");
const resultEl = document.getElementById("result");

function pct(value) { return value === null ? "unknown" : value.toFixed(1) + "%"; }
function num(value) { return value === null ? "n/a" : String(value); }
function day(seconds) { return new Date(seconds * 1000).toISOString().slice(0, 10); }

function addRow(list, label, value, sample, kind) {
  const dt = document.createElement("dt");
  dt.textContent = label;
  const dd = document.createElement("dd");
  const strong = document.createElement("strong");
  strong.textContent = value;
  dd.appendChild(strong);
  dd.appendChild(document.createTextNode(" — sample " + sample + ", " + kind));
  list.append(dt, dd);
}

fetch("/api/summary").then(r => r.json()).then(d => {
  summaryEl.replaceChildren();
  addRow(summaryEl, "Tournaments", num(d.tournaments), num(d.tournaments) + " saved tournaments", "exact");
  if (d.span) {
    addRow(summaryEl, "Span", day(d.span[0]) + " to " + day(d.span[1]), num(d.tournaments) + " tournaments", "exact");
  } else {
    const note = document.createElement("p");
    note.textContent = "No tournaments saved yet.";
    summaryEl.append(note);
  }
  const c = d.coverage;
  addRow(summaryEl, "Entries", num(c.entries), num(c.entries) + " standings rows", "exact");
  addRow(summaryEl, "Entries with a deck", num(c["with a deck"]), num(c.entries) + " entries", "exact");
  addRow(summaryEl, "Deck coverage", pct(c.share), num(c.entries) + " entries", "exact");
  const g = d["selection gap"];
  if (g) {
    addRow(summaryEl, "Covered win rate", pct(g["covered win rate"]), num(g["covered entries"]) + " covered entries", "estimate");
    addRow(summaryEl, "All entries win rate", pct(g["all entries win rate"]), num(g["all entries"]) + " entries with a known cut", "estimate");
    addRow(summaryEl, "Covered conversion", pct(g["covered conversion"]), num(g["covered entries"]) + " covered entries", "estimate");
    addRow(summaryEl, "All entries conversion", pct(g["all entries conversion"]), num(g["all entries"]) + " entries with a known cut", "estimate");
  } else {
    const note = document.createElement("p");
    note.textContent = "No covered entries in a tournament with a known cut, so there is no selection gap.";
    summaryEl.append(note);
  }
}).catch(() => { summaryEl.textContent = "could not load data"; });

document.getElementById("form").onsubmit = e => {
  e.preventDefault();
  const name = document.getElementById("commander").value;
  fetch("/api/commander?name=" + encodeURIComponent(name))
    .then(r => r.json())
    .then(d => {
      resultEl.replaceChildren();
      if (d === null) {
        resultEl.textContent = "No entries for that commander.";
        return;
      }
      const heading = document.createElement("h3");
      heading.textContent = d.commander;
      resultEl.append(heading);
      if (!d.reliable) {
        const warning = document.createElement("p");
        warning.className = "small";
        warning.textContent = "not enough data: " + num(d.entries) + " entries (30 needed), so treat these numbers as a small sample.";
        resultEl.append(warning);
      }
      const dl = document.createElement("dl");
      addRow(dl, "Entries", num(d.entries), num(d.entries) + " entries", "exact");
      addRow(dl, "Win rate", pct(d["win rate"]), num(d.games) + " games", "estimate");
      addRow(dl, "Top cuts", num(d["top cuts"]), num(d["known cuts"]) + " entries in tournaments with a known top cut", "exact");
      addRow(dl, "Conversion rate", pct(d["conversion rate"]), num(d["known cuts"]) + " entries in tournaments with a known top cut", "estimate");
      addRow(dl, "Conversion score", d["conversion score"] === null ? "n/a" : d["conversion score"].toFixed(1), num(d["known cuts"]) + " entries in tournaments with a known top cut", "estimate");
      addRow(dl, "Meta share", pct(d["meta share"]), num(d["all entries"]) + " entries with a deck", "estimate");
      resultEl.append(dl);

      const table = document.createElement("table");
      const head = document.createElement("tr");
      for (const label of ["Card", "Decks running it"]) {
        const th = document.createElement("th");
        th.textContent = label;
        head.append(th);
      }
      table.append(head);
      for (const card of d.cards) {
        const row = document.createElement("tr");
        const nameCell = document.createElement("td");
        nameCell.textContent = card.name;
        const countCell = document.createElement("td");
        countCell.textContent = card.with + " of " + card.of + " complete decks (sample " + card.of + ", exact)";
        row.append(nameCell, countCell);
        table.append(row);
      }
      const caption = document.createElement("caption");
      caption.textContent = "Most played cards across " + num(d["complete decks"]) + " complete decks";
      table.prepend(caption);
      resultEl.append(table);
    })
    .catch(() => { resultEl.textContent = "could not load data"; });
};
</script>
</body></html>""".replace("__ATTRIBUTION__", ATTRIBUTION)


class Handler(BaseHTTPRequestHandler):
    snapshot: Snapshot
    summary: dict

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/":
            self._send(200, PAGE.encode(), "text/html; charset=utf-8")
        elif parsed.path == "/api/summary":
            self._send_json(self.summary)
        elif parsed.path == "/api/commander":
            name = urllib.parse.parse_qs(parsed.query).get("name", [""])[0]
            self._send_json(commander_data(self.snapshot, name))
        else:
            self._send(404, b"Not found\n", "text/plain; charset=utf-8")

    def _send_json(self, data: object) -> None:
        self._send(200, json.dumps(data).encode(), "application/json")

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


def create_server(snapshot_path: Path, port: int = 0, since_days: int | None = None) -> ThreadingHTTPServer:
    snapshot = Snapshot(snapshot_path)
    if since_days is not None:
        snapshot = snapshot.last_days(since_days)
    handler = type("Bound", (Handler,), {"snapshot": snapshot, "summary": summary_data(snapshot)})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)
