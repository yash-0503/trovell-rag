"""
tests/test_pgvector_indexes_live.py

The pgvector backend's vector index, against a real Postgres.

The mocked tests in `test_pgvector_indexes.py` pin what the adapter
*asks* for. They cannot check that the server accepts the DDL, that
the planner picks the index, or that an index-backed search still
returns the same rows as the scan it replaced. Those are the things
that break silently: a DDL Postgres rejects leaves the table
unindexed, and an index the planner ignores leaves every query a
sequential scan.

They skip when no server is reachable:

    PG_CONN=postgresql://user:pass@localhost:5432/db \\
        pytest tests/test_pgvector_indexes_live.py

The pgvector extension is needed, so a plain Postgres will not do —
the project's own compose profile does:

    docker compose --profile pgvector up -d pgvector

The tests work in a schema of their own (`trovell_live_test`), so the
server's own `chunks` table is left alone.
"""

from __future__ import annotations

import json
import random
import uuid

import pytest

from tests.pg_live import (
    drop_chunks_table,
    ensure_schema,
    live_dsn,
    pg_available,
)
from trovell.adapters import (
    _PG_CHILDREN_INDEX,
    _PG_INDEXES,
    _PG_IS_PARENT_FALSE,
    _PG_OLD_CHILDREN_INDEX,
    _pg_index_valid,
)
from trovell.models import ChunkRecord, SourceMetadata

DIM = 4
CORPUS = 20000
PARENT_EVERY = 10
SEED = 1234


def _rand_unit(rng):
    v = [rng.gauss(0, 1) for _ in range(DIM)]
    n = sum(x * x for x in v) ** 0.5
    return [x / n for x in v]


def _record(rng, i, is_parent):
    return ChunkRecord(
        doc_id=f"doc-{i // 50}",
        chunk_id=str(uuid.UUID(int=i)),
        ingest_run_id="run-1",
        text=f"chunk {i}",
        embed_text=f"chunk {i}",
        element_type="paragraph",
        source=SourceMetadata(file_name=f"f{i}.txt", page_number=1),
        char_span=(0, 1),
        content_hash=f"h{i}",
        schema_version=1,
        is_parent=is_parent,
        child_ids=[],
        embedding=_rand_unit(rng),
    )


def _pg_available() -> bool:
    return pg_available()


