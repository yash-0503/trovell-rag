"""
tests/test_vision_queue_memory.py

H2 — the vision queue must not accumulate full-resolution page images.

The audit finding: `_queue_vision_caption` kept the *original* image
bytes for every image it queued, for the OCR fallback to read if the
vision call failed. Measured: 30 scanned pages retained 166 MB of
original PNGs in one parse (5.5 MB per page), 300 pages retained
~1.7 GB, and 1,000 pages ~5.5 GB — all live at once, for the whole
parse.

The original was never read. The fallback needs an OCR adapter, and
when there is one, OCR has already read the original at queue time
(the result travels with the queued item as `ocr_text`). With no OCR
adapter — the default — the fallback cannot run at all, so the bytes
were retained for a reader that did not exist.

The queue now holds the downscaled JPEG only (the bytes the vision
call is made with), and it is capped by accumulated bytes so the
growth is bounded rather than proportional to the page count.
"""
from __future__ import annotations

import io
import random
import threading
import time
from unittest.mock import MagicMock

import pytest

from trovell.universal_parser import ParsedElement, UniversalParser


def _page_png(seed: int = 0, width: int = 600, height: int = 800) -> bytes:
    """A page render, as a PNG.

    Noise, so the PNG is much larger than the JPEG the vision queue
    actually keeps — which is the whole point of the H2 assertions.
    The seed makes every page distinct: the vision queue caches by
    image digest, so two identical pages are captioned once.
    """
    from PIL import Image

    raw = random.Random(seed).randbytes(width * height * 3)
    img = Image.frombytes("RGB", (width, height), raw)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _element() -> ParsedElement:
    return ParsedElement(type="image_caption", text="[pending vision]", page=1)


@pytest.fixture(autouse=True)
def _reset_the_shared_budget(monkeypatch):
    """The vision queue's byte budget is a process-level counter.

    A test that queues images without resolving them would leave their
    bytes counted against every later test in the session. Start each
    test from a known state.
    """
    import trovell.universal_parser as up

    monkeypatch.setattr(up, "_vision_queue_bytes", 0, raising=False)


def _parser(**kwargs):
    vision = MagicMock()
    vision.describe_image.return_value = "A caption of the image."
    return UniversalParser(vision_adapter=vision, **kwargs), vision


def test_the_queue_does_not_retain_the_full_resolution_original():
    """H2 — the queued bytes are the downscaled ones, not the original."""
    parser, _ = _parser()
    page = _page_png()

    parser._queue_vision_caption(_element(), page, "image/png")

    queued = parser._parse_state()["pending"]
    assert len(queued) == 1
    assert queued[0][1] is not page, "the full-resolution original is still queued"
    assert len(queued[0][1]) < len(page), "the queued image is not smaller than the original"


def test_an_undecodable_image_is_not_queued_at_all():
    """H2 — the queue must not fall back to the original.

    `_downscale_for_vision` used to return the input unchanged when
    Pillow could not decode it, so an image the parser cannot read was
    queued at full resolution — the exact cost H2 removed. Nothing can
    read such an image (OCR has already had its turn, and a vision
    model decodes images the same way), so it is reported as skipped
    rather than queued.
    """
    parser, vision = _parser()
    undecodable = b"\x89PNG\r\n\x1a\n" + b"not an image" * 500
    element = _element()

    parser._queue_vision_caption(element, undecodable, "image/png")

    assert parser._parse_state()["pending"] == [], (
        "an undecodable image was queued — the full-resolution bytes are back"
    )
    assert element.text == ""
    assert element.skipped_reason == "image_not_decodable"
    # And nothing was sent to the model either.
    assert vision.describe_image.call_count == 0


def test_a_document_of_scanned_pages_does_not_retain_the_page_renders():
    """H2 — the audited measurement, over a document of scanned pages.

    Before the fix the queue held a full-resolution copy of every
    page (166 MB for 30 pages). Now it holds the downscaled JPEGs and
    nothing else.
    """
    parser, _ = _parser()
    pages = 10
    originals = 0

    for n in range(pages):
        page = _page_png(seed=n)
        originals += len(page)
        parser._queue_vision_caption(_element(), page, "image/png")

    queued = parser._parse_state()["pending"]
    assert len(queued) == pages
    retained = sum(len(item[1]) for item in queued)
    assert retained < originals / 2, (
        f"the queue retained {retained} bytes for {originals} bytes of "
        f"original images — the full-resolution copies are still in there"
    )


