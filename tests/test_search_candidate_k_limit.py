"""
tests/test_search_candidate_k_limit.py

POST /search caps candidate_k so one request cannot rerank an unbounded
number of candidates (#83).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from trovell.job_store import JobStore
from trovell.main import SearchRequest, app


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


@pytest.mark.parametrize("value", [1, 30, 1000])
def test_candidate_k_up_to_the_cap_is_accepted(client, value):
    http, _ = client
    res = http.post("/search", json={"query": "x", "rerank": False, "candidate_k": value})
    assert res.status_code == 200, res.text


@pytest.mark.parametrize("value", [1001, 100000000])
@pytest.mark.parametrize("rerank", [False, True])
def test_candidate_k_above_the_cap_is_rejected_before_embedding(client, value, rerank):
    http, embedder = client
    embedder.reset_mock()
    res = http.post("/search", json={"query": "x", "rerank": rerank, "candidate_k": value})
    assert res.status_code == 422, res.text
    assert not any(call[0].startswith("embed") for call in embedder.method_calls)


@pytest.mark.parametrize("extra", [{}, {"candidate_k": None}])
def test_missing_or_null_candidate_k_keeps_the_default(client, extra):
    http, _ = client
    res = http.post("/search", json={"query": "x", "rerank": False, **extra})
    assert res.status_code == 200, res.text


@pytest.mark.parametrize("value", [0, -1])
def test_non_positive_candidate_k_keeps_its_error(client, value):
    http, _ = client
    res = http.post("/search", json={"query": "x", "rerank": False, "candidate_k": value})
    assert res.status_code == 422
    assert res.json()["detail"] == "candidate_k must be positive"


def test_the_cap_is_documented_on_the_field():
    schema = SearchRequest.model_json_schema()["properties"]["candidate_k"]
    assert "Maximum 1000" in schema["description"]
    assert any(option.get("maximum") == 1000 for option in schema["anyOf"])
