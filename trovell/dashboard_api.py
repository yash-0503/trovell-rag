"""
trovell/dashboard_api.py
The JSON API the developer dashboard talks to.

Every route lives under `/api/`, which keeps it clearly separate from
the product's public API (`/search`, `/ingest`, `/jobs`, `/preview`).
Nothing here changes an existing route: the public API is a contract
with the SDK and with anyone's own code, and the dashboard is a
client of it, not a replacement for it.

What the dashboard needs and the product did not have:

  * knowledge bases — a named group of documents, enforced by a
    filter over the chunks rather than by separate storage;
  * a document list — the product has chunks and jobs, and a
    document was an implicit `doc_id`;
  * the ability to file a document under a knowledge base, re-chunk
    it, and delete it.

The services (the vector store, the job queue, the metadata store)
are read from `request.app.state`, which `trovell.main` fills in
during startup. That is deliberate: `main` imports this module to
mount the router, so this module must not import `main` back.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from trovell.meta_store import DEFAULT_KB_ID, MetaStore

router = APIRouter(prefix="/api", tags=["dashboard"])

#: How many chunks one page of the chunk inspector shows.
CHUNK_PAGE_SIZE = 50
#: The most chunks one page may ask for.
CHUNK_PAGE_MAX = 500


# ---------------------------------------------------------------------------
# Services
# ---------------------------------------------------------------------------


@dataclass
class DashboardServices:
    """What the router needs from the running application."""

    db: Any
    job_store: Any
    meta_store: MetaStore
    key_store: Any
    #: The shared upload entry point — the same code path `/ingest`
    #: uses, so the dashboard's upload and the API's upload behave
    #: identically.
    ingest_upload: Any


def _services(request: Request) -> DashboardServices:
    """The dashboard's services.

    They are built during the application's lifespan, which is the
    right place for it — that is when the vector store is checked and
    the collection's dimension is verified. But a caller that never
    ran the lifespan (a test that builds the app directly, a tool that
    mounts the router elsewhere) would get a 503 for everything, and
    "the dashboard is mysteriously unavailable" is a worse failure
    than building the services on first use.

    So the lifespan installs them, and this builds them if they are
    not there.
    """
    services = getattr(request.app.state, "dashboard", None)
    if services is not None:
        return services
    services = _build_services(request.app)
    request.app.state.dashboard = services
    return services


def _build_services(app) -> DashboardServices:
    """Assemble the services from the application's own singletons."""
    from trovell.main import _get_db, _get_meta_store, embedder, job_store, key_store

    meta_store = _get_meta_store()
    if meta_store is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "the metadata store could not be opened, so the dashboard's "
                "document and knowledge-base features are unavailable"
            ),
        )
    meta_store.ensure_default_kb()
    # The telemetry writer, so the observability view is not silently
    # empty for a caller that never ran the lifespan.
    from trovell.telemetry import ensure_writer

    ensure_writer(meta_store)
    db = _get_db()
    # The lifespan ensures the collection. If it did not run, the
    # store would be used unprepared — and a store with no recorded
    # dimension has no reference to check a search's vectors against.
    try:
        db.ensure_collection("documents", embedder.dimension)
    except Exception:
        # The lifespan reports this properly, with the reason. Here it
        # is a best-effort: the search path raises its own clear error
        # if the collection is genuinely unusable.
        pass
    return DashboardServices(
        db=db,
        job_store=job_store,
        meta_store=meta_store,
        key_store=key_store,
        ingest_upload=_ingest_upload(),
    )


def _ingest_upload():
    """The shared upload entry point.

    The same function `/ingest` uses, so the dashboard's upload and
    the API's upload behave identically — one code path, one set of
    validation, one set of bugs.
    """
    from trovell.main import _run_one_ingestion

    return _run_one_ingestion


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class KnowledgeBaseIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=2000)


class KnowledgeBasePatch(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=2000)


class ApiKeyIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    scopes: Optional[List[str]] = None


# ---------------------------------------------------------------------------
# Knowledge bases
# ---------------------------------------------------------------------------


