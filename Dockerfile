# Trovell — container image.
#
# The image installs from pyproject.toml, not requirements.txt: the
# distribution metadata is the source of truth for what "trovell" is,
# and requirements.txt is a dev convenience that had already drifted
# from it (pinned floors vs. ranges).
#
#   docker build -t trovell-rag .
#   docker build -t trovell-rag --build-arg EXTRAS="ocr,rerank" .
#
# The runtime image needs libmagic (python-magic's native library) and
# nothing else from the OS. Tesseract is deliberately NOT installed:
# it is a host-level binary, the `ocr` extra is opt-in, and shipping it
# would add ~30 MB to every image for a feature most deployments do
# not use. If you want OCR in the container, either use the
# `rapidocr` provider (pure pip) or build a derived image that adds
# `apt-get install tesseract-ocr`.

FROM python:3.12-slim AS base

# libmagic: python-magic's native library. Without it the MIME
# detector falls back to the extension table, which is fine but
# weaker.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libmagic1 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Optional extras, e.g. --build-arg EXTRAS="ocr,rerank".
ARG EXTRAS=""

# Dependencies first: this layer is cached until pyproject.toml
# changes, so a code-only edit doesn't reinstall the world.
COPY pyproject.toml README.md LICENSE MANIFEST.in ./
COPY trovell ./trovell
RUN if [ -n "$EXTRAS" ]; then \
        pip install --no-cache-dir ".[$EXTRAS]"; \
    else \
        pip install --no-cache-dir .; \
    fi

# Non-root. The API writes one file (the SQLite job queue) and needs
# a writable HOME for model caches.
RUN useradd --create-home --uid 10001 trovell \
    && mkdir -p /data \
    && chown -R trovell:trovell /app /data
USER trovell

# The job queue lives here. Mount a volume to keep job history across
# container restarts, and to share the queue with a worker container.
#
# `TROVELL_DATA_DIR` puts the *corpus* here too. It used to be unset,
# so the local store resolved `trovell_local.db` against the working
# directory (/app) — the container's own writable layer. The queue was
# shared and the corpus was not: the API ingested into one copy and
# the worker into another, silently. The corpus must be on the same
# volume as the queue for the same reason.

# The metadata store lives here too, for the same reason: it holds the
# knowledge bases and the document rows the dashboard reads, and the
# worker writes to it. A metadata file that was not on the shared
# volume would leave the API and the worker with two different views
# of the same corpus.
#
# `TROVELL_BIND` is what the startup check reads to decide whether the
# server is reachable from the network. The CMD below binds 0.0.0.0 —
# a container has to, or Docker's port publishing forwards to an
# address nothing is listening on — so the image has to say so. Left
# unset, the check read the default (127.0.0.1) and concluded the
# server was local while it was in fact serving every interface.
ENV JOB_DB_PATH=/data/jobs.db \
    META_DB_PATH=/data/trovell_meta.db \
    TROVELL_DATA_DIR=/data \
    TROVELL_BIND=0.0.0.0 \
    EMBED_BASE_URL=http://host.docker.internal:11434

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-m", "trovell.healthcheck"]

# The graceful-shutdown window, the same value `trovell serve` uses.
# It has to be passed here as well: this CMD runs uvicorn directly, so
# it does not go through the CLI, and without the flag a SIGTERM waits
# on the in-flight requests for ever — until `docker stop` SIGKILLs
# the container mid-ingest.
#
# `exec` keeps uvicorn as PID 1, so it still receives the SIGTERM.
CMD ["sh", "-c", "exec uvicorn trovell.main:app --host 0.0.0.0 --port 8000 --timeout-graceful-shutdown ${SHUTDOWN_GRACE_SECONDS:-30}"]
