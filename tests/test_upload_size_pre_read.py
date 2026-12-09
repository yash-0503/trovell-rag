"""
tests/test_upload_size_pre_read.py

H3 (Production_audit.md): the upload-size check used to run *after*
the body had been received and parsed. FastAPI resolves the
`File(...)` dependencies of a route before the handler body runs, so
`check_content_length()` inside the handler fired only once Starlette
had already spooled the whole multipart body to a temp file. A client
that advertised a gigabyte therefore got the disk used and then got
its 413.

These tests assert the property the audit says was missing: an
oversize upload is refused *before* any of its bytes are read.

The ASGI-level cases drive the app with a custom `receive` that counts
the body bytes the server pulls off the wire — that is the measurement
the audit is about, and a status-code assertion alone cannot tell
"rejected before the read" from "rejected after the read".
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from trovell.universal_parser import ParsedElement

BOUNDARY = "H3BOUNDARY"


@pytest.fixture
def app_with_mocks(monkeypatch):
    from trovell.job_store import JobStore
    from trovell.main import app

    parser = MagicMock()
    parser.parse.return_value = [
        ParsedElement(type="paragraph", text="A paragraph of text.", page=1),
    ]
    parser.last_parse_ocr_failures = 0

    embedder = MagicMock()
    embedder.embed.return_value = [[0.0] * 8]
    embedder.dimension = 8
    embedder.health.return_value = True

    db = MagicMock()
    db.health.return_value = True
    db.ensure_collection.return_value = None
    db.upsert.return_value = None
    db.replace_chunks.return_value = None

    monkeypatch.setattr("trovell.main.parser", parser)
    monkeypatch.setattr("trovell.main.embedder", embedder)
    monkeypatch.setattr("trovell.main.db", db)
    monkeypatch.setattr("trovell.main.job_store", JobStore(db_path=":memory:"))
    return app, parser, embedder, db


def _multipart_body(payload: bytes = b"x" * 64, field: str = "files") -> bytes:
    return (
        f"--{BOUNDARY}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="a.pdf"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ).encode() + payload + f"\r\n--{BOUNDARY}--\r\n".encode()


def _call_asgi(app, path: str, headers: list[tuple[bytes, bytes]], body: bytes):
    """Drive the ASGI app directly and report how much body it read.

    Returns (status, body_bytes_read, response_body).
    """
    state = {"bytes_read": 0, "calls": 0, "status": None, "body": b""}

    async def receive():
        state["calls"] += 1
        if state["calls"] == 1:
            state["bytes_read"] += len(body)
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.start":
            state["status"] = message["status"]
        elif message["type"] == "http.response.body":
            state["body"] += message.get("body", b"")

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 5000),
        "server": ("testserver", 80),
    }

    async def run():
        await app(scope, receive, send)

    asyncio.run(run())
    return state["status"], state["bytes_read"], state["body"]


def _upload_headers(content_length: bytes | None) -> list[tuple[bytes, bytes]]:
    headers = [
        (b"host", b"testserver"),
        (b"content-type", f"multipart/form-data; boundary={BOUNDARY}".encode()),
    ]
    if content_length is not None:
        headers.append((b"content-length", str(content_length).encode()))
    return headers


# ---------------------------------------------------------------------------
# 1. The gate: an oversize upload is refused without the body being read
# ---------------------------------------------------------------------------


def test_an_oversize_upload_is_refused_before_the_body_is_read(
    app_with_mocks, monkeypatch
):
    app, _, _, _ = app_with_mocks
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "1000")

    body = _multipart_body()
    # The client advertises more than the cap but sends a small body:
    # the point is that the *advertised* size alone must stop the read.
    status, bytes_read, payload = _call_asgi(
        app, "/ingest", _upload_headers(len(body) + 5000), body
    )

    assert status == 413
    assert bytes_read == 0, "the body was read before the upload was refused"
    assert "MAX_UPLOAD_BYTES" in json.loads(payload)["detail"]


def test_the_jobs_endpoint_refuses_an_oversize_upload_before_reading_it(
    app_with_mocks, monkeypatch
):
    app, _, _, _ = app_with_mocks
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "1000")

    body = _multipart_body(field="file")
    status, bytes_read, payload = _call_asgi(
        app, "/jobs", _upload_headers(len(body) + 5000), body
    )

    assert status == 413
    assert bytes_read == 0, "the body was read before the upload was refused"
    assert "MAX_UPLOAD_BYTES" in json.loads(payload)["detail"]


def test_a_chunked_upload_is_refused_before_the_body_is_read(
    app_with_mocks, monkeypatch
):
    """No Content-Length: the request is refused with 411, and still
    nothing is read off the wire."""
    app, _, _, _ = app_with_mocks
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "1000")

    body = _multipart_body()
    status, bytes_read, payload = _call_asgi(app, "/ingest", _upload_headers(None), body)

    assert status == 411
    assert bytes_read == 0, "the body was read before the upload was refused"
    assert "Content-Length" in json.loads(payload)["detail"]


def test_a_jobs_upload_between_the_two_caps_is_refused_before_the_body_is_read(
    app_with_mocks, monkeypatch
):
    """/jobs has its own cap (50 MB) below the global one (100 MB).

    A request that is over the route's cap but under the global cap
    must still be refused before the body is parsed — otherwise the
    route's own check only fires once the body has been spooled.
    """
    app, _, _, _ = app_with_mocks
    monkeypatch.setenv("MAX_UPLOAD_BYTES", str(100 * 1024 * 1024))

    body = _multipart_body(field="file")
    advertised = 60 * 1024 * 1024  # over the 50 MB route cap, under the 100 MB global cap
    status, bytes_read, payload = _call_asgi(
        app, "/jobs", _upload_headers(advertised), body
    )

    assert status == 413
    assert bytes_read == 0, "the body was read before the upload was refused"
    assert "limit" in json.loads(payload)["detail"]


def test_a_jobs_upload_under_the_route_cap_is_not_refused(
    app_with_mocks, monkeypatch
):
    """The tighter /jobs cap must not reject what it allows: a request
    under both caps reaches the handler."""
    app, _, _, _ = app_with_mocks
    monkeypatch.setenv("MAX_UPLOAD_BYTES", str(100 * 1024 * 1024))

    # Real PDF magic bytes, so the handler's own mime check passes and
    # the request reaches the enqueue.
    body = _multipart_body(payload=b"%PDF-1.4\n%%EOF", field="file")
    status, bytes_read, payload = _call_asgi(
        app, "/jobs", _upload_headers(40 * 1024 * 1024), body
    )

    assert status == 202
    assert bytes_read > 0
    assert json.loads(payload)["job_id"]


# ---------------------------------------------------------------------------
# 2. The gate does not block what it should not block
# ---------------------------------------------------------------------------


def test_an_upload_within_the_limit_is_still_ingested(app_with_mocks, monkeypatch):
    app, _, _, _ = app_with_mocks
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "1000000")
    client = TestClient(app)

    res = client.post(
        "/ingest",
        files=[("files", ("a.pdf", b"%PDF-1.4\n%%EOF", "application/pdf"))],
    )

    assert res.status_code == 200
    assert res.json()["jobs"][0]["job_id"]


def test_a_non_upload_body_is_not_subject_to_the_upload_gate(
    app_with_mocks, monkeypatch
):
    """The gate is about uploads. A JSON body is not spooled to disk by
    the multipart parser, so it is not what the gate is for."""
    app, _, _, _ = app_with_mocks
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "1000")

    status, _, _ = _call_asgi(
        app,
        "/search",
        [
            (b"host", b"testserver"),
            (b"content-type", b"application/json"),
            (b"content-length", b"5000"),
        ],
        b'{"query": "x"}',
    )

    # 422: the body is not a valid search request. What matters is that
    # it is not 411 or 413 — the upload gate did not fire.
    assert status not in (411, 413)
