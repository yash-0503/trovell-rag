# Security

## Reporting a vulnerability

Please **do not open a public issue** for a security problem.

Use **GitHub's private vulnerability reporting**:
<https://github.com/yash-0503/trovell-rag/security/advisories/new>

(If it is not working email us at 
`security@trovell.tech` directly.)

Include:

- what the problem is, and what an attacker could do with it;
- the version (`trovell version`), the Python version, and the platform;
- the smallest reproduction you can manage — a file, a request, a command.

You will get an acknowledgement within a few days, and a fix or a
mitigation plan once the problem is confirmed. Please give the project a
reasonable window to publish a fix before disclosing it publicly.

## What is in scope

- The HTTP API: the bearer-token gate, the upload path, the MIME
  sniffing, and the file-size limits.
- The dashboard: the exemption for its static shell, the key that
  guards everything behind it, and the key's storage in the browser.
- The document parser: a file you upload should not be able to reach the
  filesystem outside its own workspace, and a malformed document should
  fail rather than misbehave.
- The CLI and the worker: anything reachable from an uploaded document.

## What is not in scope

- **The model and the vector store are not part of this package.** The
  embedding endpoint and the vector database are yours; a misconfigured
  one is an operational problem, not a vulnerability here.
- Missing rate limiting on a deployment you have not put behind a proxy.
- Denial of service from a document large enough to exhaust memory —
  `MAX_UPLOAD_BYTES` exists for that, and the default is 100 MB.

## The dashboard and the key

The dashboard's own files are static, and they hold nothing — no
corpus data, no configuration, no secret. They are served without a
key, and that is deliberate: the shell has to load before a key can be
typed into it. The only exempt paths are `/dashboard*` and `/health`.

Everything behind the shell is not exempt. `/api/*`, `/search`,
`/ingest`, `/jobs` and `/preview` all carry the bearer token like any
other endpoint — and so do `/docs`, `/openapi.json` and `/redoc`,
because with a key set those describe the whole API surface to anyone
who asks.

The key is held in memory by default: it is used for the page and
forgotten when the tab closes. The one opt-in is "keep me connected
for this browser session", which puts it in `sessionStorage` — not
`localStorage`, which would leave it on the machine. It is never put
in a URL, never logged, and never sent anywhere but the API it belongs
to.

## Notes for operators

- `API_KEY` empty means every endpoint is open. Set it for anything that
  is not a laptop. `trovell doctor` says so.
- `ALLOWED_MIME_TYPES` empty means any type the detector returns is
  accepted. Set it on a hostile upload surface.
- The API binds `127.0.0.1` by default. Serving on a non-loopback
  address takes **both** an `API_KEY` and `TROVELL_ALLOW_NETWORK=1`:
  a key alone is a speed bump, and the switch alone is an accident
  waiting to happen. The server refuses to start without both — before
  it accepts traffic, not after.
- The **container** binds `0.0.0.0`, because it has to: Docker's port
  publishing forwards to an address, and nothing would be listening on
  a loopback one. So the same rule applies to it. The Compose stack
  sets `TROVELL_ALLOW_NETWORK=1`, keeps its key in `.env.docker`, and
  publishes its ports on the host's loopback — the stack is local
  unless you say otherwise.
