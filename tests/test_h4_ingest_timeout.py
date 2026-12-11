"""
test_h4_ingest_timeout.py

Regression tests for audit H4: "No request timeout on the ingest path;
a client can hang indefinitely, and SIGTERM shutdown hangs with it."

The three halves of H4, and what each test pins:

* the inline /ingest path answers a client that waits for ever — with
  a 504 once INGEST_TIMEOUT_SECONDS has passed;
* the deadline does not swallow the ordinary failures of an ingest, and
  does not confuse an inner timeout (a socket timeout from the
  embedder, say) with the request deadline;
* a client that has been given up on does not leave the server unable
  to serve the next one;
* the worker's per-job watchdog is armed by default;
* `trovell serve` gives uvicorn a bounded graceful-shutdown window,
  so a SIGTERM does not wait on whatever the server is doing.

Run:  pytest tests/test_h4_ingest_timeout.py -v
"""

from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from trovell.job_store import JobStore
from trovell.universal_parser import ParsedElement

PDF = (b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\nxref\n0 1\n"
       b"0000000000 65535 f\ntrailer\n<<>>\nstartxref\n9\n%%EOF")


@pytest.fixture
def app_with_mocks(monkeypatch):
    """The app with the parser, embedder, store and job store stubbed.

    Same shape as the fixture in test_phase1b.py: the module-level
    singletons are what the handlers talk to.
    """
    import trovell.main as main
    from trovell.main import app

    fake_parser = MagicMock()
    fake_parser.parse.return_value = [
        ParsedElement(type="paragraph", text="A paragraph of text.", page=1),
    ]
    fake_embedder = MagicMock()
    fake_embedder.embed.return_value = [[0.0] * 8]
    fake_embedder.health.return_value = True
    fake_db = MagicMock()
    fake_db.health.return_value = True
    fake_db.ensure_collection.return_value = None
    fake_db.upsert.return_value = None

    monkeypatch.setattr(main, "parser", fake_parser)
    monkeypatch.setattr(main, "embedder", fake_embedder)
    monkeypatch.setattr(main, "db", fake_db)
    monkeypatch.setattr(main, "job_store", JobStore(db_path=":memory:"))

    return app


@pytest.fixture
def ingest_timeout(monkeypatch):
    """A deadline short enough to keep the test quick.

    `raising=False`: on the code this test guards, the attribute does
    not exist at all, and the test has to run — and fail — rather than
    error out in the fixture.
    """
    monkeypatch.setattr("trovell.main.INGEST_TIMEOUT_SECONDS", 1.0, raising=False)
    return 1.0


@pytest.fixture
def release_hung_ingest():
    """Let a hung ingest finish, so its thread does not outlive the test.

    A timed-out ingest cannot be preempted — Python has no way to kill
    a thread — so the test that provokes one has to end it. The
    fixture yields the event the hung ingest is waiting on and sets it
    on teardown.
    """
    event = threading.Event()
    yield event
    event.set()


def _post(client) -> "object":
    return client.post("/ingest", files=[("files", ("a.pdf", PDF, "application/pdf"))])


# ---------------------------------------------------------------------------
# The deadline
# ---------------------------------------------------------------------------

def test_an_ingest_that_never_finishes_is_answered_with_504(
    app_with_mocks, ingest_timeout, release_hung_ingest, monkeypatch
):
    """The defect: the client held the request open for ever.

    The ingest never finishes; the request must still be answered, and
    answered with 504 — the deadline passed.
    """
    import trovell.main as main

    def never_finishes(*args, **kwargs):
        release_hung_ingest.wait(30)

    monkeypatch.setattr(main, "run_ingestion", never_finishes)

    client = TestClient(app_with_mocks)
    started = time.monotonic()
    res = _post(client)
    elapsed = time.monotonic() - started

    assert res.status_code == 504, res.text
    assert "INGEST_TIMEOUT_SECONDS" in res.text
    # It answered rather than hung: the deadline is what released it.
    assert elapsed < ingest_timeout + 10


def test_an_ingest_that_finishes_in_time_is_answered_with_200(
    app_with_mocks, ingest_timeout, monkeypatch
):
    """The deadline must not change the ordinary case."""
    import trovell.main as main

    def finishes(*args, **kwargs):
        return None

    monkeypatch.setattr(main, "run_ingestion", finishes)

    client = TestClient(app_with_mocks)
    res = _post(client)

    assert res.status_code == 200, res.text
    assert res.json()["jobs"][0]["job_id"]