@pytest.mark.skipif(not _pg_available(), reason="no live Postgres at PG_CONN")
class TestPgVectorIndexesLive:
    @pytest.fixture(scope="class")
    def adapter(self):
        from trovell.adapters import PgVectorAdapter

        ensure_schema()
        dsn = live_dsn()
        # Start from an empty table so the run is repeatable: the
        # adapter checks the table's vector dimension when the
        # table is already there, and it cannot create the table
        # it checks against.
        drop_chunks_table(dsn)

        adapter = PgVectorAdapter(conn_info=dsn)
        adapter.ensure_collection("documents", DIM)

        rng = random.Random(SEED)
        adapter.upsert([
            _record(rng, i, i % PARENT_EVERY == 0) for i in range(CORPUS)
        ])
        with adapter.pool.connection() as conn:
            conn.execute("ANALYZE chunks")
        yield adapter
        adapter.close()

    def test_the_vector_and_doc_id_indexes_exist(self, adapter):
        """Without these, every search is a sequential scan with a
        full sort and every ingest deletes by scanning the table."""
        with adapter.pool.connection() as conn:
            rows = conn.execute(
                "SELECT c.relname, i.indisvalid, pg_get_indexdef(i.indexrelid) "
                "FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                "WHERE i.indrelid = to_regclass('chunks')"
            ).fetchall()
        indexes = {name: (valid, ddl) for name, valid, ddl in rows}
        assert indexes["idx_chunks_embedding_hnsw"][0] is True
        assert "USING hnsw" in indexes["idx_chunks_embedding_hnsw"][1]
        assert "vector_cosine_ops" in indexes["idx_chunks_embedding_hnsw"][1]
        assert indexes["idx_chunks_doc_id"][0] is True
        assert "(doc_id)" in indexes["idx_chunks_doc_id"][1]
        assert indexes["idx_chunks_embedding_hnsw_children_v2"][0] is True
        assert "WHERE" in indexes["idx_chunks_embedding_hnsw_children_v2"][1]

    def test_the_search_uses_the_vector_index(self, adapter):
        """The plan is the proof: an `Index Scan using
        idx_chunks_embedding_hnsw` is an index-backed search, a
        `Seq Scan` is the bug this index exists to fix."""
        rng = random.Random(SEED)
        q = _rand_unit(rng)
        with adapter.pool.connection() as conn:
            plan = " ".join(
                row[0] for row in conn.execute(
                    "EXPLAIN SELECT chunk_id FROM chunks "
                    "ORDER BY embedding <=> %s::vector LIMIT 10",
                    (q,),
                ).fetchall()
            )
        assert "idx_chunks_embedding_hnsw" in plan
        assert "Seq Scan" not in plan

    def test_the_filtered_search_uses_the_partial_index(self, adapter):
        """The v1 filter lives inside the index, so a filtered search
        still answers with `top_k` rows."""
        rng = random.Random(SEED)
        q = _rand_unit(rng)
        with adapter.pool.connection() as conn:
            plan = " ".join(
                row[0] for row in conn.execute(
                    "EXPLAIN SELECT chunk_id FROM chunks "
                    f"WHERE {_PG_IS_PARENT_FALSE} "
                    "ORDER BY embedding <=> %s::vector LIMIT 10",
                    (q,),
                ).fetchall()
            )
        assert "idx_chunks_embedding_hnsw_children_v2" in plan
        assert "Seq Scan" not in plan

    def test_the_filtered_search_returns_top_k_rows(self, adapter):
        """A filtered search must not come back short.

        This is what the partial index buys: with the filter applied
        after the ANN scan, the search can return fewer rows than
        asked for.
        """
        rng = random.Random(SEED)
        for _ in range(5):
            q = _rand_unit(rng)
            assert len(adapter.search_children(q, top_k=10)) == 10

    def test_the_delete_by_doc_id_uses_the_doc_id_index(self, adapter):
        """`replace_chunks` and `delete_stale_chunks` delete by
        `doc_id`; without the index, every ingest scans the table."""
        with adapter.pool.connection() as conn:
            plan = " ".join(
                row[0] for row in conn.execute(
                    "EXPLAIN DELETE FROM chunks "
                    "WHERE doc_id = %s AND ingest_run_id != %s",
                    ("doc-3", "run-1"),
                ).fetchall()
            )
        assert "idx_chunks_doc_id" in plan
        assert "Seq Scan" not in plan

    def test_the_indexed_search_finds_the_same_rows_as_the_scan(self, adapter):
        """An index may answer approximately, but it must not answer
        differently: the rows it returns are the rows the sequential
        scan returned."""
        rng = random.Random(SEED + 1)
        queries = [_rand_unit(rng) for _ in range(5)]
        with adapter.pool.connection() as conn:
            for q in queries:
                exact = [
                    str(row[0]) for row in conn.execute(
                        "SELECT chunk_id FROM chunks "
                        "ORDER BY embedding <=> %s::vector LIMIT 10",
                        (q,),
                    ).fetchall()
                ]
                indexed = [
                    hit["chunk_id"] for hit in adapter.search(q, top_k=10)
                ]
                assert indexed == exact

    def test_an_upsert_still_works_against_the_indexed_table(self, adapter):
        """The write path runs `INSERT ... ON CONFLICT DO UPDATE`
        against a table the HNSW index now maintains."""
        rng = random.Random(SEED)
        record = _record(rng, 0, False)
        adapter.upsert([record])
        adapter.upsert([record])
        assert adapter.count_chunks() == CORPUS


