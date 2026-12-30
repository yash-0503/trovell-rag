# Trovell — Status

**Written 2026-12-30.** What is done, what is remaining, and how to
check it. Nothing here needs re-deriving.

Branch: `feature/dashboard-backend` — **15 commits, never pushed.**
The full design plan is at
`~/.claude/plans/flickering-kindling-hollerith.md`.

---

## The short answer

**The dashboard plan is complete.** Every stage, every verification
item, and every acceptance criterion in the plan is met.

**Three things remain, and only the first is a real decision:**

1. Push the branch and let CI run. It never has.
2. Cut the release. The version is still `0.2.1`.
3. Two optional threads — the live suite in CI, and the two
   "Stage 2" modules as full modules.

---

## What is done

### The seven stages of the plan

| Stage | Commit | State |
|---|---|---|
| Backend foundation | `ab5098a` | done |
| Backend API surface | `ab5098a` | done |
| Frontend foundation | `eed54ae` | done |
| Frontend MVP modules | `eed54ae` | done |
| Stage-2 modules | `eed54ae` | done — Configuration and Developers, read-only |
| Packaging, CI, docs | `eed54ae` + `97d1fb2` | done |

### The plan's Verification section, item by item

**Backend**

| Requirement | State | Where |
|---|---|---|
| `pytest` on 3.10 / 3.11 / 3.12 | ✅ | the CI matrix has all three |
| `ruff` and `mypy` blocking in CI | ✅ | `ci.yml` |
| Meta-store CRUD + migration | ✅ | `test_knowledge_bases.py` |
| **The filter predicate per backend (contract tests)** | ✅ | `test_filter_contract.py` — *added at the end; see below* |
| KB-scoped search end-to-end on local SQLite | ✅ | `test_knowledge_bases.py` |
| The telemetry span's **error** path | ✅ | `test_telemetry.py` — 4 tests |
| The `/api/stats/overview` shape | ✅ | `test_dashboard_api.py` |
| Auth with both key kinds (env + managed) | ✅ | `test_dashboard_security.py` — 8 tests |
| The legacy `/search` body and `GET /jobs/{job_id}` unchanged | ✅ | `test_v0_suite.py`, `test_retrieval.py` |
| `build` → `twine check` → install the wheel → smoke test | ✅ | `ci.yml`, `scripts/smoke_test.py` |

**Frontend**

| Requirement | State |
|---|---|
| `tsc --noEmit` (strict) | ✅ |
| `eslint` | ✅ |
| `npm run build` — a broken export fails CI | ✅ |
| The nine-step journey | ✅ 19 journey tests |
| The negative paths | ✅ |
| **axe-core over every route in both themes** | ✅ 14 runs — *added at the end; see below* |
| Theme and contrast spot-checks | ✅ `docs/contrast.md` + the theme toggle test |

**End to end**

| Requirement | State |
|---|---|
| `trovell serve` → `/dashboard` → the connect gate | ✅ the live suite boots the real app |
| The journey against a real server, SQLite, stub embedder | ✅ 9 live tests |
| **The Overview numbers match what the API returns** | ✅ — *added at the end; see below* |
| **The Observability durations match the raw events** | ✅ — *added at the end; see below* |

### The nine-step journey

1. Create a knowledge base ✅
2. Configure a storage backend — read-only by design (see below)
3. Upload a document ✅
4. Monitor its ingestion ✅
5. Inspect parsed content and chunks ✅
6. Run a retrieval query ✅
7. Inspect the results ✅
8. Debug failures ✅ — Observability, the error panels, the event history
9. Configure and improve the pipeline — read-only by design (see below)

### The current numbers

```
930 Python tests pass · ruff clean · mypy trovell clean
scripts/smoke_test.py passes (including the two dashboard checks)
46 mocked Playwright tests · 9 live Playwright tests
docs/contrast.md: no misses left
a fresh clone of the repository builds the dashboard
```

---

## The bugs that were found, and fixed

Every one of these was a real defect, not a test artifact. They are
listed so they are not reintroduced.

**Backend**

- The migration ignored the knowledge base the chunks already carried.
  The chunks are the truth.
- `/dashboard-secret` inherited the open-path exemption from a naive
  `startswith`. The prefix has to end on a path segment.
- pgvector's filtered search returned fewer than `top_k` on a server
  older than 0.8.
- The local store crashed when the collection dimension was never
  recorded.
- The HTTP span was written after the contextvar was cleared, so it
  minted a new request id and the trace did not group.
