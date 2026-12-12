"""
tests/test_preview_shared_state.py

The two ways H1's off-loop fix could still hurt the server.

1. The OCR failure counter was process-wide. `UniversalParser.parse()`
   resets `ocr.failures` at the start and the adapter increments the
   same object during OCR, so two parses running at once reset and
   added to each other's counter — and the ingest read whichever
   number happened to be there. The counter is now per-thread, which
   is per-document, because every OCR call for a document happens on
   that document's parse thread.

2. `/preview` had no concurrency limit. Its blocking work ran in the
   loop's shared default executor, so enough large previews would
   occupy every worker and make `/search` queue behind them — the
   availability problem the off-loop fix was meant to remove,
   recreated under load. Previews now run on a pool of their own.
"""
from __future__ import annotations

import asyncio
import threading
import time
from unittest.mock import MagicMock

import httpx
import pytest

from trovell.universal_parser import ParsedElement


class CountingOCR:
    """An OCR adapter that records how many pages it could not read.

    It counts the way the real adapters do: a reset at the start of a
    document, an increment per failed page. The counter lives on the
    *instance*, which is the point — the adapters are process-wide
    singletons, so a per-instance counter is shared by every document
    parsed in the process unless it is per-thread.
    """

    def __init__(self, failures_per_call: int = 0):
        self.failures_per_call = failures_per_call
        self._failures = 0
        self._last_error = ""

    @property
    def failures(self) -> int:
        return self._failures

    @property
    def last_error(self) -> str:
        return self._last_error

    def reset_failures(self) -> None:
        self._failures = 0
        self._last_error = ""

    def _record_failure(self, reason: str) -> None:
        self._failures += 1
        self._last_error = reason

    def transcribe(self, image_bytes: bytes, lang=None) -> str:
        for _ in range(self.failures_per_call):
            self._record_failure("the page came back empty")
        return ""

    def health(self) -> bool:
        return True


# ---------------------------------------------------------------------------
# 1. The OCR failure counter is per-document
# ---------------------------------------------------------------------------


def test_the_ocr_failure_counter_is_per_thread():
    """H1 — two documents parsed at once do not share a failure count.

    Before the fix, the counter was one object on the process-wide
    adapter: document B's reset wiped document A's count, and A read
    B's number.
    """
    from trovell.ocr_adapter import OcrFailureCounter

    adapter = OcrFailureCounter()
    counts: dict[str, int] = {}
    barrier = threading.Barrier(2)

    def parse_document(name: str) -> None:
        adapter.reset_failures()
        barrier.wait()          # both documents have reset
        for _ in range(3):
            adapter._record_failure("the page came back empty")
        barrier.wait()          # both documents have failed
        counts[name] = adapter.failures

    threads = [
        threading.Thread(target=parse_document, args=(name,))
        for name in ("a", "b")
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert counts == {"a": 3, "b": 3}, (
        f"the two documents shared a failure count: {counts}"
    )


def test_the_adapters_use_the_per_thread_counter():
    """H1 — both real adapters inherit the per-thread accounting."""
    from trovell.ocr_adapter import (
        OcrFailureCounter,
        RapidOCRAdapter,
        TesseractOCRAdapter,
    )

    assert issubclass(TesseractOCRAdapter, OcrFailureCounter)
    assert issubclass(RapidOCRAdapter, OcrFailureCounter)


def test_the_count_is_read_on_the_parse_thread():
    """H1 — the ingest reads the count on the thread that parsed.

    `pipeline.ingest_document` reads `parser.last_parse_ocr_failures`
    after the parse. That property reads the adapter's counter, so it
    has to be read on the parse thread — the same rule as the parser's
    other per-parse state.
    """
    from trovell.universal_parser import UniversalParser

    ocr = CountingOCR(failures_per_call=2)
    parser = UniversalParser(ocr_adapter=ocr)

    # The parse runs on this thread, so the count read here is this
    # document's.
    parser.parse(b"not really an image", "a.png", "image/png")

    assert parser.last_parse_ocr_failures == 2


# ---------------------------------------------------------------------------
# 2. /preview is bounded and does not take the shared thread pool
# ---------------------------------------------------------------------------


@pytest.fixture
def app_with_mocks(monkeypatch):
    from trovell.job_store import JobStore as Store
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
    db.count_chunks.return_value = 42

    monkeypatch.setattr("trovell.main.parser", parser)
    monkeypatch.setattr("trovell.main.embedder", embedder)
    monkeypatch.setattr("trovell.main._db", db)
    monkeypatch.setattr("trovell.main.job_store", Store(db_path=":memory:"))
    return app, parser, embedder, db


def _post_preview(client):
    return client.post(
        "/preview",
        files={"file": ("a.md", b"# Title\n\nbody", "text/markdown")},
    )


def test_previews_run_on_a_pool_of_their_own(app_with_mocks, monkeypatch):
    """H1 — the preview's blocking work does not use the shared pool.

    The default executor is shared with every other `to_thread` call
    in the process — /search's embedder call, /ingest's ingestion.
    A preview that occupied those workers would make a search queue
    behind it.
    """
    app, parser, _, _ = app_with_mocks
    threads: list[tuple[str, bool]] = []

    def parse(*args, **kwargs):
        current = threading.current_thread()
        threads.append((current.name, current.daemon))
        return [ParsedElement(type="paragraph", text="A paragraph of text.", page=1)]

    parser.parse.side_effect = parse

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await _post_preview(client)

    res = asyncio.run(scenario())

    assert res.status_code == 200, res.text
    assert threads, "the parse never ran"
    assert all(name.startswith("preview") for name, _ in threads), (
        f"the preview ran on the shared executor: {threads}"
    )
    # The worker is a daemon thread, not a ThreadPoolExecutor worker:
    # an executor joins its workers at exit, so a wedged parse would
    # hold the process open past shutdown. Admission (not a pool)
    # bounds how many of these threads can exist.
    assert all(daemon for _, daemon in threads), (
        f"the preview worker is not a daemon thread: {threads}"
    )


def test_the_preview_pool_is_bounded(app_with_mocks, monkeypatch):
    """H1 — no more previews parse at once than the pool allows.

    Without a bound, every concurrent preview took a worker for the
    length of its parse, and the shared pool had no more to give.
    """
    monkeypatch.setenv("PREVIEW_CONCURRENCY", "2")
    import trovell.main as main_module

    # Admission reads PREVIEW_CONCURRENCY at request time, so shrinking
    # it shrinks how many preview threads may exist at once.
    monkeypatch.setattr(main_module, "PREVIEW_CONCURRENCY", 2)

    app, parser, _, _ = app_with_mocks
    running = 0
    peak = 0
    lock = threading.Lock()

    def parse(*args, **kwargs):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.05)
        with lock:
            running -= 1
        return [ParsedElement(type="paragraph", text="A paragraph of text.", page=1)]

    parser.parse.side_effect = parse

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            await asyncio.gather(*[_post_preview(client) for _ in range(8)])

    asyncio.run(scenario())

    assert peak <= 2, f"{peak} previews parsed at once; the pool allows 2"
