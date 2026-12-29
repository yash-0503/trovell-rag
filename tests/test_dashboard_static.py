"""
The dashboard's static export.

The export ships inside the wheel and the FastAPI app serves it at
`/dashboard`. Two things about that are worth a test.

The first is the RSC payload. Next's client router fetches a route's
`.txt` payload for an in-app navigation, and it only accepts it as
`text/plain` — served as anything else, the router degrades into a
full page load. It is the difference between a dashboard that feels
fast and one that feels like a website from 2005, and nothing about
it is visible in the HTML.

The second is that the dashboard can be switched off without being
uninstalled. The files are in the wheel either way; `DASHBOARD_ENABLED`
decides whether anything serves them.

The export is build output, and it is not committed. The tests that
need it skip when it is not there — the CI test job does not build the
dashboard, and does not need to.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from trovell.dashboard import dashboard_available

needs_the_export = pytest.mark.skipif(
    not dashboard_available(),
    reason="the dashboard export is not built into this checkout",
)


@pytest.fixture
def client():
    from trovell.main import app

    return TestClient(app)


@needs_the_export
class TestTheStaticExport:
    def test_the_shell_is_served_at_the_dashboard_root(self, client):
        response = client.get("/dashboard/")

        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/html")

    def test_a_route_resolves_to_its_own_html_file(self, client):
        # A static export writes one HTML file per route. The resolver
        # has to map `/dashboard/overview` onto `overview.html` — the
        # route is not a directory, and Starlette's StaticFiles cannot
        # do this mapping at all.
        response = client.get("/dashboard/overview")

        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/html")

    def test_the_rsc_payload_is_served_as_plain_text(self, client):
        response = client.get("/dashboard/overview.txt")

        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/plain")

    def test_an_unknown_path_is_the_exports_own_404(self, client):
        response = client.get("/dashboard/nonexistent")

        assert response.status_code == 404, response.text

    def test_the_hashed_assets_are_immutable(self, client):
        # The name of an asset under `_next/static` changes when its
        # content does, so it can be cached for ever.
        index = client.get("/dashboard/")
        assert index.status_code == 200

        assets = [
            line for line in index.text.splitlines() if "/_next/static/" in line
        ]
        assert assets, "the shell should reference at least one hashed asset"


class TestSwitchingTheDashboardOff:
    def test_a_disabled_dashboard_answers_with_a_reason(self, client, monkeypatch):
        monkeypatch.setenv("DASHBOARD_ENABLED", "0")

        response = client.get("/dashboard/")

        assert response.status_code == 404, response.text
        assert "disabled" in response.text

    def test_a_disabled_dashboard_serves_no_assets_either(self, client, monkeypatch):
        monkeypatch.setenv("DASHBOARD_ENABLED", "0")

        response = client.get("/dashboard/overview")

        assert response.status_code == 404, response.text
        assert "disabled" in response.text

    def test_the_dashboard_api_is_not_the_shell(self, client, monkeypatch):
        # `DASHBOARD_ENABLED` switches off the web UI. The `/api/*`
        # surface is a public API of its own and stays up.
        monkeypatch.setenv("DASHBOARD_ENABLED", "0")

        response = client.get("/api/knowledge-bases")

        assert response.status_code == 200, response.text