def test_the_queue_is_capped_by_accumulated_bytes(monkeypatch):
    """H2 — past the cap the pending calls are resolved, not accumulated."""
    monkeypatch.setenv("MAX_VISION_QUEUE_BYTES", "1024")
    parser, vision = _parser()

    for n in range(5):
        parser._queue_vision_caption(_element(), _page_png(seed=n), "image/png")

    # The cap is 1 KB and every image is bigger than that, so each one
    # is resolved as it arrives: the queue never holds more than one.
    assert len(parser._parse_state()["pending"]) <= 1
    assert vision.describe_image.call_count == 5, (
        "the queued calls were not resolved as the cap was reached"
    )


def test_the_queue_cap_can_be_turned_off(monkeypatch):
    """H2 — a cap of 0 means no cap, and the queue accumulates as before."""
    monkeypatch.setenv("MAX_VISION_QUEUE_BYTES", "0")
    parser, vision = _parser()

    for n in range(5):
        parser._queue_vision_caption(_element(), _page_png(seed=n), "image/png")

    assert len(parser._parse_state()["pending"]) == 5
    assert vision.describe_image.call_count == 0


def test_the_byte_budget_is_the_process_one_not_the_parse_one(monkeypatch):
    """H2 — the cap is the whole process's, not one parse's.

    The parser is a singleton and `/ingest` runs up to
    INGEST_CONCURRENCY parses at once. A budget counted per parse would
    let four concurrent parses hold four times the cap — the memory the
    operator asked to be allowed, times the concurrency.

    The property asserted is the sum of what every parse holds at
    once: it must stay within the cap. With a per-parse budget that
    sum is up to four times the cap.
    """
    import trovell.universal_parser as up

    cap = 2 * 1024 * 1024
    monkeypatch.setenv("MAX_VISION_QUEUE_BYTES", str(cap))
    monkeypatch.setattr(up, "_vision_queue_bytes", 0, raising=False)
    # A short wait, so the test does not sit through the production
    # timeout when the budget is contended.
    monkeypatch.setattr(up, "VISION_QUEUE_WAIT_SECONDS", 2.0, raising=False)

    image = _page_png(seed=1)
    states = []
    lock = threading.Lock()

    def worker(idx):
        # A vision adapter that takes a moment, so the queues actually
        # build up instead of resolving the instant they are added.
        vision = MagicMock()
        vision.describe_image.side_effect = lambda *a, **k: (
            time.sleep(0.02) or "caption"
        )
        p = UniversalParser(vision_adapter=vision)
        with lock:
            states.append(p._parse_state())
        for _ in range(12):
            p._queue_vision_caption(_element(), image, "image/png")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()

    peak = {"sum": 0, "queued": 0}
    stop = threading.Event()

    def monitor():
        while not stop.is_set():
            with lock:
                total = sum(s["pending_bytes"] for s in states)
            peak["sum"] = max(peak["sum"], total)
            time.sleep(0.002)

    mon = threading.Thread(target=monitor)
    mon.start()
    for t in threads:
        t.join()
    stop.set()
    mon.join()

    # The fixture must actually contend for the budget, or it does not
    # reach the code path this test is about.
    assert peak["sum"] > cap // 2, (
        f"the fixture only reached {peak['sum']} bytes of the {cap}-byte "
        f"budget — it does not exercise the contended path"
    )
    # And the process must never hold more than the budget (plus the
    # one image being added when it trips the cap).
    assert peak["sum"] <= cap + len(image), (
        f"the process held {peak['sum']} bytes against a {cap}-byte budget"
    )


def test_vision_byte_reservations_wait_atomically_for_capacity(monkeypatch):
    import trovell.universal_parser as up

    monkeypatch.setattr(up, "_vision_queue_bytes", 0, raising=False)
    monkeypatch.setattr(up, "VISION_QUEUE_WAIT_SECONDS", 2.0, raising=False)
    first = UniversalParser(vision_adapter=object())
    second = UniversalParser(vision_adapter=object())
    first_reserved = threading.Event()
    release_first = threading.Event()
    second_started = threading.Event()
    waiting_for_capacity = threading.Event()
    second_reserved = threading.Event()
    totals = []
    original_wait = up._vision_queue_available.wait

    def signal_wait(timeout=None):
        waiting_for_capacity.set()
        return original_wait(timeout)

    monkeypatch.setattr(up._vision_queue_available, "wait", signal_wait)

    def reserve_first():
        totals.append(first._reserve_vision_bytes(6, cap=10))
        first_reserved.set()
        release_first.wait(2)
        first._release_vision_bytes(6)

    def reserve_second():
        first_reserved.wait(2)
        second_started.set()
        totals.append(second._reserve_vision_bytes(6, cap=10))
        second_reserved.set()
        second._release_vision_bytes(6)

    first_thread = threading.Thread(target=reserve_first)
    second_thread = threading.Thread(target=reserve_second)
    first_thread.start()
    assert first_reserved.wait(1)
    second_thread.start()
    assert second_started.wait(1)
    assert waiting_for_capacity.wait(1)
    assert not second_reserved.wait(0.05)

    release_first.set()
    first_thread.join(1)
    second_thread.join(1)

    assert not first_thread.is_alive()
    assert not second_thread.is_alive()
    assert second_reserved.is_set()
    assert totals == [6, 6]


