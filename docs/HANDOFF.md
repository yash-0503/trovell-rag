# Trovell — Session Handoff

**Written 2026-12-30.** Read this after clearing the session. Everything
below is the state of the work and what is left; nothing below needs
re-deriving.

Branch: `feature/dashboard-backend`. The last commit on it is
`97d1fb2`. Nothing is uncommitted except the scratch files listed at
the very bottom.

---

## Where the work got to

The dashboard plan is **complete**. All seven items from the previous
handoff are done, plus four things found along the way.

| Commit | What it did |
|---|---|
| `ab5098a` | The backend: the metadata store, filters, telemetry, managed keys, the `/api/*` surface, the Python client, the legacy migration |
| `eed54ae` | The frontend and the packaging: the Next.js app, the wheel's package data, the CI job, the release-workflow build, the smoke checks |
| `ad59cd7` | The root-redirect fix (the 404 you reported), the live Playwright project, `DASHBOARD_ENABLED` actually doing something |
| `1743759` | The Docker exposure fix |
| `97d1fb2` | The two contrast fixes, `docs/contrast.md`, and the README/CHANGELOG/CONTRIBUTING/SECURITY work |

**Verified at the last commit:** 890 Python tests pass; ruff clean;
`mypy trovell` clean; the smoke test passes; 37 mocked Playwright
tests pass; 7 live Playwright tests pass against the real app.

---

## The four things found after the handoff

### 1. The dashboard's root 404'd (you reported this)

`dashboard/src/app/page.tsx` redirected with `router.replace('/dashboard/overview')`.
Next prepends `basePath` itself, so the reader landed on
`/dashboard/dashboard/overview` — the 404 page. **Every visitor to
`/dashboard` got "404: This page could not be found."**

Three more hrefs had the same defect: the not-found page's "Go to
Overview", the Overview's "Upload a document", and its "Inspect" link
on a failed request. All four are the app's own path now.

The mocked suite never visited the root, which is why it shipped
broken. There is now a test that loads `/dashboard` and asserts where
it lands, plus one for the 404 page.

### 2. The Docker container was serving an open endpoint on the LAN

The note said the container would "refuse to start". It did not — it
started, with **no API key**, bound to `0.0.0.0` and published on
every interface of the host. The startup check reads `TROVELL_BIND`,
which the image never set, so it read the default (`127.0.0.1`),
concluded the server was local, and let it through.

Fixed: the image sets `TROVELL_BIND=0.0.0.0`, the Compose stack sets
`TROVELL_ALLOW_NETWORK=1` and keeps its key in `.env.docker`, and the
published ports are loopback-only.

### 3. `DASHBOARD_ENABLED` did nothing

It was in the configuration table, in `.env.example`, and in
`config.py` — and nothing read it. It now switches the dashboard off,
and the router is always mounted so it can answer with a *reason*
rather than FastAPI's bare 404.

### 4. Two contrast failures that axe-core cannot see

Measured with `scripts/contrast_report.py`:

- The destructive text was at `/90` and `/80` opacity on the
  destructive tint — where every error message sits — at 3.92:1 and
  3.39:1 against the 4.5:1 text needs. Now full strength (5.91:1).
- The active nav icon painted the signal fill on the accent wash,
  which already contains that orange: 2.32:1, effectively invisible.
  Now `text-signal-dim dark:text-signal`.

---

## What is left

Nothing from the plan. If you want more, these are the open threads
in rough order of value:

1. **Two documented contrast misses.** The destructive button's hover
   fill (4.38:1 dark) and the input's border (1.48:1 light). Both are
   named in `docs/contrast.md` under "Known misses" with the numbers
   and the reasoning. The border one is the more defensible to fix:
   WCAG 1.4.11 asks 3:1 of the cue that there is a field at all, and
   the input's fill is the page fill, so the border is the only cue.
   Fixing it means darkening `--border` in the light theme, which
   changes the look of every rule on the page.
