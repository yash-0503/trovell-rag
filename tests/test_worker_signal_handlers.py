"""
tests/test_worker_signal_handlers.py

The worker's SIGTERM and SIGINT handlers are installed by ``main()``,
not when ``trovell.worker`` is imported (#80).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_ROOT = Path(__file__).resolve().parents[1]


def _run(code: str) -> subprocess.CompletedProcess[str]:
    # A fresh interpreter, so the module is imported for the first time.
    env = dict(os.environ, PYTHONPATH=str(_ROOT))
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)],
        cwd=_ROOT, env=env, capture_output=True, text=True, timeout=120,
    )


def test_importing_the_worker_keeps_the_host_signal_handlers():
    res = _run("""
        import signal
        def host(signum, frame):
            pass
        signal.signal(signal.SIGTERM, host)
        signal.signal(signal.SIGINT, host)
        import trovell.worker
        assert signal.getsignal(signal.SIGTERM) is host
        assert signal.getsignal(signal.SIGINT) is host
    """)
    assert res.returncode == 0, res.stderr


def test_importing_the_worker_from_another_thread_does_not_raise():
    res = _run("""
        import threading
        errors = []
        def target():
            try:
                import trovell.worker
            except BaseException as exc:
                errors.append(repr(exc))
        thread = threading.Thread(target=target)
        thread.start()
        thread.join()
        assert not errors, errors
    """)
    assert res.returncode == 0, res.stderr


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_main_installs_the_handlers_and_stops_cleanly(monkeypatch, signum):
    from trovell import worker

    saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    store = MagicMock()
    store.release_stale_claims.return_value = 0
    claims = []

    def claim_next(_worker_id):
        claims.append(1)
        assert len(claims) == 1, "the worker kept going after the signal"
        assert signal.getsignal(signum) is worker._handle_signal
        signal.raise_signal(signum)
        return None

    store.claim_next.side_effect = claim_next
    monkeypatch.setattr(worker, "_shutdown", False)
    monkeypatch.setattr(worker, "_build_parser_and_ocr", lambda: (None, None, None))
    monkeypatch.setattr(worker, "_build_embedder", MagicMock)
    monkeypatch.setattr(worker, "_build_db", MagicMock)
    monkeypatch.setattr(worker, "_build_job_store", lambda: store)
    monkeypatch.setattr(worker.time, "sleep", lambda _s: None)
    try:
        signal.signal(signum, signal.default_int_handler if signum == signal.SIGINT else signal.SIG_DFL)
        assert worker.main() == 0
    finally:
        for s, handler in saved.items():
            signal.signal(s, handler)
    assert claims == [1]
    store.close.assert_called_once()
