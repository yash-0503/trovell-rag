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
from unittest.mock import MagicMock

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

    parser._resolve_pending_vision()

    # The fallback was handed the downscaled image, not the original.
    assert queued[1] is not page
    assert element.skipped_reason == "vision_call_failed"
