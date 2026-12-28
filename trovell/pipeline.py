import logging
import threading
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from trovell.adapters import EmbeddingAdapter, VectorDBAdapter
from trovell.errors import NoReadableContentError, dependency_failure, mark_dependency_failure
from trovell.models import ChunkRecord, SourceMetadata

log = logging.getLogger("ingest.pipeline")

# 2026-10-17: was `chunk_elements` (legacy structure-aware path). Now
# routes through the dispatcher so /jobs picks up the same chunking
# the consumer-facing /ingest + /retrieval_lab endpoints use, and so
# future preset/strategy changes propagate without a pipeline edit.
from trovell.security import sanitize_job_error
from trovell.smart_chunker import DEFAULT_CHUNKING_MODE, chunk_with_mode
from trovell.telemetry import (
    STAGE_CHUNK,
    STAGE_EMBED,
    STAGE_PARSE,
    STAGE_STORE,
    span as telemetry_span,
)
from trovell.universal_parser import PAGE_LEVEL_SKIP_REASONS, UniversalParser

# ---------------------------------------------------------------------------
# Per-document locking
# ---------------------------------------------------------------------------
#
# Two ingests of the same document at the same time interleave: one
# writes its chunks, the other deletes them as "stale", and the corpus
# ends up holding a mix of two versions that belongs to neither.
#
# The lock is per document, so unrelated documents still ingest in
# parallel, and it is per process, so the API and the worker each
# serialise their own ingests. Across processes the deterministic
# chunk ids are what make a repeated ingest idempotent.
_DOC_LOCKS: dict = {}
_DOC_LOCKS_GUARD = threading.Lock()


def doc_lock(doc_id: str):
    """A lock for one document's ingest."""
    with _DOC_LOCKS_GUARD:
        lock = _DOC_LOCKS.get(doc_id)
        if lock is None:
            lock = threading.Lock()
            _DOC_LOCKS[doc_id] = lock
    return lock



def _check_document_size(elements, chunks) -> None:
    """Refuse a document that is too big to ingest.

    The upload cap bounds the bytes; this bounds what those bytes turn
    into. A 100 MB PDF can be ten thousand pages, and every page
    becomes chunks, and every chunk becomes a vector that is held in
    memory until the whole document has been embedded. Without a
    ceiling, a legal upload is a way to take the process out of memory.
    """
    from trovell.config import env_int

    max_chunks = env_int("MAX_CHUNKS_PER_DOCUMENT")
    max_pages = env_int("MAX_PAGES_PER_DOCUMENT")

    if max_chunks and len(chunks) > max_chunks:
        raise ValueError(
            f"this document produces {len(chunks)} chunks, which is over the "
            f"limit of {max_chunks}. Split it, or raise "
            f"MAX_CHUNKS_PER_DOCUMENT."
        )
    # Only the pages the format actually reported count towards this
    # cap. A document whose format has no pages (HTML, Markdown, XLSX,
    # ...) reports none, and its size is bounded by the chunk cap
    # alone; a DOCX reports the number of page breaks in the file, not
    # a heading count.
    pages = {e.page for e in elements if getattr(e, "page", None)}
    if max_pages and pages and max(pages) > max_pages:
        raise ValueError(
            f"this document has {max(pages)} pages, which is over the limit "
            f"of {max_pages}. Split it, or raise MAX_PAGES_PER_DOCUMENT."
        )


def _build_chunk_record(
    sc,  # trovell.smart_chunker.ChunkRecord (dataclass; type-avoided for import cost)
    ingest_run_id: str,
    kb_id: Optional[str] = None,
) -> ChunkRecord:
    """Project a smart-chunker ChunkRecord into the FastAPI ChunkRecord,
    preserving the v1 (parent-child) metadata that downstream
    `retrieve_and_rerank` reads from the persisted payload.

    `is_parent` and `schema_version` are derived deterministically:
      - `is_parent` = bool(child_ids). A parent has at least one child.
      - `schema_version` = 1 iff the chunk participates in a parent-
        child relationship (is_parent or parent_id is set), else 0.
    These are not passed by the chunker; deriving them here keeps the
    chunker API unchanged and avoids a class of "forgot to set
    schema_version" bugs at the producer.

    `chunking_strategy` is copied off the chunk: the chunker stamps
    the strategy it actually ran, so the recorded value is the truth
    rather than a re-derivation of the requested mode.
    """
    parent_id = getattr(sc, "parent_id", None)
    child_ids = list(getattr(sc, "child_ids", []) or [])
    is_parent = bool(child_ids)
    schema_version = 1 if (is_parent or parent_id) else 0

    source = SourceMetadata(
        file_name=sc.source.file_name,
        page_number=sc.source.page_number,
        bbox=sc.source.bbox,
        section_path=sc.source.section_path,
        page_numbers=getattr(sc.source, 'page_numbers', []) or [sc.source.page_number]
            if sc.source.page_number else [],
        section_index=getattr(sc.source, "section_index", None),
    )
    return ChunkRecord(
        doc_id=sc.doc_id,
        chunk_id=sc.chunk_id,
        ingest_run_id=ingest_run_id,
        text=sc.text,
        embed_text=getattr(sc, 'embed_text', None) or sc.text,
        element_type=sc.element_type,
        source=source,
        char_span=sc.char_span,
        content_hash=sc.content_hash,
        parent_id=parent_id,
        is_parent=is_parent,
        child_ids=child_ids,
        schema_version=schema_version,
        chunking_strategy=getattr(sc, "chunking_strategy", "") or "",
        kb_id=kb_id,
    )


