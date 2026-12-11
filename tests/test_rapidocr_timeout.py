"""
tests/test_rapidocr_timeout.py

Issue #103 (Production_audit.md M30): `RapidOCRAdapter.__init__` stored
``self.timeout`` but ``transcribe`` never used it, so a pathological ONNX
inference hung the calling thread indefinitely — unlike the Tesseract
path, which passes its timeout to pytesseract.

Run:  pytest tests/test_rapidocr_timeout.py -v
"""
from __future__ import annotations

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
