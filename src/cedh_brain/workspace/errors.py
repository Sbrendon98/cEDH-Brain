"""Errors the API turns into JSON responses: ``{"error": ..., "detail": ...}`` with a status code."""
from __future__ import annotations


class ApiError(Exception):
    """A request the API refuses, with the status it is answered with and any headers that status needs."""

    def __init__(self, error: str, detail: str = "", status: int = 400, headers: dict[str, str] | None = None):
        super().__init__(f"{error}: {detail}" if detail else error)
        self.error = error
        self.detail = detail
        self.status = status
        self.headers = headers or {}

    def to_dict(self) -> dict[str, str]:
        return {"error": self.error, "detail": self.detail}


def bad_input(detail: str) -> ApiError:
    """400: the request carries a value the endpoint cannot use."""
    return ApiError("bad input", detail, 400)


def forbidden(detail: str) -> ApiError:
    """403: the request comes from a place this local server does not serve."""
    return ApiError("forbidden", detail, 403)


def not_found(what: str, name: str) -> ApiError:
    """404: the id, token or route names nothing."""
    return ApiError(f"unknown {what}", name, 404)


def no_route(path: str) -> ApiError:
    return ApiError("not found", f"there is no endpoint at {path}", 404)


def method_not_allowed(method: str, allowed: list[str]) -> ApiError:
    return ApiError("method not allowed", f"{method} is not used here; use {', '.join(allowed)}", 405, {"Allow": ", ".join(allowed)})


def conflicts(detail: str) -> ApiError:
    """409: the request clashes with the state of the deck, as a stale base version does."""
    return ApiError("conflict", detail, 409)


def length_required() -> ApiError:
    return ApiError("length required", "send a Content-Length with the JSON body", 411)


def payload_too_large(limit: int) -> ApiError:
    return ApiError("payload too large", f"a request body is at most {limit} bytes", 413)


def unsupported_media() -> ApiError:
    return ApiError("unsupported media type", "send Content-Type: application/json", 415)


def unloadable(detail: str) -> ApiError:
    """422: a deck cannot be read from the source given."""
    return ApiError("unloadable deck", detail, 422)


def internal() -> ApiError:
    """500: something broke here; the cause is logged for the owner and never sent to the page."""
    return ApiError("internal error", "the request failed unexpectedly; the cause is in the server's log", 500)


def stored_data(detail: str) -> ApiError:
    """500: a saved file is damaged; the message names the file, nothing else."""
    return ApiError("stored data problem", detail, 500)


def data_source_failed(detail: str) -> ApiError:
    """502: a source the request needs (Scryfall, Commander Spellbook) failed, with its reason."""
    return ApiError("data source failed", detail, 502)