@dataclass
class IngestResult:
    """What one ingestion run produced.

    Returned by `ingest_document` so a caller that is not a queue
    worker — the CLI, the HTTP service — can report counts and check
    for failure without reading a job row.
    """

    doc_id: str
    ingest_run_id: str
    chunks_written: int
    elements_parsed: int
    chunking_mode: str
    #: Pages the OCR engine could not read. Zero for a document that was
    #: not scanned. It is reported rather than swallowed, because a
    #: scanned document that OCRed to nothing still looks like a
    #: successful ingest otherwise.
    ocr_failures: int = 0
    #: Elements the parser dropped instead of emitting them: pages of a
    #: scan that nothing could read, images that turned out to be
    #: decoration, vision calls that failed. They are not indexed, so
    #: they cannot crowd out the text that was — but the count is
    #: reported, because a document that quietly lost half its pages
    #: is a document the operator needs to know about.
    skipped_elements: int = 0
    #: Why they were skipped, and how many of each reason.
    skipped_reasons: Dict[str, int] = field(default_factory=dict)
    #: How many pages the document has. Zero for a format with no
    #: pages (HTML, Markdown, XLSX, ...) — a heading count is a
    #: section number, not a page number.
    page_count: int = 0
    #: The strategy the chunker actually ran, which is not the mode
    #: that was asked for: `balanced` resolves to `baseline`,
    #: `precise` to `structure_aware`, `context_rich` to
    #: `parent_child`. The chunker stamps the truth on every chunk,
    #: and this takes it from there.
    chunking_strategy: str = ""


def format_skipped(reasons: Optional[Dict[str, int]]) -> str:
    """The skip reasons as one compact, comparable string.

    "no_vision_or_ocr_adapter=12,image_blank=3". The same string is
    used on the job row, in the failure message, and in the CLI, so
    the three never disagree about why a document lost content.

    The order is by count and then by reason, so two documents that
    lost the same things produce the same string and a job table can
    be compared across rows.
    """
    if not reasons:
        return ""
    ordered = sorted(reasons.items(), key=lambda pair: (-pair[1], pair[0]))
    return ",".join(f"{reason}={count}" for reason, count in ordered)


def describe_skipped(reasons: Optional[Dict[str, int]]) -> str:
    """The skip reasons as a sentence, for a person to read.

    "12 page(s) unreadable, 3 image(s) skipped". A page skip and an
    element skip are different problems — one document is short of
    content, the other has a few pictures missing — so they are
    counted apart.

    Every element-level reason today is an image: a picture that was
    decoration, a vision call that failed, a vision budget that ran
    out. So the count is reported as images, which is what the
    operator will recognise.
    """
    if not reasons:
        return ""
    pages = sum(
        count for reason, count in reasons.items()
        if reason in PAGE_LEVEL_SKIP_REASONS
    )
    elements = sum(reasons.values()) - pages
    parts = []
    if pages:
        parts.append(f"{pages} page(s) unreadable")
    if elements:
        parts.append(f"{elements} image(s) skipped")
    return ", ".join(parts)


