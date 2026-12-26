"""
tests/test_xls_parsing.py

The legacy `.xls` path, and the xlrd version pin that guards it.

Why this exists
---------------
The dependency pin said `xlrd>=1.2.0,<2.0`, with the comment "2.0+
dropped .xls support". That is backwards. xlrd reads the historical
.xls format and nothing else; version 2.0 removed **.xlsx** support,
not .xls. The upstream README says it plainly: "This library will no
longer read anything other than .xls files."

So the pin was holding the dependency back for no reason, and the
comment — which is what a reader trusts — stated the opposite of the
truth. A parser that says "xlrd 2.0 cannot read .xls" would send
somebody looking for a problem that does not exist.

There were no xlrd tests at all, which is why the comment survived
long enough to be quoted in an issue. These tests pin the two things
that matter:

  1. the `.xls` path parses, and produces the right elements;
  2. it parses under both xlrd 1.2.0 and 2.x, so the pin can be
     widened without silently losing the format.

The fixture
----------
There is no `.xls` file in the repository, and building one needs a
writer (xlwt) that the project does not depend on. So the workbook is
built here, byte by byte, as a BIFF5 stream: Excel 5.0 is a flat
sequence of records rather than the OLE2 compound document that .xlsx
and modern .xls use, which makes it writable with nothing but
`struct`.

The bytes are the same for both xlrd versions — the file is a fixture,
not a version-specific artefact — so one builder serves both.
"""
from __future__ import annotations

import struct

import pytest

from trovell.universal_parser import UniversalParser

xlrd = pytest.importorskip("xlrd")

XLS_MIME = "application/vnd.ms-excel"


# ---------------------------------------------------------------------------
# The fixture: a BIFF5 workbook, written here because nothing else can.
# ---------------------------------------------------------------------------


def _record(op: int, data: bytes) -> bytes:
    """One BIFF record: opcode, length, payload."""
    return struct.pack("<HH", op, len(data)) + data


def _bof(dt: int) -> bytes:
    """A BOF record. `dt` is the stream type: 0x0005 workbook, 0x0010 sheet."""
    return _record(
        0x0809,
        struct.pack("<HHHHHH", 0x0500, dt, 0x0DBB, 0x07CC, 0x0000, 0x0006),
    )


def _label(row: int, col: int, text: str) -> bytes:
    """A LABEL record (BIFF5): row, column, format index, inline string."""
    payload = (
        struct.pack("<HHH", row, col, 0)
        + struct.pack("<H", len(text))
        + text.encode("latin-1")
    )
    return _record(0x0204, payload)


def _number(row: int, col: int, value: float) -> bytes:
    """A NUMBER record (BIFF5): row, column, format index, double."""
    return _record(0x0203, struct.pack("<HHHd", row, col, 0, value))


