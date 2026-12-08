"""
tests/test_header_footer_strip.py

The running-header/footer strip must not delete the document.

The band test used to ask "does this block's bounding box touch the
top 8% of the page?". A page whose body is one dense paragraph
starting near the top margin answers yes — the block's TOP edge is in
the band even though the block runs to the bottom of the page — so the
whole of that page's text was registered as the header candidate.

The candidate is compared with the digits folded away, so pages that
differ only in their numbers collapse onto one string. When that
happened on every page, the strip removed every element it had, and
the ingest failed with "No content parsed." Eight pages in, zero
elements out. Total, silent content loss, on a document that was
perfectly readable.

The trigger conditions are ordinary, not adversarial: body text
starting within about 0.9 in of the top edge (63.4 pt on Letter, 67.4
pt on A4), and page content that repeats modulo digits — financial
schedules, per-page tables, forms, printed log pages, numbered
regulatory filings.

These tests pin both halves of the fix:

  - a body paragraph that reaches into the band is not a header, so
    the document survives; and
  - a real running header is still stripped, because the strip is
    the feature, not the bug.

The PDFs are built here rather than read from a fixture, so the test
needs no fixture corpus and cannot skip.
"""

from __future__ import annotations

from typing import Optional

import pytest

from trovell.universal_parser import UniversalParser

# ---------------------------------------------------------------------------
# A minimal PDF, built by hand so the test needs no fixture
# ---------------------------------------------------------------------------

LETTER = (612.0, 792.0)
A4 = (595.0, 842.0)

# The body repeats on every page, differing only in its digits, so the
# repeat check — which folds every digit run to "#" — sees one string.
BODY = (
    "Section {p} report page {p} account value is {p} dollars total. "
    "The quarterly balance for segment {p} was {p} dollars at the "
    "close of the period and the variance against the prior period "
    "was {p} dollars which the controller has reviewed and signed."
)

# The same, but written so the block ends near the bottom of the page.
BODY_TAIL = (
    "Account {p} carries a balance of {p} dollars for the period and "
    "the controller has reviewed and signed the schedule."
)


def _make_pdf(
    pages: int = 8,
    page_size: tuple[float, float] = LETTER,
    body: str = BODY,
    body_top_pt: float = 48.0,
    body_lines: int = 20,
    header: Optional[str] = None,
) -> bytes:
    """A PDF whose pages carry a body that repeats, differing only in digits.

    `body_top_pt` is the distance from the top of the page to the
    first body line. At 48 pt it is inside the 8% band on both page
    sizes — the condition that used to make the whole page a header
    candidate.

    `header` adds a running header at the very top of every page. It
    is right-aligned, as running headers usually are, so that it sits
    in its own column and becomes an element of its own — the way a
    real running header does.
    """
    catalog_obj = 1
    page_tree_obj = 2
    font_obj = 3
    first_page_obj = 4

    bodies: dict[int, bytes] = {
        catalog_obj: f"<< /Type /Catalog /Pages {page_tree_obj} 0 R >>".encode(),
        font_obj: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }

    width, height = page_size
    kids: list[str] = []
    for index in range(pages):
        page_obj = first_page_obj + index * 2
        content_obj = page_obj + 1
        kids.append(f"{page_obj} 0 R")

        pieces: list[str] = []
        if header is not None:
            y = height - 40
            pieces.append(f"BT /F1 9 Tf 400 {y:.0f} Td ({header}) Tj ET")
        text = body.format(p=index + 1)
        for line in range(body_lines):
            y = height - body_top_pt - line * 12
            pieces.append(f"BT /F1 10 Tf 72 {y:.0f} Td ({text}) Tj ET")
        stream = " ".join(pieces).encode()

        bodies[content_obj] = (
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
            + stream + b"\nendstream"
        )
        bodies[page_obj] = (
            f"<< /Type /Page /Parent {page_tree_obj} 0 R "
            f"/MediaBox [0 0 {width:g} {height:g}] "
            f"/Contents {content_obj} 0 R "
            f"/Resources << /Font << /F1 {font_obj} 0 R >> >> >>"
        ).encode()

    bodies[page_tree_obj] = (
        f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {pages} >>"
    ).encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for number in sorted(bodies):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode() + bodies[number] + b"\nendobj\n"

    xref_at = len(out)
    total = max(bodies) + 1
    out += f"xref\n0 {total}\n".encode()
    out += b"0000000000 65535 f \n"
    for number in range(1, total):
        out += f"{offsets[number]:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {total} /Root {catalog_obj} 0 R >>\nstartxref\n{xref_at}\n%%EOF\n"
    ).encode()
    return bytes(out)


