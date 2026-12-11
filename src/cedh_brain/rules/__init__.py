"""Rules text: a saved copy of the Comprehensive Rules and the card facts that rules answers cite."""
from __future__ import annotations

from pathlib import Path

from cedh_brain.config import data_dir

RULES_COPY_NAME = "comprehensive-rules.txt"


def default_rules_path() -> Path:
    """Where the saved copy of the Comprehensive Rules lives in the data folder."""
    return data_dir() / "rules" / RULES_COPY_NAME