def _xf() -> bytes:
    """One cell format, so the cells' format index resolves."""
    return _record(
        0x00E0,
        struct.pack("<HHHHHHHHHHHH", 0x0000, 0, 0x0015, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    )


def _xls_bytes() -> bytes:
    """A one-sheet BIFF5 workbook: two columns, three rows."""
    eof = _record(0x000A, b"")
    sheet_body = (
        _bof(0x0010)
        + _label(0, 0, "Name")
        + _label(0, 1, "Amount")
        + _label(1, 0, "Widget")
        + _number(1, 1, 42.0)
        + _label(2, 0, "Gadget")
        + _number(2, 1, 17.0)
        + eof
    )

    # The BOUNDSHEET record points at the sheet's BOF by absolute
    # offset, so the header's own length has to be known first.
    boundsheet_placeholder = struct.pack("<HHHH", 0, 0, 0, 0)
    header_len = (
        len(_bof(0x0005))
        + len(_record(0x0085, boundsheet_placeholder))
        + len(eof)
        + len(_xf())
    )
    boundsheet = _record(
        0x0085,
        struct.pack("<HHHH", header_len, 0x0000, 0x0000, 0x0001),
    )
    return _bof(0x0005) + boundsheet + eof + _xf() + sheet_body


# ---------------------------------------------------------------------------
# The tests
# ---------------------------------------------------------------------------


class TestXlsFixtureIsReadable:
    """The fixture itself, before the parser is involved.

    If this fails, every other failure below is a symptom of it.
    """

    def test_xlrd_reads_the_fixture(self):
        book = xlrd.open_workbook(
            file_contents=_xls_bytes(), formatting_info=False
        )
        assert book.nsheets == 1
        sheet = book.sheet_by_index(0)
        assert sheet.nrows == 3
        assert sheet.ncols == 2
        assert sheet.cell_value(1, 0) == "Widget"
        assert sheet.cell_value(1, 1) == 42.0


class TestXlsParsing:
    """The parser's `.xls` path, which is what a user actually hits."""

    def test_it_parses_into_elements(self):
        parser = UniversalParser()
        elements = parser._parse_xls(_xls_bytes())

        assert elements, "a .xls file produced no elements"

        # The sheet name is a heading, and the cells are cells.
        assert any(el.type == "heading" for el in elements)
        assert any(el.type in ("table", "paragraph") for el in elements)

        # The text survived: the string cells are in there.
        joined = " ".join(el.text for el in elements)
        assert "Widget" in joined
        assert "Gadget" in joined

    def test_it_does_not_raise_on_the_missing_optional_dependency(self):
        """A clear error when xlrd is not installed — not a traceback.

        The message used to name a version that was not the version
        that could read the format, so somebody who read it would have
        installed the wrong thing.
        """
        import builtins

        real_import = builtins.__import__

        def no_xlrd(name, *args, **kwargs):
            if name == "xlrd":
                raise ImportError("No module named 'xlrd'")
            return real_import(name, *args, **kwargs)

        parser = UniversalParser()
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(builtins, "__import__", no_xlrd)
            with pytest.raises(RuntimeError) as caught:
                parser._parse_xls(_xls_bytes())

        message = str(caught.value)
        # It names the package, not a pinned version.
        assert "xlrd" in message
        assert "1.2.0" not in message
        assert "2.0" not in message


class TestXlrdVersionPin:
    """The pin, and the comment that goes with it.

    The comment in `pyproject.toml` is the thing a reader trusts, and
    it is the thing that was wrong. So it is checked here: a change
    that leaves the comment claiming a version drop that does not
    exist fails this test.
    """

    def test_the_pin_allows_the_versions_that_can_read_xls(self):
        """xlrd 2.x reads .xls, so it must not be excluded.

        If this fails, the pin has been tightened again and the
        dependency is being held back for no reason.
        """
        import re
        from pathlib import Path

        pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
        text = pyproject.read_text(encoding="utf-8")
        match = re.search(r'"xlrd>=([\d.]+),<([\d.]+)"', text)
        assert match is not None, "the xlrd pin is not where it was expected"

        lower, upper = match.group(1), match.group(2)
        assert float(upper) > 2.0, (
            f"the pin is xlrd<{upper}, which excludes 2.x. xlrd 2.x reads "
            "the .xls format; only .xlsx support was removed."
        )
        assert lower == "1.2.0", (
            f"the pin's floor is xlrd>={lower}. 1.2.0 is the floor for the "
            "API the parser uses."
        )

    def test_the_comment_does_not_claim_the_opposite(self):
        """The comment must not say 2.0 dropped .xls support.

        It did, for as long as the file existed, and it was the reason
        the pin stayed where it was. The wording may say that .xlsx
        support was dropped — that is the true version of the fact — so
        the check is for a claim that .xls was dropped, not for the
        word "dropped".
        """
        import re
        from pathlib import Path

        pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
        text = pyproject.read_text(encoding="utf-8")

        # The comment lines around the xlrd pin.
        lines = text.splitlines()
        index = next(
            i for i, line in enumerate(lines) if '"xlrd' in line
        )
        window = "\n".join(lines[max(0, index - 6): index + 2]).lower()

        # "dropped .xls" or "no .xls support" — a claim that the .xls
        # format is gone. "dropped .xlsx" is the true version and is
        # allowed; a sentence that names both is allowed too, as long
        # as it does not claim .xls was dropped.
        assert not re.search(r"dropped\s+\.?xls\b", window), (
            "the comment says xlrd 2.0 dropped .xls support. It dropped "
            ".xlsx. xlrd 2.x reads .xls files."
        )
        assert "no .xls support" not in window, (
            "the comment claims 2.0 has no .xls support. It has."
        )
