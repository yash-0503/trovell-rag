"""
tests/test_rapidocr_timeout.py

Issue #103 (Production_audit.md M30): `RapidOCRAdapter.__init__` stored
``self.timeout`` but ``transcribe`` never used it, so a pathological ONNX
inference hung the calling thread indefinitely — unlike the Tesseract
path, which passes its timeout to pytesseract.

Run:  pytest tests/test_rapidocr_timeout.py -v
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time

from trovell.ocr_adapter import OcrFailureCounter, RapidOCRAdapter


def _adapter(engine, timeout: float = 0.2) -> RapidOCRAdapter:
    """An adapter with the engine swapped out.

    The real constructor loads the ONNX models and needs the optional
    `rapidocr-onnxruntime` extra; the timeout behaviour lives in
    ``transcribe``, so the test bypasses the constructor the same way
    test_resilience_p1 replaces ``_engine`` after construction — without
    requiring the extra to be installed.
    """
    adapter = RapidOCRAdapter.__new__(RapidOCRAdapter)
    OcrFailureCounter.__init__(adapter)
    adapter.lang = "eng"
    adapter.timeout = timeout
    adapter._engine = engine
    return adapter


def _hanging_engine(release: threading.Event):
    def hang(_bytes):
        # Bounded so a leaked worker thread can never outlive the suite
        # by long; the test sets the event on teardown to end it sooner.
        release.wait(10)
        return ([[None, "too late", 0.9]], 0.1)

    return hang


def test_a_hanging_rapidocr_call_returns_empty_within_the_timeout():
    release = threading.Event()
    adapter = _adapter(_hanging_engine(release), timeout=0.2)
    try:
        started = time.monotonic()
        text = adapter.transcribe(b"not really an image")
        elapsed = time.monotonic() - started

        assert text == ""
        # Returned while the engine was still hung (release not yet set),
        # shortly after the configured timeout — not at engine speed.
        assert not release.is_set()
        assert elapsed < 2.0, f"took {elapsed:.2f}s for a 0.2s timeout"
    finally:
        release.set()


def test_a_rapidocr_timeout_is_recorded_as_an_ocr_failure():
    release = threading.Event()
    adapter = _adapter(_hanging_engine(release), timeout=0.2)
    try:
        assert adapter.transcribe(b"not really an image") == ""
    finally:
        release.set()

    assert adapter.failures == 1
    assert "timed out" in adapter.last_error.lower()


def test_a_timed_out_page_does_not_wedge_the_next_one():
    release = threading.Event()
    adapter = _adapter(_hanging_engine(release), timeout=0.2)
    try:
        assert adapter.transcribe(b"first") == ""
        adapter._engine = lambda _bytes: ([[None, "hello", 0.9]], 0.1)
        assert adapter.transcribe(b"second") == "hello"
    finally:
        release.set()


def test_a_fast_rapidocr_call_still_returns_its_text():
    def engine(_bytes):
        return ([[None, "hello", 0.9], [None, "world", 0.8]], 0.1)

    adapter = _adapter(engine, timeout=5.0)
    assert adapter.transcribe(b"an image") == "hello\nworld"
    assert adapter.failures == 0


def test_a_rapidocr_engine_error_is_still_recorded_as_a_failure():
    def boom(_bytes):
        raise RuntimeError("the engine fell over")

    adapter = _adapter(boom, timeout=5.0)
    assert adapter.transcribe(b"not an image") == ""
    # Recorded on this (the calling) thread even though the engine ran
    # elsewhere — the counter is thread-local, i.e. per document.
    assert adapter.failures == 1
    assert "fell over" in adapter.last_error


def _rapidocr_thread_idents():
    return {
        t.ident for t in threading.enumerate()
        if t.name.startswith("rapidocr")
    }


def test_repeated_timeouts_do_not_leak_a_thread_per_page():
    """ONNX inference cannot be interrupted, so a timed-out call keeps
    burning CPU on its worker until it returns on its own. Spawning a
    thread per page therefore leaks one thread (and one ONNX session)
    per timed-out page — measured at 300 threads for 300 pages. The
    bounded semaphore caps the thread count instead: a thread is only
    started after acquiring a slot, held until the engine returns, so
    every page still times out and is recorded, but no more than
    `_max_workers` threads ever exist."""
    release = threading.Event()
    adapter = _adapter(_hanging_engine(release), timeout=0.05)
    before = _rapidocr_thread_idents()
    try:
        for _ in range(20):
            assert adapter.transcribe(b"not really an image") == ""
        slots = adapter._worker_slots
        # Count while the wedged calls are still wedged.
        new_threads = _rapidocr_thread_idents() - before
    finally:
        release.set()

    try:
        assert adapter.failures == 20
        assert "timed out" in adapter.last_error.lower()
        assert len(new_threads) <= adapter._max_workers
        # The semaphore is built once and reused across calls, not
        # per page, and there is no executor to join at exit.
        assert slots is not None
        assert adapter._worker_slots is slots
        assert getattr(adapter, "_executor", None) is None
    finally:
        adapter.close()


def test_the_engine_runs_on_a_daemon_thread():
    """The worker must be a daemon: a `ThreadPoolExecutor` joins its
    workers from an atexit hook, so one wedged ONNX call would hang
    interpreter shutdown (and `docker stop`) forever. A daemon thread
    is simply abandoned at exit."""
    seen = {}

    def engine(_bytes):
        current = threading.current_thread()
        seen["daemon"] = current.daemon
        seen["name"] = current.name
        return ([[None, "hello", 0.9]], 0.1)

    adapter = _adapter(engine, timeout=5.0)
    try:
        assert adapter.transcribe(b"an image") == "hello"
    finally:
        adapter.close()
    assert seen["daemon"] is True
    assert seen["name"].startswith("rapidocr")


def test_process_can_exit_with_a_wedged_ocr_call():
    """Regression test for the executor design: with a wedged engine
    call still running, the interpreter must exit promptly instead of
    joining the worker at shutdown. Measured with the executor: the
    process was still alive after 6 s for one wedged call."""
    script = (
        "import threading\n"
        "from trovell.ocr_adapter import OcrFailureCounter, RapidOCRAdapter\n"
        "adapter = RapidOCRAdapter.__new__(RapidOCRAdapter)\n"
        "OcrFailureCounter.__init__(adapter)\n"
        "adapter.lang = 'eng'\n"
        "adapter.timeout = 0.2\n"
        "adapter._engine = lambda _b: (threading.Event().wait(60), ([], 0))[1]\n"
        "assert adapter.transcribe(b'x') == ''\n"
        "print('done', flush=True)\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True, text=True, timeout=15,
    )
    assert completed.returncode == 0, completed.stderr
    assert "done" in completed.stdout


def test_close_does_not_block_on_a_wedged_call():
    """`close()` cannot interrupt ONNX inference, so it must not wait
    for it either: it drops the semaphore and returns, and a later
    `transcribe` gets a fresh semaphore and works."""
    release = threading.Event()
    adapter = _adapter(_hanging_engine(release), timeout=0.1)
    try:
        assert adapter.transcribe(b"one") == ""
        started = time.monotonic()
        adapter.close()
        assert time.monotonic() - started < 2.0
        assert adapter._worker_slots is None

        adapter._engine = lambda _bytes: ([[None, "hello", 0.9]], 0.1)
        adapter.timeout = 5.0
        assert adapter.transcribe(b"two") == "hello"
    finally:
        release.set()
        adapter.close()


def test_a_page_succeeds_again_once_wedged_calls_return():
    """Slots are held until the wedged engine call actually returns,
    then released — so once the stuck pages drain, OCR works again
    rather than the pool staying wedged for the process's lifetime."""
    release = threading.Event()
    adapter = _adapter(_hanging_engine(release), timeout=0.1)
    try:
        # Fill every worker with a call that times out.
        assert adapter.transcribe(b"one") == ""
        assert adapter.transcribe(b"two") == ""
        # No slot free: this page times out waiting, submitting nothing.
        assert adapter.transcribe(b"three") == ""

        release.set()
        adapter._engine = lambda _bytes: ([[None, "hello", 0.9]], 0.1)
        adapter.timeout = 5.0
        assert adapter.transcribe(b"four") == "hello"
    finally:
        release.set()
        adapter.close()


def test_a_fallback_timeout_is_not_double_counted():
    """`transcribe_for_fallback` suppresses failure recording for its
    retry; that suppression is thread-local, so it must still apply when
    the engine runs on the adapter's worker thread."""
    release = threading.Event()
    adapter = _adapter(_hanging_engine(release), timeout=0.2)
    try:
        assert adapter.transcribe_for_fallback(b"not really an image") == ""
    finally:
        release.set()

    assert adapter.failures == 0