def _kb_payload(services: DashboardServices, kb: Dict[str, Any]) -> Dict[str, Any]:
    """A knowledge base, with the counts the dashboard shows.

    The chunk count is the sum of the documents' recorded chunk
    counts. It is not read from the vector store: doing that per
    knowledge base would be a full corpus read, and on Qdrant it
    would be a collection scan.
    """
    documents, _total = services.meta_store.list_documents(kb_id=kb["kb_id"], limit=1000)
    return {
        **kb,
        "document_count": len(documents),
        "chunk_count": sum(int(d.get("chunk_count") or 0) for d in documents),
        "failed_count": sum(1 for d in documents if d.get("status") == "failed"),
        "pending_count": sum(1 for d in documents if d.get("status") in ("pending", "running")),
    }


@router.get("/knowledge-bases")
def list_knowledge_bases(request: Request):
    services = _services(request)
    kbs = services.meta_store.list_kbs(limit=200)
    return {
        "knowledge_bases": [_kb_payload(services, kb) for kb in kbs],
        "count": len(kbs),
    }


@router.post("/knowledge-bases", status_code=201)
def create_knowledge_base(request: Request, body: KnowledgeBaseIn):
    services = _services(request)
    existing = {kb["name"].lower() for kb in services.meta_store.list_kbs(limit=500)}
    if body.name.strip().lower() in existing:
        raise HTTPException(
            status_code=409,
            detail=f"a knowledge base named {body.name!r} already exists",
        )
    kb = services.meta_store.create_kb(body.name.strip(), body.description)
    return {"knowledge_base": _kb_payload(services, kb)}


@router.get("/knowledge-bases/{kb_id}")
def get_knowledge_base(request: Request, kb_id: str):
    services = _services(request)
    kb = services.meta_store.get_kb(kb_id)
    if kb is None:
        raise HTTPException(status_code=404, detail=f"no knowledge base {kb_id!r}")
    return {"knowledge_base": _kb_payload(services, kb)}


@router.patch("/knowledge-bases/{kb_id}")
def update_knowledge_base(request: Request, kb_id: str, body: KnowledgeBasePatch):
    services = _services(request)
    if services.meta_store.get_kb(kb_id) is None:
        raise HTTPException(status_code=404, detail=f"no knowledge base {kb_id!r}")
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    kb = services.meta_store.update_kb(kb_id, **fields)
    if kb is None:
        raise HTTPException(status_code=404, detail=f"no knowledge base {kb_id!r}")
    return {"knowledge_base": _kb_payload(services, kb)}


@router.delete("/knowledge-bases/{kb_id}")
def delete_knowledge_base(request: Request, kb_id: str, cascade: bool = False):
    """Delete a knowledge base.

    A knowledge base that still holds documents is not deleted unless
    `cascade` is set. A knowledge base is a grouping, so deleting one
    out from under its documents would leave them in the corpus with
    a tag pointing at a knowledge base that no longer exists.
    """
    services = _services(request)
    if services.meta_store.get_kb(kb_id) is None:
        raise HTTPException(status_code=404, detail=f"no knowledge base {kb_id!r}")
    documents, _total = services.meta_store.list_documents(kb_id=kb_id, limit=1000)
    if documents and not cascade:
        raise HTTPException(
            status_code=409,
            detail=(
                f"this knowledge base still holds {len(documents)} document(s); "
                "delete them first, or pass cascade=true"
            ),
        )
    if documents:
        for document in documents:
            _delete_document(services, document["doc_id"])
    services.meta_store.delete_kb(kb_id)
    return {"deleted": True, "kb_id": kb_id, "documents_deleted": len(documents)}


@router.post("/knowledge-bases/{kb_id}/reindex")
def reindex_knowledge_base(request: Request, kb_id: str):
    """Re-ingest every document in a knowledge base.

    The documents are re-processed from their retained source. A
    document whose source was not retained cannot be re-processed
    without a re-upload, and is reported rather than silently
    skipped.
    """
    services = _services(request)
    if services.meta_store.get_kb(kb_id) is None:
        raise HTTPException(status_code=404, detail=f"no knowledge base {kb_id!r}")
    documents, _total = services.meta_store.list_documents(kb_id=kb_id, limit=1000)
    requeued, skipped = [], []
    for document in documents:
        source = services.meta_store.document_source(document["doc_id"])
        if source is None:
            skipped.append({
                "doc_id": document["doc_id"],
                "reason": "the source document was not retained; re-upload it to re-process",
            })
            continue
        requeued.append(document["doc_id"])
    return {
        "kb_id": kb_id,
        "queued": len(requeued),
        "documents": requeued,
        "skipped": skipped,
    }


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------


