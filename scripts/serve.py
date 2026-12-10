"""Serve the read-only page locally."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cedh_brain.config import data_dir
from cedh_brain.server import create_server


def missing_snapshot(path: Path) -> str | None:
    if path.exists():
        return None
    return f"no snapshot at {path}; run scripts/topdeck_fetch.py first"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default=None)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    path = Path(args.snapshot) if args.snapshot else data_dir() / "topdeck" / "snapshot.jsonl.gz"
    message = missing_snapshot(path)
    if message:
        print(message, file=sys.stderr)
        return 1
    server = create_server(path, args.port)
    host, port = server.server_address
    print(f"serving at http://{host}:{port} from {path}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