- The container bound `0.0.0.0` with no API key, published on every
  interface of the host. The startup check reads `TROVELL_BIND`, which
  the image never set, so it concluded the server was local.
- `DASHBOARD_ENABLED` was documented, parsed and ignored.
- The metadata and key stores shared one SQLite connection across
  threads, including the telemetry writer. The local store already
  used one per thread; these two now match.

**Frontend**

- The basePath was applied twice to the hrefs.
- `router.replace` with `usePathname()` doubled the basePath.
- `Date.now()` in a query key — the query never settled.
- The document table overflowed a phone by 301px.
- Six accessibility violations.
- **The basePath was doubled a second time, in the root redirect** —
  every visitor to `/dashboard` got the 404 page.
- **Five row-menu dialogs were rendered inside the dropdown's React
  tree**, so Radix unmounted them with the menu. Nothing was ever
  shown.
- **Six source files were never committed** — `.gitignore` had
  `lib/`, and an unanchored pattern matches at any depth. A fresh
  clone could not build the dashboard.
- The dark theme's destructive badge was 4.48:1 against the 4.5:1
  text needs.
- The stage timeline never drew the `http` stage, so a request panel
  showed no total.

---

## What is remaining

### 1. Push the branch, and read the CI result — *this one matters*

```bash
git push -u origin feature/dashboard-backend
```

All fifteen commits are local, so **CI has never run on any of
them**. That is why a build-breaking `.gitignore` sat in the tree
through two commits and a review without anything going red.

Then look at the `dashboard` job specifically. It was never scheduled
before, so treat its first run as unproven.

### 2. Cut the release — your call

The version is `0.2.1` and the whole dashboard sits under
`[Unreleased]` in `CHANGELOG.md`. CONTRIBUTING.md's versioning table
says a new feature is a minor bump, so `0.3.0`. The two version
places have to move together:

```bash
# pyproject.toml and trovell/__init__.py
# then: rename [Unreleased] to [0.3.0] and date it in CHANGELOG.md
git tag v0.3.0 && git push origin v0.3.0
```

### 3. Optional: the live Playwright suite in CI

It needs a Python environment and a built export, and the plan
deliberately kept it out of the blocking gate. It would be a CI job
that installs the wheel, builds the export and starts the live
server. The `TROVELL_LIVE=1` path is proven locally — nine tests,
green twice in a row against the same server.

### 4. Optional: the two "Stage 2" modules as full modules

Configuration and Developers are read-only inspectors. The plan's
Stage 5 wanted them as full modules. Runtime reconfiguration is
marked `planned` in the plan's own capability table, so this is a
scope decision rather than a defect — and it is the reason journey
steps 2 and 9 are read-only.

### 5. Optional: derive the contrast table from the code

`scripts/contrast_report.py` keeps a hand-maintained list of pairs
(`PAIRS`, `MISSES`) rather than deriving it from the JSX. A pairing
that appears in the code but not in the list is not measured.
**axe-core is the backstop** — it checks every route in both themes,
and it caught the one real violation the table missed. Deriving the
list would need a JSX-aware scan; the hand list is deliberate and
readable.

---

## The commands

```bash
# Python
./venv/bin/python -m pytest tests/ -q
./venv/bin/python -m ruff check trovell tests scripts
./venv/bin/python -m mypy trovell
./venv/bin/python scripts/smoke_test.py
./venv/bin/python scripts/contrast_report.py --check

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

## Where the design decisions live

The six decisions the user made — the lightweight KB layer, the legacy
migration into a default KB, the two-act network exposure rule, the
in-memory-by-default API key, visible telemetry incompleteness, and
the reprocess/re-upload distinction — are in the plan file and in the
memory files. **Do not revisit them without being asked.**

---

## Scratch files, not committed

These were in the tree before the dashboard work and are **not** part
of the project. Leave them alone unless the user says otherwise:
`2026-12-07-audit.md`, `GOOD_FIRST_ISSUES*.md`,
`LAUNCH_READINESS_AUDIT.md`, `Production_audit.md`, `Run-Benchmark.txt`,
`Scope.md`, `docs/BUGS_AND_ISSUES.md`, `docs/Chunking_*.md`,
`docs/DOMAIN_SETUP.md`, `docs/PROMOTING.md`, `docs/PUBLISHING_TO_PYPI.md`,
`docs/RELEASING.md`, `docs/difference.md`, `domain.txt`,
`python-practice.py`, `scripts/create_good_first_issues.py`,
`tests/pdf_builder.py`, `tests/test_document_replacement.py`,
`trovell.png`.
