"""Serve the page and the local JSON API over HTTP on the loopback address only."""
from __future__ import annotations

import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from cedh_brain.page import ATTRIBUTION, commander_data, summary_data
from cedh_brain.snapshot import Snapshot
from cedh_brain.workspace.api import Api, to_api_error
from cedh_brain.workspace.errors import (
    ApiError,
    bad_input,
    forbidden,
    length_required,
    method_not_allowed,
    no_route,
    payload_too_large,
    unsupported_media,
)
from cedh_brain.workspace.service import Workspace

MAX_BODY_BYTES = 1 << 20
LOOPBACK = "127.0.0.1"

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
    api: Api
    allowed_hosts: frozenset[str]

    def do_GET(self) -> None:
        self._serve("GET")

    def do_POST(self) -> None:
        self._serve("POST")

    def do_PUT(self) -> None:
        self._serve("PUT")

    def do_DELETE(self) -> None:
        self._serve("DELETE")

    def do_PATCH(self) -> None:
        self._serve("PATCH")

    def _serve(self, method: str) -> None:
        try:
            self._route(method)
        except ApiError as error:
            self._send_error(error)
        except Exception as error:  # the cause goes to the owner's log, never to the page
            self._send_error(to_api_error(error))

    def _route(self, method: str) -> None:
        self._check_host()
        parsed = urllib.parse.urlsplit(self.path)
        if not parsed.path.startswith("/api/"):
            self._page(method, parsed.path)
        elif parsed.path in PLAN_TWO:
            if method != "GET":
                raise method_not_allowed(method, ["GET"])
            self._send_json(PLAN_TWO[parsed.path](self, parsed.query))
        else:
            body = self._body() if method == "POST" else None
            status, payload = self.api.handle(method, parsed.path, parsed.query, body)
            self._send_json(payload, status)

    def _page(self, method: str, path: str) -> None:
        if method == "GET" and path == "/":
            self._send(200, PAGE.encode(), "text/html; charset=utf-8")
        else:
            raise no_route(path)

    def _check_host(self) -> None:
        if self.headers.get("Host") not in self.allowed_hosts:
            raise forbidden("this server answers requests addressed to 127.0.0.1 or localhost on its own port only")

    def _body(self) -> dict[str, Any]:
        """The JSON object of a POST: it comes from this server's own origin, as JSON, within the size limit."""
        if self.headers.get("Origin") not in {f"http://{host}" for host in self.allowed_hosts}:
            raise forbidden("a change must come from this server's own page (a matching Origin)")
        if self.headers.get_content_type() != "application/json":
            raise unsupported_media()
        length = self._content_length()
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise bad_input("the body is not valid JSON") from None
        if not isinstance(data, dict):
            raise bad_input("the body must be a JSON object")
        return data

    def _content_length(self) -> int:
        text = self.headers.get("Content-Length")
        if text is None:
            raise length_required()
        try:
            length = int(text)
        except ValueError:
            raise bad_input("Content-Length must be a whole number") from None
        if length < 0:
            raise bad_input("Content-Length must not be negative")
        if length > MAX_BODY_BYTES:
            raise payload_too_large(MAX_BODY_BYTES)
        return length

    def _send_error(self, error: ApiError) -> None:
        self._send_json(error.to_dict(), error.status, error.headers)

    def _send_json(self, data: object, status: int = 200, headers: dict[str, str] | None = None) -> None:
        self._send(status, json.dumps(data).encode(), "application/json", headers)

    def _send(self, status: int, body: bytes, content_type: str, headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass

    def _summary(self, query: str) -> object:
        return self.summary

    def _commander(self, query: str) -> object:
        name = urllib.parse.parse_qs(query).get("name", [""])[0]
        return commander_data(self.snapshot, name)


PLAN_TWO = {"/api/summary": Handler._summary, "/api/commander": Handler._commander}


def create_server(
    snapshot_path: Path, port: int = 0, since_days: int | None = None, *, workspace: Workspace | None = None
) -> ThreadingHTTPServer:
    """A server on 127.0.0.1 over the snapshot; ``workspace`` carries the saved decks and the analyses."""
    workspace = workspace if workspace is not None else Workspace(snapshot_path)
    snapshot = workspace.snapshot()
    if since_days is not None:
        snapshot = snapshot.last_days(since_days)
    server = ThreadingHTTPServer((LOOPBACK, port), Handler)
    bound = server.server_address[1]
    handler = type(
        "Bound",
        (Handler,),
        {
            "snapshot": snapshot,
            "summary": summary_data(snapshot),
            "api": Api(workspace),
            "allowed_hosts": frozenset({f"{LOOPBACK}:{bound}", f"localhost:{bound}"}),
        },
    )
    server.RequestHandlerClass = handler
    return server
