"""Offline pieces shared by the workspace API and page tests: a snapshot, a fake network, a started server.

Nothing here touches a site: Scryfall and Commander Spellbook are answered from the saved fixtures.
"""
from __future__ import annotations

import json
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from cedh_brain.server import create_server
from cedh_brain.snapshot import Snapshot
from cedh_brain.workspace.service import Workspace
from tests.scryfall_fakes import CollectionFetcher, scryfall_card

FIXTURES = Path(__file__).parent / "fixtures"
KINNAN_SNAPSHOT = FIXTURES / "field" / "kinnan-sample.jsonl.gz"
PAIRS_SNAPSHOT = FIXTURES / "field" / "pairs-sample.jsonl.gz"
DECK_COMBOS = FIXTURES / "spellbook" / "find-my-combos-kinnan.json"
POOL_COMBOS = FIXTURES / "spellbook" / "find-my-combos-kinnan-pool.json"
POOL_SIZE = 200  # a deck lists about a hundred cards; a field's pool request lists far more

KINNAN = "Kinnan, Bonder Prodigy"
KINNAN_TEXT = "// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n1 Mana Vault\n1 Sol Ring\n2 Forest\n1 Island\n"
KINNAN_TEXT_2 = "// Commander\n1 Kinnan, Bonder Prodigy\n// Main\n1 Sol Ring\n1 Counterspell\n2 Forest\n1 Island\n"
PAIR = ("Thrasios, Triton Hero", "Tymna the Weaver")
PAIR_LABEL = " / ".join(PAIR)
PAIR_TEXT = "// Commander\n1 Thrasios, Triton Hero\n1 Tymna the Weaver\n// Main\n1 Sol Ring\n1 Mana Vault\n2 Forest\n"


def scryfall_pool() -> list[dict]:
    """The cards Scryfall "knows" in tests: the saved fixtures plus the few the decks above need."""
    pool = {}
    for path in sorted((FIXTURES / "scryfall").glob("*.json")):
        data = json.loads(path.read_text())
        if data.get("object") == "card":
            pool[data["name"]] = data
    for item in json.loads((FIXTURES / "scryfall" / "collection-sample.json").read_text())["data"]:
        pool[item["name"]] = item
    pool["Forest"] = {**scryfall_card("Forest", ()), "type_line": "Basic Land — Forest", "mana_cost": "", "cmc": 0}
    pool["Island"] = {**scryfall_card("Island", ()), "type_line": "Basic Land — Island", "mana_cost": "", "cmc": 0}
    pool[KINNAN] = {**scryfall_card(KINNAN, ("G", "U")), "type_line": "Legendary Creature — Human Artificer"}
    for name, identity in (("Thrasios, Triton Hero", ("G", "U")), ("Tymna the Weaver", ("W", "B"))):
        pool.setdefault(name, {**scryfall_card(name, identity), "type_line": "Legendary Creature — Human"})
    return list(pool.values())


class Net:
    """The fake network: Scryfall's collection route and Commander Spellbook's find-my-combos, both from fixtures.

    ``calls`` lists each request as ``("scryfall" | "spellbook", body)``. ``down`` names the sites that fail.
    """

    def __init__(self, *, down: tuple[str, ...] = (), delay: float = 0.0):
        self.scryfall = CollectionFetcher(scryfall_pool())
        self.calls: list[tuple[str, object]] = []
        self.down = set(down)
        self.delay = delay
        self._lock = threading.Lock()

    def __call__(self, url, headers, body=None):
        assert "api.scryfall.com" in url or "commanderspellbook" in url, f"unexpected request {url}"
        site = "scryfall" if "scryfall" in url else "spellbook"
        with self._lock:
            self.calls.append((site, json.loads(body) if body else None))
        if self.delay:
            time.sleep(self.delay)
        if site in self.down:
            raise urllib.error.URLError(f"{site} is down")
        if site == "scryfall":
            return self.scryfall(url, headers, body)
        return (POOL_COMBOS if len(json.loads(body)["main"]) > POOL_SIZE else DECK_COMBOS).read_bytes()

    def count(self, site: str) -> int:
        return sum(1 for name, _ in self.calls if name == site)


def combined_snapshot(path: Path) -> Path:
    """A snapshot file holding the Kinnan sample and the Thrasios / Tymna sample together."""
    path.parent.mkdir(parents=True, exist_ok=True)
    snapshot = Snapshot(path)
    snapshot.merge(Snapshot(KINNAN_SNAPSHOT).tournaments())
    snapshot.merge(Snapshot(PAIRS_SNAPSHOT).tournaments())
    snapshot.save()
    return path


@dataclass
class Running:
    server: object
    workspace: Workspace
    net: Net
    base: str
    data_dir: Path
    thread: threading.Thread

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def start(
    tmp_path: Path, net: Net | None = None, snapshot_source: Path | None = None, default_window_days: int | None = 180
) -> Running:
    """A workspace server on a free port over a fresh data directory and a copy of the combined snapshot."""
    data_dir = tmp_path / "data"
    snapshot = data_dir / "topdeck" / "snapshot.jsonl.gz"
    if snapshot_source is None:
        combined_snapshot(snapshot)
    else:
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(snapshot_source, snapshot)
    net = net or Net()
    workspace = Workspace(snapshot, data_dir, fetch=net, default_window_days=default_window_days)
    server = create_server(snapshot, 0, workspace=workspace)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return Running(server, workspace, net, f"http://{host}:{port}", data_dir, thread)


class Client:
    """A small JSON client for the workspace server; an error status is returned, never raised."""

    def __init__(self, base: str):
        self.base = base

    def request(self, method: str, path: str, body=None, *, headers: dict | None = None, raw: bytes | None = None):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        sent = {"Content-Type": "application/json", "Origin": self.base} if method != "GET" else {}
        sent.update(headers or {})
        request = urllib.request.Request(self.base + urllib.parse.quote(path, safe="/?&=:%,"), data=data, method=method, headers=sent)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            payload = error.read()
            return error.code, json.loads(payload) if payload else None

    def get(self, path: str):
        return self.request("GET", path)

    def post(self, path: str, body=None, **options):
        return self.request("POST", path, {} if body is None else body, **options)