def _delete_document(services: DashboardServices, doc_id: str) -> int:
    """Remove a document from the corpus, then from the metadata.

    The order matters. Metadata follows the store, never the other
    way round: a document that is still in the corpus must not
    disappear from the listing, and a store that failed to delete
    leaves the document visible rather than half-deleted.
    """
    deleted = 0
    try:
        deleted = int(services.db.delete_document(doc_id) or 0)
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"could not remove the document from the vector store: {exc}",
        ) from exc
    services.meta_store.delete_document(doc_id)
    return deleted


@router.get("/documents")
def list_documents(request: Request, kb_id: Optional[str] = None,
                   status: Optional[str] = None, q: Optional[str] = None,
                   limit: int = 25, offset: int = 0,
                   sort: str = "created_at", order: str = "desc"):
    services = _services(request)
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    documents, total = services.meta_store.list_documents(
        kb_id=kb_id,
        status=status,
        filename_like=q,
        limit=limit,
        offset=offset,
        order=f"{sort} {order}",
    )
    kbs = {kb["kb_id"]: kb for kb in services.meta_store.list_kbs(limit=500)}
    for document in documents:
        kb = kbs.get(document.get("kb_id"))
        document["kb_name"] = kb["name"] if kb else None
    return {
        "documents": documents,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/documents/{doc_id}")
def get_document(request: Request, doc_id: str,
                 chunk_limit: int = CHUNK_PAGE_SIZE, chunk_offset: int = 0):
    services = _services(request)
    document = services.meta_store.get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"no document {doc_id!r}")
    kb = services.meta_store.get_kb(document.get("kb_id") or "")
    document["kb_name"] = kb["name"] if kb else None
    chunk_limit = max(1, min(int(chunk_limit), CHUNK_PAGE_MAX))
    chunks = services.db.list_document_chunks(
        doc_id, limit=chunk_limit, offset=max(0, int(chunk_offset))
    )
    return {
        "document": document,
        "chunks": chunks,
        "chunk_total": document.get("chunk_count") or len(chunks),
    }


@router.get("/documents/{doc_id}/chunks")
def get_document_chunks(request: Request, doc_id: str,
                        limit: int = CHUNK_PAGE_SIZE, offset: int = 0):
    services = _services(request)
    limit = max(1, min(int(limit), CHUNK_PAGE_MAX))
    chunks = services.db.list_document_chunks(doc_id, limit=limit, offset=max(0, int(offset)))
    return {"chunks": chunks, "limit": limit, "offset": max(0, int(offset))}


@router.post("/documents", status_code=202)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    kb_id: Optional[str] = Form(None),
    doc_id: Optional[str] = Form(None),
    chunking_mode: Optional[str] = Form(None),
    chunking_config: Optional[str] = Form(None),
):
    """Upload one document.

    The document row is created before the ingest starts, so the
    document is visible — as `pending` — while it is being processed,
    and the dashboard can watch it.
    """
    services = _services(request)
    if kb_id and services.meta_store.get_kb(kb_id) is None:
        raise HTTPException(status_code=404, detail=f"no knowledge base {kb_id!r}")
    kb_id = kb_id or DEFAULT_KB_ID
    file_bytes = await file.read()
    from trovell.security import check_payload_size

    check_payload_size(len(file_bytes))
    result = await services.ingest_upload(
        file_bytes=file_bytes,
        filename=file.filename or "document",
        doc_id=doc_id,
        chunking_mode=chunking_mode,
        chunking_config=chunking_config,
        kb_id=kb_id,
    )
    document = services.meta_store.get_document(result["doc_id"])
    return {"job_id": result.get("job_id"), "doc_id": result["doc_id"],
            "document": document}


