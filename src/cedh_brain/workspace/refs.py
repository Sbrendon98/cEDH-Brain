"""The request-side pieces the endpoints share: query parameters, deck references, filters, previews."""
from __future__ import annotations

import hashlib
import json
import threading
import urllib.parse
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from cedh_brain.deck import Deck
from cedh_brain.store.codec import deck_to_dict
from cedh_brain.workspace.errors import bad_input, not_found

PREVIEW_LIMIT = 8
DEFAULT_WINDOW_DAYS = 180


def require_text(value: Any, name: str, meaning: str = "text") -> str:
    """A non-blank string from a request body; anything else is bad input naming the field."""
    if not isinstance(value, str) or not value.strip():
        raise bad_input(f"{name} must be {meaning}")
    return value.strip()


def require_whole(value: Any, name: str) -> int:
    """A whole number (not a bool, not text) from a request body."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise bad_input(f"{name} must be a whole number")
    return value


class Query:
    """A parsed query string: a parameter may repeat, so a card list is one parameter given once per card."""

    def __init__(self, text: str = "", default_window_days: int | None = DEFAULT_WINDOW_DAYS):
        self._values = urllib.parse.parse_qs(text, keep_blank_values=True)
        self.default_window_days = default_window_days

    def one(self, name: str) -> str | None:
        values = self._values.get(name)
        if not values:
            return None
        if len(values) > 1:
            raise bad_input(f"{name} was given {len(values)} times; it takes one value")
        return values[0]

    def many(self, name: str) -> tuple[str, ...]:
        return tuple(value.strip() for value in self._values.get(name, []) if value.strip())

    def has(self, name: str) -> bool:
        return name in self._values

    def whole(self, name: str, *, minimum: int = 1) -> int | None:
        value = self.one(name)
        if value is None:
            return None
        try:
            number = int(value)
        except ValueError:
            raise bad_input(f"{name} must be a whole number, not {value!r}") from None
        if number < minimum:
            raise bad_input(f"{name} must be at least {minimum}")
        return number


@dataclass(frozen=True)
class Filters:
    """The window and tournament-size filters every analysis takes; ``since_days`` None means all time."""

    since_days: int | None = DEFAULT_WINDOW_DAYS
    min_players: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"since_days": self.since_days, "all_time": self.since_days is None, "min_players": self.min_players}

    def key(self) -> tuple[int | None, int | None]:
        return (self.since_days, self.min_players)


def filters_from(query: Query) -> Filters:
    """``since_days`` (default 180), ``all_time`` (no window), ``min_players``; naming a window and all time is refused."""
    days = query.whole("since_days")
    if query.has("all_time"):
        if days is not None:
            raise bad_input("since_days and all_time exclude each other")
        return Filters(None, query.whole("min_players"))
    return Filters(query.default_window_days if days is None else days, query.whole("min_players"))


@dataclass(frozen=True)
class DeckRef:
    """A saved deck (id, optionally pinned to a version) or an unsaved preview by token."""

    deck_id: str | None = None
    version: int | None = None
    token: str | None = None

    def pinned(self, version: int) -> DeckRef:
        """The same saved deck at one concrete version, which is what a cache key must name."""
        return DeckRef(self.deck_id, version, self.token)

    def key(self) -> str:
        return f"preview:{self.token}" if self.token else f"{self.deck_id}@{self.version}"


def ref_from(query: Query, name: str = "deck") -> DeckRef:
    """``deck=<id>`` with an optional ``version=N``, or ``deck=preview:<token>``; ``first_version`` for ``first``."""
    value = (query.one(name) or "").strip()
    if not value:
        raise bad_input(f"{name} is required: a saved deck id or preview:TOKEN")
    if value.startswith("preview:"):
        token = value[len("preview:"):]
        if not token:
            raise bad_input(f"{name} names an empty preview token")
        return DeckRef(token=token)
    return DeckRef(deck_id=value, version=query.whole("version" if name == "deck" else f"{name}_version"))


def ref_from_body(data: Any, name: str = "deck") -> DeckRef:
    if not isinstance(data, dict):
        raise bad_input(f"{name} must be an object with deck_id (and version) or token")
    version = data.get("version")
    if version is not None and (not isinstance(version, int) or isinstance(version, bool)):
        raise bad_input(f"{name} version must be a whole number")
    deck_id, token = data.get("deck_id"), data.get("token")
    if (deck_id is None) == (token is None):
        raise bad_input(f"{name} needs exactly one of a saved deck_id or a preview token")
    return DeckRef(deck_id=deck_id, version=version, token=token)


class Previews:
    """Unsaved decks kept in memory for analysis, keyed by a token that is a digest of the deck's content."""

    def __init__(self, limit: int = PREVIEW_LIMIT):
        self._decks: OrderedDict[str, Deck] = OrderedDict()
        self._limit = limit
        self._lock = threading.Lock()

    def remember(self, deck: Deck) -> str:
        """The token of a loaded deck; the same content gives the same token, so repeats share cached results."""
        digest = hashlib.sha256(json.dumps(deck_to_dict(deck), sort_keys=True).encode()).hexdigest()[:12]
        with self._lock:
            self._decks[digest] = deck
            self._decks.move_to_end(digest)
            while len(self._decks) > self._limit:
                self._decks.popitem(last=False)
        return digest

    def deck(self, token: str) -> Deck:
        with self._lock:
            deck = self._decks.get(token)
        if deck is None:
            raise not_found("preview token", token)
        return deck
