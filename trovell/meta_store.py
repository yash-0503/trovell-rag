"""
trovell/meta_store.py
Metadata about the corpus, kept outside the vector store.

Why this file exists
--------------------
The vector store holds chunks. It is one of three different products
(SQLite file, Qdrant collection, Postgres table) with three different
DDL dialects, and the dashboard needs the same metadata whether the
deployment uses any of them. So the metadata lives here, in a plain
SQLite file, the way the job queue already does.

The job store was the obvious place to put it and it is the wrong one.
`JobStore.purge_terminal_jobs` deletes terminal rows after a day, so
documents would vanish from the dashboard while still being
searchable. `JobStore.update` nulls the payload on completion, so the
uploaded bytes are deliberately dropped — a document row must never
hold file bytes in the queue's payload. And `jobs.status` is a queue
state machine with legal transitions; a document's status is derived,
not transitioned.

So: a separate file, a separate module, opened by both the API
process and the worker with WAL and a busy timeout, exactly like
`JobStore`.

House style: one class holding one connection, `CREATE TABLE IF NOT
EXISTS` everywhere, a `_migrate` pass for columns a newer build
expects and an older file lacks, and a `close()`.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

# The knowledge base every document lands in when the caller does not
# name one, and the one every pre-KB document is migrated into. A
# stable, readable id: it appears in API paths and in the dashboard's
# URL, and a random uuid there would be noise.
DEFAULT_KB_ID = "default"
DEFAULT_KB_NAME = "Default"

# How many times a write retries when SQLite reports the database is
# locked. Mirrors `local_store.WRITE_RETRIES`.
WRITE_RETRIES = 6

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS knowledge_bases (
    kb_id       TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_kb_name ON knowledge_bases(name);
CREATE TABLE IF NOT EXISTS documents (
    doc_id            TEXT PRIMARY KEY,
    kb_id             TEXT,
    filename          TEXT,
    mime_type         TEXT,
    size_bytes        INTEGER,
    page_count        INTEGER,
    status            TEXT NOT NULL,
    chunk_count       INTEGER,
    chunking_mode     TEXT,
    chunking_strategy TEXT,
    error             TEXT,
    job_id            TEXT,
    ingest_run_id     TEXT,
    request_id        TEXT,
    duration_ms       REAL,
    source            BLOB,
    source_filename   TEXT,
    created_at        REAL NOT NULL,
    updated_at        REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_documents_kb ON documents(kb_id);
CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status);
CREATE INDEX IF NOT EXISTS idx_documents_created ON documents(created_at);
CREATE TABLE IF NOT EXISTS request_events (
    event_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id      TEXT NOT NULL,
    parent_event_id INTEGER,
    stage           TEXT NOT NULL,
    operation       TEXT,
    status          TEXT NOT NULL,
    started_at      REAL NOT NULL,
    duration_ms     REAL,
    error_type      TEXT,
    error_message   TEXT,
    attributes      TEXT,
    process         TEXT,
    created_at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_request ON request_events(request_id);
CREATE INDEX IF NOT EXISTS idx_events_created ON request_events(created_at);
CREATE INDEX IF NOT EXISTS idx_events_stage ON request_events(stage, created_at);
CREATE TABLE IF NOT EXISTS telemetry_counters (
    name  TEXT PRIMARY KEY,
    value INTEGER NOT NULL DEFAULT 0
);
"""

# Columns added after the first release. `CREATE TABLE IF NOT EXISTS`
# does not add a column to a table that already exists, so an existing
# file keeps its old shape and a query that reads the new columns
# fails against it. Each one is added here, once, if it is missing.
_MIGRATED_COLUMNS = {
    "documents": (
        ("source", "BLOB"),
        ("source_filename", "TEXT"),
        ("request_id", "TEXT"),
        ("duration_ms", "REAL"),
    ),
}

