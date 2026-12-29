"""
tests/test_search_query_length.py

``POST /search`` rejects an over-long query with 422 instead of sending
it whole to the embedder (#84).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from trovell.job_store import JobStore
from trovell.main import SearchRequest, app

LIMIT = 8192


@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("HYBRID_ENABLED", "0")
    monkeypatch.setenv("RERANK_ENABLED", "0")
    embedder = MagicMock()
    embedder.embed.return_value = [[0.0] * 8]
    embedder.dimension = 8
    embedder.health.return_value = True
    db = MagicMock()
    db.health.return_value = True
    db.count_chunks.return_value = 0
    db.collection_schema_version.return_value = 0
    db.search.return_value = []
    db.search_children.return_value = []
    db.retrieve_parents.return_value = {}
    monkeypatch.setattr("trovell.main.embedder", embedder)
    monkeypatch.setattr("trovell.main.db", db)
    monkeypatch.setattr("trovell.main.job_store", JobStore(db_path=":memory:"))
    return TestClient(app), embedder


def test_the_model_enforces_the_limit():
    assert len(SearchRequest(query="a" * LIMIT).query) == LIMIT
    with pytest.raises(ValidationError):
        SearchRequest(query="a" * (LIMIT + 1))


def test_a_query_at_the_limit_is_accepted(client):
    http, _ = client
    res = http.post("/search", json={"query": "a" * LIMIT, "rerank": False})
    assert res.status_code == 200, res.text


def test_a_query_over_the_limit_is_rejected_before_embedding(client):
    http, embedder = client
    embedder.reset_mock()
    res = http.post("/search", json={"query": "a" * (LIMIT + 1), "rerank": False})
    assert res.status_code == 422
    assert not any(
        call[0].startswith("embed") for call in embedder.method_calls
    ), "an over-long query reached the embedder"


def test_the_limit_counts_characters_not_bytes():
    SearchRequest(query="\u00e9" * LIMIT)
    SearchRequest(query="\U0001f600" * LIMIT)
    with pytest.raises(ValidationError):
        SearchRequest(query="\u00e9" * (LIMIT + 1))


def test_a_null_query_is_still_rejected(client):
    http, _ = client
    assert http.post("/search", json={"query": None}).status_code == 422