# ---------------------------------------------------------------------------
# The strip must not delete the document
# ---------------------------------------------------------------------------


class TestTheDocumentSurvives:
    """A body that reaches into the band is not a running header."""

    @pytest.mark.parametrize("page_size", [LETTER, A4])
    def test_a_dense_body_starting_in_the_band_is_kept(self, page_size):
        """The regression: eight pages in, zero elements out.

        The body is one dense block whose top edge sits inside the 8%
        band, and the pages differ only in their digits. Before the
        fix the whole of that text was registered as a header
        candidate, matched on every page, and stripped.
        """
        elements = UniversalParser().parse(
            _make_pdf(pages=8, page_size=page_size), "doc.pdf", "application/pdf"
        )

        assert len(elements) == 8, (
            "every page must still contribute its text; "
            f"the strip removed all but {len(elements)}"
        )
        for index, element in enumerate(elements):
            assert element.page == index + 1
            assert element.text.strip(), "no element may be emptied"

    def test_the_body_text_itself_is_intact(self):
        """Not merely "some elements" — the actual words must be there."""
        elements = UniversalParser().parse(
            _make_pdf(pages=8), "doc.pdf", "application/pdf"
        )

        text = " ".join(element.text for element in elements)

        assert "controller has reviewed and signed" in text
        assert "quarterly balance" in text

    def test_a_body_ending_in_the_bottom_band_is_kept(self):
        """The same defect at the other edge of the page.

        The bottom band is tested the same way, so a body that ends
        inside it is the mirror image of the case above.
        """
        elements = UniversalParser().parse(
            _make_pdf(pages=8, body=BODY_TAIL, body_top_pt=48.0, body_lines=60),
            "doc.pdf",
            "application/pdf",
        )

        assert len(elements) == 8, (
            f"the strip removed all but {len(elements)} of the 8 pages"
        )


# ---------------------------------------------------------------------------
# The strip is the feature, not the bug
# ---------------------------------------------------------------------------


class TestRealHeadersAreStillStripped:
    """A genuine running header must still be removed."""

    def test_a_running_header_is_stripped(self):
        """The same header on every page is removed from every page."""
        elements = UniversalParser().parse(
            _make_pdf(pages=8, header="ACME Corporation Confidential", body_top_pt=90.0),
            "doc.pdf",
            "application/pdf",
        )

        text = " ".join(element.text for element in elements)

        assert "ACME Corporation Confidential" not in text, (
            "a running header repeated on every page must be stripped"
        )
        assert elements, "the body must survive the strip"

    def test_the_body_survives_while_the_header_is_stripped(self):
        """Stripping the header must not take the body with it."""
        elements = UniversalParser().parse(
            _make_pdf(pages=8, header="ACME Corporation Confidential", body_top_pt=90.0),
            "doc.pdf",
            "application/pdf",
        )

        assert len(elements) == 8
        text = " ".join(element.text for element in elements)
        assert "controller has reviewed and signed" in text

    def test_the_body_alone_is_unchanged(self):
        """The control: with no header, the document is untouched.

        This is what the header test above is compared against — the
        only difference between the two documents is the header line.
        """
        elements = UniversalParser().parse(
            _make_pdf(pages=8, body_top_pt=90.0), "doc.pdf", "application/pdf"
        )

        assert len(elements) == 8
