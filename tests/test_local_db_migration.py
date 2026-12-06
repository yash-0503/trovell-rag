"""
tests/test_local_db_migration.py

The product was renamed from Atrium to Trovell, and the local corpus
file was renamed with it (`atrium_local.db` → `trovell_local.db`).

Without a migration, an existing corpus is silently orphaned: the
operator gets a working, *empty* store, and `/search` returns `[]` —
indistinguishable from "nothing matched", with no error to explain it.
That is the same silent-orphaning failure the production audit flagged
as M9.

These tests cover the migration's three cases:

  1. the legacy file is moved and its rows survive;
  2. an existing `trovell_local.db` is never clobbered;
  3. a non-default file name is left alone entirely.
"""
from __future__ import annotations

import sqlite3

from trovell.local_store import SqliteAdapter


def _write_legacy_db(path) -> None:
    """Write a minimal corpus file that looks like the real one."""
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE chunks (chunk_id TEXT PRIMARY KEY, doc_id TEXT)")
    conn.execute("INSERT INTO chunks VALUES ('chunk-1', 'doc-1')")
    conn.commit()
    conn.close()


def _read_chunk_ids(path) -> list:
    conn = sqlite3.connect(path)
    try:
        return [row[0] for row in conn.execute("SELECT chunk_id FROM chunks")]
    finally:
        conn.close()


def test_the_legacy_corpus_is_moved_and_its_rows_survive(tmp_path):
    legacy = tmp_path / "atrium_local.db"
    _write_legacy_db(legacy)

    SqliteAdapter(path=str(tmp_path / "trovell_local.db"))

    assert not legacy.exists()
    assert (tmp_path / "trovell_local.db").exists()
    assert _read_chunk_ids(tmp_path / "trovell_local.db") == ["chunk-1"]


def test_an_existing_trovell_db_is_never_clobbered(tmp_path):
    legacy = tmp_path / "atrium_local.db"
    _write_legacy_db(legacy)
    current = tmp_path / "trovell_local.db"
    _write_legacy_db(current)
    conn = sqlite3.connect(current)
    conn.execute("INSERT INTO chunks VALUES ('chunk-2', 'doc-2')")
    conn.commit()
    conn.close()

    SqliteAdapter(path=str(current))

    # The new file keeps its own rows; the legacy one is left in place
    # rather than deleted, because deleting it would lose data.
    assert _read_chunk_ids(current) == ["chunk-1", "chunk-2"]
    assert legacy.exists()


def test_a_custom_file_name_is_not_migrated(tmp_path):
    """An operator who named their corpus file is not second-guessed."""
    legacy = tmp_path / "atrium_local.db"
    _write_legacy_db(legacy)

    SqliteAdapter(path=str(tmp_path / "corpus.db"))

    assert legacy.exists()
    assert not (tmp_path / "corpus.db").exists()
