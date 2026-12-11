"""The page's files, read from the package by name: a fixed set of scripts and styles, nothing from outside."""
from __future__ import annotations

import re
from pathlib import Path

from cedh_brain.workspace.errors import no_route

WEB = Path(__file__).resolve().parent.parent / "web"
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
_NAME = re.compile(r"^[a-z][a-z0-9_]*\.(?:js|css)$")
INDEX = "index.html"


def front_page() -> bytes:
    return (WEB / INDEX).read_bytes()


def static_file(name: str) -> tuple[bytes, str]:
    """A script or style of the page by its bare name; any other name (a path, a dot-file, the page itself) is no route."""
    path = WEB / name
    if not _NAME.match(name) or not path.is_file():
        raise no_route(f"/static/{name}")
    return path.read_bytes(), TYPES[path.suffix]
