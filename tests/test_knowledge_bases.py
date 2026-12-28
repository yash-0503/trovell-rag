"""
Knowledge bases: the migration, and the isolation.

The product has exactly one vector collection, so a knowledge base is
a *grouping* enforced by a filter over the chunks rather than by
separate storage. That makes two things load-bearing, and this file
is what holds them in place:

  * every chunk belongs to a knowledge base — the migration brings a
    corpus that predates them into the default one, and an untagged
    chunk is a hole in the isolation;
  * a search scoped to a knowledge base returns that knowledge base's
    chunks and nothing else — no leakage through the vector search,
    through the lexical fusion, or through the parent resolution.
"""

import uuid
from pathlib import Path

import pytest

from trovell.filters import ChunkFilter
from trovell.local_store import SqliteAdapter
from trovell.meta_store import DEFAULT_KB_ID, MetaStore
from trovell.migration import migrate_legacy_corpus
from trovell.models import ChunkRecord, SourceMetadata

DIM = 8


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def store(tmp_path: Path):
    adapter = SqliteAdapter(path=str(tmp_path / "trovell_local.db"))
    adapter.ensure_collection("documents", DIM)
    return adapter


@pytest.fixture
def meta(tmp_path: Path):
    return MetaStore(db_path=str(tmp_path / "trovell_meta.db"))


def _embedder():
    """A deterministic embedder: a word hash, normalised.

    Not a semantic embedding, and it does not pretend to be. It is a
    real similarity function over real text — text sharing words gets
    vectors closer together — which is enough for the isolation
    questions this file asks.
    """
    import hashlib
    import math

    class _HashEmbedder:
        dimension = DIM

        def embed(self, texts):
            out = []
            for text in texts:
                vec = [0.0] * DIM
                for word in str(text).lower().split():
                    bucket = int(hashlib.sha256(word.encode()).hexdigest(), 16) % DIM
                    vec[bucket] += 1.0
                norm = math.sqrt(sum(v * v for v in vec)) or 1.0
                out.append([v / norm for v in vec])
            return out

        def health(self):
            return True

    return _HashEmbedder()


def _chunk(doc_id: str, text: str, kb_id, run_id="run-1", index=0) -> ChunkRecord:
    return ChunkRecord(
        doc_id=doc_id,
        chunk_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{doc_id}|{run_id}|{index}")),
        ingest_run_id=run_id,
        text=text,
        embedding=_embedder().embed([text])[0],
        element_type="paragraph",
        source=SourceMetadata(file_name=f"{doc_id}.pdf", page_number=1),
        char_span=(0, len(text)),
        content_hash=run_id,
        chunking_strategy="baseline",
        kb_id=kb_id,
    )


def _kb(meta, name: str) -> str:
    """Create a knowledge base and return its id."""
    return meta.create_kb(name)["kb_id"]


def _write(store, doc_id: str, text: str, kb_id, run_id="run-1"):
    chunk = _chunk(doc_id, text, kb_id, run_id)
    store.replace_chunks(doc_id, [chunk], run_id)


# ---------------------------------------------------------------------------
# The migration
# ---------------------------------------------------------------------------


class TestLegacyMigration:
    def test_a_corpus_with_no_knowledge_bases_is_filed_under_the_default_one(
        self, store, meta
    ):
        """A corpus ingested before knowledge bases existed still works.

        Without the migration, a knowledge-base-scoped search would
        return nothing from this corpus — silently, with no error.
        """
        # A chunk written the way the old code wrote it: no kb_id.
        legacy = _chunk("legacy-doc", "retention policy", None)
        assert legacy.kb_id is None
        store.replace_chunks("legacy-doc", [legacy], "run-1")

        report = migrate_legacy_corpus(store, meta)

        assert report["ran"] is True
        assert report["documents"] == 1
        assert report["errors"] == []

        document = meta.get_document("legacy-doc")
        assert document is not None, "the legacy document has no row at all"
        assert document["kb_id"] == DEFAULT_KB_ID
        assert document["status"] == "complete"
        assert document["chunk_count"] == 1

        # The chunk itself is re-tagged, not just the row. This is the
        # part that matters: the filter reads the chunk.
        chunks = store.list_chunks()
        assert [c["kb_id"] for c in chunks] == [DEFAULT_KB_ID]

    def test_the_migration_runs_once_and_says_so_the_second_time(self, store, meta):
        _write(store, "doc-a", "alpha", None)
        migrate_legacy_corpus(store, meta)
        again = migrate_legacy_corpus(store, meta)
        assert again["ran"] is False
        assert again["reason"] == "already migrated"

    def test_a_chunk_written_without_a_knowledge_base_is_not_left_behind(self, store, meta):
        """The untagged state must not be a permanent state.

        A chunk with no knowledge base is invisible to every scoped
        search, and it is a hole in the isolation the filter exists to
        provide.
        """
        _write(store, "doc-a", "alpha", None)
        migrate_legacy_corpus(store, meta)
        assert all(c["kb_id"] for c in store.list_chunks()), (
            "a chunk with no knowledge base survived the migration"
        )

    def test_the_migration_leaves_an_already_filed_document_alone(self, store, meta):
        """A document that is already in a knowledge base keeps it."""
        other = _kb(meta, "Handbook")
        _write(store, "doc-a", "alpha", other)
        migrate_legacy_corpus(store, meta)

        document = meta.get_document("doc-a")
        assert document["kb_id"] == other
        assert [c["kb_id"] for c in store.list_chunks()] == [other]

    def test_one_unmigratable_document_does_not_stop_the_others(self, store, meta):
        _write(store, "doc-a", "alpha", None)
        _write(store, "doc-b", "beta", None)

        original = store.set_document_kb

        def _fail_on_doc_b(doc_id, kb_id):
            if doc_id == "doc-b":
                raise RuntimeError("boom")
            return original(doc_id, kb_id)

        store.set_document_kb = _fail_on_doc_b
        report = migrate_legacy_corpus(store, meta)
        store.set_document_kb = original

        assert len(report["errors"]) == 1
        assert "doc-b" in report["errors"][0]
        assert meta.get_document("doc-a") is not None