# Columns a caller may set through `update_document` / `update_kb`.
# The names are interpolated into SQL, so the list is a whitelist
# rather than a convenience.
_DOCUMENT_UPDATABLE = frozenset({
    "kb_id", "filename", "mime_type", "size_bytes", "page_count", "status",
    "chunk_count", "chunking_mode", "chunking_strategy", "error", "job_id",
    "ingest_run_id", "request_id", "duration_ms", "source", "source_filename",
})
_KB_UPDATABLE = frozenset({"name", "description"})


def _now() -> float:
    return time.time()


class MetaStore:
    """The corpus metadata: knowledge bases, documents, request events."""

    def __init__(self, db_path: str = "trovell_meta.db") -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        # One connection *per thread*, not one for the process.
        #
        # The telemetry writer is a background thread that writes while
        # a request thread reads, and a single sqlite3.Connection
        # shared between them is not safe: one thread's statement can
        # be reset underneath the other's cursor, and sqlite3 raises
        # "bad parameter or other API misuse" when that happens. It is
        # intermittent, and it happens on the busiest server.
        #
        # WAL is what makes this cheap — a reader does not block the
        # writer, and the writer does not block the readers.
        self._local = threading.local()
        self._ensure_schema()

    # -- connection ----------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        """This thread's connection, opened on first use.

        WAL lets the API process read while the worker writes, which is
        the whole point of putting this in its own file: the queue's
        write lock and the metadata's write lock never contend.
        """
        conn = getattr(self._local, "conn", None)
        if conn is None:
            parent = os.path.dirname(os.path.abspath(self.db_path))
            if parent and not os.path.isdir(parent):
                os.makedirs(parent, exist_ok=True)
            conn = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=10000")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = conn
        return conn

    def _ensure_schema(self) -> None:
        conn = self._connect()
        with self._lock:
            conn.executescript(_SCHEMA)
            self._migrate(conn)
            conn.commit()

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        """Add any column a newer build expects but an older file lacks."""
        for table, columns in _MIGRATED_COLUMNS.items():
            try:
                have = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            except sqlite3.Error:
                continue
            for name, decl in columns:
                if name in have:
                    continue
                try:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
                except sqlite3.Error:
                    pass

    def _write(self, sql: str, params: Tuple = ()) -> None:
        """Run a write under the lock, retrying if the database is locked.

        Two processes writing the same file — the API and the worker —
        can collide on SQLite's write lock. The busy timeout absorbs a
        short collision; a long one (a bulk write holding the lock)
        needs a retry, or the writer fails outright.
        """
        delay = 0.05
        last: Optional[BaseException] = None
        for _attempt in range(WRITE_RETRIES):
            try:
                with self._lock:
                    conn = self._connect()
                    conn.execute(sql, params)
                    conn.commit()
                return
            except sqlite3.OperationalError as exc:
                last = exc
                time.sleep(delay)
                delay = min(delay * 2, 1.0)
        if last is not None:
            raise last

    # -- meta keys -----------------------------------------------------

    def get_meta(self, key: str) -> Optional[str]:
        row = self._connect().execute(
            "SELECT value FROM meta WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self._write(
            "INSERT INTO meta(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    # -- knowledge bases ------------------------------------------------

    def ensure_default_kb(self) -> str:
        """The default KB, created if it is not there yet.

        Every document lands in a knowledge base — there is no
        "outside any KB" state to fall back on. This is what makes KB
        isolation strict: a scoped search is `kb_id IN (...)`, with no
        untagged escape hatch.
        """
        now = _now()
        self._write(
            "INSERT INTO knowledge_bases(kb_id, name, description, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(kb_id) DO NOTHING",
            (DEFAULT_KB_ID, DEFAULT_KB_NAME,
             "Documents that were not assigned to a named knowledge base.", now, now),
        )
        return DEFAULT_KB_ID

    def create_kb(self, name: str, description: Optional[str] = None,
                  kb_id: Optional[str] = None) -> Dict[str, Any]:
        now = _now()
        kb_id = kb_id or f"kb_{os.urandom(6).hex()}"
        self._write(
            "INSERT INTO knowledge_bases(kb_id, name, description, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (kb_id, name, description, now, now),
        )
        return self.get_kb(kb_id) or {}

    def get_kb(self, kb_id: str) -> Optional[Dict[str, Any]]:
        row = self._connect().execute(
            "SELECT kb_id, name, description, created_at, updated_at "
            "FROM knowledge_bases WHERE kb_id = ?",
            (kb_id,),
        ).fetchone()
        return self._kb_row_to_dict(row) if row else None

    def list_kbs(self, limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
        rows = self._connect().execute(
            "SELECT kb_id, name, description, created_at, updated_at "
            "FROM knowledge_bases ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [self._kb_row_to_dict(row) for row in rows]

    def update_kb(self, kb_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
        sets = []
        params: List[Any] = []
        for key, value in fields.items():
            if key not in _KB_UPDATABLE:
                continue
            sets.append(f"{key} = ?")
            params.append(value)
        if not sets:
            return self.get_kb(kb_id)
        sets.append("updated_at = ?")
        params.append(_now())
        params.append(kb_id)
        self._write(f"UPDATE knowledge_bases SET {', '.join(sets)} WHERE kb_id = ?", tuple(params))
        return self.get_kb(kb_id)

    def delete_kb(self, kb_id: str) -> None:
        self._write("DELETE FROM knowledge_bases WHERE kb_id = ?", (kb_id,))

    def kb_document_count(self, kb_id: str) -> int:
        row = self._connect().execute(
            "SELECT COUNT(*) AS n FROM documents WHERE kb_id = ?", (kb_id,)
        ).fetchone()
        return int(row["n"]) if row else 0

    def kb_document_ids(self, kb_id: str) -> List[str]:
        rows = self._connect().execute(
            "SELECT doc_id FROM documents WHERE kb_id = ?", (kb_id,)
        ).fetchall()
        return [row["doc_id"] for row in rows]

    @staticmethod
    def _kb_row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "kb_id": row["kb_id"],
            "name": row["name"],
            "description": row["description"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # -- documents -------------------------------------------------------

    def create_document(self, doc_id: str, *, kb_id: Optional[str] = None,
                        filename: Optional[str] = None,
                        mime_type: Optional[str] = None,
                        size_bytes: Optional[int] = None,
                        status: str = "pending",
                        job_id: Optional[str] = None,
                        request_id: Optional[str] = None,
                        source: Optional[bytes] = None,
                        page_count: Optional[int] = None,
                        chunk_count: Optional[int] = None,
                        chunking_mode: Optional[str] = None,
                        chunking_strategy: Optional[str] = None) -> Dict[str, Any]:
        now = _now()
        self._write(
            "INSERT INTO documents(doc_id, kb_id, filename, mime_type, size_bytes, status, "
            "job_id, request_id, source, source_filename, page_count, chunk_count, "
            "chunking_mode, chunking_strategy, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(doc_id) DO UPDATE SET "
            "kb_id = excluded.kb_id, filename = excluded.filename, "
            "mime_type = excluded.mime_type, size_bytes = excluded.size_bytes, "
            "status = excluded.status, job_id = excluded.job_id, "
            "request_id = excluded.request_id, updated_at = excluded.updated_at",
            (doc_id, kb_id, filename, mime_type, size_bytes, status, job_id,
             request_id, source, filename, page_count, chunk_count,
             chunking_mode, chunking_strategy, now, now),
        )
        return self.get_document(doc_id) or {}

    def update_document(self, doc_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
        sets = []
        params: List[Any] = []
        for key, value in fields.items():
            if key not in _DOCUMENT_UPDATABLE:
                continue
            sets.append(f"{key} = ?")
            params.append(value)
        if not sets:
            return self.get_document(doc_id)
        sets.append("updated_at = ?")
        params.append(_now())
        params.append(doc_id)
        self._write(f"UPDATE documents SET {', '.join(sets)} WHERE doc_id = ?", tuple(params))
        return self.get_document(doc_id)

    def get_document(self, doc_id: str) -> Optional[Dict[str, Any]]:
        row = self._connect().execute(
            "SELECT * FROM documents WHERE doc_id = ?", (doc_id,)
        ).fetchone()
        return self._document_row_to_dict(row) if row else None

    def list_documents(self, *, kb_id: Optional[str] = None,
                       status: Optional[str] = None,
                       filename_like: Optional[str] = None,
                       limit: int = 25, offset: int = 0,
                       order: str = "created_at DESC") -> Tuple[List[Dict[str, Any]], int]:
        clauses = []
        params: List[Any] = []
        if kb_id:
            clauses.append("kb_id = ?")
            params.append(kb_id)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if filename_like:
            clauses.append("filename LIKE ?")
            params.append(f"%{filename_like}%")
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        total_row = self._connect().execute(
            f"SELECT COUNT(*) AS n FROM documents{where}", tuple(params)
        ).fetchone()
        total = int(total_row["n"]) if total_row else 0
        # The sort column is a whitelist, not a parameter — SQLite
        # cannot bind an identifier, and the value comes from a query
        # string.
        column = order if order in ("created_at", "updated_at", "filename") else "created_at"
        direction = "DESC" if "DESC" in order.upper() else "ASC"
        rows = self._connect().execute(
            f"SELECT * FROM documents{where} ORDER BY {column} {direction} LIMIT ? OFFSET ?",
            tuple(params) + (limit, offset),
        ).fetchall()
        return [self._document_row_to_dict(row) for row in rows], total

    def delete_document(self, doc_id: str) -> None:
        self._write("DELETE FROM documents WHERE doc_id = ?", (doc_id,))

    def document_source(self, doc_id: str) -> Optional[bytes]:
        """The retained source bytes, if the document has any."""
        row = self._connect().execute(
            "SELECT source FROM documents WHERE doc_id = ?", (doc_id,)
        ).fetchone()
        if not row or row["source"] is None:
            return None
        return bytes(row["source"])

    def documents_without_rows_in(self, known_doc_ids: List[str]) -> List[str]:
        """Documents the vector store knows about but the metadata does not.

        Used by the migration to find the corpus that predates the
        `documents` table.
        """
        rows = self._connect().execute("SELECT doc_id FROM documents").fetchall()
        have = {row["doc_id"] for row in rows}
        return [doc_id for doc_id in known_doc_ids if doc_id not in have]

    @staticmethod
    def _document_row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        # The source bytes are reported as a boolean, never as the
        # bytes themselves. A document listing is not a file server.
        keys = row.keys()
        return {
            "doc_id": row["doc_id"],
            "kb_id": row["kb_id"],
            "filename": row["filename"],
            "mime_type": row["mime_type"],
            "size_bytes": row["size_bytes"],
            "page_count": row["page_count"],
            "status": row["status"],
            "chunk_count": row["chunk_count"],
            "chunking_mode": row["chunking_mode"],
            "chunking_strategy": row["chunking_strategy"],
            "error": row["error"],
            "job_id": row["job_id"],
            "ingest_run_id": row["ingest_run_id"],
            "request_id": row["request_id"],
            "duration_ms": row["duration_ms"],
            "source_available": bool(row["source"]) if "source" in keys else False,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # -- request events --------------------------------------------------

    def record_event(self, *, request_id: str, stage: str, status: str,
                     started_at: float, duration_ms: Optional[float] = None,
                     operation: Optional[str] = None,
                     parent_event_id: Optional[int] = None,
                     error_type: Optional[str] = None,
                     error_message: Optional[str] = None,
                     attributes: Optional[Dict[str, Any]] = None,
                     process: Optional[str] = None) -> int:
        now = _now()
        payload = json.dumps(attributes, ensure_ascii=False, default=str) if attributes else None
        with self._lock:
            conn = self._connect()
            cursor = conn.execute(
                "INSERT INTO request_events(request_id, parent_event_id, stage, operation, "
                "status, started_at, duration_ms, error_type, error_message, attributes, "
                "process, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (request_id, parent_event_id, stage, operation, status, started_at,
                 duration_ms, error_type, error_message, payload, process, now),
            )
            conn.commit()
            return int(cursor.lastrowid or 0)

    def list_events(self, *, request_id: Optional[str] = None,
                    stage: Optional[str] = None,
                    status: Optional[str] = None,
                    since: Optional[float] = None,
                    until: Optional[float] = None,
                    limit: int = 50, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        clauses = []
        params: List[Any] = []
        if request_id:
            clauses.append("request_id = ?")
            params.append(request_id)
        if stage:
            clauses.append("stage = ?")
            params.append(stage)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if since is not None:
            clauses.append("created_at >= ?")
            params.append(since)
        if until is not None:
            clauses.append("created_at <= ?")
            params.append(until)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        total_row = self._connect().execute(
            f"SELECT COUNT(*) AS n FROM request_events{where}", tuple(params)
        ).fetchone()
        total = int(total_row["n"]) if total_row else 0
        rows = self._connect().execute(
            f"SELECT * FROM request_events{where} "
            f"ORDER BY created_at DESC, event_id DESC LIMIT ? OFFSET ?",
            tuple(params) + (limit, offset),
        ).fetchall()
        return [self._event_row_to_dict(row) for row in rows], total

    def get_event(self, event_id: int) -> Optional[Dict[str, Any]]:
        row = self._connect().execute(
            "SELECT * FROM request_events WHERE event_id = ?", (event_id,)
        ).fetchone()
        return self._event_row_to_dict(row) if row else None

    def events_for_request(self, request_id: str) -> List[Dict[str, Any]]:
        rows = self._connect().execute(
            "SELECT * FROM request_events WHERE request_id = ? ORDER BY started_at, event_id",
            (request_id,),
        ).fetchall()
        return [self._event_row_to_dict(row) for row in rows]

    def prune_events(self, older_than_seconds: float) -> int:
        cutoff = _now() - older_than_seconds
        with self._lock:
            conn = self._connect()
            cursor = conn.execute("DELETE FROM request_events WHERE created_at < ?", (cutoff,))
            conn.commit()
            return int(cursor.rowcount or 0)

    @staticmethod
    def _event_row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        attributes = None
        raw = row["attributes"]
        if raw:
            try:
                attributes = json.loads(raw)
            except (ValueError, TypeError):
                attributes = None
        return {
            "event_id": row["event_id"],
            "request_id": row["request_id"],
            "parent_event_id": row["parent_event_id"],
            "stage": row["stage"],
            "operation": row["operation"],
            "status": row["status"],
            "started_at": row["started_at"],
            "duration_ms": row["duration_ms"],
            "error_type": row["error_type"],
            "error_message": row["error_message"],
            "attributes": attributes,
            "process": row["process"],
            "created_at": row["created_at"],
        }

    # -- telemetry counters ------------------------------------------------

    def bump_counter(self, name: str, amount: int = 1) -> None:
        """Add to a named counter.

        The counters exist so that incomplete telemetry is *visible*.
        A writer that silently drops spans produces traces that look
        complete and are not; a counter that says so is the difference
        between "this pipeline was slow" and "we lost the record of
        what the pipeline did".
        """
        self._write(
            "INSERT INTO telemetry_counters(name, value) VALUES (?, ?) "
            "ON CONFLICT(name) DO UPDATE SET value = value + excluded.value",
            (name, amount),
        )

    def get_counters(self) -> Dict[str, int]:
        rows = self._connect().execute(
            "SELECT name, value FROM telemetry_counters"
        ).fetchall()
        return {row["name"]: int(row["value"]) for row in rows}

    def set_counter(self, name: str, value: int) -> None:
        """Set a counter to an absolute value.

        The counters are absolute rather than deltas because they are
        written from a writer thread that may die between two
        increments: a delta that is lost takes the count with it, and
        a count that goes backwards is worse than one that is stale.
        """
        self._write(
            "INSERT INTO telemetry_counters(name, value) VALUES (?, ?) "
            "ON CONFLICT(name) DO UPDATE SET value = excluded.value",
            (name, int(value)),
        )

    # -- lifecycle ----------------------------------------------------------

    def close(self) -> None:
        """Close this thread's connection.

        A thread that has used the store holds its own connection, and
        only that thread can close it — so this closes the caller's and
        leaves the others to be reclaimed when their threads end.
        """
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            finally:
                self._local.conn = None
