"""
The metadata store, under concurrency.

The store is read by the request threads and written by the telemetry
writer — a background thread that flushes spans while the server is
answering requests. Both go through one `MetaStore`, so the store has
to be safe when they overlap.

It was not. The store held a single `sqlite3.Connection` and shared it
across threads with `check_same_thread=False`, which removes
sqlite3's thread check but nothing else: a connection is still one
statement at a time, and a statement in flight can be reset by
another thread's use of the same connection. The symptom is

    sqlite3.InterfaceError: bad parameter or other API misuse

and it is intermittent — it shows up on a busy server and nowhere
else, which is the hardest kind of bug to catch.

The fix is one connection per thread. WAL is what makes that cheap: a
reader does not block the writer, and the writer does not block the
readers.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from trovell.meta_store import MetaStore


@pytest.fixture
def store(tmp_path: Path) -> MetaStore:
    return MetaStore(db_path=str(tmp_path / "meta.db"))


class TestConcurrentReadsAndWrites:
    def test_a_reader_and_the_telemetry_writer_do_not_collide(self, store):
        """Reads and writes at the same time, many times over.

        The writer is the telemetry thread's job: it records a span
        while the request thread reads the corpus back. Both go
        through the same store, on the same file.
        """
        stop = threading.Event()
        errors: list[BaseException] = []

        def writer() -> None:
            try:
                while not stop.is_set():
                    store.record_event(
                        request_id="req-1",
                        stage="http",
                        status="ok",
                        started_at=time.time(),
                        duration_ms=1.0,
                        operation="POST /search",
                    )
            except BaseException as exc:  # noqa: BLE001 — the test wants it
                errors.append(exc)
                raise

        thread = threading.Thread(target=writer, daemon=True)
        thread.start()
        try:
            for _ in range(300):
                store.list_documents()
                store.list_kbs()
                store.get_kb("default")
                store.list_events(limit=10)
        finally:
            stop.set()
            thread.join(timeout=5)

        assert not errors, (
            f"reading the store while the writer wrote to it raised "
            f"{errors[0]!r}. A shared sqlite3 connection lets one thread's "
            "statement be reset by another's."
        )

    def test_two_writers_at_once_do_not_collide(self, store):
        """Two writers, as the API and the worker would be.

        The API records an event and the worker records one too, and
        they are separate processes sharing one file. In-process, two
        threads doing the same thing is the same hazard.
        """
        errors: list[BaseException] = []

        def write(tag: str) -> None:
            try:
                for index in range(100):
                    store.record_event(
                        request_id=f"req-{tag}",
                        stage="http",
                        status="ok",
                        started_at=time.time(),
                        duration_ms=float(index),
                        operation="POST /ingest",
                    )
            except BaseException as exc:  # noqa: BLE001 — the test wants it
                errors.append(exc)

        threads = [threading.Thread(target=write, args=(tag,)) for tag in ("a", "b")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        assert not errors, f"two writers raised {errors[0]!r}"
        rows, total = store.list_events(limit=500)
        assert len(rows) == 200
        assert total == 200

    def test_every_thread_gets_its_own_connection(self, store):
        """The connections are per thread, not per process.

        This is the property the fix rests on: two threads must not
        be handed the same connection, or the collision is still there.
        """
        seen: list[int] = []

        def grab() -> None:
            seen.append(id(store._connect()))

        threads = [threading.Thread(target=grab) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        assert len(set(seen)) == len(seen), (
            "two threads were handed the same connection — the fix is "
            "not in place"
        )

    def test_a_closed_store_reopens(self, store):
        """Closing is per thread now, so the next use has to work."""
        store.record_event(
            request_id="req-1",
            stage="http",
            status="ok",
            started_at=time.time(),
            duration_ms=1.0,
        )
        store.close()

        # The thread's connection was closed; the next call opens a
        # fresh one rather than failing on a closed handle.
        assert store.list_events(limit=1)[0] is not None


class TestTheKeyStoreIsAlsoThreadSafe:
    """The key store has the same shape as the metadata store, and the
    same hazard: it is read from request threads and written from
    request threads, and it shared one connection across them."""

    def test_two_threads_never_share_a_connection(self, tmp_path: Path):
        from trovell.keys import KeyStore

        store = KeyStore(db_path=str(tmp_path / "keys.db"))
        seen: list[int] = []

        def grab() -> None:
            seen.append(id(store._connect()))

        threads = [threading.Thread(target=grab) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        assert len(set(seen)) == len(seen), (
            "two threads were handed the same connection — the fix is "
            "not in place"
        )

    def test_a_key_can_be_minted_while_another_is_read(self, tmp_path: Path):
        from trovell.keys import KeyStore

        store = KeyStore(db_path=str(tmp_path / "keys.db"))
        record, token = store.create_key("first")
        errors: list[BaseException] = []

        def writer() -> None:
            try:
                for index in range(50):
                    store.create_key(f"key-{index}")
            except BaseException as exc:  # noqa: BLE001 — the test wants it
                errors.append(exc)

        thread = threading.Thread(target=writer)
        thread.start()
        try:
            for _ in range(50):
                store.list_keys()
                assert store.get_key(record["key_id"]) is not None
                assert store.verify(token) is not None
        finally:
            thread.join(timeout=10)

        assert not errors, f"reading the key store while writing raised {errors[0]!r}"