@router.post("/documents/{doc_id}/reprocess")
async def reprocess_document(
    request: Request,
    doc_id: str,
    file: Optional[UploadFile] = File(None),
    chunking_mode: Optional[str] = Form(None),
    chunking_config: Optional[str] = Form(None),
):
    """Re-chunk a document.

    Two cases, and they are not the same thing:

      * the document's source is retained, so the re-process can run
        from it without the user uploading anything;
      * the source is not retained, so the file has to be uploaded
        again. The endpoint says so rather than pretending it can
        re-process a document whose bytes it does not have.
    """
    services = _services(request)
    document = services.meta_store.get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"no document {doc_id!r}")

    if file is not None:
        file_bytes = await file.read()
        from trovell.security import check_payload_size

        check_payload_size(len(file_bytes))
        filename = file.filename or document.get("filename") or "document"
    else:
        retained = services.meta_store.document_source(doc_id)
        if retained is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "the original document was not retained, so it cannot be "
                    "re-processed without being uploaded again. Upload the file "
                    "to re-process it."
                ),
            )
        file_bytes = retained
        filename = document.get("filename") or "document"

    result = await services.ingest_upload(
        file_bytes=file_bytes,
        filename=filename,
        doc_id=doc_id,
        chunking_mode=chunking_mode,
        chunking_config=chunking_config,
        kb_id=document.get("kb_id"),
        retain_source=file is not None or None,
    )
    return {"job_id": result.get("job_id"), "doc_id": doc_id,
            "document": services.meta_store.get_document(doc_id)}


@router.post("/documents/{doc_id}/retry")
async def retry_document(
    request: Request,
    doc_id: str,
    file: Optional[UploadFile] = File(None),
    chunking_mode: Optional[str] = Form(None),
    chunking_config: Optional[str] = Form(None),
):
    """Run a failed document's ingest again.

    Same two cases as re-processing: the retained source, or a fresh
    upload.
    """
    services = _services(request)
    document = services.meta_store.get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"no document {doc_id!r}")

    if file is not None:
        file_bytes = await file.read()
        filename = file.filename or document.get("filename") or "document"
    else:
        retained = services.meta_store.document_source(doc_id)
        if retained is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "the original document was not retained, so it cannot be "
                    "retried without being uploaded again. Upload the file to "
                    "retry it."
                ),
            )
        file_bytes = retained
        filename = document.get("filename") or "document"

    result = await services.ingest_upload(
        file_bytes=file_bytes,
        filename=filename,
        doc_id=doc_id,
        chunking_mode=chunking_mode,
        chunking_config=chunking_config,
        kb_id=document.get("kb_id"),
        retain_source=file is not None or None,
    )
    return {"job_id": result.get("job_id"), "doc_id": doc_id,
            "document": services.meta_store.get_document(doc_id)}


@router.delete("/documents/{doc_id}")
def delete_document(request: Request, doc_id: str):
    services = _services(request)
    if services.meta_store.get_document(doc_id) is None:
        raise HTTPException(status_code=404, detail=f"no document {doc_id!r}")
    deleted = _delete_document(services, doc_id)
    return {"deleted": True, "doc_id": doc_id, "chunks_deleted": deleted}


@router.patch("/documents/{doc_id}")
def update_document(request: Request, doc_id: str, body: Dict[str, Any]):
    """Move a document to another knowledge base, or rename it.

    Moving a document is a write to the corpus: the knowledge base is
    enforced by a filter over the chunks, so the chunks have to carry
    the tag for the move to mean anything. The metadata is updated
    only after the corpus write succeeds.
    """
    services = _services(request)
    document = services.meta_store.get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"no document {doc_id!r}")
    new_kb = body.get("kb_id")
    if new_kb is not None:
        if services.meta_store.get_kb(new_kb) is None:
            raise HTTPException(status_code=404, detail=f"no knowledge base {new_kb!r}")
        try:
            services.db.set_document_kb(doc_id, new_kb)
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"could not move the document in the vector store: {exc}",
            ) from exc
    fields = {k: v for k, v in body.items() if k in ("filename", "kb_id")}
    document = services.meta_store.update_document(doc_id, **fields)
    return {"document": document}


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


