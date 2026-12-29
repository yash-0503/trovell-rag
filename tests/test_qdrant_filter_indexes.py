from unittest.mock import MagicMock

import pytest
from qdrant_client.models import PayloadSchemaType

from trovell.adapters import QdrantAdapter


def make_adapter(exists=False):
    client = MagicMock()
    client.collection_exists.return_value = exists
    client.get_collection.return_value.config.params.vectors.size = 4
    adapter = QdrantAdapter.__new__(QdrantAdapter)
    adapter.client = client
    return adapter, client


EXPECTED = {
    "schema_version": PayloadSchemaType.INTEGER,
    "doc_id": PayloadSchemaType.KEYWORD,
    "ingest_run_id": PayloadSchemaType.KEYWORD,
    "is_parent": PayloadSchemaType.BOOL,
}


@pytest.mark.parametrize("exists", [False, True])
def test_ensure_collection_creates_all_filter_indexes(exists):
    adapter, client = make_adapter(exists)
    adapter.ensure_collection("documents", 4)
    calls = [c.kwargs for c in client.create_payload_index.call_args_list]
    assert {c["field_name"]: c["field_schema"] for c in calls} == EXPECTED
    assert len(calls) == len(EXPECTED)
    assert all(c["collection_name"] == "documents" for c in calls)


@pytest.mark.parametrize("failing", list(EXPECTED))
def test_one_refused_index_does_not_stop_the_others(failing, caplog):
    adapter, client = make_adapter(True)

    def create(**kwargs):
        if kwargs["field_name"] == failing:
            raise RuntimeError("index refused")

    client.create_payload_index.side_effect = create
    with caplog.at_level("WARNING"):
        adapter.ensure_collection("documents", 4)
    called = [c.kwargs["field_name"] for c in client.create_payload_index.call_args_list]
    assert called == list(EXPECTED)
    assert f"could not create the {failing} payload index" in caplog.text


def test_repeated_ensure_requests_the_same_indexes():
    adapter, client = make_adapter(True)
    adapter.ensure_collection("documents", 4)
    first = list(client.create_payload_index.call_args_list)
    client.create_payload_index.reset_mock()
    adapter.ensure_collection("documents", 4)
    assert client.create_payload_index.call_args_list == first
    assert len(first) == len(EXPECTED)
