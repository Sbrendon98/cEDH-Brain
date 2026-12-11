"""Where local data and secrets live."""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SECRETS_FILE = Path.home() / ".config" / "cedh-brain" / "secrets.env"


def data_dir() -> Path:
    return Path(os.environ.get("CEDH_BRAIN_DATA", PROJECT_ROOT / "data"))


def decks_dir() -> Path:
    return data_dir() / "decks"


def suggestions_dir() -> Path:
    return data_dir() / "suggestions"


def snapshot_path(root: Path | None = None) -> Path:
    return (data_dir() if root is None else root) / "topdeck" / "snapshot.jsonl.gz"


def load_secret(name: str) -> str:
    try:
        lines = SECRETS_FILE.read_text().splitlines()
    except FileNotFoundError as error:
        raise RuntimeError(f"No secrets file at {SECRETS_FILE}") from error
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() == name:
            return value.strip()
    raise RuntimeError(f"{name} is not set in {SECRETS_FILE}")