def ingest_document(
    doc_id: str,
    file_bytes: bytes,
    filename: str,
    mime_type: str,
    parser: UniversalParser,
    embedder: EmbeddingAdapter,
    db: VectorDBAdapter,
    chunking_mode: str = DEFAULT_CHUNKING_MODE,
    chunking_config: Optional[dict] = None,
    kb_id: Optional[str] = None,
) -> IngestResult:
    """Parse, chunk, embed and upsert one document.

    Raises on failure — this is the worker-free core. `run_ingestion`
    wraps it with job-store bookkeeping for the queue path.

    Chunking strategy is a parameter, not a fixed setting: the same
    document can be re-ingested later with a different strategy, and
    the versioned upsert (`delete_stale_chunks`) replaces the previous
    chunks rather than mixing granularities in one collection.

    `kb_id` is the knowledge base the document belongs to. It is
    stamped on every chunk, because the knowledge base is enforced by
    a filter over the chunks rather than by a label on the document.
    """
    ingest_run_id = str(uuid.uuid4())

    # 1. Parse using the ML-free universal parser.
    with telemetry_span(STAGE_PARSE, filename=filename) as parse_span:
        raw_elements = parser.parse(file_bytes, filename, mime_type)
    parse_span.attributes["elements"] = len(raw_elements)
    # The skips are read here, immediately after the parse, and kept in
    # a local: the parser is shared between documents and its state
    # belongs to whichever parse ran last, so reading it later — after
    # the chunking, or after a failure — can report another document's
    # numbers.
    skipped = dict(getattr(parser, "last_parse_skipped", {}) or {})
    skipped_total = sum(skipped.values())
    if not raw_elements:
        # Nothing readable at all. The ingest fails rather than
        # reporting a clean success with nothing in it: a document
        # that produced zero chunks must not look like an ingested
        # document. A document that lost *some* content is not a
        # failure — it completes, and the skips are reported.
        if skipped:
            raise NoReadableContentError(
                f"No readable content: {describe_skipped(skipped)} "
                f"({format_skipped(skipped)}). "
                "Enable OCR_ENABLED=1 or VISION_ENABLED=1 to read scanned pages.",
                skipped_elements=skipped_total,
                skipped_reasons=skipped,
            )
        raise ValueError("No content parsed.")

    # 2. Smart Chunking (handles overlap, table splitting, and content hashing).
    # 2026-10-17: dispatch through the mode-aware entry point. Default
    # `mode='auto'` now resolves to PRESETS['precise'] (D-precise,
    # structure_aware strategy) — was previously the baseline
    # sliding-window path that silently degraded /jobs accuracy.
    with telemetry_span(
        STAGE_CHUNK, mode=chunking_mode, filename=filename
    ) as chunk_span:
        smart_chunks = chunk_with_mode(
            raw_elements, doc_id=doc_id, file_name=filename,
            mode=chunking_mode, config=chunking_config,
        )
    chunk_span.attributes["chunks"] = len(smart_chunks)

    # 3. Refuse a document that would cost more than the deployment
    #    allows, before the embedding cost is incurred.
    _check_document_size(raw_elements, smart_chunks)

    # 4. Map to FastAPI/DB-compatible ChunkRecord. v1 metadata
    # (parent_id, is_parent, child_ids, schema_version) is propagated
    # in _build_chunk_record — flat chunkers leave everything at the
    # v0 defaults; parent-child chunkers populate the four fields
    # deterministically. `chunking_strategy` is copied off the chunk,
    # which the chunker stamped with the strategy it actually ran.
    chunks: List[ChunkRecord] = [
        _build_chunk_record(sc, ingest_run_id, kb_id) for sc in smart_chunks
    ]

    # 5. Embed & Upsert in batches — embed against embed_text (text +
    # heading breadcrumb) so retrieval gets the section context the
    # chunker already built, not just the bare display text.
    batch_size = 100
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i:i + batch_size]
        batch_index = i // batch_size
        try:
            with telemetry_span(
                STAGE_EMBED, batch=batch_index, count=len(batch), kind="document"
            ):
                embeddings = embedder.embed([c.embed_text or c.text for c in batch])
        except Exception as exc:
            # The embedding endpoint was not answering. That is a fact
            # about the deployment, not about the document, so it is
            # marked as one: the queue retries it, the HTTP path
            # answers 503. The exception itself is re-raised unchanged
            # — only the marker is added, and only when the endpoint
            # was unreachable (a rejected key is not, and fails at
            # once).
            mark_dependency_failure(exc, "the embedding endpoint")
            raise
        for c, emb in zip(batch, embeddings):
            c.embedding = emb

    # 6. Write this version and remove the previous one, as one
    #    operation, under a lock on this document.
    #
    #    `replace_chunks` is atomic where the store can be (SQLite runs
    #    both statements in one transaction; Postgres likewise), and is
    #    ordered delete-then-write where it cannot be, so a crash
    #    leaves the document absent — recoverable by re-ingesting —
    #    rather than present twice, which is not.
    with doc_lock(doc_id):
        try:
            with telemetry_span(STAGE_STORE, chunks=len(chunks), doc_id=doc_id):
                db.replace_chunks(doc_id, chunks, ingest_run_id)
        except Exception as exc:
            # Same as above: the vector store was not answering. The
            # document is fine and the write never happened, so the
            # job is worth retrying.
            mark_dependency_failure(exc, "the vector store")
            raise

    return IngestResult(
        doc_id=doc_id,
        ingest_run_id=ingest_run_id,
        chunks_written=len(chunks),
        elements_parsed=len(raw_elements),
        chunking_mode=chunking_mode,
        ocr_failures=int(getattr(parser, "last_parse_ocr_failures", 0) or 0),
        skipped_elements=skipped_total,
        skipped_reasons=skipped,
        page_count=len({e.page for e in raw_elements if getattr(e, "page", None)}),
        chunking_strategy=(chunks[0].chunking_strategy if chunks else ""),
    )