@pytest.mark.skipif(not _pg_available(), reason="no live Postgres at PG_CONN")
class TestIsParentFilterLive:
    @pytest.fixture
    def adapter(self):
        from trovell.adapters import PgVectorAdapter

        ensure_schema()
        dsn = live_dsn()
        drop_chunks_table(dsn)
        adapter = PgVectorAdapter(conn_info=dsn)
        adapter.ensure_collection("documents", DIM)
        yield adapter
        adapter.close()

    @staticmethod
    def _insert(adapter, i, payload):
        """Write a row the way a producer outside this library would."""
        chunk_id = str(uuid.UUID(int=i))
        with adapter.pool.connection() as conn:
            conn.execute(
                "INSERT INTO chunks (chunk_id, doc_id, embedding, payload) "
                "VALUES (%s, 'doc', '[1,0,0,0]', %s)",
                (chunk_id, json.dumps(payload)),
            )
        return chunk_id

    def test_a_malformed_is_parent_is_not_a_parent(self, adapter):
        """One `is_parent` that is not a boolean used to fail every
        filtered search."""
        children = {
            self._insert(adapter, i, payload)
            for i, payload in enumerate([
                {"is_parent": "maybe"},
                {"is_parent": False},
                {"is_parent": None},
                {},
            ])
        }
        self._insert(adapter, 10, {"is_parent": True})
        hits = adapter.search_children([1.0, 0.0, 0.0, 0.0], top_k=10)
        assert {hit["chunk_id"] for hit in hits} == children

    def test_the_old_children_index_is_replaced(self, adapter):
        """An index from an earlier release has the cast in it, so it
        rejects the malformed row at write time."""
        with adapter.pool.connection() as conn:
            conn.execute("DROP INDEX idx_chunks_embedding_hnsw_children_v2")
            conn.execute(
                "CREATE INDEX idx_chunks_embedding_hnsw_children "
                "ON chunks USING hnsw (embedding vector_cosine_ops) "
                "WHERE COALESCE((payload->>'is_parent')::boolean, false) = false"
            )
        adapter.ensure_collection("documents", DIM)
        with adapter.pool.connection() as conn:
            names = {
                row[0] for row in conn.execute(
                    "SELECT c.relname FROM pg_index i "
                    "JOIN pg_class c ON c.oid = i.indexrelid "
                    "WHERE i.indrelid = to_regclass('chunks') AND i.indisvalid"
                ).fetchall()
            }
        assert "idx_chunks_embedding_hnsw_children_v2" in names
        assert "idx_chunks_embedding_hnsw_children" not in names
        self._insert(adapter, 1, {"is_parent": "maybe"})

    def test_the_old_children_index_is_kept_until_the_new_one_is_valid(
        self, adapter, monkeypatch, caplog
    ):
        """A failed build must not leave the table with neither index,
        and the next good build replaces the old one."""
        old, new = _PG_OLD_CHILDREN_INDEX, _PG_CHILDREN_INDEX

        def valid():
            with adapter.pool.connection() as conn:
                return _pg_index_valid(conn, old), _pg_index_valid(conn, new)

        with adapter.pool.connection() as conn:
            conn.execute(f"DROP INDEX {new}")
            conn.execute(
                f"CREATE INDEX {old} "
                "ON chunks USING hnsw (embedding vector_cosine_ops) "
                "WHERE COALESCE((payload->>'is_parent')::boolean, false) = false"
            )
        with monkeypatch.context() as patch:
            patch.setattr("trovell.adapters._PG_INDEXES", tuple(
                (name, f"{ddl} AND no_such_column" if name == new else ddl, needs)
                for name, ddl, needs in _PG_INDEXES
            ))
            with caplog.at_level("ERROR", logger="ingest.adapters"):
                adapter.ensure_collection("documents", DIM)
        assert valid() == (True, None)
        assert f"old {old} index is kept" in caplog.text
        adapter.ensure_collection("documents", DIM)
        assert valid() == (None, True)
