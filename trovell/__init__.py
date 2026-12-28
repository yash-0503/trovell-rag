"""
trovell — RAG ingestion engine.

A FastAPI-based document ingestion service that parses, chunks, embeds,
and stores PDFs, Office documents, HTML, Markdown, and more into a
vector database (Qdrant or pgvector). Retrieval is via a unified
helper that supports optional reranking, parent-child chunking, and
Dense retrieval.

Quickstart::

    from trovell.pipeline import run_ingestion
    from trovell.adapters import QdrantAdapter
    from trovell.embedder_config import build_embedder

    db = QdrantAdapter(host="localhost", port=6333)
    embedder = build_embedder()
    db.ensure_collection("documents", embedder.dimension)
    # ... pass db and embedder into run_ingestion(...) ...

The version constant is the single source of truth — packaged in
pyproject.toml and exposed here for runtime introspection.
"""

from __future__ import annotations

__version__ = "0.2.1"

# Load `.env` into the process environment exactly once, here — before
# any submodule reads a setting. This is the fix for a real hole:
# `uvicorn trovell.main:app` used to ignore `.env` completely (there is
# no python-dotenv dependency), so an operator who set `API_KEY` in
# `.env` and booted the server with uvicorn directly got a server with
# no authentication on any route.
#
# Importing `trovell.config` here — rather than in each submodule —
# guarantees the load happens first no matter which module the
# operator imported.
from trovell.config import load_env_file as _load_env_file

_load_env_file()

__all__ = ["__version__", "Client", "TrovellAPIError"]


def __getattr__(name: str):
    """Resolve the HTTP client lazily.

    `import trovell` must not pull in `httpx`: the package goes out of
    its way to keep the heavy dependencies (the Qdrant client, the
    Postgres pool) out of the import path, and `httpx` belongs in the
    same category. The lazy `__getattr__` means `from trovell import
    Client` works while a plain `import trovell` stays light.
    """
    if name in ("Client", "TrovellAPIError"):
        from trovell.client import Client, TrovellAPIError

        return {"Client": Client, "TrovellAPIError": TrovellAPIError}[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")