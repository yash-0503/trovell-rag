# Trovell Developer Dashboard — Working Notes

**Status as of 2026-12-30.** Read this first; it is the handoff state.

Branch: `feature/dashboard-backend`. The backend stage is committed as
`ab5098a`, the frontend and packaging stages as `eed54ae`, and the
closing stage (the docs, the Docker exposure fix and the live
Playwright project) as the commit on top of it.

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

### Frontend (committed, `eed54ae`)

`dashboard/` — 57 source files, ~8,900 lines. Next.js 16 App Router,
React 19, TS, Tailwind 4, shadcn/ui, lucide-react, ECharts, TanStack
Query + Table, RHF + Zod, Playwright.

All seven module routes build and prerender as static: `overview`,
`knowledge-bases`, `documents`, `playground`, `observability`,
`configuration`, `developers`.

### Packaging (committed, `eed54ae`)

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

### The closing stage

- **`docs/contrast.md`** — the measured contrast table, generated from
  the tokens by `scripts/contrast_report.py` and kept honest by
  `tests/test_dashboard_contrast.py`. It has **no misses left**.
- **README, CHANGELOG, CONTRIBUTING, SECURITY** — the dashboard's own
  section, the changelog entry, the note that `dashboard/` is a
  sub-project a Python-only maintainer can ignore, and the key model.
- **The Docker exposure fix** — the container now tells the truth about
  its bind address, the Compose stack names the exposure explicitly,
  and the published ports are loopback-only.
- **`dashboard/tests/e2e/live.spec.ts`** — the live Playwright project,
  against the real FastAPI app with a stub embedder.
- **The root-redirect fix** — `/dashboard` was redirecting to
  `/dashboard/dashboard/overview` and 404'ing.
- **The row-menu dialog fix** — the five confirmations opened from a
  row menu were rendered inside the dropdown's tree and unmounted with
  it. Nothing was ever shown.

**Verified:** the Python suite passes; ruff clean; `mypy trovell`
clean; the smoke test passes including the two dashboard checks; the
mocked Playwright suites pass (39); the live Playwright project passes
against the real app (7).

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
- **The basePath was doubled a second time, in the root redirect.**
  `src/app/page.tsx` did `router.replace('/dashboard/overview')`, and
  Next prepends the basePath itself — so `/dashboard` became
  `/dashboard/dashboard/overview` and every visitor to the dashboard's
  root got the 404 page. The other three hand-written hrefs (the
  not-found page's link, the Overview's "Upload a document" and its
  "Inspect") had the same defect. The mocked suite never visited the
  root, so nothing caught it; there is now a test that loads
  `/dashboard` and asserts where it lands.
- **A dialog inside a dropdown's tree is unmounted with the menu.**
  All five row-menu confirmations (KB delete and reindex, document
  delete, retry and re-process) were invisible: they appeared for the
  ~400ms the menu's exit animation ran and then vanished with the
  subtree. Render the dialog *outside* the menu — a sibling of the
  `<DropdownMenu>`, not a child of its content. A React portal does
  not help; the portal is still in the tree. The reference shape is
  the topbar's connect gate. The regression test waits for
  `[data-slot="dropdown-menu-content"]` to leave the DOM — waiting for
  it to be hidden is not enough, it is hidden immediately.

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
TROVELL_LIVE=1 ./node_modules/.bin/playwright test --project=live
```

**Three gotchas that cost time:**
- `rm -rf .next` before a build if a previous build was interrupted —
  Next refuses to start ("Another next build process is already
  running").
- Run `npm install` from **inside** `dashboard/`. Running it from the
  repo root creates a stray `node_modules/` in a Python repo.
- The live project's server binds a fixed port (3199). A socket left in
  `TIME_WAIT` from the last run is not a port in use, and the check
  has to set `SO_REUSEADDR` or it refuses to start for no reason.

---

## Where the design decisions live

The six decisions the user made (lightweight KB layer, legacy
migration into a default KB, the two-act network exposure rule, the
in-memory-by-default API key, visible telemetry incompleteness, and
the reprocess/re-upload distinction) are recorded in the plan file and
in the memory files. Do not revisit them without being asked.
