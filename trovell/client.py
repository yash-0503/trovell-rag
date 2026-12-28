"""
trovell/client.py
A small, synchronous client for the Trovell HTTP API.

The product has always been usable as a library — `ingest_document`,
`retrieve_and_rerank` — and over HTTP with `curl`. What it did not
have was a client for the HTTP API, so every example in the docs was
either a shell command or a direct import from the internals.

This is that client, and it is deliberately thin: it does not
reimplement anything the server does, it does not retry, and it does
not paginate for you. It sends the request, checks the status, and
hands back the parsed body or raises.

The error type carries the request id, because the server puts one
on every response — so a failed call can be looked up in the
dashboard's event history and seen next to the stages it did record.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Sequence

import httpx

__all__ = ["Client", "TrovellAPIError"]


class TrovellAPIError(Exception):
    """The server refused a request.

    `status_code` is the HTTP status, `detail` is the server's
    message, and `request_id` ties the failure to the server's own
    record of what happened.
    """

    def __init__(
        self,
        status_code: int,
        detail: str,
        request_id: Optional[str] = None,
        path: Optional[str] = None,
    ):
        self.status_code = status_code
        self.detail = detail
        self.request_id = request_id
        self.path = path
        where = f" on {path}" if path else ""
        super().__init__(f"HTTP {status_code}{where}: {detail}")


class Client:
    """A synchronous client for the Trovell HTTP API.

        from trovell import Client

        client = Client(base_url="http://localhost:8000", api_key="...")
        print(client.health())
        hits = client.search("retention policy", top_k=8)
    """

    def __init__(
        self,
        base_url: str = "http://localhost:8000",
        api_key: Optional[str] = None,
        timeout: float = 60.0,
        verify: bool = True,
    ):
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers=headers,
            timeout=timeout,
            verify=verify,
        )

    # -- plumbing ---------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        files: Optional[Any] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Send a request and return the parsed body.

        A transport failure (the server is not there, the connection
        dropped) surfaces as `httpx.HTTPError`, not as
        `TrovellAPIError`. The two are different things: one is the
        server refusing, the other is the server not answering, and
        the SDK does not pretend otherwise.
        """
        response = self._http.request(
            method, path, json=json, params=params, files=files, data=data
        )
        if response.status_code >= 400:
            raise TrovellAPIError(
                response.status_code,
                _detail_of(response),
                request_id=response.headers.get("X-Request-ID"),
                path=path,
            )
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            return {"raw": response.text}

    # -- the product's API -------------------------------------------------

    def health(self) -> Dict[str, Any]:
        """The service's liveness and dependency probe."""
        return self._request("GET", "/health")

    def search(
        self,
        query: str,
        *,
        top_k: Optional[int] = None,
        rerank: Optional[bool] = None,
        candidate_k: Optional[int] = None,
        score_threshold: Optional[float] = None,
        kb_id: Optional[str] = None,
        kb_ids: Optional[List[str]] = None,
        doc_ids: Optional[List[str]] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Search the corpus.

        `kb_id` confines the search to one knowledge base; `filters`
        restricts it by chunk metadata. Both are optional, and a
        request without them behaves exactly as it always has.
        """
        body: Dict[str, Any] = {"query": query}
        if top_k is not None:
            body["top_k"] = top_k
        if rerank is not None:
            body["rerank"] = rerank
        if candidate_k is not None:
            body["candidate_k"] = candidate_k
        if score_threshold is not None:
            body["score_threshold"] = score_threshold
        if kb_id is not None:
            body["kb_id"] = kb_id
        if kb_ids is not None:
            body["kb_ids"] = kb_ids
        if doc_ids is not None:
            body["doc_ids"] = doc_ids
        if filters is not None:
            body["filters"] = filters
        return self._request("POST", "/search", json=body)

    def ingest(
        self,
        paths: str | os.PathLike | Sequence[str | os.PathLike],
        *,
        doc_ids: Optional[str] = None,
        chunking_mode: Optional[str] = None,
        chunking_config: Optional[Dict[str, Any]] = None,
        kb_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Ingest one or more documents, inline.

        The files are read and sent as multipart. `chunking_config`
        is a dict here, not the JSON string the HTTP API takes — the
        client serialises it.
        """
        files = []
        for path in _as_paths(paths):
            with open(path, "rb") as handle:
                files.append(("files", (os.path.basename(str(path)), handle.read())))
        data: Dict[str, Any] = {}
        if doc_ids is not None:
            data["doc_ids"] = doc_ids
        if chunking_mode is not None:
            data["chunking_mode"] = chunking_mode
        if chunking_config is not None:
            import json

            data["chunking_config"] = json.dumps(chunking_config)
        if kb_id is not None:
            data["kb_id"] = kb_id
        return self._request("POST", "/ingest", files=files, data=data or None)

    def enqueue_job(
        self,
        path: str | os.PathLike,
        *,
        doc_id: Optional[str] = None,
        chunking_mode: Optional[str] = None,
        chunking_config: Optional[Dict[str, Any]] = None,
        kb_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Queue one document for the worker to ingest."""
        with open(path, "rb") as handle:
            files = [("file", (os.path.basename(str(path)), handle.read()))]
        data: Dict[str, Any] = {}
        if doc_id is not None:
            data["doc_id"] = doc_id
        if chunking_mode is not None:
            data["chunking_mode"] = chunking_mode
        if chunking_config is not None:
            import json

            data["chunking_config"] = json.dumps(chunking_config)
        if kb_id is not None:
            data["kb_id"] = kb_id
        return self._request("POST", "/jobs", files=files, data=data or None)

    def job_status(self, job_id: str) -> Dict[str, Any]:
        """A job's status — the same three keys the HTTP API returns."""
        return self._request("GET", f"/jobs/{job_id}")

    def preview(
        self,
        path: str | os.PathLike,
        *,
        chunking_mode: Optional[str] = None,
        chunking_config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Parse and chunk a document without storing it."""
        with open(path, "rb") as handle:
            files = [("file", (os.path.basename(str(path)), handle.read()))]
        data: Dict[str, Any] = {}
        if chunking_mode is not None:
            data["chunking_mode"] = chunking_mode
        if chunking_config is not None:
            import json

            data["chunking_config"] = json.dumps(chunking_config)
        return self._request("POST", "/preview", files=files, data=data or None)

    # -- the dashboard's API -------------------------------------------------

    def list_knowledge_bases(self) -> Dict[str, Any]:
        return self._request("GET", "/api/knowledge-bases")

    def create_knowledge_base(self, name: str, description: Optional[str] = None) -> Dict[str, Any]:
        body: Dict[str, Any] = {"name": name}
        if description is not None:
            body["description"] = description
        return self._request("POST", "/api/knowledge-bases", json=body)

    def get_knowledge_base(self, kb_id: str) -> Dict[str, Any]:
        return self._request("GET", f"/api/knowledge-bases/{kb_id}")

    def update_knowledge_base(self, kb_id: str, **fields: Any) -> Dict[str, Any]:
        return self._request("PATCH", f"/api/knowledge-bases/{kb_id}", json=fields)

    def delete_knowledge_base(self, kb_id: str, cascade: bool = False) -> Dict[str, Any]:
        params = {"cascade": "true"} if cascade else None
        return self._request("DELETE", f"/api/knowledge-bases/{kb_id}", params=params)

    def list_documents(self, **params: Any) -> Dict[str, Any]:
        return self._request("GET", "/api/documents", params=params or None)

    def get_document(self, doc_id: str, **params: Any) -> Dict[str, Any]:
        return self._request("GET", f"/api/documents/{doc_id}", params=params or None)

    def upload_document(
        self,
        path: str | os.PathLike,
        *,
        kb_id: Optional[str] = None,
        doc_id: Optional[str] = None,
        chunking_mode: Optional[str] = None,
        chunking_config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Upload one document through the dashboard's API."""
        with open(path, "rb") as handle:
            files = [("file", (os.path.basename(str(path)), handle.read()))]
        data: Dict[str, Any] = {}
        if kb_id is not None:
            data["kb_id"] = kb_id
        if doc_id is not None:
            data["doc_id"] = doc_id
        if chunking_mode is not None:
            data["chunking_mode"] = chunking_mode
        if chunking_config is not None:
            import json

            data["chunking_config"] = json.dumps(chunking_config)
        return self._request("POST", "/api/documents", files=files, data=data or None)

    def delete_document(self, doc_id: str) -> Dict[str, Any]:
        return self._request("DELETE", f"/api/documents/{doc_id}")

    def list_jobs(self, **params: Any) -> Dict[str, Any]:
        return self._request("GET", "/api/jobs", params=params or None)

    def list_events(self, **params: Any) -> Dict[str, Any]:
        return self._request("GET", "/api/events", params=params or None)

    def get_event(self, event_id: int) -> Dict[str, Any]:
        return self._request("GET", f"/api/events/{event_id}")

    def overview(self) -> Dict[str, Any]:
        """The overview aggregate — counts, timings and recent activity."""
        return self._request("GET", "/api/stats/overview")

    def config(self) -> Dict[str, Any]:
        """The effective configuration, redacted."""
        return self._request("GET", "/api/config")

    def list_keys(self) -> Dict[str, Any]:
        return self._request("GET", "/api/keys")

    def create_key(self, name: str, scopes: Optional[List[str]] = None) -> Dict[str, Any]:
        body: Dict[str, Any] = {"name": name}
        if scopes is not None:
            body["scopes"] = scopes
        return self._request("POST", "/api/keys", json=body)

    # -- lifecycle -----------------------------------------------------------

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def _as_paths(paths: Any) -> List[str | os.PathLike]:
    if isinstance(paths, (str, os.PathLike)):
        return [paths]
    return list(paths)


def _detail_of(response: httpx.Response) -> str:
    """The server's message for a failed request.

    FastAPI's errors are `{"detail": "..."}` or `{"detail": [{...}]}`
    for a validation failure. Anything else is shown as the raw
    text, truncated — a server that is not Trovell may answer with
    HTML, and a page of HTML in an exception is not an error message.
    """
    try:
        body = response.json()
    except ValueError:
        return response.text[:500]
    if isinstance(body, dict) and "detail" in body:
        detail = body["detail"]
        if isinstance(detail, str):
            return detail
        if isinstance(detail, list):
            parts = []
            for item in detail:
                if isinstance(item, dict) and "msg" in item:
                    location = ".".join(str(part) for part in item.get("loc", []))
                    parts.append(f"{location}: {item['msg']}" if location else item["msg"])
            if parts:
                return "; ".join(parts)
        return str(detail)
    return response.text[:500]
