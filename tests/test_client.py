"""
The Python SDK client.

The client is thin on purpose: it does not reimplement anything the
server does, it does not retry, and it does not paginate for you. What
it has to get right is the error path — a transport failure and an
API rejection are different things, and the SDK must not pretend
otherwise — and the request id, which is what ties a failed call to
the server's own record of what happened.
"""

from __future__ import annotations

import httpx
import pytest

from trovell.client import Client, TrovellAPIError


@pytest.fixture
def transport():
    """An httpx transport that answers without a server."""
    return httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"ok": True, "path": request.url.path},
            headers={"X-Request-ID": "req-abc"},
        )
    )


def _client(transport, **kwargs):
    """A client whose transport is mocked.

    The client owns an `httpx.Client`; swapping its transport is
    simpler than threading one through the constructor, and it keeps
    the constructor's signature exactly what a user sees.
    """
    instance = Client(base_url="http://trovell.test", **kwargs)
    instance._http = httpx.Client(
        base_url="http://trovell.test",
        headers=instance._http.headers,
        transport=transport,
    )
    return instance


class TestRequests:
    def test_a_get_returns_the_parsed_body(self, transport):
        client = _client(transport)
        assert client.health() == {"ok": True, "path": "/health"}

    def test_the_api_key_is_sent_as_a_bearer_token(self, transport):
        seen = {}

        def _handler(request):
            seen["auth"] = request.headers.get("authorization")
            return httpx.Response(200, json={})

        client = _client(httpx.MockTransport(_handler), api_key="secret")
        client.health()
        assert seen["auth"] == "Bearer secret"

    def test_no_api_key_means_no_authorization_header(self, transport):
        seen = {}

        def _handler(request):
            seen["auth"] = request.headers.get("authorization")
            return httpx.Response(200, json={})

        client = _client(httpx.MockTransport(_handler))
        client.health()
        assert seen["auth"] is None

    def test_a_search_sends_the_query(self, transport):
        seen = {}

        def _handler(request):
            seen["body"] = request.read().decode()
            return httpx.Response(200, json={"results": []})

        client = _client(httpx.MockTransport(_handler))
        client.search("retention policy", top_k=5)
        assert "retention policy" in seen["body"]
        assert '"top_k":5' in seen["body"].replace(" ", "")

    def test_a_search_without_options_sends_only_the_query(self, transport):
        """The old shape stays the old shape."""
        seen = {}

        def _handler(request):
            seen["body"] = request.read().decode()
            return httpx.Response(200, json={"results": []})

        client = _client(httpx.MockTransport(_handler))
        client.search("hello")
        assert seen["body"].strip() == '{"query":"hello"}'

    def test_the_chunking_config_is_serialised_as_json(self, transport, tmp_path):
        """The HTTP API takes a JSON string; the client takes a dict."""
        seen = {}

        def _handler(request):
            seen["body"] = request.read().decode()
            return httpx.Response(200, json={})

        document = tmp_path / "report.pdf"
        document.write_bytes(b"%PDF-1.4 fake")
        client = _client(httpx.MockTransport(_handler))
        client.preview(str(document), chunking_config={"target_chars": 900})
        assert "target_chars" in seen["body"]


class TestErrors:
    def test_an_api_rejection_raises_with_the_detail(self):
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                422, json={"detail": "query is empty"},
                headers={"X-Request-ID": "req-xyz"},
            )
        )
        client = _client(transport)
        with pytest.raises(TrovellAPIError) as excinfo:
            client.search("")
        error = excinfo.value
        assert error.status_code == 422
        assert error.detail == "query is empty"
        assert error.request_id == "req-xyz"

    def test_a_validation_error_lists_the_fields(self):
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                422,
                json={"detail": [{"loc": ["body", "top_k"], "msg": "must be <= 100"}]},
            )
        )
        client = _client(transport)
        with pytest.raises(TrovellAPIError) as excinfo:
            client.search("x", top_k=999)
        assert "body.top_k" in excinfo.value.detail
        assert "must be <= 100" in excinfo.value.detail

    def test_a_transport_failure_is_not_an_api_error(self):
        """A server that is not there is not a server that said no."""
        def _boom(request):
            raise httpx.ConnectError("connection refused")

        client = _client(httpx.MockTransport(_boom))
        with pytest.raises(httpx.ConnectError):
            client.health()

    def test_a_non_json_error_body_is_truncated_not_dumped(self):
        transport = httpx.MockTransport(
            lambda request: httpx.Response(502, text="<html>" + "x" * 2000)
        )
        client = _client(transport)
        with pytest.raises(TrovellAPIError) as excinfo:
            client.health()
        assert len(excinfo.value.detail) <= 500


class TestLifecycle:
    def test_the_client_is_a_context_manager(self, transport):
        with _client(transport) as client:
            assert client.health()["ok"] is True

    def test_the_exported_name_is_the_client(self):
        import trovell

        assert trovell.Client is Client
        assert trovell.TrovellAPIError is TrovellAPIError

    def test_importing_trovell_does_not_import_httpx(self):
        """The package keeps its heavy dependencies out of the import path."""
        import subprocess
        import sys

        code = (
            "import sys, trovell;"
            "print('httpx' in sys.modules)"
        )
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True
        )
        assert result.stdout.strip() == "False", (
            "importing trovell pulled in httpx: " + result.stdout
        )