# ---------------------------------------------------------------------------
# Isolation
# ---------------------------------------------------------------------------


class TestKnowledgeBaseIsolation:
    def test_a_scoped_search_returns_only_that_knowledge_base(self, store, meta):
        handbook = _kb(meta, "Handbook")
        policies = _kb(meta, "Policies")
        _write(store, "doc-h", "retention policy handbook", handbook)
        _write(store, "doc-p", "retention policy appendix", policies)

        hits = store.search(
            _embedder().embed(["retention policy"])[0],
            top_k=10,
            filter=ChunkFilter(kb_ids=(handbook,)),
        )
        assert hits, "the scoped search returned nothing"
        assert {h["doc_id"] for h in hits} == {"doc-h"}

    def test_a_scoped_search_returns_nothing_from_another_knowledge_base(self, store, meta):
        """The whole point: the filter is enforced at the source."""
        handbook = _kb(meta, "Handbook")
        _write(store, "doc-p", "retention policy appendix", _kb(meta, "Policies"))

        hits = store.search(
            _embedder().embed(["retention policy"])[0],
            top_k=10,
            filter=ChunkFilter(kb_ids=(handbook,)),
        )
        assert hits == [], "a search leaked a chunk from another knowledge base"

    def test_an_untagged_chunk_is_not_returned_by_a_scoped_search(self, store, meta):
        """The isolation does not depend on the migration having run.

        An untagged chunk is excluded rather than included, so a
        knowledge base can never pick up a chunk that was never filed
        under it.
        """
        handbook = _kb(meta, "Handbook")
        _write(store, "doc-legacy", "retention policy", None)

        hits = store.search(
            _embedder().embed(["retention policy"])[0],
            top_k=10,
            filter=ChunkFilter(kb_ids=(handbook,)),
        )
        assert hits == []

    def test_an_unfiltered_search_still_returns_everything(self, store, meta):
        """Backwards compatibility: no filter means no filter."""
        handbook = _kb(meta, "Handbook")
        _write(store, "doc-h", "retention policy handbook", handbook)
        _write(store, "doc-p", "retention policy appendix", _kb(meta, "Policies"))

        hits = store.search(
            _embedder().embed(["retention policy"])[0], top_k=10
        )
        assert {h["doc_id"] for h in hits} == {"doc-h", "doc-p"}

    def test_the_document_filter_narrows_the_result(self, store, meta):
        _write(store, "doc-h", "alpha beta", _kb(meta, "Handbook"))
        _write(store, "doc-p", "alpha gamma", _kb(meta, "Policies"))

        hits = store.search(
            _embedder().embed(["alpha"])[0],
            top_k=10,
            filter=ChunkFilter(doc_ids=("doc-h",)),
        )
        assert {h["doc_id"] for h in hits} == {"doc-h"}

    def test_the_element_type_filter_narrows_the_result(self, store, meta):
        table = _chunk("doc-t", "a table of numbers", "kb-1")
        table.element_type = "table"
        store.replace_chunks("doc-t", [table], "run-1")
        para = _chunk("doc-p", "a paragraph of words", "kb-1", run_id="run-2")
        store.replace_chunks("doc-p", [para], "run-2")

        hits = store.search(
            _embedder().embed(["a table of numbers"])[0],
            top_k=10,
            filter=ChunkFilter(element_types=("table",)),
        )
        assert {h["doc_id"] for h in hits} == {"doc-t"}

    def test_a_hit_carries_the_knowledge_base_it_came_from(self, store, meta):
        handbook = _kb(meta, "Handbook")
        _write(store, "doc-h", "alpha", handbook)
        hits = store.search(_embedder().embed(["alpha"])[0], top_k=5)
        assert hits[0]["kb_id"] == handbook
