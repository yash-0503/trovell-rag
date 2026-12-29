#!/usr/bin/env python3
"""scripts/live_dashboard_server.py

Run the dashboard against the *real* FastAPI app, with a stub embedder.

The Playwright suite that ships with the dashboard mocks the API at
the network boundary: fast, hermetic, deterministic. That is the right
default, but it cannot catch the failure this script exists for. A
mocked test passes whether or not the resolver maps ``/dashboard/overview``
onto the file the export actually wrote, whether the RSC payload is
served as ``text/plain`` or as something the client router rejects, and
whether the API endpoints the shell calls exist at all. Those are the
failures that make the dashboard a white screen in production and a
perfect page in CI.

So this script starts the real thing:

* a stub embedding endpoint that answers ``/v1/models`` and
  ``/v1/embeddings`` with deterministic vectors, so an ingest needs no
  model weights and no network;
* the real app, on 127.0.0.1, with the real SQLite store, the real
  metadata store and the real job queue;
* the real worker, so an uploaded document is actually parsed, chunked
  and embedded rather than sitting in the queue.

Everything lives in a temporary directory that is removed on exit, so
a live run never touches the corpus on the developer's machine.

Usage::

    python scripts/live_dashboard_server.py

The Playwright ``live`` project starts this for you — see
``dashboard/playwright.config.ts``.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List

#: The dimension the stub returns. Small enough to be fast, big enough
#: that a dimension mismatch is still a real mismatch.
DIM = 384

#: The model name the stub advertises.
MODEL = "stub-384"


def vector_for(text: str, dim: int = DIM) -> List[float]:
    """A deterministic embedding for a text.

    The hashing trick: every token contributes a fixed pseudo-random
    vector, so two texts that share words end up with similar vectors
    and a search for a word finds the sentence that has it. A random
    vector per text — the obvious implementation — would make every
    search return noise, and a search that returns noise cannot tell
    the reader whether retrieval works.
    """
    vector = [0.0] * dim
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        seed = int.from_bytes(hashlib.sha256(token.encode("utf-8")).digest()[:8], "big")
        rng = random.Random(seed)
        for index in range(dim):
            vector[index] += rng.uniform(-1.0, 1.0)
    length = sum(value * value for value in vector) ** 0.5
    if length == 0.0:
        return vector
    return [value / length for value in vector]


class StubEmbedderHandler(BaseHTTPRequestHandler):
    """The stub embedding endpoint.

    It speaks the OpenAI-compatible shape that
    ``OpenAICompatibleEmbedder`` expects, and nothing else.
    """

    protocol_version = "HTTP/1.1"

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 — the name is BaseHTTPRequestHandler's
        if self.path.rstrip("/").endswith("/models"):
            self._send_json(200, {"object": "list", "data": [{"id": MODEL, "object": "model"}]})
            return
        self._send_json(404, {"error": f"no route for {self.path}"})

    def do_POST(self) -> None:  # noqa: N802 — the name is BaseHTTPRequestHandler's
        if not self.path.rstrip("/").endswith("/embeddings"):
            self._send_json(404, {"error": f"no route for {self.path}"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._send_json(400, {"error": "the body is not JSON"})
            return
        inputs = payload.get("input") or []
        if isinstance(inputs, str):
            inputs = [inputs]
        self._send_json(
            200,
            {
                "object": "list",
                "model": payload.get("model") or MODEL,
                "data": [
                    {"object": "embedding", "index": index, "embedding": vector_for(text)}
                    for index, text in enumerate(inputs)
                ],
                "usage": {"prompt_tokens": 0, "total_tokens": 0},
            },
        )

    def log_message(self, *args: Any) -> None:
        """Quiet.

        The stub's request log is noise next to the app's, and the app
        is what the run is about.
        """


def port_is_free(preferred: int) -> bool:
    """Whether a port can be bound on the loopback.

    `SO_REUSEADDR` is set, because a socket in TIME_WAIT from the last
    run is not a port in use — uvicorn sets it too, and it would bind
    the port without complaint. Without it the check reports a port as
    busy that the server can in fact take.
    """
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", preferred))
        except OSError:
            return False
    return True


def free_port(preferred: int) -> int:
    """A port to use — `preferred` if it is free, another one if not.

    For the internal stub endpoint only. The server's own port cannot
    float: the Playwright config has to know where the server is, and
    it knows one address.
    """
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(("127.0.0.1", preferred))
        except OSError:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as spare:
                spare.bind(("127.0.0.1", 0))
                return int(spare.getsockname()[1])
    return preferred


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    data_dir = Path(tempfile.mkdtemp(prefix="trovell-live-"))
    port = int(os.environ.get("TROVELL_LIVE_PORT", "3199"))
    if not port_is_free(port):
        print(
            f"port {port} is already in use. Stop whatever is on it, or set "
            "TROVELL_LIVE_PORT to another one.",
            file=sys.stderr,
        )
        return 1
    embed_port = free_port(int(os.environ.get("TROVELL_LIVE_EMBED_PORT", "3198")))

    # The configuration is set in the environment *before* anything
    # imports trovell, because that is when the configuration is read.
    #
    # `RAG_INGEST_ENV` points at a file that does not exist, so no
    # `.env` on the developer's machine leaks into the run. Everything
    # the run needs is set here.
    os.environ.update(
        {
            "RAG_INGEST_ENV": str(data_dir / "no-such.env"),
            "TROVELL_DATA_DIR": str(data_dir),
            "JOB_DB_PATH": str(data_dir / "jobs.db"),
            "META_DB_PATH": str(data_dir / "meta.db"),
            "VECTOR_DB": "sqlite",
            "EMBED_BASE_URL": f"http://127.0.0.1:{embed_port}/v1",
            "EMBED_MODEL": MODEL,
            "EMBED_DIM": str(DIM),
            "TROVELL_BIND": "127.0.0.1",
            "DASHBOARD_ENABLED": "1",
            "REQUEST_EVENTS_ENABLED": "1",
            "RETAIN_SOURCE_BYTES": "1",
            "LOG_LEVEL": "WARNING",
            # No key by default: the dashboard connects to a server
            # that does not demand one, which is the common local case.
            # Set TROVELL_LIVE_API_KEY to run the gated path instead.
            "API_KEY": os.environ.get("TROVELL_LIVE_API_KEY", ""),
        }
    )

    embedder = ThreadingHTTPServer(("127.0.0.1", embed_port), StubEmbedderHandler)
    threading.Thread(target=embedder.serve_forever, daemon=True).start()

    worker = subprocess.Popen(
        [sys.executable, "-m", "trovell.worker"],
        cwd=str(repo_root),
        env=dict(os.environ),
    )

    print(f"live dashboard: http://127.0.0.1:{port}/dashboard")
    print(f"data directory: {data_dir}")

    def stop() -> None:
        """The worker, the stub and the data directory, tidied up.

        Safe to call twice: the second call finds the worker already
        gone and the directory already removed.
        """
        worker.terminate()
        try:
            worker.wait(timeout=10)
        except subprocess.TimeoutExpired:
            worker.kill()
        embedder.shutdown()
        shutil.rmtree(data_dir, ignore_errors=True)

    def on_signal(*_: Any) -> None:
        stop()
        sys.exit(0)

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    try:
        import uvicorn

        uvicorn.run(
            "trovell.main:app",
            host="127.0.0.1",
            port=port,
            log_level="warning",
            timeout_graceful_shutdown=5,
        )
    finally:
        # Not `sys.exit` — this runs on the way out of a failed start
        # too, and it must not turn a failure into a success.
        stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