def test_a_failing_ingest_keeps_its_own_status(
    app_with_mocks, ingest_timeout, monkeypatch
):
    """The deadline must not swallow an ordinary failure.

    A broken document is a 422, and a broken dependency is a 503; the
    deadline is not a reason to answer either of them differently.
    """
    import trovell.main as main

    def unparseable(*args, **kwargs):
        raise ValueError("No content parsed.")

    monkeypatch.setattr(main, "run_ingestion", unparseable)

    client = TestClient(app_with_mocks)
    res = _post(client)

    assert res.status_code == 422, res.text


def test_an_inner_timeout_is_not_reported_as_the_request_deadline(
    app_with_mocks, ingest_timeout, monkeypatch
):
    """A timeout inside the ingest is the ingest's failure, not the
    deadline's.

    The embedder's socket timeout surfaces as a TimeoutError. It must
    not be answered with the deadline's 504, which says something quite
    different ("you waited too long") about a different fault.
    """
    import trovell.main as main

    def times_out(*args, **kwargs):
        raise TimeoutError("the embedder did not answer")

    monkeypatch.setattr(main, "run_ingestion", times_out)

    client = TestClient(app_with_mocks)
    res = _post(client)

    assert res.status_code == 500, res.text
    assert "INGEST_TIMEOUT_SECONDS" not in res.text


# ---------------------------------------------------------------------------
# What a timeout leaves behind
# ---------------------------------------------------------------------------

def test_a_timed_out_ingest_does_not_stop_the_next_one(
    app_with_mocks, ingest_timeout, release_hung_ingest, monkeypatch
):
    """The server is still able to serve after a 504.

    The hung ingest keeps its concurrency slot — it is still running —
    but the pool has room for the others, and the next client is
    answered normally rather than queued behind a request that will
    never end.
    """
    import trovell.main as main

    def never_finishes(*args, **kwargs):
        release_hung_ingest.wait(30)

    def finishes(*args, **kwargs):
        return None

    monkeypatch.setattr(main, "run_ingestion", never_finishes)
    client = TestClient(app_with_mocks)
    first = _post(client)
    assert first.status_code == 504, first.text

    monkeypatch.setattr(main, "run_ingestion", finishes)
    second = _post(client)
    assert second.status_code == 200, second.text


# ---------------------------------------------------------------------------
# The worker and the shutdown
# ---------------------------------------------------------------------------

def test_the_workers_per_job_watchdog_is_armed_by_default():
    """WORKER_JOB_TIMEOUT defaulted to 0, which disabled the watchdog:
    one document that never finished wedged a worker for ever."""
    from trovell.config import DEFAULTS, env_float

    assert float(DEFAULTS["WORKER_JOB_TIMEOUT"]) > 0
    # The worker reads exactly this.
    assert env_float("WORKER_JOB_TIMEOUT") > 0


def test_serve_gives_uvicorn_a_bounded_graceful_shutdown(monkeypatch):
    """`uvicorn.run` had no timeout_graceful_shutdown, so a SIGTERM
    waited on the in-flight requests for ever."""
    import uvicorn

    import trovell.cli as cli

    captured = {}

    def fake_run(app, **kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(uvicorn, "run", fake_run)

    cli.serve(host="127.0.0.1", port=8123, reload=False)

    assert "timeout_graceful_shutdown" in captured
    assert captured["timeout_graceful_shutdown"] > 0


def test_a_zero_graceful_shutdown_is_not_taken_as_wait_for_ever(monkeypatch):
    """Zero is not "no timeout" — it is "cancel everything now".

    uvicorn's asyncio.timeout(0) fires immediately, so a zero would
    reintroduce the mid-ingest kill the window exists to prevent.
    """
    import uvicorn

    import trovell.cli as cli

    captured = {}

    monkeypatch.setenv("SHUTDOWN_GRACE_SECONDS", "0")
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: captured.update(kwargs))

    cli.serve(host="127.0.0.1", port=8123, reload=False)

    assert captured["timeout_graceful_shutdown"] > 0


def test_the_container_image_gives_uvicorn_the_same_window():
    """The image runs uvicorn directly, so it does not go through the
    CLI — the window has to be on the CMD as well."""
    import re
    from pathlib import Path

    dockerfile = (Path(__file__).resolve().parent.parent / "Dockerfile").read_text()
    cmd = next(line for line in dockerfile.splitlines() if line.startswith("CMD "))
    assert "--timeout-graceful-shutdown" in cmd
    assert re.search(r"--timeout-graceful-shutdown\s+\S", cmd)
