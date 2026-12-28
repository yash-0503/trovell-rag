"""
The dashboard's security posture.

Three things are load-bearing, and each of them has a way of going
wrong quietly:

  * the dashboard's *shell* has to load before a key exists, because
    that is where the key is entered — but every byte of data behind
    it must still be behind the token;
  * serving beyond this machine must take two deliberate acts, not
    one, so an accidental `--host 0.0.0.0` does not open an ingest
    endpoint to the network;
  * the managed keys must never give their secret back.
"""

from __future__ import annotations

import pytest

from trovell.security import (
    _is_open_path,
    check_network_exposure,
    is_loopback,
    require_scope,
)


class TestOpenPaths:
    def test_the_dashboard_shell_is_open(self):
        """It has to load before a key exists.

        It holds no corpus data, no configuration and no secret. The
        page is where the key is typed in.
        """
        assert _is_open_path("/dashboard") is True
        assert _is_open_path("/dashboard/") is True
        assert _is_open_path("/dashboard/overview") is True

    def test_health_is_open(self):
        assert _is_open_path("/health") is True

    def test_the_data_endpoints_are_not_open(self):
        """The shell is open; the data behind it is not."""
        assert _is_open_path("/api/documents") is False
        assert _is_open_path("/api/knowledge-bases") is False
        assert _is_open_path("/api/stats/overview") is False
        assert _is_open_path("/api/events") is False
        assert _is_open_path("/api/keys") is False

    def test_the_product_api_is_not_open(self):
        assert _is_open_path("/search") is False
        assert _is_open_path("/ingest") is False
        assert _is_open_path("/jobs") is False
        assert _is_open_path("/preview") is False

    def test_the_schema_browsers_are_not_open(self):
        """They describe the whole API surface."""
        assert _is_open_path("/docs") is False
        assert _is_open_path("/openapi.json") is False
        assert _is_open_path("/redoc") is False

    def test_a_path_that_merely_starts_with_dashboard_is_not_open(self):
        """The prefix match is on a path *segment*.

        `/dashboard-secret` is a different route from `/dashboard`,
        and it must not inherit the exemption.
        """
        assert _is_open_path("/dashboard-secret") is False
        assert _is_open_path("/dashboardx/documents") is False


class TestNetworkExposure:
    def test_loopback_is_recognised(self):
        assert is_loopback("127.0.0.1") is True
        assert is_loopback("localhost") is True
        assert is_loopback("::1") is True
        assert is_loopback("") is True
        assert is_loopback(None) is True

    def test_a_public_address_is_not_loopback(self):
        assert is_loopback("0.0.0.0") is False
        assert is_loopback("192.168.1.10") is False

    def test_loopback_needs_nothing_extra(self):
        """The default case: nothing to configure."""
        check_network_exposure("127.0.0.1")

    def test_a_public_address_without_a_key_is_refused(self, monkeypatch):
        """The important case.

        Without a key every endpoint — ingest, search, the dashboard
        — would be open to anyone who could route to the server.
        """
        monkeypatch.setenv("API_KEY", "")
        with pytest.raises(RuntimeError) as excinfo:
            check_network_exposure("0.0.0.0")
        assert "API_KEY" in str(excinfo.value)

    def test_a_public_address_with_a_key_but_no_switch_is_refused(self, monkeypatch):
        """A key alone is a speed bump; the switch is the decision."""
        monkeypatch.setenv("API_KEY", "a-real-key")
        monkeypatch.setenv("TROVELL_ALLOW_NETWORK", "0")
        with pytest.raises(RuntimeError) as excinfo:
            check_network_exposure("0.0.0.0")
        assert "TROVELL_ALLOW_NETWORK" in str(excinfo.value)

    def test_a_public_address_with_both_is_allowed(self, monkeypatch):
        monkeypatch.setenv("API_KEY", "a-real-key")
        monkeypatch.setenv("TROVELL_ALLOW_NETWORK", "1")
        check_network_exposure("0.0.0.0")


class TestScopes:
    def test_the_legacy_env_key_carries_every_scope(self):
        """No scopes at all means the operator's own key."""
        class _Request:
            class state:
                pass

        request = _Request()
        request.state = _Request.state
        # No `api_key_scopes` attribute → the legacy key.
        require_scope(request, "admin")

    def test_a_managed_key_without_the_scope_is_refused(self):
        from fastapi import HTTPException

        class _Request:
            pass

        request = _Request()
        request.state = type("S", (), {"api_key_scopes": ["read"]})()
        with pytest.raises(HTTPException) as excinfo:
            require_scope(request, "admin")
        assert excinfo.value.status_code == 403

    def test_an_admin_scope_satisfies_any_request(self):
        class _Request:
            pass

        request = _Request()
        request.state = type("S", (), {"api_key_scopes": ["read", "admin"]})()
        require_scope(request, "write")


class TestKeyConfidentiality:
    def test_a_minted_key_cannot_be_read_back(self, tmp_path):
        from trovell.keys import KeyStore

        store = KeyStore(db_path=str(tmp_path / "meta.db"))
        record, plaintext = store.create_key("ci")
        assert plaintext.startswith("tvk_")

        # The listing has the prefix and the metadata, never the key.
        listing = store.list_keys()
        assert plaintext not in str(listing)
        assert listing[0]["prefix"] == plaintext[:12]

        # And the verification path finds it by hash, without storing it.
        assert store.verify(plaintext)["key_id"] == record["key_id"]

    def test_a_revoked_key_stops_working(self, tmp_path):
        from trovell.keys import KeyStore

        store = KeyStore(db_path=str(tmp_path / "meta.db"))
        record, plaintext = store.create_key("ci")
        assert store.verify(plaintext) is not None
        store.revoke_key(record["key_id"])
        assert store.verify(plaintext) is None

    def test_the_store_holds_no_plaintext(self, tmp_path):
        """The file on disk has the hash, not the key."""
        path = tmp_path / "meta.db"
        from trovell.keys import KeyStore

        store = KeyStore(db_path=str(path))
        _record, plaintext = store.create_key("ci")
        store.close()
        raw = path.read_bytes()
        assert plaintext.encode("utf-8") not in raw
