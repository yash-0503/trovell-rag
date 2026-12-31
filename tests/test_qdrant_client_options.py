from unittest.mock import patch

import pytest

from trovell.adapters import QdrantAdapter, build_store

KEYS = ("QDRANT_API_KEY", "QDRANT_HTTPS", "QDRANT_TIMEOUT")
BASE = {"host": "qdrant.example", "port": 6333}


@pytest.fixture(autouse=True)
def clear_options(monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


def built():
    with patch("trovell.adapters.QdrantClient") as client:
        QdrantAdapter(host="qdrant.example", port=6333)
    client.assert_called_once()
    return client.call_args.kwargs


def test_unset_options_keep_client_defaults():
    assert built() == BASE


@pytest.mark.parametrize("empty", ["", "   "])
def test_empty_options_keep_client_defaults(monkeypatch, empty):
    for key in KEYS:
        monkeypatch.setenv(key, empty)
    assert built() == BASE


def test_build_store_passes_configured_options(monkeypatch):
    monkeypatch.setenv("QDRANT_HOST", "cloud.example")
    monkeypatch.setenv("QDRANT_PORT", "6333")
    monkeypatch.setenv("QDRANT_API_KEY", "test-key-é")
    monkeypatch.setenv("QDRANT_HTTPS", " TRUE ")
    monkeypatch.setenv("QDRANT_TIMEOUT", "60")
    with patch("trovell.adapters.QdrantClient") as client:
        build_store("qdrant")
    client.assert_called_once_with(
        host="cloud.example", port=6333, api_key="test-key-é", https=True, timeout=60
    )


@pytest.mark.parametrize(
    "value,expected",
    [("1", True), ("yes", True), ("on", True), ("0", False), ("false", False),
     ("no", False), ("OFF", False)],
)
def test_https_boolean_values(monkeypatch, value, expected):
    monkeypatch.setenv("QDRANT_HTTPS", value)
    assert built() == {**BASE, "https": expected}


@pytest.mark.parametrize("key,value", [
    ("QDRANT_HTTPS", "maybe"),
    ("QDRANT_TIMEOUT", "0"),
    ("QDRANT_TIMEOUT", "-1"),
    ("QDRANT_TIMEOUT", "1.5"),
    ("QDRANT_TIMEOUT", "nan"),
    ("QDRANT_TIMEOUT", "abc"),
])
def test_invalid_options_fail_without_creating_client(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    monkeypatch.setenv("QDRANT_API_KEY", "test-secret")
    with patch("trovell.adapters.QdrantClient") as client:
        with pytest.raises(ValueError, match=key) as error:
            QdrantAdapter(host="qdrant.example")
    client.assert_not_called()
    assert "test-secret" not in str(error.value)


def test_setup_and_doctor_use_the_supplied_configuration():
    from trovell.cli import _probe_vector_db
    from trovell.setup import store_from_values

    values = {
        "VECTOR_DB": "qdrant",
        "QDRANT_HOST": "setup.example",
        "QDRANT_PORT": "6333",
        "QDRANT_API_KEY": "setup-key",
        "QDRANT_HTTPS": "true",
        "QDRANT_TIMEOUT": "30",
    }
    expected = dict(host="setup.example", port=6333, api_key="setup-key", https=True, timeout=30)
    with patch("trovell.adapters.QdrantClient") as client:
        store_from_values(values)
    client.assert_called_once_with(**expected)
    with patch("qdrant_client.QdrantClient") as client:
        ok, _ = _probe_vector_db(values)
    assert ok
    client.assert_called_once_with(**expected)


def test_shell_environment_overrides_supplied_configuration(monkeypatch):
    from trovell import config
    from trovell.setup import store_from_values

    monkeypatch.setenv("QDRANT_TIMEOUT", "90")
    monkeypatch.setattr(config, "_SHELL_ENV", config._SHELL_ENV | frozenset({"QDRANT_TIMEOUT"}))
    with patch("trovell.adapters.QdrantClient") as client:
        store_from_values({"VECTOR_DB": "qdrant", "QDRANT_TIMEOUT": "30"})
    assert client.call_args.kwargs["timeout"] == 90
