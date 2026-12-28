"""
trovell/migration.py
Bring a corpus that predates knowledge bases into one.

The problem
-----------
Every document belongs to exactly one knowledge base, and that is
enforced by a filter over the chunks rather than by a label on a
document row. A corpus ingested before knowledge bases existed has
chunks with no knowledge base at all, and no document rows at all.

Left alone, those chunks would be invisible to every knowledge-base
scoped search — a search that says "search the handbook" would return
nothing from a corpus ingested last month, with no error and no
explanation. And a chunk that belongs to no knowledge base is a hole
in the isolation the filter is there to provide.

So the migration does two things, and it does them for real rather
than by labelling:

  * it creates a document row for every document the vector store
    knows about, filed under the default knowledge base;
  * it re-tags the chunks themselves, so every chunk in the corpus
    carries a knowledge base.

After it has run, "not in any knowledge base" is not a state the
corpus can be in.

Cost
----
One full corpus read — the same cost as building the lexical index —
and one write per document. It runs once, guarded by a marker in the
metadata store, and it is safe to run again: a second run finds
nothing to do.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from trovell.meta_store import MetaStore

log = logging.getLogger("ingest.migration")

# The marker that says the migration has already run. Stored in the
# metadata store's `meta` table.
MIGRATION_KEY = "kb_migration_version"
MIGRATION_VERSION = "1"


def migrate_legacy_corpus(
    db,
    meta_store: MetaStore,
    *,
    force: bool = False,
) -> Dict[str, Any]:
    """File every document and every chunk under a knowledge base.

    Returns a report: the documents and chunks it touched, and what
    it could not do.
    """
    default_kb = meta_store.ensure_default_kb()

    if not force and meta_store.get_meta(MIGRATION_KEY) == MIGRATION_VERSION:
        return {
            "ran": False,
            "reason": "already migrated",
            "documents": 0,
            "chunks": 0,
            "errors": [],
        }

    report: Dict[str, Any] = {
        "ran": True,
        "knowledge_base": default_kb,
        "documents": 0,
        "chunks": 0,
        "errors": [],
    }

    try:
        chunks = db.list_chunks()
    except Exception as exc:
        report["errors"].append(f"could not read the corpus: {exc}")
        return report

    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for chunk in chunks:
        doc_id = chunk.get("doc_id")
        if not doc_id:
            continue
        grouped.setdefault(str(doc_id), []).append(chunk)

    for doc_id, doc_chunks in grouped.items():
        try:
            _migrate_document(db, meta_store, doc_id, doc_chunks, default_kb)
            report["documents"] += 1
            report["chunks"] += len(doc_chunks)
        except Exception as exc:
            # One document that cannot be migrated must not stop the
            # rest. It is reported, so the operator can look at it.
            report["errors"].append(f"{doc_id}: {type(exc).__name__}: {exc}")

    meta_store.set_meta(MIGRATION_KEY, MIGRATION_VERSION)
    log.info(
        "knowledge-base migration: %d document(s), %d chunk(s), %d error(s)",
        report["documents"], report["chunks"], len(report["errors"]),
    )
    return report


def _migrate_document(
    db,
    meta_store: MetaStore,
    doc_id: str,
    doc_chunks: List[Dict[str, Any]],
    default_kb: str,
) -> None:
    """File one document, and re-tag its chunks."""
    document = meta_store.get_document(doc_id)

    # Where the document belongs is decided by the strongest evidence
    # available, in this order:
    #
    #   1. the document row, if there is one — it is the operator's
    #      own filing decision;
    #   2. the chunks themselves, when they all agree — the chunks
    #      carry the knowledge base that the filter reads, so they
    #      are the truth about where the document already lives;
    #   3. the default knowledge base.
    #
    # The order matters. A document ingested into a knowledge base
    # before this migration existed has no row but does have tagged
    # chunks; filing it under the default would move it out of the
    # knowledge base it was ingested into.
    chunk_kbs = {c.get("kb_id") for c in doc_chunks}
    agreed_chunk_kb = next(iter(chunk_kbs)) if len(chunk_kbs) == 1 else None

    if document is not None and document.get("kb_id"):
        target_kb = document["kb_id"]
    elif agreed_chunk_kb:
        target_kb = agreed_chunk_kb
    else:
        target_kb = default_kb

    filename = _first(doc_chunks, "filename")
    pages = [
        int(c["page_number"]) for c in doc_chunks
        if isinstance(c.get("page_number"), int)
    ]
    strategies = {c.get("chunking_strategy") for c in doc_chunks if c.get("chunking_strategy")}

    if document is None:
        meta_store.create_document(
            doc_id,
            kb_id=target_kb,
            filename=filename,
            mime_type=None,
            size_bytes=None,
            status="complete",
            chunk_count=len(doc_chunks),
            page_count=max(pages) if pages else 0,
            chunking_strategy=next(iter(strategies), "") if strategies else "",
        )
    elif document.get("kb_id") is None:
        meta_store.update_document(doc_id, kb_id=target_kb)

    # The chunks themselves. A chunk's knowledge base is what the
    # filter reads, so a document row that says "kb_x" while its
    # chunks say nothing is a document that cannot be found.
    if chunk_kbs != {target_kb}:
        db.set_document_kb(doc_id, target_kb)


def _first(chunks: List[Dict[str, Any]], key: str) -> Optional[str]:
    """The first non-empty value of `key` across the chunks.

    `list_chunks` does not carry the filename in every backend — it
    comes from the payload's `source.file_name` — so it is read here
    from the raw chunk dict when the store offers it.
    """
    for chunk in chunks:
        value = chunk.get(key)
        if value:
            return str(value)
    return None


def document_filename(chunk: Dict[str, Any]) -> Optional[str]:
    """The source file name of a chunk, from wherever the store keeps it."""
    direct = chunk.get("filename")
    if direct:
        return str(direct)
    source = chunk.get("source")
    if isinstance(source, dict) and source.get("file_name"):
        return str(source["file_name"])
    return None