def test_the_vision_call_still_receives_the_downscaled_image():
    """H2 — the bytes sent to the model are unchanged by the fix."""
    parser, vision = _parser()
    page = _page_png()

    parser._queue_vision_caption(_element(), page, "image/png")
    parser._resolve_pending_vision()

    sent = vision.describe_image.call_args.args[0]
    assert sent is not page
    assert len(sent) < len(page)
    assert vision.describe_image.call_count == 1


def test_vision_cache_is_bounded(monkeypatch):
    """The vision caption cache does not grow without limit.

    With MAX_VISION_CACHE_SIZE=3, after 5 distinct images the cache
    should hold at most 3 entries (LRU eviction of the oldest).
    A repeated image still hits the cache (no extra vision call).
    """
    monkeypatch.setenv("MAX_VISION_CACHE_SIZE", "3")
    parser, vision = _parser()

    # Queue 5 distinct images; each has a unique seed so digests differ.
    for n in range(5):
        parser._queue_vision_caption(_element(), _page_png(seed=n), "image/png")

    # After resolving, the cache should have at most 3 entries.
    parser._resolve_pending_vision()
    cache_size = len(parser._vision_cache)
    assert cache_size <= 3, (
        f"vision cache grew to {cache_size} entries (max 3), "
        f"cache contents: {list(parser._vision_cache.keys())}"
    )

    # Re-queue the 1st image (seed 0) and verify a cache hit:
    # describe_image should not be called a second time.
    prior_call_count = vision.describe_image.call_count
    parser._queue_vision_caption(_element(), _page_png(seed=0), "image/png")
    assert vision.describe_image.call_count == prior_call_count, (
        "repeated image should hit the cache, not make a new vision call"
    )


def test_the_ocr_fallback_reads_the_queued_image():
    """H2 — on a vision failure the fallback gets the queued bytes."""
    ocr = MagicMock()
    ocr.transcribe.return_value = ""
    vision = MagicMock()
    vision.describe_image.side_effect = RuntimeError("the model is down")
    parser = UniversalParser(vision_adapter=vision, ocr_adapter=ocr)
    page = _page_png()
    element = _element()

    parser._queue_vision_caption(element, page, "image/png")
    queued = parser._parse_state()["pending"][0]
    parser._ocr_fallback = MagicMock(return_value=False)

    parser._resolve_pending_vision()

    parser._ocr_fallback.assert_called_once()
    assert parser._ocr_fallback.call_args.args[1] is queued[1]
    assert queued[1] is not page
    assert element.skipped_reason == "vision_call_failed"


def test_an_ocr_fallback_failure_is_not_counted_as_another_page():
    from trovell.ocr_adapter import OcrFailureCounter

    class FailingOCR(OcrFailureCounter):
        def transcribe(self, _image_bytes, lang=None):
            self._record_failure("the engine failed")
            return ""

    ocr = FailingOCR()
    vision = MagicMock()
    vision.describe_image.side_effect = RuntimeError("the model is down")
    parser = UniversalParser(vision_adapter=vision, ocr_adapter=ocr)

    parser._queue_vision_caption(_element(), _page_png(), "image/png")
    assert parser.last_parse_ocr_failures == 1

    parser._resolve_pending_vision()

    assert parser.last_parse_ocr_failures == 1


def test_vision_calls_run_on_bounded_daemon_threads():
    """A ThreadPoolExecutor joins its workers at exit, so one wedged
    vision call would hold the process open at shutdown. The calls
    run on daemon threads gated by a semaphore acquired *before* the
    thread starts, so no more than `vision_concurrency` of them exist
    however long the queue is — and none of them can block exit."""
    parser, _ = _parser(vision_concurrency=2)
    lock = threading.Lock()
    running = 0
    peak = 0
    daemons: list[bool] = []

    def describe(*args, **kwargs):
        nonlocal running, peak
        current = threading.current_thread()
        with lock:
            running += 1
            peak = max(peak, running)
            daemons.append(current.daemon)
        time.sleep(0.05)
        with lock:
            running -= 1
        return "caption"

    parser._describe_with_retry = describe
    for seed in range(6):
        parser._queue_vision_caption(_element(), _page_png(seed=seed), "image/png")

    parser._resolve_pending_vision()

    assert peak <= 2, f"{peak} vision calls ran at once; the bound allows 2"
    assert len(daemons) == 6
    assert all(daemons), "a vision worker is not a daemon thread"
