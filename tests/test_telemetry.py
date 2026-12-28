"""
The telemetry: what it records, and what it says when it cannot.

The point of the observability view is to show what the pipeline
actually did. That makes two failure modes worth testing:

  * a *failed* stage must still be recorded, with its error — a
    failed stage is the one you most want to see;
  * a stage that could not be *written* must be counted, so the
    trace is labelled incomplete rather than presented as if it were
    whole.
"""

from __future__ import annotations

import time

import pytest

from trovell.telemetry import (
    STAGE_EMBED,
    STAGE_PARSE,
    EventWriter,
    current_request_id,
    new_request_id,
    reset_request_id,
    set_request_id,
    set_writer,
    span,
)


@pytest.fixture(autouse=True)
def _no_writer():
    """No writer between tests, so nothing leaks across them."""
    set_writer(None)
    yield
    set_writer(None)


class _Capture:
    """A writer that keeps the spans in memory."""

    def __init__(self):
        self.spans = []

    def submit(self, record):
        self.spans.append(record)


class TestSpan:
    def test_a_span_records_its_duration(self):
        capture = _Capture()
        set_writer(capture)
        with span(STAGE_PARSE, filename="a.pdf"):
            time.sleep(0.01)
        assert len(capture.spans) == 1
        assert capture.spans[0].stage == STAGE_PARSE
        assert capture.spans[0].duration_ms >= 5
        assert capture.spans[0].status == "ok"

    def test_a_span_records_its_attributes(self):
        capture = _Capture()
        set_writer(capture)
        with span(STAGE_PARSE, filename="a.pdf"):
            pass
        assert capture.spans[0].attributes["filename"] == "a.pdf"

    def test_a_failed_span_is_recorded_with_its_error(self):
        """A failed stage is the one you most want to see."""
        capture = _Capture()
        set_writer(capture)
        with pytest.raises(ValueError):
            with span(STAGE_EMBED):
                raise ValueError("the embedding endpoint refused the batch")
        assert len(capture.spans) == 1
        record = capture.spans[0]
        assert record.status == "error"
        assert record.error_type == "ValueError"
        assert "refused" in record.error_message

    def test_a_failed_span_still_has_a_duration(self):
        capture = _Capture()
        set_writer(capture)
        with pytest.raises(ValueError):
            with span(STAGE_EMBED):
                raise ValueError("boom")
        assert capture.spans[0].duration_ms is not None

    def test_the_error_message_is_redacted(self):
        """A host or a path in an exception must not reach the table."""
        capture = _Capture()
        set_writer(capture)
        with pytest.raises(ValueError):
            with span(STAGE_EMBED):
                raise ValueError("could not reach http://secret-host:11434/v1 at /etc/passwd")
        message = capture.spans[0].error_message
        assert "secret-host" not in message
        assert "/etc/passwd" not in message

    def test_a_span_with_no_writer_still_works(self):
        """Telemetry being off must not change the call sites."""
        with span(STAGE_PARSE):
            pass

    def test_the_span_carries_the_request_id(self):
        capture = _Capture()
        set_writer(capture)
        token = set_request_id("req-123")
        try:
            with span(STAGE_PARSE):
                pass
        finally:
            reset_request_id(token)
        assert capture.spans[0].request_id == "req-123"


class TestRequestId:
    def test_the_request_id_is_readable_inside_the_span(self):
        token = set_request_id("req-abc")
        try:
            assert current_request_id() == "req-abc"
        finally:
            reset_request_id(token)

    def test_the_request_id_is_restored_afterwards(self):
        token = set_request_id("req-abc")
        reset_request_id(token)
        assert current_request_id() is None

    def test_two_request_ids_are_different(self):
        assert new_request_id() != new_request_id()


class TestEventWriter:
    def test_a_span_is_written_to_the_store(self, tmp_path):
        from trovell.meta_store import MetaStore

        meta = MetaStore(db_path=str(tmp_path / "meta.db"))
        writer = EventWriter(meta)
        writer.start()
        set_writer(writer)
        try:
            with span(STAGE_PARSE, filename="a.pdf"):
                pass
            writer.flush(timeout=2.0)
        finally:
            writer.close()
            set_writer(None)

        events, total = meta.list_events(limit=10)
        assert total == 1
        assert events[0]["stage"] == STAGE_PARSE

    def test_a_full_queue_drops_the_span_and_counts_it(self, tmp_path):
        """Dropping telemetry is better than blocking a search.

        But dropping it silently would produce a trace that looks
        complete and is not, so the drop is counted.
        """
        from trovell.meta_store import MetaStore

        meta = MetaStore(db_path=str(tmp_path / "meta.db"))
        writer = EventWriter(meta, max_queue=1)
        set_writer(writer)
        # No `start()`, so nothing drains the queue.
        for _ in range(5):
            with span(STAGE_PARSE):
                pass
        assert writer.dropped >= 1, "the dropped spans were not counted"

    def test_a_failed_write_is_counted(self, tmp_path):
        """A hole in the trace has to be visible."""
        from trovell.meta_store import MetaStore


        class _BrokenStore(MetaStore):
            def record_event(self, **kwargs):
                raise RuntimeError("the database is gone")

        broken = _BrokenStore(db_path=str(tmp_path / "meta.db"))
        writer = EventWriter(broken)
        writer.start()
        set_writer(writer)
        try:
            with span(STAGE_PARSE):
                pass
            writer.flush(timeout=2.0)
        finally:
            writer.close()
            set_writer(None)
        assert writer.write_failures >= 1

    def test_the_counters_survive_a_restart(self, tmp_path):
        """The number the dashboard shows has to outlive the process."""
        from trovell.meta_store import MetaStore

        path = str(tmp_path / "meta.db")
        meta = MetaStore(db_path=path)
        writer = EventWriter(meta)
        writer.start()
        set_writer(writer)
        try:
            with span(STAGE_PARSE):
                pass
            writer.flush(timeout=2.0)
        finally:
            writer.close()
            set_writer(None)

        reopened = MetaStore(db_path=path)
        counters = reopened.get_counters()
        assert counters.get("recorded_events", 0) >= 1
