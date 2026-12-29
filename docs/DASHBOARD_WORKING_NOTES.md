# Trovell Developer Dashboard — Working Notes

**Status as of 2026-12-29.** Read this first; it is the handoff state.

Branch: `feature/dashboard-backend` (the backend stage is committed as
`ab5098a`; the frontend and packaging stages are **not** committed).

The full design plan is at
`~/.claude/plans/flickering-kindling-hollerith.md`.

---

## What is DONE and verified

### Backend (committed, `ab5098a`)

New modules: `trovell/meta_store.py`, `trovell/filters.py`,
`trovell/telemetry.py`, `trovell/keys.py`, `trovell/dashboard_api.py`,
`trovell/client.py`, `trovell/migration.py`.

Changed: `adapters.py` (the `filter=` protocol change across all three
stores, `delete_document`, `set_document_kb`, Qdrant `doc_id`/`kb_id`
payload indexes, pgvector `kb_id` expression index, iterative-scan
handling), `local_store.py` (the `kb_id` column + index, the filter in
the selection loop, `list_document_chunks`), `models.py`
(`ChunkRecord.kb_id`), `pipeline.py` (kb_id plumbing + the stage spans),
`retrieval.py` (`chunk_filter` through the vector search, the BM25
fusion and the parent resolution), `security.py` (`_OPEN_PREFIXES`,
managed keys, `require_scope`, `check_network_exposure`), `config.py`,
`job_store.py` (`request_id` + `filename` columns, filterable
`list_jobs`), `worker.py`, `cli.py` (`reindex-documents`), `main.py`
(the request-id middleware, the `/api` router, the dashboard mount).

New env vars: `META_DB_PATH`, `DASHBOARD_ENABLED`,
`RETAIN_SOURCE_BYTES`, `REQUEST_EVENTS_ENABLED`,
`REQUEST_EVENTS_RETENTION_SECONDS`, `API_KEY_MANAGEMENT_ENABLED`,
`TROVELL_ALLOW_NETWORK`.

New tests: `tests/test_knowledge_bases.py`,
`tests/test_dashboard_api.py`, `tests/test_dashboard_security.py`,
`tests/test_telemetry.py`, `tests/test_client.py`.

**Verified:** 876 Python tests pass; ruff clean; `mypy trovell` clean;
the smoke test passes including the two new dashboard checks.

### Frontend (built, NOT committed)

`dashboard/` — 57 source files, ~8,900 lines. Next.js 16 App Router,
React 19, TS, Tailwind 4, shadcn/ui, lucide-react, ECharts, TanStack
Query + Table, RHF + Zod, Playwright.

All seven module routes build and prerender as static: `overview`,
`knowledge-bases`, `documents`, `playground`, `observability`,
`configuration`, `developers`.

**Verified:** 35 Playwright tests pass (journey, responsive at two
viewports, accessibility via axe-core over all seven routes); ESLint
clean; `tsc --noEmit` clean; `next build` clean.

### Packaging (done, NOT committed)

- `pyproject.toml`: `package-data` includes `static/dashboard/**`.
- `MANIFEST.in`: `recursive-include trovell/static/dashboard *`.
- `scripts/smoke_test.py`: two new checks — the assets are in the
  installed package, and `/dashboard` is served with the right
  content types.
- `.github/workflows/ci.yml`: a `dashboard` job; the dashboard is built
  before the wheel in the `install` and `build` jobs.
- `.github/workflows/release.yml`: the dashboard is built before the
  published wheel.
- `Dockerfile`: `META_DB_PATH=/data/trovell_meta.db`.
- `.gitignore`: the dashboard's build output.

**Verified:** the wheel carries all 57 dashboard files (27 JS assets).

---

## What is NOT done

1. **Commit the frontend and packaging stages.** They are uncommitted
   on `feature/dashboard-backend`.
2. **The Docker `api` service** does not set `TROVELL_ALLOW_NETWORK=1`.
   The container binds `0.0.0.0`, so the lifespan's network check will
   **refuse to start** unless the env var is set. This is the one
   thing that will break the container as it stands — set it in
   `docker-compose.yml` (and note it in `.env.docker`).
3. **`docs/contrast.md`** — the measured contrast table the plan calls
   for. The values are in `dashboard/src/app/globals.css` comments and
   in the memory file.
4. **README + CHANGELOG** for the dashboard itself. The backend stage
   updated the README's API/configuration/CLI tables; the dashboard
   needs its own section.
5. **`CONTRIBUTING.md`** — a note that the dashboard is a self-contained
   sub-project a Python-only maintainer can ignore.
6. **`SECURITY.md`** — the key model, and the fact that the dashboard
   *shell* is unauthenticated while the data behind it is not.
7. **The `live` Playwright project** — configured in
   `playwright.config.ts` but `tests/e2e/live.spec.ts` does not exist.

---

## The commands

```bash
# Python
./venv/bin/python -m pytest tests/ -q
./venv/bin/python -m ruff check trovell tests scripts
./venv/bin/python -m mypy trovell
./venv/bin/python scripts/smoke_test.py

# Dashboard
cd dashboard
npm run typecheck
npm run lint
npm run build
npm run build:python      # copies out/ into trovell/static/dashboard/
./node_modules/.bin/playwright test    # NOT `npx playwright` — npx fetches a
                                        # different version and the projects
                                        # are not found
```

**Two gotchas that cost time:**
- `rm -rf .next` before a build if a previous build was interrupted —
  Next refuses to start ("Another next build process is already
  running").
- Run `npm install` from **inside** `dashboard/`. Running it from the
  repo root creates a stray `node_modules/` in a Python repo.

---

## The bugs the tests found (do not reintroduce)

Backend:
- The migration ignored the KB the chunks already carried, filing a
  document under the default when it had been ingested into a named
  one. The chunks are the truth.
- `/dashboard-secret` inherited the open-path exemption from a naive
  `startswith`. The prefix has to end on a path segment.
- `MutableHeaders.append` takes a `str`, not bytes.
- pgvector's filtered search returned fewer than `top_k` on a server
  older than 0.8.
- The local store crashed when the collection dimension was never
  recorded (a pre-existing latent bug).
- The HTTP span was written after the contextvar was cleared, so it
  minted a new request id and the trace did not group.

Frontend:
- The basePath was applied twice to hrefs → every navigation 404'd.
- `router.replace` with `usePathname()` doubled the basePath too.
- `Date.now()` in a query key → the query never settled.
- The document table overflowed a phone by 301px.
- Six accessibility violations (see the memory file).

---

## Where the design decisions live

The six decisions the user made (lightweight KB layer, legacy
migration into a default KB, the two-act network exposure rule, the
in-memory-by-default API key, visible telemetry incompleteness, and
the reprocess/re-upload distinction) are recorded in the plan file and
in the memory files. Do not revisit them without being asked.
