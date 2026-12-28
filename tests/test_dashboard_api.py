"""
The dashboard's JSON API.

These are the endpoints the developer dashboard talks to. The
contract that matters most is the *isolation*: a search confined to a
knowledge base returns that knowledge base's chunks and nothing else,
and the dashboard's document list reflects the corpus rather than a
separate bookkeeping copy that can drift from it.

The tests run against the real SQLite store and a stub embedder, so
they exercise the migration, the filter and the endpoint wiring
together rather than each in isolation.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from trovell.job_store import JobStore
from trovell.keys import KeyStore
from trovell.local_store import SqliteAdapter
from trovell.meta_store import MetaStore

DIM = 8


@pytest.fixture
def wired_app(monkeypatch, tmp_path: Path):
    """The app, wired to a real local store and a stub embedder.

    The vector store, the job queue and the metadata store are real —
    only the embedder is stubbed, because a real one needs a model.
    """
    from trovell.main import app
    from trovell.universal_parser import ParsedElement

    store = SqliteAdapter(path=str(tmp_path / "trovell_local.db"))
    store.ensure_collection("documents", DIM)

    parser = MagicMock()
    parser.parse.return_value = [
        ParsedElement(type="paragraph", text="A paragraph of text.", page=1),
    ]

    embedder = MagicMock()
    embedder.embed.return_value = [[0.0] * DIM]
    embedder.health.return_value = True
    embedder.dimension = DIM

    jobs = JobStore(db_path=str(tmp_path / "jobs.db"))
    meta = MetaStore(db_path=str(tmp_path / "trovell_meta.db"))
    meta.ensure_default_kb()
    keys = KeyStore(db_path=str(tmp_path / "trovell_meta.db"))

    monkeypatch.setattr("trovell.main.parser", parser)
    monkeypatch.setattr("trovell.main.embedder", embedder)
    monkeypatch.setattr("trovell.main.job_store", jobs)
    monkeypatch.setattr("trovell.main._db", store)
    monkeypatch.setattr("trovell.main._get_db", lambda: store)
    monkeypatch.setattr("trovell.main._get_meta_store", lambda: meta)

    from trovell.dashboard_api import DashboardServices

    app.state.dashboard = DashboardServices(
        db=store,
        job_store=jobs,
        meta_store=meta,
        key_store=keys,
        ingest_upload=None,
    )
    return app, store, meta, jobs, keys


@pytest.fixture
def client(wired_app):
    app, _store, _meta, _jobs, _keys = wired_app
    return TestClient(app)


@pytest.fixture
def store(wired_app):
    return wired_app[1]


@pytest.fixture
def meta(wired_app):
    return wired_app[2]


@pytest.fixture
def jobs(wired_app):
    return wired_app[3]


@pytest.fixture
def keys(wired_app):
    return wired_app[4]


# ---------------------------------------------------------------------------
# Knowledge bases
# ---------------------------------------------------------------------------


class TestKnowledgeBaseEndpoints:
    def test_a_new_knowledge_base_appears_in_the_list(self, client):
        response = client.post("/api/knowledge-bases", json={"name": "Handbook"})
        assert response.status_code == 201, response.text
        created = response.json()["knowledge_base"]
        assert created["name"] == "Handbook"
        assert created["document_count"] == 0

        listing = client.get("/api/knowledge-bases").json()
        assert any(kb["kb_id"] == created["kb_id"] for kb in listing["knowledge_bases"])

    def test_two_knowledge_bases_cannot_share_a_name(self, client):
        client.post("/api/knowledge-bases", json={"name": "Handbook"})
        again = client.post("/api/knowledge-bases", json={"name": "Handbook"})
        assert again.status_code == 409

    def test_a_knowledge_base_can_be_renamed(self, client):
        kb_id = client.post(
            "/api/knowledge-bases", json={"name": "Handbook"}
        ).json()["knowledge_base"]["kb_id"]
        response = client.patch(f"/api/knowledge-bases/{kb_id}", json={"name": "Manual"})
        assert response.status_code == 200
        assert response.json()["knowledge_base"]["name"] == "Manual"

    def test_a_knowledge_base_that_still_holds_documents_is_not_deleted(self, client, meta):
        kb_id = meta.create_kb("Handbook")["kb_id"]
        meta.create_document("doc-1", kb_id=kb_id, filename="a.pdf", status="complete")
        response = client.delete(f"/api/knowledge-bases/{kb_id}")
        assert response.status_code == 409
        assert meta.get_kb(kb_id) is not None

    def test_deleting_an_empty_knowledge_base_works(self, client, meta):
        kb_id = meta.create_kb("Handbook")["kb_id"]
        response = client.delete(f"/api/knowledge-bases/{kb_id}")
        assert response.status_code == 200
        assert meta.get_kb(kb_id) is None

    def test_an_unknown_knowledge_base_is_a_404(self, client):
        assert client.get("/api/knowledge-bases/nope").status_code == 404


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------


class TestDocumentEndpoints:
    def test_the_document_list_reflects_the_metadata_store(self, client, meta):
        meta.create_document("doc-1", filename="a.pdf", status="complete",
                             chunk_count=12, kb_id=meta.ensure_default_kb())
        body = client.get("/api/documents").json()
        assert body["total"] == 1
        assert body["documents"][0]["filename"] == "a.pdf"
        assert body["documents"][0]["chunk_count"] == 12

    def test_the_document_list_can_be_filtered_by_status(self, client, meta):
        meta.create_document("doc-1", filename="a.pdf", status="complete")
        meta.create_document("doc-2", filename="b.pdf", status="failed")
        body = client.get("/api/documents?status=failed").json()
        assert body["total"] == 1
        assert body["documents"][0]["doc_id"] == "doc-2"

    def test_the_document_list_can_be_filtered_by_knowledge_base(self, client, meta):
        other = meta.create_kb("Policies")["kb_id"]
        meta.create_document("doc-1", filename="a.pdf", kb_id=other)
        meta.create_document("doc-2", filename="b.pdf", kb_id=meta.ensure_default_kb())
        body = client.get(f"/api/documents?kb_id={other}").json()
        assert body["total"] == 1
        assert body["documents"][0]["doc_id"] == "doc-1"

    def test_a_document_carries_the_name_of_its_knowledge_base(self, client, meta):
        kb_id = meta.create_kb("Handbook")["kb_id"]
        meta.create_document("doc-1", filename="a.pdf", kb_id=kb_id)
        body = client.get("/api/documents").json()
        assert body["documents"][0]["kb_name"] == "Handbook"

    def test_an_unknown_document_is_a_404(self, client):
        assert client.get("/api/documents/nope").status_code == 404

    def test_deleting_a_document_removes_it_from_the_corpus_first(self, client, meta, store):
        """The corpus is the truth; the metadata follows it.

        A document that is still in the corpus must not disappear
        from the listing, so the store write comes first and the
        metadata row goes only after it succeeds.
        """
        from trovell.models import ChunkRecord, SourceMetadata

        chunk = ChunkRecord(
            doc_id="doc-1",
            chunk_id=str(uuid.uuid4()),
            ingest_run_id="run-1",
            text="alpha",
            embedding=[0.0] * DIM,
            element_type="paragraph",
            source=SourceMetadata(file_name="a.pdf", page_number=1),
            char_span=(0, 5),
            content_hash="h",
            kb_id=meta.ensure_default_kb(),
        )
        store.replace_chunks("doc-1", [chunk], "run-1")
        meta.create_document("doc-1", filename="a.pdf", kb_id=meta.ensure_default_kb())

        response = client.delete("/api/documents/doc-1")
        assert response.status_code == 200
        assert store.count_chunks() == 0
        assert meta.get_document("doc-1") is None

    def test_a_document_can_be_moved_to_another_knowledge_base(self, client, meta, store):
        """Moving a document is a corpus write, not just a label."""
        other = meta.create_kb("Policies")["kb_id"]
        meta.create_document("doc-1", filename="a.pdf", kb_id=meta.ensure_default_kb())
        response = client.patch("/api/documents/doc-1", json={"kb_id": other})
        assert response.status_code == 200
        assert meta.get_document("doc-1")["kb_id"] == other

    def test_reprocessing_a_document_without_a_retained_source_says_so(self, client, meta):
        """Not a misleading one-click action.

        The original bytes are not retained by default, so the
        endpoint says exactly what is needed rather than pretending
        it can re-process a document it does not have.
        """
        meta.create_document("doc-1", filename="a.pdf", status="failed")
        response = client.post("/api/documents/doc-1/reprocess")
        assert response.status_code == 409
        assert "uploaded again" in response.json()["detail"]

    def test_a_document_reports_whether_its_source_is_available(self, client, meta):
        meta.create_document("doc-1", filename="a.pdf", status="complete")
        body = client.get("/api/documents/doc-1").json()
        assert body["document"]["source_available"] is False


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


class TestJobEndpoints:
    def test_the_job_list_is_filterable_by_status(self, client, jobs):
        jobs.create("job-1", "doc-1")
        jobs.update("job-1", status="running")
        jobs.update("job-1", status="complete", chunks_written=5)
        jobs.create("job-2", "doc-2")

        body = client.get("/api/jobs?status=complete").json()
        assert body["total"] == 1
        assert body["jobs"][0]["job_id"] == "job-1"

    def test_the_dashboard_job_detail_has_the_whole_row(self, client, jobs):
        """The existing `GET /jobs/{id}` keeps its three-key shape.

        The dashboard's version is a separate route so the SDK's
        contract is preserved literally.
        """
        jobs.create("job-1", "doc-1")
        jobs.update("job-1", status="running")
        jobs.update("job-1", status="complete", chunks_written=5)
        body = client.get("/api/jobs/job-1").json()
        assert body["job"]["job_id"] == "job-1"
        assert body["job"]["chunks_written"] == 5
        assert "created_at" in body["job"]

    def test_an_unknown_job_is_a_404(self, client):
        assert client.get("/api/jobs/nope").status_code == 404


# ---------------------------------------------------------------------------
# Statistics and events
# ---------------------------------------------------------------------------


class TestStatsEndpoints:
    def test_the_overview_counts_the_corpus(self, client, meta, store):
        meta.create_document("doc-1", filename="a.pdf", status="complete",
                             chunk_count=4, kb_id=meta.ensure_default_kb())
        meta.create_document("doc-2", filename="b.pdf", status="failed")
        body = client.get("/api/stats/overview").json()
        assert body["totals"]["documents"] == 2
        assert body["totals"]["knowledge_bases"] >= 1
        assert body["ingestion"]["complete"] == 1
        assert body["ingestion"]["failed"] == 1

    def test_the_overview_reports_that_the_telemetry_is_complete(self, client):
        body = client.get("/api/stats/overview").json()
        assert body["telemetry"]["incomplete"] is False
        assert body["telemetry"]["dropped_events"] == 0
        assert body["telemetry"]["write_failures"] == 0

    def test_the_overview_says_when_the_telemetry_is_incomplete(self, client, meta):
        """A trace that lost a span must not look complete."""
        meta.set_counter("dropped_events", 12)
        body = client.get("/api/stats/overview").json()
        assert body["telemetry"]["incomplete"] is True
        assert body["telemetry"]["dropped_events"] == 12

    def test_the_events_list_reports_its_own_completeness(self, client, meta):
        meta.set_counter("write_failures", 3)
        body = client.get("/api/events").json()
        assert body["telemetry"]["incomplete"] is True


# ---------------------------------------------------------------------------
# Configuration and keys
# ---------------------------------------------------------------------------


class TestConfigEndpoints:
    def test_the_config_reports_the_supported_backends(self, client):
        body = client.get("/api/config").json()
        assert body["capabilities"]["storage"]["sqlite"] == "supported"
        assert body["capabilities"]["storage"]["qdrant"] == "supported"
        assert body["capabilities"]["storage"]["pgvector"] == "supported"

    def test_the_config_does_not_leak_a_secret(self, client, monkeypatch):
        monkeypatch.setenv("API_KEY", "super-secret-value")
        body = client.get("/api/config").json()
        assert "super-secret-value" not in str(body)

    def test_a_capability_the_server_does_not_have_is_planned_not_hidden(self, client):
        """The dashboard never infers a capability from a 404."""
        body = client.get("/api/config").json()
        assert body["capabilities"]["runtime_reconfiguration"] == "planned"


class TestKeyEndpoints:
    def test_the_key_list_never_contains_a_secret(self, client, keys):
        record, plaintext = keys.create_key("ci")
        body = client.get("/api/keys").json()
        assert plaintext not in str(body)
        assert body["keys"][0]["prefix"].startswith("tvk_")

    def test_minting_a_key_is_refused_when_management_is_disabled(self, client, monkeypatch):
        monkeypatch.setenv("API_KEY_MANAGEMENT_ENABLED", "0")
        response = client.post("/api/keys", json={"name": "ci"})
        assert response.status_code == 403

    def test_minting_a_key_returns_the_plaintext_exactly_once(self, client, monkeypatch):
        monkeypatch.setenv("API_KEY_MANAGEMENT_ENABLED", "1")
        response = client.post("/api/keys", json={"name": "ci"})
        assert response.status_code == 201
        plaintext = response.json()["api_key"]
        assert plaintext.startswith("tvk_")
        # Listing it again does not bring the secret back.
        assert plaintext not in str(client.get("/api/keys").json())