2. **The `live` Playwright project is not in CI.** It needs a Python
   environment and a built export, and the plan deliberately kept it
   out of the blocking gate. It would run in a CI job that installs
   the wheel, builds the export and starts the live server. The
   `TROVELL_LIVE=1` path is proven locally.
3. **`docs/contrast.md` covers the pairs, not every rendered
   instance.** The pair list in `scripts/contrast_report.py` is
   hand-maintained (`PAIRS` and `MISSES`), not derived from the JSX.
   A pair that appears in the code but not in the list is not
   measured. Deriving it would need a JSX-aware scan; the hand list
   is deliberate and readable.
4. **The dashboard's two "Stage 2" modules** (Configuration and
   Developers) are marked planned in the sidebar and read from
   `/api/config` and `/api/keys`. The plan's Stage 5 says they should
   be full modules; they are read-only inspectors today.
5. **A release.** The version is still `0.2.1`; the dashboard's
   changelog entry sits under `[Unreleased]`. Cutting `0.3.0` is the
   user's call — the versioning table in CONTRIBUTING.md says a new
   feature is a minor bump.

---

## The commands

```bash
# Python
./venv/bin/python -m pytest tests/ -q
./venv/bin/python -m ruff check trovell tests scripts
./venv/bin/python -m mypy trovell
./venv/bin/python scripts/smoke_test.py
./venv/bin/python scripts/contrast_report.py --check   # the contrast table

# Dashboard
cd dashboard
npm run typecheck
npm run lint
npm run build
npm run build:python      # copies out/ into trovell/static/dashboard/
./node_modules/.bin/playwright test    # NOT `npx playwright`
TROVELL_LIVE=1 ./node_modules/.bin/playwright test --project=live
```

**Three gotchas that cost time:**
- `rm -rf .next` before a build if a previous build was interrupted.
- Run `npm install` from **inside** `dashboard/`.
- The live server binds a fixed port (3199). A socket in `TIME_WAIT`
  is not a port in use — the check has to set `SO_REUSEADDR` or it
  refuses to start for no reason.

---

## The design decisions — do not revisit without being asked

The six decisions the user made: the lightweight KB layer, the legacy
migration into a default KB, the two-act network exposure rule, the
in-memory-by-default API key, visible telemetry incompleteness, and
the reprocess/re-upload distinction. They are in
`~/.claude/plans/flickering-kindling-hollerith.md` and in the memory
files.

---

## Scratch files, not committed

These were in the tree before this session and are **not** part of the
project. Leave them alone unless the user says otherwise:
`2026-12-07-audit.md`, `GOOD_FIRST_ISSUES*.md`, `LAUNCH_READINESS_AUDIT.md`,
`Production_audit.md`, `Run-Benchmark.txt`, `docs/BUGS_AND_ISSUES.md`,
`docs/Chunking_*.md`, `docs/DOMAIN_SETUP.md`, `docs/PROMOTING.md`,
`docs/PUBLISHING_TO_PYPI.md`, `docs/RELEASING.md`, `docs/difference.md`,
`domain.txt`, `python-practice.py`, `scripts/create_good_first_issues.py`,
`tests/pdf_builder.py`, `tests/test_document_replacement.py`, `trovell.png`.

---

## The bugs the tests found (do not reintroduce)

Backend:
- The migration ignored the KB the chunks already carried — the
  chunks are the truth.
- `/dashboard-secret` inherited the open-path exemption from a naive
  `startswith`. The prefix has to end on a path segment.
- `MutableHeaders.append` takes a `str`, not bytes.
- pgvector's filtered search returned fewer than `top_k` on a server
  older than 0.8.
- The local store crashed when the collection dimension was never
  recorded.
- The HTTP span was written after the contextvar was cleared.

Frontend:
- The basePath applied twice to hrefs.
- `router.replace` with `usePathname()` doubled the basePath.
- `Date.now()` in a query key → the query never settled.
- The document table overflowed a phone by 301px.
- Six accessibility violations.
- **The basePath doubled a second time, in the root redirect** — the
  one that shipped broken.
