"""
trovell/filters.py
One filter spec, compiled per vector-store backend.

The three stores hold the same fields under three different physical
layouts: SQLite keeps the page number in a column and the strategy in
the payload JSON, Qdrant keeps everything in the payload, Postgres
keeps everything in JSONB. A filter that has to mean the same thing on
all three therefore cannot be written once in SQL — but it can be
written once as a *spec*, and compiled per backend.

This module holds the spec and the backend-independent predicate. The
per-backend SQL is compiled next to the adapter that runs it.

The portable fields are the ones that mean the same thing everywhere:
`kb_id`, `doc_id`, `element_type`, `chunking_strategy`, `page_number`.

`section_path` is deliberately absent. It is a *list* in the payload,
and "path starts with A/B" means three different things across the
three stores — a string comparison in SQLite, a JSONB containment
operator in Postgres, and an exact-array match in Qdrant. A filter
that means three different things is worse than no filter. The
portable form, if it is ever wanted, is a scalar `section_path_key`
written into the payload at ingest.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple


@dataclass(frozen=True)
class ChunkFilter:
    """A compiled-per-backend predicate over stored chunks."""

    #: Knowledge bases the search is confined to. A search that names a
    #: KB is *strictly* confined to it — the isolation is enforced at
    #: every retrieval stage, not just the vector query.
    kb_ids: Optional[Tuple[str, ...]] = None
    #: Documents the search is confined to.
    doc_ids: Optional[Tuple[str, ...]] = None
    #: Element types ("paragraph", "table", "heading", ...).
    element_types: Optional[Tuple[str, ...]] = None
    #: The chunking strategy that produced the chunk.
    chunking_strategies: Optional[Tuple[str, ...]] = None
    #: Exact page numbers.
    page_numbers: Optional[Tuple[int, ...]] = None
    min_page: Optional[int] = None
    max_page: Optional[int] = None

    def is_empty(self) -> bool:
        """True when the filter constrains nothing."""
        return not any((
            self.kb_ids, self.doc_ids, self.element_types,
            self.chunking_strategies, self.page_numbers,
            self.min_page is not None, self.max_page is not None,
        ))

    def matches(self, meta: Dict[str, Any]) -> bool:
        """The same predicate, in Python.

        Used for the BM25 side — the sparse index is in RAM over the
        whole corpus, so filtering its result list is exact — and for
        the defensive fallback when a third-party store adapter does
        not accept a filter argument.

        `meta` is a chunk metadata dict: `kb_id`, `doc_id`,
        `element_type`, `chunking_strategy`, `page_number`.
        """
        if self.is_empty():
            return True
        if self.kb_ids is not None:
            # A chunk with no knowledge base is not in any of them.
            # Once the migration has run, every chunk carries one — an
            # untagged chunk means the corpus predates the migration,
            # and admitting it would break the isolation the caller
            # asked for.
            if meta.get("kb_id") not in self.kb_ids:
                return False
        if self.doc_ids is not None and meta.get("doc_id") not in self.doc_ids:
            return False
        if self.element_types is not None:
            if meta.get("element_type") not in self.element_types:
                return False
        if self.chunking_strategies is not None:
            if meta.get("chunking_strategy") not in self.chunking_strategies:
                return False
        if self.page_numbers is not None:
            page = meta.get("page_number")
            if page is None or int(page) not in self.page_numbers:
                return False
        if self.min_page is not None:
            page = meta.get("page_number")
            if page is None or int(page) < self.min_page:
                return False
        if self.max_page is not None:
            page = meta.get("page_number")
            if page is None or int(page) > self.max_page:
                return False
        return True
