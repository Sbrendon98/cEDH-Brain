"""What the local API refuses: other origins and hosts, wrong content types, oversize or malformed bodies, unknown routes."""
import http.client
import json

import pytest

from cedh_brain.server import MAX_BODY_BYTES
from tests.workspace_support import KINNAN_TEXT


def raw(running, method, path, *, headers=None, body=None, host=None):
    """One request with exact control over the headers; returns (status, headers, parsed JSON or text)."""
    address, port = running.server.server_address
    connection = http.client.HTTPConnection(address, port, timeout=30)
    try:
        connection.putrequest(method, path, skip_host=True)
        connection.putheader("Host", host or f"{address}:{port}")
        for name, value in (headers or {}).items():
            connection.putheader(name, value)
        if body is not None:
            connection.putheader("Content-Length", str(len(body)))
        connection.endheaders(body)
        response = connection.getresponse()
        text = response.read().decode()
        try:
            data = json.loads(text)
        except ValueError:
            data = text
        return response.status, dict(response.getheaders()), data
    finally:
        connection.close()


def origin_of(running):
    return running.base


def post(running, path, payload=b"{}", *, content_type="application/json", origin="same", host=None, extra=None):
    headers = {"Content-Type": content_type} if content_type else {}
    if origin == "same":
        headers["Origin"] = origin_of(running)
    elif origin:
        headers["Origin"] = origin
    headers.update(extra or {})
    return raw(running, "POST", path, headers=headers, body=payload, host=host)


def test_the_server_listens_on_the_loopback_address_only(running):
    assert running.server.server_address[0] == "127.0.0.1"


def test_a_page_on_another_origin_cannot_post(running):
    for origin in ("http://evil.example", "https://127.0.0.1", "null", f"http://127.0.0.1:{running.server.server_address[1] + 1}"):
        status, _, body = post(running, "/api/decks/preview", json.dumps({"source": KINNAN_TEXT}).encode(), origin=origin)
        assert (status, body["error"]) == (403, "forbidden"), origin


def test_a_post_without_an_origin_is_refused(running):
    status, _, body = post(running, "/api/decks/preview", b"{}", origin=None)
    assert (status, body["error"]) == (403, "forbidden")


def test_a_request_for_another_host_name_is_refused_even_for_reading(running):
    status, _, body = raw(running, "GET", "/api/decks", host="evil.example")
    assert (status, body["error"]) == (403, "forbidden")
    assert raw(running, "GET", "/api/decks", host="evil.example:80")[0] == 403


def test_the_localhost_name_of_this_server_is_accepted_when_host_and_origin_agree(running):
    port = running.server.server_address[1]
    host = f"localhost:{port}"
    assert raw(running, "GET", "/api/decks", host=host)[0] == 200
    status, _, _ = post(running, "/api/decks/preview", json.dumps({"source": KINNAN_TEXT}).encode(),
                        origin=f"http://{host}", host=host)
    assert status == 200
    status, _, _ = post(running, "/api/decks/preview", json.dumps({"source": KINNAN_TEXT}).encode(),
                        origin=f"http://localhost:{port}", host=f"127.0.0.1:{port}")
    assert status == 200, "both names are this server"


@pytest.mark.parametrize("content_type", [None, "text/plain", "application/x-www-form-urlencoded", "multipart/form-data"])
def test_a_post_that_is_not_json_is_415(running, content_type):
    status, _, body = post(running, "/api/decks/preview", b"source=x", content_type=content_type)
    assert (status, body["error"]) == (415, "unsupported media type")


def test_a_json_content_type_may_carry_a_charset(running):
    status, _, _ = post(running, "/api/decks/preview", json.dumps({"source": KINNAN_TEXT}).encode(),
                        content_type="application/json; charset=utf-8")
    assert status == 200


def test_a_body_over_the_limit_is_413_without_being_read(running):
    address, port = running.server.server_address
    connection = http.client.HTTPConnection(address, port, timeout=30)
    connection.putrequest("POST", "/api/decks/preview", skip_host=True)
    connection.putheader("Host", f"{address}:{port}")
    connection.putheader("Origin", running.base)
    connection.putheader("Content-Type", "application/json")
    connection.putheader("Content-Length", str(MAX_BODY_BYTES + 1))
    connection.endheaders()
    response = connection.getresponse()
    assert response.status == 413 and json.loads(response.read())["error"] == "payload too large"
    connection.close()


def test_a_post_without_a_length_is_411_and_a_bad_length_400(running):
    headers = {"Origin": running.base, "Content-Type": "application/json"}
    status, _, body = raw(running, "POST", "/api/decks/preview", headers=headers)
    assert (status, body["error"]) == (411, "length required")
    assert raw(running, "POST", "/api/decks/preview", headers={**headers, "Content-Length": "x"})[0] == 400
    assert raw(running, "POST", "/api/decks/preview", headers={**headers, "Content-Length": "-5"})[0] == 400


@pytest.mark.parametrize("payload", [b"{not json", b"", b"\xff\xfe", b"[1, 2]", b'"text"', b"null"])
def test_a_body_that_is_not_a_json_object_is_400(running, payload):
    status, _, body = post(running, "/api/decks/preview", payload)
    assert (status, body["error"]) == (400, "bad input")


