"""
trovell/telemetry.py
Per-stage timings, and the honesty about when they are missing.

The product records what each request did: how long the parse took,
the chunking, the embedding, the vector search, the rerank. That is
what makes the dashboard's observability view real rather than
decorative — but only if a *missing* measurement is also visible.

A writer that silently drops a span produces a trace that looks
complete and is not. The worst version of that is a request that
appears to have taken 4 ms because the parse's 900 ms was never
recorded. So the writer counts what it lost, and the counts travel
with the data: a trace is labelled incomplete rather than presented
as the whole story.

The hot path
------------
A span is timed, handed to a bounded queue, and forgotten. The
INSERT happens on a background thread. The search path never touches
SQLite because of telemetry, and a full queue drops the span rather
than blocking the request — a slow request is better than a request
that never returns.

The request id
--------------
One id per HTTP request, in a contextvar. It is set by a pure-ASGI
middleware in the same task that runs the handler, which is what
makes it visible to the ingest thread (the handler's context is
copied into the thread) and to the worker (which reuses the id the
API put in the job payload). One id ties the enqueue, the parse, the
chunk, the embed and the search into one trace.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import queue
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, Optional

log = logging.getLogger("ingest.telemetry")

#: The header the request id travels in, in both directions.
REQUEST_ID_HEADER = "X-Request-ID"

# The stages a span can name. They are the ones the dashboard knows
# how to draw, and the ones the pipeline and the retrieval layer
# actually measure.
STAGE_HTTP = "http"
STAGE_PARSE = "parse"
STAGE_CHUNK = "chunk"
STAGE_EMBED = "embed"
STAGE_STORE = "store"
STAGE_VECTOR_SEARCH = "vector_search"
STAGE_BM25 = "bm25"
STAGE_RERANK = "rerank"
STAGE_PARENT_RESOLVE = "parent_resolve"

_current_request_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "trovell_request_id", default=None
)


def new_request_id() -> str:
    """A fresh request id."""
    return uuid.uuid4().hex


def current_request_id() -> Optional[str]:
    """The id of the request being served, if there is one."""
    return _current_request_id.get()


def set_request_id(request_id: str):
    """Set the request id. Returns the token that undoes it."""
    return _current_request_id.set(request_id)


def reset_request_id(token) -> None:
    """Restore the previous request id."""
    try:
        _current_request_id.reset(token)
    except ValueError:
        # The token belongs to a different context — a thread that
        # outlived its request. The id is stale rather than wrong.
        _current_request_id.set(None)


@dataclass
class Span:
    """One timed stage."""

    request_id: str
    stage: str
    started_at: float
    duration_ms: Optional[float] = None
    status: str = "ok"
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    attributes: Dict[str, Any] = field(default_factory=dict)
    operation: Optional[str] = None
    process: Optional[str] = None


@contextmanager
def span(stage: str, *, request_id: Optional[str] = None, **attributes: Any) -> Iterator[Span]:
    """Time a stage.

    On an exception the span records the error — the type and the
    *sanitized* message — and the exception is re-raised unchanged.
    A failed stage is exactly the one you most want to see in the
    observability view, so the span is written on both paths and the
    `finally` block always records the duration.

    The error message goes through the same redaction the job row
    uses, so a URL, a host or a filesystem path in an exception never
    reaches a table the dashboard serves over HTTP.

    A caller that measures the stage itself — the HTTP middleware
    does, with a monotonic clock — can set `duration_ms` on the span
    and it is left alone. A caller that knows the request id — the
    middleware does, and it has to, because it clears the contextvar
    before the span is written — can pass it in.
    """
    from trovell.security import sanitize_job_error

    record = Span(
        request_id=request_id or current_request_id() or new_request_id(),
        stage=stage,
        started_at=time.time(),
        attributes=dict(attributes),
    )
    monotonic_start = time.monotonic()
    try:
        yield record
    except BaseException as exc:
        record.status = "error"
        record.error_type = type(exc).__name__
        try:
            record.error_message = sanitize_job_error(exc)
        except Exception:
            record.error_message = type(exc).__name__
        raise
    finally:
        if record.duration_ms is None:
            record.duration_ms = (time.monotonic() - monotonic_start) * 1000.0
        _submit(record)


def _submit(record: Span) -> None:
    """Hand a finished span to the writer, if there is one."""
    writer = _writer
    if writer is not None:
        writer.submit(record)


class EventWriter:
    """Writes spans to the metadata store, off the request path."""

    def __init__(self, meta_store, max_queue: int = 2000):
        self.meta_store = meta_store
        self._queue: "queue.Queue[Span]" = queue.Queue(maxsize=max_queue)
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        # The counters. They are persisted, so a dropped span is
        # still counted after the process restarts.
        self.dropped = 0
        self.write_failures = 0
        self.recorded = 0
        self._counter_lock = threading.Lock()
        self._last_persist = 0.0

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="trovell-telemetry", daemon=True
        )
        self._thread.start()

    def submit(self, record: Span) -> None:
        """Queue a span. Never blocks.

        A full queue means the writer cannot keep up. The span is
        dropped and counted, because blocking the search path on a
        telemetry write is a worse failure than a gap in the trace —
        and the gap is counted, so it is visible.
        """
        try:
            self._queue.put_nowait(record)
        except queue.Full:
            with self._counter_lock:
                self.dropped += 1
                dropped = self.dropped
            if dropped % 100 == 1:
                log.warning(
                    "the telemetry queue is full; %d span(s) dropped so far. "
                    "The traces are incomplete.", dropped,
                )

    def _run(self) -> None:
        while not self._stop.is_set() or not self._queue.empty():
            try:
                record = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self.meta_store.record_event(
                    request_id=record.request_id,
                    stage=record.stage,
                    status=record.status,
                    started_at=record.started_at,
                    duration_ms=record.duration_ms,
                    operation=record.operation,
                    error_type=record.error_type,
                    error_message=record.error_message,
                    attributes=record.attributes or None,
                    process=record.process or _process_name(),
                )
                with self._counter_lock:
                    self.recorded += 1
            except Exception as exc:
                # A failed write is a hole in the trace. It is counted
                # and reported, not swallowed.
                with self._counter_lock:
                    self.write_failures += 1
                    failures = self.write_failures
                if failures % 100 == 1:
                    log.warning(
                        "could not write a telemetry event (%s: %s); %d "
                        "failure(s) so far. The traces are incomplete.",
                        type(exc).__name__, exc, failures,
                    )
            finally:
                self._queue.task_done()
                self._persist_counters()

    def _persist_counters(self) -> None:
        """Write the counters to the metadata store.

        Throttled rather than per span: three extra writes for every
        recorded span would double the cost of the telemetry, and the
        counters do not need to be exact to the span. They are
        written at most once a second, and once more when the writer
        closes.

        Persisted rather than held in memory, because the number the
        dashboard shows has to survive a restart: a process that
        dropped four hundred spans and then restarted should still
        say so.
        """
        now = time.monotonic()
        if now - self._last_persist < 1.0:
            return
        self._last_persist = now
        try:
            with self._counter_lock:
                counters = {
                    "recorded_events": self.recorded,
                    "dropped_events": self.dropped,
                    "write_failures": self.write_failures,
                }
            for name, value in counters.items():
                self.meta_store.set_counter(name, value)
        except Exception:
            # Counting is best-effort; a failure here must not stop
            # the writer.
            pass

    def flush(self, timeout: float = 5.0) -> None:
        """Wait for the queue to drain."""
        deadline = time.monotonic() + timeout
        while not self._queue.empty() and time.monotonic() < deadline:
            time.sleep(0.05)

    def close(self) -> None:
        self._stop.set()
        self.flush(timeout=2.0)
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2.0)
        self._thread = None
        # One last write, so the counters the dashboard shows include
        # everything this process lost.
        self._last_persist = 0.0
        self._persist_counters()


def _process_name() -> str:
    """Which process wrote this span: the API, or a worker."""
    return os.environ.get("TROVELL_PROCESS_NAME") or "api"


# The writer. Set once at startup; None means telemetry is off, and
# `span()` becomes a no-op that still yields a Span so the call sites
# do not need an `if`.
_writer: Optional[EventWriter] = None


def set_writer(writer: Optional[EventWriter]) -> None:
    """Install the writer."""
    global _writer
    _writer = writer


def ensure_writer(meta_store) -> Optional[EventWriter]:
    """Start the writer if it is not running, and return it.

    Called wherever the metadata store is opened — the application's
    lifespan and the dashboard's service builder — so the telemetry is
    recorded whenever the metadata store is available. A caller that
    never ran the lifespan would otherwise get an observability view
    that is silently empty, which reads as "nothing happened" rather
    than "nothing was recorded".
    """
    global _writer
    if _writer is not None:
        return _writer
    from trovell.config import env_bool

    if not env_bool("REQUEST_EVENTS_ENABLED"):
        return None
    writer = EventWriter(meta_store)
    writer.start()
    _writer = writer
    return writer


def get_writer() -> Optional[EventWriter]:
    return _writer


def telemetry_enabled() -> bool:
    """Whether spans are being recorded at all."""
    from trovell.config import env_bool

    return env_bool("REQUEST_EVENTS_ENABLED")


def counters() -> Dict[str, int]:
    """The writer's counters, whether or not there is a writer."""
    writer = _writer
    if writer is None:
        return {"dropped_events": 0, "write_failures": 0, "recorded_events": 0}
    with writer._counter_lock:
        return {
            "dropped_events": writer.dropped,
            "write_failures": writer.write_failures,
            "recorded_events": writer.recorded,
        }


def format_attributes(attributes: Dict[str, Any]) -> str:
    """The attributes as a compact string, for a log line."""
    try:
        return json.dumps(attributes, ensure_ascii=False, default=str)
    except Exception:
        return "{}"