def run_ingestion(job_id: str, doc_id: str, file_bytes: bytes, filename: str, mime_type: str,
                  parser: UniversalParser, embedder: EmbeddingAdapter, db: VectorDBAdapter,
                  job_store,
                  chunking_mode: str = DEFAULT_CHUNKING_MODE,
                  chunking_config: Optional[dict] = None,
                  on_dependency_failure=None,
                  meta_store=None,
                  kb_id: Optional[str] = None,
                  request_id: Optional[str] = None):
    """Run one ingest and record what happened on the job row.

    `on_dependency_failure` is called with the exception when the
    failure was a dependency being unavailable — the embedder or the
    vector store — rather than the document being bad. It is the
    queue's chance to requeue the job: the document has not been
    lost, only the service it needed was briefly down. When it is
    None (the HTTP path, which answers the client instead) the job
    row is failed, as it always was.

    `meta_store` is optional. When it is given, the document's row in
    the metadata store is kept in step with the job row — so the
    dashboard's document list reflects what the worker actually did,
    even though the worker is a separate process. When it is None
    (the CLI's direct library use) the metadata store is left alone.
    """
    try:
        job_store.update(job_id, status="running")
        result = ingest_document(
            doc_id=doc_id,
            file_bytes=file_bytes,
            filename=filename,
            mime_type=mime_type,
            parser=parser,
            embedder=embedder,
            db=db,
            chunking_mode=chunking_mode,
            chunking_config=chunking_config,
            kb_id=kb_id,
        )
        job_store.update(
            job_id,
            status="complete",
            chunks_written=result.chunks_written,
            ocr_failures=result.ocr_failures,
            skipped_elements=result.skipped_elements,
            skipped_reasons=format_skipped(result.skipped_reasons),
        )
        if meta_store is not None:
            meta_store.update_document(
                doc_id,
                status="complete",
                chunk_count=result.chunks_written,
                page_count=result.page_count,
                chunking_mode=result.chunking_mode,
                chunking_strategy=result.chunking_strategy,
                ingest_run_id=result.ingest_run_id,
                error=None,
            )
        if result.ocr_failures:
            # The document is in the corpus, but some of its pages were
            # not readable. Saying so is the difference between "your
            # scan was not OCRed" and "why is my document empty?".
            log.warning(
                "job %s: %d page(s) could not be read by OCR",
                job_id, result.ocr_failures,
            )
        if result.skipped_elements:
            # The document is in the corpus, but some of it was
            # dropped rather than indexed — pages of a scan that
            # nothing could read, images that turned out to be
            # decoration. The count is on the job row so it can be
            # asked about later; the log says it now.
            log.warning(
                "job %s: %s (%s)",
                job_id,
                describe_skipped(result.skipped_reasons),
                format_skipped(result.skipped_reasons),
            )
    except NoReadableContentError as e:
        # The document had nothing readable in it. The counts travel on
        # the exception, so the row records why without reading the
        # parser's state again — the parser is shared, and its state
        # belongs to whichever parse ran last.
        log.warning("job %s failed with no readable content: %s", job_id, e)
        job_store.update(
            job_id,
            status="failed",
            error=sanitize_job_error(e),
            skipped_elements=e.skipped_elements,
            skipped_reasons=format_skipped(e.skipped_reasons),
        )
        if meta_store is not None:
            meta_store.update_document(doc_id, status="failed", error=sanitize_job_error(e))
        raise
    except Exception as e:
        if on_dependency_failure is not None and dependency_failure(e) is not None:
            # A dependency was not there. The document is fine, so the
            # caller — the queue — decides what happens to the job.
            # The row is not failed here: `failed` is terminal, and a
            # failed row also loses the payload, which is the user's
            # document.
            on_dependency_failure(e)
        else:
            log.exception("job %s failed", job_id)
            job_store.update(job_id, status="failed", error=sanitize_job_error(e))
            if meta_store is not None:
                meta_store.update_document(doc_id, status="failed", error=sanitize_job_error(e))
        # The failure is recorded on the job row *and* raised. Swallowing
        # it here meant the worker logged "complete" for a job that had
        # failed, and the HTTP path answered 200 for a document that was
        # never indexed. The row keeps the detail for anyone polling
        # GET /jobs/{id}; the exception carries the type, which is what
        # the HTTP layer maps to a status.
        raise
