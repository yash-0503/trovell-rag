"""
trovell/dashboard.py
Serve the dashboard's static export.

The dashboard is a Next.js application built with `output: 'export'`,
so it is a directory of files rather than a server. This module maps a
URL under `/dashboard` onto that directory.

The resolution algorithm
------------------------
A static export writes one HTML file per route, plus the RSC payloads
the client router fetches for in-app navigation. With
`trailingSlash: false` the layout is:

    out/index.html          the root
    out/overview.html       a route
    out/overview.txt        the RSC payload for that route
    out/404.html            the not-found page
    out/_next/static/...    the hashed assets

So a request for `/dashboard/overview` resolves to `overview.html`, and
a request for `/dashboard/overview.txt` resolves to `overview.txt`. The
`.txt` payloads matter: without them the client router cannot do an
in-app navigation, and every click becomes a full page load. That is
the difference between a dashboard that feels fast and one that feels
like a website from 2005.

An unknown path is a 404, not the shell: a genuinely unknown route
should say so rather than boot the application and let the router
discover the problem.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response

log = logging.getLogger("ingest.dashboard")

#: Where the built dashboard lives inside the package.
DASHBOARD_DIR = Path(__file__).resolve().parent / "static" / "dashboard"

#: The prefix the dashboard is mounted at. It matches the Next.js
#: `basePath`, which is what the generated asset URLs carry.
DASHBOARD_PREFIX = "/dashboard"

router = APIRouter()


def _resolve(path: str) -> Optional[Path]:
    """Map a URL path under the dashboard to a file in the export.

    Returns None when there is no such file.
    """
    if not DASHBOARD_DIR.is_dir():
        return None
    relative = path.strip("/")
    if not relative or relative == "index.html":
        return DASHBOARD_DIR / "index.html"
    # A path that walks out of the directory is refused outright.
    # `Path.resolve()` alone would not be enough: the check happens
    # before the path is used to build a file location.
    parts = relative.split("/")
    if ".." in parts or "" in parts[:-1]:
        return None
    candidate = (DASHBOARD_DIR / relative).resolve()
    try:
        candidate.relative_to(DASHBOARD_DIR.resolve())
    except ValueError:
        return None
    if candidate.is_file():
        return candidate
    # A directory in the export is a route's payload folder; the route
    # itself is the sibling `.html`.
    if candidate.is_dir():
        sibling = candidate.with_suffix(".html")
        if sibling.is_file():
            return sibling
    return None


def _cache_for(path: Path) -> str:
    """The cache header for a file.

    The hashed assets under `_next/static` are immutable — their name
    changes when their content does. Everything else has to be
    revalidated, or a user would keep seeing the previous build.
    """
    parts = path.parts
    if "_next" in parts and "static" in parts:
        return "public, max-age=31536000, immutable"
    if path.suffix == ".html":
        return "no-cache"
    return "public, max-age=0, must-revalidate"


def _not_found() -> Response:
    """The export's own not-found page, with a 404 status."""
    page = DASHBOARD_DIR / "404.html"
    if page.is_file():
        return FileResponse(page, status_code=404, headers={"Cache-Control": "no-cache"})
    return PlainTextResponse("not found", status_code=404)


@router.get(DASHBOARD_PREFIX, include_in_schema=False)
@router.get(DASHBOARD_PREFIX + "/", include_in_schema=False)
def dashboard_root() -> Response:
    """The dashboard's shell.

    It is static and holds no corpus data, no configuration and no
    secret — it is where the API key is typed in. Everything behind it
    is fetched from the API, and every one of those requests carries
    the bearer token.
    """
    index = DASHBOARD_DIR / "index.html"
    if not dashboard_enabled():
        return _disabled()
    if not index.is_file():
        return PlainTextResponse(
            "the dashboard is not built into this installation",
            status_code=404,
        )
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


@router.get(DASHBOARD_PREFIX + "/{path:path}", include_in_schema=False)
def dashboard_asset(path: str, request: Request) -> Response:
    """A file from the export."""
    if not dashboard_enabled():
        return _disabled()
    resolved = _resolve(path)
    if resolved is None:
        return _not_found()
    # The RSC payloads are plain text, and the client router only
    # accepts them with that content type. Served as anything else,
    # the router falls back to a full page load.
    if resolved.suffix == ".txt":
        return PlainTextResponse(
            resolved.read_text(encoding="utf-8"),
            headers={"Cache-Control": _cache_for(resolved)},
        )
    return FileResponse(resolved, headers={"Cache-Control": _cache_for(resolved)})


def dashboard_available() -> bool:
    """Whether the dashboard's assets are present.

    The export is built separately and shipped inside the wheel, so
    an installation without it is a normal installation — it just has
    no dashboard.
    """
    return (DASHBOARD_DIR / "index.html").is_file()


def dashboard_enabled() -> bool:
    """Whether the dashboard should be served at all.

    `DASHBOARD_ENABLED=0` turns it off without uninstalling it: the
    files are still in the wheel, but nothing serves them.

    It is read at request time rather than at import time, so the
    answer does not depend on when the module was loaded.
    """
    from trovell.config import env_bool

    return env_bool("DASHBOARD_ENABLED")


def _disabled() -> Response:
    """The dashboard is switched off."""
    return PlainTextResponse(
        "the dashboard is disabled (DASHBOARD_ENABLED=0)",
        status_code=404,
    )
