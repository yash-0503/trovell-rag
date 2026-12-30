"""
test_dashboard_contrast.py

The dashboard's palette is the difference between a tool people can read
and a tool they cannot, so its contrast ratios are measured rather than
assumed.

`scripts/contrast_report.py` reads the tokens in
`dashboard/src/app/globals.css`, composites the translucent ones over the
surface they sit on, and computes the WCAG 2.1 relative-luminance ratio
for every text/background pair the product renders. This file keeps
`docs/contrast.md` honest: the document must be exactly what the script
produces, and every pair in it must clear the threshold it is judged
against.

The script is stdlib-only and reads no network, so the whole check is
hermetic.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "contrast_report.py"
DOC = REPO_ROOT / "docs" / "contrast.md"
GLOBALS_CSS = REPO_ROOT / "dashboard" / "src" / "app" / "globals.css"

# A row of the table in docs/contrast.md.
Row = tuple[str, float, float, float, str]

ROW_PATTERN = re.compile(
    r"^\|\s*(?P<pair>[^|]+?)\s*\|\s*(?P<light>[\d.]+):1\s*\|\s*(?P<dark>[\d.]+):1\s*\|"
    r"\s*(?P<threshold>[\d.]+):1\s*\|\s*(?P<verdict>PASS|FAIL)\s*\|$"
)


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
    )


def _table_rows() -> list[Row]:
    """The measured table, as it is committed."""
    rows: list[Row] = []
    for line in DOC.read_text(encoding="utf-8").splitlines():
        match = ROW_PATTERN.match(line)
        if match is None:
            continue
        rows.append(
            (
                match.group("pair"),
                float(match.group("light")),
                float(match.group("dark")),
                float(match.group("threshold")),
                match.group("verdict"),
            )
        )
    assert rows, f"{DOC} has no measured table"
    return rows


def test_the_contrast_report_is_in_step_with_the_committed_document():
    """`docs/contrast.md` must be exactly what the script generates."""
    result = _run("--check")
    assert result.returncode == 0, (
        f"docs/contrast.md is out of date with the tokens in "
        f"{GLOBALS_CSS.relative_to(REPO_ROOT)}: "
        f"{result.stdout.strip()}{result.stderr.strip()}"
    )


def test_the_report_regenerates_identically_when_it_is_written_again():
    """Writing the document must not change it — the report is deterministic."""
    before = DOC.read_text(encoding="utf-8")
    result = _run("--write")
    assert result.returncode == 0, f"the report could not be written: {result.stderr.strip()}"
    assert DOC.read_text(encoding="utf-8") == before, (
        "docs/contrast.md changed when the report was regenerated — the report "
        "is not deterministic, so the drift check cannot be trusted"
    )


def test_no_pair_in_the_measured_table_falls_short_of_its_threshold():
    """Every pair in the table clears the threshold it is judged against."""
    failures = [
        f"{pair} is {light:.2f}:1 light and {dark:.2f}:1 dark, against {threshold:.1f}:1"
        for pair, light, dark, threshold, verdict in _table_rows()
        if light < threshold or dark < threshold
    ]
    assert not failures, "these pairings fall short of their threshold: " + "; ".join(failures)


def test_the_verdict_in_the_table_matches_the_measured_ratios():
    """A row's verdict is what its numbers say it is."""
    wrong = [
        f"{pair} is marked {verdict} but measures {light:.2f}:1 / {dark:.2f}:1"
        for pair, light, dark, threshold, verdict in _table_rows()
        if verdict != ("PASS" if light >= threshold and dark >= threshold else "FAIL")
    ]
    assert not wrong, "these verdicts contradict their ratios: " + "; ".join(wrong)


def test_the_table_covers_both_themes_and_states_a_threshold_for_every_row():
    """A row is only a measurement if it says which theme and which bar."""
    incomplete = [
        pair
        for pair, light, dark, threshold, _verdict in _table_rows()
        if light <= 0 or dark <= 0 or threshold <= 0
    ]
    assert not incomplete, "these rows are missing a measurement: " + "; ".join(incomplete)


def test_the_focus_ring_and_the_destructive_tint_are_covered():
    """The pairings the brief singles out have to be in the table."""
    pairs = {row[0] for row in _table_rows()}
    for expected in (
        "focus ring / background",
        "focus ring / accent",
        "destructive / background",
        "destructive / destructive tint",
    ):
        assert expected in pairs, f"the measured table has no {expected!r} row"
