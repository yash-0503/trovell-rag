"""
tests/test_preview_event_loop.py

H1 — `/preview` must not block the event loop.

The audit finding: `async def preview_chunks` called the *synchronous*
`parser.parse(...)` directly on the event loop. One preview of a
300-page PDF froze the whole server — `/health` stopped answering,
`/search` queued behind it, the load balancer saw the pod as hung.
`/ingest` already used `asyncio.to_thread`; the fix was applied to one
endpoint and not the other.

Offloading the parse has a second, less obvious consequence, and the
second test below pins it: `parser.last_parse_skipped` reads the
parser's *thread-local* parse state. Read it back on the event loop
after the parse ran in a worker thread, and it is always empty — every
preview would claim nothing was skipped, and the "no chunks" vs.
"nothing to read" distinction would be lost.

These tests use httpx's ASGITransport rather than TestClient on
purpose: TestClient runs every request in its own event loop, so a
blocked loop would not stop a second request from being served, and
the test would pass whether or not the bug was there.
"""
from __future__ import annotations

import asyncio
import threading
import time
from unittest.mock import MagicMock

import httpx
import pytest

from trovell.universal_parser import ParsedElement


class FakeParser:
    """A parser that behaves like the real one where it matters.

    The real parser keeps its per-parse state in a `threading.local()`,
    so `last_parse_skipped` only ever sees the skips of the parse that
    ran *on the calling thread*. This fake reproduces that, so a test
    that reads the skip state from the wrong thread fails the way the
    real parser would — silently reporting an empty skip list.
    """

    def __init__(self, delay: float = 0.0):
        self.delay = delay
        self._local = threading.local()
        self.parse_started = threading.Event()
        self.parse_finished = threading.Event()

    def parse(self, file_bytes: bytes, filename: str, mime_type: str):
        self.parse_started.set()
        time.sleep(self.delay)
        state = getattr(self._local, "state", None)
        if state is None:
            state = {"skipped": {}}
            self._local.state = state
        state["skipped"] = {"page_parse_failed": 2}
        self.parse_finished.set()
        return [ParsedElement(type="paragraph", text="A paragraph of text.", page=1)]

    @property
    def last_parse_skipped(self) -> dict:
        state = getattr(self._local, "state", None)
        return dict((state or {}).get("skipped", {}))

    @property
    def last_parse_ocr_failures(self) -> int:
        return 0


@pytest.fixture
def app_with_mocks(monkeypatch):
    from trovell.job_store import JobStore as Store
    from trovell.main import app

    parser = FakeParser()

    embedder = MagicMock()
    embedder.embed.return_value = [[0.0] * 8]
    embedder.dimension = 8
    embedder.health.return_value = True

    db = MagicMock()
    db.health.return_value = True
    db.ensure_collection.return_value = None
    db.count_chunks.return_value = 42

    monkeypatch.setattr("trovell.main.parser", parser)
    monkeypatch.setattr("trovell.main.embedder", embedder)
    monkeypatch.setattr("trovell.main.db", db)
    monkeypatch.setattr("trovell.main.job_store", Store(db_path=":memory:"))
    return app, parser, embedder, db


def _post_preview(client):
    return client.post(
        "/preview",
        files={"file": ("a.md", b"# Title\n\nbody", "text/markdown")},
    )


def test_preview_does_not_block_the_event_loop(app_with_mocks):
    """H1 — a slow preview must not stop the server answering /health."""
    app, parser, _, _ = app_with_mocks
    parser.delay = 1.0

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            preview = asyncio.create_task(_post_preview(client))
            # Wait until the parse has actually started. The `await` is
            # what gives the loop the chance to run the preview task.
            while not parser.parse_started.is_set():
                await asyncio.sleep(0.01)
            t0 = time.monotonic()
            health = await client.get("/health")
            elapsed = time.monotonic() - t0
            # If the loop had been blocked by the parse, /health could
            # not have been served until the parse was over.
            parse_still_running = not parser.parse_finished.is_set()
            preview_response = await preview
            return health, elapsed, parse_still_running, preview_response

    health, elapsed, parse_still_running, preview = asyncio.run(scenario())

    assert health.status_code == 200, health.text
    assert parse_still_running, "the event loop was blocked for the whole parse"
    assert elapsed < 0.5, f"/health took {elapsed:.2f}s — the loop was blocked"
    assert preview.status_code == 200, preview.text


def test_preview_reports_the_skips_from_the_parse(app_with_mocks):
    """H1 — the skip state is read on the thread that ran the parse."""
    app, parser, _, _ = app_with_mocks

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await _post_preview(client)

    res = asyncio.run(scenario())

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["skipped_elements"] == 2
    assert body["skipped_reasons"] == "page_parse_failed=2"


def test_preview_rejects_excess_requests_before_parsing(app_with_mocks, monkeypatch):
    app, parser, _, _ = app_with_mocks
    parser.delay = 0.5
    monkeypatch.setattr("trovell.main.PREVIEW_CONCURRENCY", 1)

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            first = asyncio.create_task(_post_preview(client))
            while not parser.parse_started.is_set():
                await asyncio.sleep(0.01)
            second = await _post_preview(client)
            first_response = await first
            return first_response, second

    first, second = asyncio.run(scenario())

    assert first.status_code == 200, first.text
    assert second.status_code == 503, second.text
    assert second.json()["detail"] == "preview capacity is full; retry later"