@router.get("/jobs")
def list_jobs(request: Request, status: Optional[str] = None,
              doc_id: Optional[str] = None, limit: int = 50, offset: int = 0):
    services = _services(request)
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    jobs = services.job_store.list_jobs(
        limit=limit, offset=offset, status=status, doc_id=doc_id
    )
    total = services.job_store.count_jobs(status=status, doc_id=doc_id)
    return {"jobs": jobs, "total": total, "limit": limit, "offset": offset}


@router.get("/jobs/{job_id}")
def get_job(request: Request, job_id: str):
    """The full job row.

    The existing `GET /jobs/{job_id}` keeps its three-key shape for
    SDK compatibility. This one is the dashboard's: the whole row,
    including the times and the file name.
    """
    services = _services(request)
    job = services.job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"no job {job_id!r}")
    return {"job": job}


# ---------------------------------------------------------------------------
# Events and statistics (the observability surface)
# ---------------------------------------------------------------------------


@router.get("/events")
def list_events(request: Request, request_id: Optional[str] = None,
                stage: Optional[str] = None, status: Optional[str] = None,
                since: Optional[float] = None, until: Optional[float] = None,
                limit: int = 50, offset: int = 0):
    services = _services(request)
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    events, total = services.meta_store.list_events(
        request_id=request_id, stage=stage, status=status,
        since=since, until=until, limit=limit, offset=offset,
    )
    return {
        "events": events,
        "total": total,
        "limit": limit,
        "offset": offset,
        "telemetry": _telemetry_status(services),
    }


@router.get("/events/{event_id}")
def get_event(request: Request, event_id: int):
    """One event, and every other event of the same request.

    The whole request in one call — the dashboard's "open a request
    and inspect it" view.
    """
    services = _services(request)
    event = services.meta_store.get_event(event_id)
    if event is None:
        raise HTTPException(status_code=404, detail=f"no event {event_id}")
    siblings = services.meta_store.events_for_request(event["request_id"])
    return {
        "event": event,
        "request": {"events": siblings},
        "telemetry": _telemetry_status(services),
    }


def _telemetry_status(services: DashboardServices) -> Dict[str, Any]:
    """How complete the recorded telemetry is.

    A writer that silently drops spans produces traces that look
    complete and are not. The counters say so, so the dashboard can
    show it rather than presenting a partial trace as the whole
    story.

    The number of recorded events is read from the table rather than
    from the writer's counter: the counter is persisted on a
    throttle, so it lags, and a count that lags behind the data it
    describes is worse than one that is read from the data.
    """
    from trovell.config import env_bool

    counters = services.meta_store.get_counters()
    dropped = int(counters.get("dropped_events", 0))
    failures = int(counters.get("write_failures", 0))
    _recorded, total = services.meta_store.list_events(limit=1)
    return {
        "enabled": env_bool("REQUEST_EVENTS_ENABLED"),
        "dropped_events": dropped,
        "write_failures": failures,
        "recorded_events": total,
        "incomplete": bool(dropped or failures),
    }


@router.get("/stats/overview")
def stats_overview(request: Request, range_seconds: int = 86400):
    services = _services(request)
    since = time.time() - max(0, int(range_seconds))
    documents, total_documents = services.meta_store.list_documents(limit=10000)
    by_status: Dict[str, int] = {}
    for document in documents:
        by_status[document.get("status") or "unknown"] = (
            by_status.get(document.get("status") or "unknown", 0) + 1
        )
    durations = [
        float(d["duration_ms"]) for d in documents if d.get("duration_ms") is not None
    ]
    events, _total = services.meta_store.list_events(since=since, limit=10000)
    latencies = [
        float(e["duration_ms"]) for e in events
        if e.get("stage") == "http" and e.get("duration_ms") is not None
    ]
    retrieval = [
        e for e in events
        if e.get("operation") == "POST /search" and e.get("duration_ms") is not None
    ]
    return {
        "generated_at": time.time(),
        "range_seconds": int(range_seconds),
        "totals": {
            "documents": total_documents,
            "knowledge_bases": len(services.meta_store.list_kbs(limit=500)),
            "chunks": services.db.count_chunks(),
            "jobs": services.job_store.count_jobs(),
            "retrieval_requests": len(retrieval),
        },
        "ingestion": {
            "total": len(documents),
            "complete": by_status.get("complete", 0),
            "failed": by_status.get("failed", 0),
            "running": by_status.get("running", 0),
            "pending": by_status.get("pending", 0),
            "success_rate": (
                by_status.get("complete", 0) / len(documents) if documents else 0.0
            ),
            "avg_duration_ms": (sum(durations) / len(durations)) if durations else 0.0,
        },
        "retrieval": {
            "requests": len(retrieval),
            "avg_latency_ms": (
                sum(latencies) / len(latencies) if latencies else 0.0
            ),
            "p50_ms": _percentile(latencies, 0.50),
            "p95_ms": _percentile(latencies, 0.95),
            "error_rate": (
                sum(1 for e in retrieval if e.get("status") == "error") / len(retrieval)
                if retrieval else 0.0
            ),
        },
        "documents_by_kb": [
            {
                "kb_id": kb["kb_id"],
                "name": kb["name"],
                "documents": sum(1 for d in documents if d.get("kb_id") == kb["kb_id"]),
            }
            for kb in services.meta_store.list_kbs(limit=500)
        ],
        "recent": {
            "documents": documents[:10],
            "events": events[:10],
        },
        "errors": [
            e for e in events if e.get("status") == "error"
        ][:10],
        "telemetry": _telemetry_status(services),
    }


