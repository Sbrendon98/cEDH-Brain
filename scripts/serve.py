"""Serve the read-only page locally."""
from __future__ import annotations

import argparse
from pathlib import Path

from cedh_brain.config import data_dir
from cedh_brain.server import create_server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default=None)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    path = Path(args.snapshot) if args.snapshot else data_dir() / "topdeck" / "snapshot.jsonl.gz"
    server = create_server(path, args.port)
    host, port = server.server_address
    print(f"serving at http://{host}:{port} from {path}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