def test_an_unknown_route_or_method_is_a_json_error(running):
    status, headers, body = raw(running, "GET", "/api/nothing")
    assert (status, body["error"]) == (404, "not found") and headers["Content-Type"].startswith("application/json")
    assert raw(running, "GET", "/api/decks/x/nothing")[0] == 404
    for method in ("PUT", "DELETE", "PATCH"):
        status, headers, body = raw(running, method, "/api/decks", headers={"Origin": running.base})
        assert (status, body["error"]) == (405, "method not allowed"), method
        assert "GET" in headers["Allow"] and "POST" in headers["Allow"]
    assert raw(running, "GET", "/api/decks/preview")[0] == 404, "no deck has the id preview"
    assert post(running, "/api/decks/x/versions/1")[0] == 404
    assert post(running, "/api/summary")[0] == 405


def test_an_unexpected_failure_is_a_500_without_a_stack_trace_or_the_message(running, monkeypatch, capsys):
    def boom():
        raise RuntimeError("secret detail at /Users/someone/file.py")

    monkeypatch.setattr(running.workspace, "list_decks", boom)
    status, _, body = raw(running, "GET", "/api/decks")
    text = json.dumps(body)
    assert (status, body["error"]) == (500, "internal error")
    assert "Traceback" not in text and "secret" not in text and "/Users" not in text
    assert "RuntimeError" in capsys.readouterr().err, "the cause is logged for the owner, not sent to the page"


def test_the_plan_two_summary_and_commander_endpoints_still_answer(running):
    status, _, summary = raw(running, "GET", "/api/summary")
    assert status == 200 and summary["tournaments"] == 290
    status, _, commander = raw(running, "GET", "/api/commander?name=Kinnan%2C%20Bonder%20Prodigy")
    assert status == 200 and commander["commander"] == "Kinnan, Bonder Prodigy"
    status, headers, text = raw(running, "GET", "/")
    assert status == 200 and headers["Content-Type"].startswith("text/html") and "cEDH brain" in text


def test_the_page_is_told_the_default_window_and_where_its_data_is(running):
    status, _, config = raw(running, "GET", "/api/config")
    assert status == 200
    assert config == {"default_window_days": 180, "snapshot": "snapshot.jsonl.gz", "credits": [
        "Data provided by TopDeck.gg", "Card data from Scryfall", "Combos from Commander Spellbook"]}


def test_an_analysis_without_a_window_uses_the_default_the_server_was_started_with(tmp_path, snapshot_file):
    from tests.workspace_support import Client, start

    running = start(tmp_path, snapshot_source=snapshot_file, default_window_days=30)
    try:
        api = Client(running.base)
        assert api.get("/api/config")[1]["default_window_days"] == 30
        token = api.post("/api/decks/preview", {"source": KINNAN_TEXT})[1]["token"]
        report = api.get(f"/api/analysis/ratings?deck=preview:{token}")[1]
        assert report["provenance"]["filters"]["since_days"] == 30
        assert api.get(f"/api/analysis/ratings?deck=preview:{token}&all_time")[1]["provenance"]["filters"]["since_days"] is None
        assert api.get(f"/api/analysis/ratings?deck=preview:{token}&since_days=90")[1]["provenance"]["filters"]["since_days"] == 90
    finally:
        running.close()


def test_a_browser_that_hangs_up_mid_request_leaves_no_traceback(running, monkeypatch, capsys):
    import socket
    import struct
    import time

    def slow():
        time.sleep(0.4)
        return {"decks": [], "damaged": []}

    monkeypatch.setattr(running.workspace, "list_decks", slow)
    address, port = running.server.server_address
    with socket.create_connection((address, port)) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # close with a reset, as a browser tab does
        sock.sendall(f"GET /api/decks HTTP/1.1\r\nHost: {address}:{port}\r\n\r\n".encode())
    time.sleep(0.8)
    assert capsys.readouterr().err == ""
    assert raw(running, "GET", "/api/config")[0] == 200


def test_a_zero_length_body_is_bad_json_not_a_negative_length(running):
    status, _, data = post(running, "/api/edit-preview", payload=b"")
    assert status == 400 and "not valid JSON" in data["detail"]


def test_a_body_of_exactly_the_limit_is_accepted(running):
    padding = "a" * (MAX_BODY_BYTES - len('{"a":""}'))
    status, _, data = post(running, "/api/edit-preview", payload=f'{{"a":"{padding}"}}'.encode())
    assert status != 413, data


def test_a_hung_up_connection_is_silent_and_other_errors_are_reported(monkeypatch):
    from http.server import ThreadingHTTPServer

    from cedh_brain.server import LocalServer

    reported = []
    monkeypatch.setattr(ThreadingHTTPServer, "handle_error", lambda self, request, address: reported.append(request))
    try:
        raise ConnectionError()
    except ConnectionError:
        LocalServer.handle_error(LocalServer.__new__(LocalServer), None, None)  # the browser went away: nobody to tell
    assert reported == []
    try:
        raise ValueError()
    except ValueError:
        LocalServer.handle_error(LocalServer.__new__(LocalServer), None, None)
    assert reported == [None]


def test_the_server_defaults_to_an_ephemeral_port(tmp_path):
    from cedh_brain.server import create_server
    from tests.workspace_support import combined_snapshot

    server = create_server(combined_snapshot(tmp_path / "snapshot.jsonl.gz"))
    try:
        assert server.server_address[1] != 1
    finally:
        server.server_close()