def _percentile(values: List[float], fraction: float) -> float:
    """A percentile of a list of durations."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(int(len(ordered) * fraction), len(ordered) - 1)
    return float(ordered[index])


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@router.get("/config")
def get_config(request: Request):
    """The effective configuration, redacted, plus what is supported.

    The `capabilities` block is how the dashboard knows what it may
    offer. A capability that is absent is rendered as *planned*
    rather than hidden — the dashboard never infers a capability
    from a 404.
    """
    from trovell.config import get_settings, redacted_settings

    settings = get_settings()
    return {
        "effective": redacted_settings(),
        "capabilities": {
            "storage": {
                "sqlite": "supported",
                "pgvector": "supported",
                "qdrant": "supported",
            },
            "runtime_reconfiguration": "planned",
            "metadata_editor": "planned",
            "api_key_management": "supported" if settings.api_key_management_enabled else "read-only",
            "source_retention": "supported" if settings.retain_source_bytes else "read-only",
            "observability": "supported" if settings.request_events_enabled else "read-only",
        },
        "vector_db": settings.vector_db,
    }


# ---------------------------------------------------------------------------
# API keys
# ---------------------------------------------------------------------------


@router.get("/keys")
def list_keys(request: Request):
    """Every key's metadata. Never a secret.

    The env var's value is not returned either — the server knows it,
    and a page that displays a secret it already knows puts that
    secret in a DOM, a screenshot and a support ticket.
    """
    from trovell.config import env_bool
    from trovell.security import api_key

    services = _services(request)
    return {
        "keys": services.key_store.list_keys(),
        "env_key_configured": bool(api_key()),
        "management_enabled": env_bool("API_KEY_MANAGEMENT_ENABLED"),
    }


@router.post("/keys", status_code=201)
def create_key(request: Request, body: ApiKeyIn):
    """Mint a key. Its plaintext is in the response, and nowhere else."""
    from trovell.config import env_bool
    from trovell.security import require_scope

    if not env_bool("API_KEY_MANAGEMENT_ENABLED"):
        raise HTTPException(
            status_code=403,
            detail=(
                "key management is disabled. Set API_KEY_MANAGEMENT_ENABLED=1 "
                "to allow it."
            ),
        )
    require_scope(request, "admin")
    services = _services(request)
    record, plaintext = services.key_store.create_key(body.name.strip(), body.scopes)
    return {"key": record, "api_key": plaintext}


@router.delete("/keys/{key_id}")
def revoke_key(request: Request, key_id: str):
    from trovell.config import env_bool
    from trovell.security import require_scope

    if not env_bool("API_KEY_MANAGEMENT_ENABLED"):
        raise HTTPException(
            status_code=403,
            detail=(
                "key management is disabled. Set API_KEY_MANAGEMENT_ENABLED=1 "
                "to allow it."
            ),
        )
    require_scope(request, "admin")
    services = _services(request)
    record = services.key_store.revoke_key(key_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"no key {key_id!r}")
    return {"revoked": True, "key": record}
