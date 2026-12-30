"""
trovell/keys.py
Managed API keys, alongside the legacy `API_KEY` env var.

The product has always had exactly one key: the `API_KEY` environment
variable, compared with `hmac.compare_digest`. That keeps working
exactly as it did — an operator with the env var is the operator, and
an empty env var still means "no authentication", which is the
documented development posture.

Managed keys exist for the case where one deployment needs more than
one credential: a dashboard session, a CI job, a colleague. They are
stored as hashes. The plaintext is returned exactly once, at creation,
and cannot be recovered afterwards — a key list is a list of
prefixes, not of secrets.

The table lives in the metadata file so the dashboard can read it
without opening a second database, and so the two are deleted
together when a deployment is torn down.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

# The prefix every managed key carries. It makes a leaked key
# identifiable in a log, and it gives the list a column worth showing:
# the first few characters, and nothing else.
KEY_PREFIX = "tvk_"
_KEY_BYTES = 16
# The scopes a key can hold. `admin` is what key management itself
# requires, so a deployment can hand the dashboard a `read` key and
# keep the ability to mint keys to itself.
SCOPES = ("read", "write", "admin")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS api_keys (
    key_id       TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    key_hash     TEXT NOT NULL,
    prefix       TEXT NOT NULL,
    scopes       TEXT NOT NULL,
    created_at   REAL NOT NULL,
    last_used_at REAL,
    revoked_at   REAL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_api_keys_hash ON api_keys(key_hash);
CREATE INDEX IF NOT EXISTS idx_api_keys_prefix ON api_keys(prefix);
"""

# Columns added after the first release.
_MIGRATED_COLUMNS = (
    ("last_used_at", "REAL"),
    ("revoked_at", "REAL"),
)


def hash_key(token: str) -> str:
    """The stored form of a key.

    A plain SHA-256, not a password hash: the key is a high-entropy
    random string, not a human-chosen secret, so there is nothing for
    a slow KDF to slow down — and the lookup is by exact hash on an
    indexed column.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class KeyStore:
    """The managed API keys."""

    def __init__(self, db_path: str = "trovell_meta.db") -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        # One connection per thread, as in `meta_store` and
        # `local_store`: a single sqlite3 connection shared between
        # threads is not safe, and this store is read from request
        # threads while the telemetry writer is writing.
        self._local = threading.local()
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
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
        try:
            have = {row["name"] for row in conn.execute("PRAGMA table_info(api_keys)")}
        except sqlite3.Error:
            return
        for name, decl in _MIGRATED_COLUMNS:
            if name in have:
                continue
            try:
                conn.execute(f"ALTER TABLE api_keys ADD COLUMN {name} {decl}")
            except sqlite3.Error:
                pass

    # -- CRUD -----------------------------------------------------------

    def create_key(self, name: str, scopes: Optional[List[str]] = None) -> Tuple[Dict[str, Any], str]:
        """Mint a key.

        Returns `(record, plaintext)`. The plaintext is in the
        response and nowhere else — it is not stored, and it cannot be
        looked up afterwards.
        """
        plaintext = KEY_PREFIX + secrets.token_hex(_KEY_BYTES)
        key_id = "key_" + secrets.token_hex(8)
        granted = list(scopes) if scopes else ["read", "write"]
        now = time.time()
        with self._lock:
            conn = self._connect()
            conn.execute(
                "INSERT INTO api_keys(key_id, name, key_hash, prefix, scopes, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (key_id, name, hash_key(plaintext), plaintext[:12],
                 ",".join(granted), now),
            )
            conn.commit()
        record = self.get_key(key_id) or {}
        return record, plaintext

    def list_keys(self) -> List[Dict[str, Any]]:
        """Every key's metadata. Never the secret."""
        rows = self._connect().execute(
            "SELECT key_id, name, prefix, scopes, created_at, last_used_at, revoked_at "
            "FROM api_keys ORDER BY created_at DESC"
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def get_key(self, key_id: str) -> Optional[Dict[str, Any]]:
        row = self._connect().execute(
            "SELECT key_id, name, prefix, scopes, created_at, last_used_at, revoked_at "
            "FROM api_keys WHERE key_id = ?",
            (key_id,),
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def revoke_key(self, key_id: str) -> Optional[Dict[str, Any]]:
        """Revoke a key.

        The row is kept, not deleted: a revoked key has to stay
        visible, or "who revoked this and when" has no answer.
        """
        with self._lock:
            conn = self._connect()
            conn.execute(
                "UPDATE api_keys SET revoked_at = ? WHERE key_id = ? AND revoked_at IS NULL",
                (time.time(), key_id),
            )
            conn.commit()
        return self.get_key(key_id)

    def verify(self, token: str) -> Optional[Dict[str, Any]]:
        """Resolve a bearer token to its key record.

        Returns None for an unknown, malformed or revoked token. The
        lookup is by exact hash on an indexed column, so there is
        nothing to compare in constant time — the timing of a hash
        lookup leaks nothing about the hash.
        """
        if not token:
            return None
        row = self._connect().execute(
            "SELECT key_id, name, prefix, scopes, created_at, last_used_at, revoked_at "
            "FROM api_keys WHERE key_hash = ?",
            (hash_key(token),),
        ).fetchone()
        if row is None:
            return None
        if row["revoked_at"] is not None:
            return None
        try:
            with self._lock:
                conn = self._connect()
                conn.execute(
                    "UPDATE api_keys SET last_used_at = ? WHERE key_id = ?",
                    (time.time(), row["key_id"]),
                )
                conn.commit()
        except sqlite3.Error:
            # Failing to record the use is not a reason to reject the
            # key.
            pass
        return self._row_to_dict(row)

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "key_id": row["key_id"],
            "name": row["name"],
            "prefix": row["prefix"],
            "scopes": [s for s in (row["scopes"] or "").split(",") if s],
            "created_at": row["created_at"],
            "last_used_at": row["last_used_at"],
            "revoked_at": row["revoked_at"],
            "revoked": row["revoked_at"] is not None,
        }

    def close(self) -> None:
        """Close this thread's connection."""
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            finally:
                self._local.conn = None


def constant_time_equals(a: str, b: str) -> bool:
    """Compare two secrets without leaking their length through timing."""
    return hmac.compare_digest(a, b)
