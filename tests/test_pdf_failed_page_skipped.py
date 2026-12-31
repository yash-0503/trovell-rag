"""A PDF page that fails to parse is reported as skipped (issue #94)."""
from __future__ import annotations

import logging

import fitz
import pytest

from trovell.errors import NoReadableContentError
from trovell.pipeline import describe_skipped, ingest_document
from trovell.universal_parser import PAGE_LEVEL_SKIP_REASONS, UniversalParser


def _pdf(pages: int = 3) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {i + 1} body text about rainfall and crops.")
    data = doc.tobytes()
    doc.close()
    return data


def test_failed_page_is_skipped_not_indexed(monkeypatch):
    parser = UniversalParser()
    original = parser._parse_pdf_page

    def flaky(page, page_num, *args, **kwargs):
        if page_num == 2:
            raise RuntimeError("boom")
        return original(page, page_num, *args, **kwargs)

    monkeypatch.setattr(parser, "_parse_pdf_page", flaky)
    elements = parser.parse(_pdf(), "doc.pdf", "application/pdf")

    assert not any("could not be parsed" in (el.text or "") for el in elements)
    assert not any(el.page == 2 for el in elements)
    assert any(el.page == 1 for el in elements)
    assert any(el.page == 3 for el in elements)
    assert parser.last_parse_skipped.get("page_parse_failed") == 1


def test_good_pdf_reports_no_failed_pages():
    parser = UniversalParser()
    elements = parser.parse(_pdf(), "doc.pdf", "application/pdf")
    assert elements
    assert "page_parse_failed" not in parser.last_parse_skipped

def test_failed_pages_are_described_as_parse_failures():
    assert "page_parse_failed" in PAGE_LEVEL_SKIP_REASONS
    assert describe_skipped({"page_parse_failed": 3}) == "3 page(s) failed to parse"
    assert describe_skipped({
        "no_vision_or_ocr_adapter": 2,
        "page_parse_failed": 1,
        "image_blank": 4,
    }) == "2 page(s) unreadable, 1 page(s) failed to parse, 4 image(s) skipped"
    assert describe_skipped(None) == ""


def test_failed_page_logs_exception_type_and_message(monkeypatch, caplog):
    parser = UniversalParser()

    def broken(*args, **kwargs):
        raise RuntimeError("malformed content stream")

    monkeypatch.setattr(parser, "_parse_pdf_page", broken)
    with caplog.at_level(logging.WARNING, logger="ingest.parser"):
        parser.parse(_pdf(1), "doc.pdf", "application/pdf")

    assert any(
        "Page 1 could not be parsed: RuntimeError: malformed content stream" in record.getMessage()
        for record in caplog.records
    )


def _failed_ingest_message(parser):
    with pytest.raises(NoReadableContentError) as excinfo:
        ingest_document(
            doc_id="doc-1",
            file_bytes=_pdf(),
            filename="doc.pdf",
            mime_type="application/pdf",
            parser=parser,
            embedder=None,
            db=None,
        )
    return str(excinfo.value)


def test_all_pages_failing_reports_parse_failures_without_ocr_hint(monkeypatch):
    parser = UniversalParser()

    def broken(*args, **kwargs):
        raise RuntimeError("malformed content stream")

    monkeypatch.setattr(parser, "_parse_pdf_page", broken)
    message = _failed_ingest_message(parser)

    assert "3 page(s) failed to parse" in message
    assert "image(s)" not in message
    assert "repair or re-export" in message
    assert "OCR" not in message
    assert "VISION" not in message


@pytest.mark.parametrize("other_reason, expects_ocr", [
    ("no_vision_or_ocr_adapter", True),
    ("image_blank", False),
    ("ocr_returned_no_text", False),
    ("page_too_large_to_render", False),
])
def test_mixed_unreadable_document_limits_ocr_hint_to_scans(other_reason, expects_ocr):
    class _Parser:
        last_parse_skipped = {"page_parse_failed": 1, other_reason: 2}

        def parse(self, file_bytes, filename, mime_type):
            return []

    message = _failed_ingest_message(_Parser())
    assert "1 page(s) failed to parse" in message
    assert "repair or re-export" in message
    if expects_ocr:
        assert (
            "For scanned pages, enable OCR_ENABLED=1 or VISION_ENABLED=1."
            in message
        )
    else:
        assert "OCR_ENABLED" not in message
        assert "VISION_ENABLED" not in message
