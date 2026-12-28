"""
test_readme_documentation_drift.py

The README's hand-maintained tables are the first thing a reader checks.
These checks pin the two values that drifted once already:

  * the chunking preset sizes (issue #104: `auto` / `precise` are
    1200/100, not the old 700/100), and
  * the `RERANK_BACKEND` default (unset, not `bge-local`).

They read the shipped README and compare it with the code, so the next
time either side changes without the other, the suite fails here.
"""

from __future__ import annotations

import re
from pathlib import Path

from trovell.config import DEFAULTS
from trovell.smart_chunker import DEFAULT_CHUNKING_MODE, PRESETS

REPO_ROOT = Path(__file__).resolve().parent.parent
README = REPO_ROOT / "README.md"


def _table_rows(header: str) -> list[list[str]]:
    """Rows of the first Markdown table whose first cell is `header`."""
    lines = README.read_text(encoding="utf-8").splitlines()
    rows: list[list[str]] = []
    in_table = False
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("|"):
            if in_table:
                break
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not in_table:
            in_table = cells[0] == header
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        rows.append(cells)
    assert in_table, f"README has no {header!r} table"
    return rows


def _mode(cell: str) -> str:
    return cell.split()[0].strip("`")


def test_readme_chunk_sizes_match_the_presets():
    rows = _table_rows("Mode")
    documented = {_mode(row[0]): row[2] for row in rows}

    # `auto` resolves to the precise preset; see _resolve_chunk_config.
    for mode, preset_name in (
        ("auto", "precise"),
        ("balanced", "balanced"),
        ("precise", "precise"),
    ):
        preset = PRESETS[preset_name]
        match = re.search(r"(\d+) chars,\s*(\d+) overlap", documented[mode])
        assert match, f"README has no size for {mode!r}: {documented[mode]!r}"
        assert (int(match.group(1)), int(match.group(2))) == (
            preset.target_chars,
            preset.overlap_chars,
        ), (
            f"README says {mode!r} is {documented[mode]!r}; the {preset_name} "
            f"preset is {preset.target_chars}/{preset.overlap_chars}"
        )


def test_readme_marks_the_real_default_chunking_mode():
    rows = _table_rows("Mode")
    default_rows = [row for row in rows if "(default)" in row[0]]
    assert len(default_rows) == 1, "README must mark exactly one default mode"
    assert _mode(default_rows[0][0]) == DEFAULT_CHUNKING_MODE


def test_readme_rerank_backend_default_matches_config():
    if "RERANK_BACKEND" not in DEFAULTS:
        return  # the setting was removed; nothing to document
    rows = _table_rows("Variable")
    row = next(
        (row for row in rows if row[0].strip("`") == "RERANK_BACKEND"), None,
    )
    assert row is not None, "README's configuration table omits RERANK_BACKEND"

    actual = DEFAULTS["RERANK_BACKEND"]
    documented = row[1].strip().strip("`").strip()
    if actual == "":
        assert documented in {"", "-", "—", "unset", "(unset)"}, (
            f"README says RERANK_BACKEND defaults to {documented!r}; "
            "the code default is unset"
        )
    else:
        assert documented == actual, (
            f"README says RERANK_BACKEND defaults to {documented!r}; "
            f"the code default is {actual!r}"
        )


# Every setting has to be documented *somewhere* a reader looks: the
# README's configuration table for the common ones, and `.env.example`
# for the full list. The README says so — "The full list, with
# comments, is in `.env.example`" — so the rule is the union of the
# two, not either one alone.
#
# A setting that is in neither is a setting nobody can find, which is
# how a default gets rediscovered the hard way.
ENV_EXAMPLE = REPO_ROOT / ".env.example"


def _documented_variables(text: str) -> set[str]:
    """The env var names a file mentions."""
    found = set()
    for line in text.splitlines():
        match = re.match(r"\s*#?\s*([A-Z][A-Z0-9_]*)\s*=", line)
        if match:
            found.add(match.group(1))
    return found


def test_every_setting_is_documented_somewhere():
    """No setting may be missing from both documentation files."""
    documented = _documented_variables(README.read_text(encoding="utf-8"))
    documented |= _documented_variables(ENV_EXAMPLE.read_text(encoding="utf-8"))

    missing = sorted(key for key in DEFAULTS if key not in documented)
    assert not missing, (
        "these settings are documented in neither README.md nor "
        ".env.example: " + ", ".join(missing)
    )


def test_every_new_setting_is_in_the_readme_configuration_table():
    """The settings this feature added, in the README's own table.

    The README's table is the short list — the one a reader reads —
    so the settings that change how the service behaves belong in it
    rather than only in `.env.example`.
    """
    rows = _table_rows("Variable")
    documented = {row[0].strip("`").strip() for row in rows}
    documented |= {
        part.strip()
        for cell in documented
        for part in cell.split("/")
    }

    expected = (
        "TROVELL_ALLOW_NETWORK",
        "META_DB_PATH",
        "DASHBOARD_ENABLED",
        "RETAIN_SOURCE_BYTES",
        "REQUEST_EVENTS_ENABLED",
        "REQUEST_EVENTS_RETENTION_SECONDS",
        "API_KEY_MANAGEMENT_ENABLED",
    )
    missing = [key for key in expected if key not in documented]
    assert not missing, (
        "README's configuration table omits: " + ", ".join(missing)
    )
