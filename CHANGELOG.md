# Changelog

All notable changes to this project are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added — the developer dashboard

`trovell serve` now serves a dashboard at `/dashboard`. It shows what
the corpus holds, what the pipeline has been doing, and gives a
playground to try retrieval against it — without hand-crafting an API
call.

Seven modules: **Overview** (what the corpus holds and what the
pipeline has been doing), **Knowledge bases**, **Documents** (upload,
watch an ingest, read the parsed content and the chunks, reprocess,
delete), **Playground** (a retrieval query, with the scores and the raw
response), **Observability** (every request and every stage, with its
duration and its request id), **Configuration** (the effective
configuration, read-only, with what is supported and what is not) and
**Developers** (API keys, usage, a quickstart, and a generated `curl`
for every route).

It is a Next.js application built with `output: 'export'`, so the
static files ship inside the wheel and the FastAPI app serves them.
There is no Node at runtime, no second process, and the Python package
gains **zero** dependencies.

Two things about the shape are deliberate. The entity lives in the
query string, not the route — a knowledge base, a document and an
event open as panels over `/dashboard/documents?doc=doc-42`, because a
static export cannot prerender a route for an id it does not know yet,
and the links are still real and still shareable. And the URL is the
only state: one hook reads and writes it, so every page agrees on how
the URL changes and the browser's back button works.

### Added — the backend the dashboard reads

The dashboard could not show most of what it shows, because the
backend did not have it yet. New in the Python package:

- `trovell/meta_store.py` — the metadata store: knowledge bases,
  document rows, request events and counters.
- `trovell/filters.py` — one portable filter spec, compiled per
  backend, and a `filter=` argument on `VectorDBAdapter.search()` in
  all three stores.
- `trovell/telemetry.py` — a request id, a `span()` helper and a
  background writer. The writer counts dropped spans and write
  failures and persists both, so an incomplete trace is visibly
  incomplete rather than quietly short.
- `trovell/keys.py` — managed API keys, off by default.
- `trovell/client.py` — a thin synchronous `httpx` client, so
  "Python SDK" in the docs points at something real.
- `trovell/migration.py` and `trovell reindex-documents` — a one-time
  migration of a legacy corpus into a default knowledge base. The
  chunks are the truth: they are re-tagged, not just labelled.
- `trovell/dashboard_api.py` — the `/api/*` surface, all of it
  additive. No existing endpoint changes its method, its path, its
  body or its response keys.

New environment variables: `META_DB_PATH`, `DASHBOARD_ENABLED`,
`RETAIN_SOURCE_BYTES`, `REQUEST_EVENTS_ENABLED`,
`REQUEST_EVENTS_RETENTION_SECONDS`, `API_KEY_MANAGEMENT_ENABLED`.

### Changed — serving on the network takes two things

Serving on a non-loopback address now requires **both** an `API_KEY`
and an explicit `TROVELL_ALLOW_NETWORK=1`. Neither alone is enough: a
key is a speed bump, and the switch on its own is an accident waiting
to happen. The refusal happens before the server starts accepting
traffic, not after.

The container now tells the truth about its own bind address
(`TROVELL_BIND=0.0.0.0`), so the check applies to it as well. The
Compose stack sets `TROVELL_ALLOW_NETWORK=1` explicitly and keeps its
API key in `.env.docker`; its published ports are bound to the
host's loopback, so the stack is local unless you say otherwise.

### Added — the contrast table

`docs/contrast.md` measures every text/background pair the dashboard
uses, in both themes, against the WCAG thresholds. The brand palette
failed four of them, and the tokens carry the corrected values: the
muted foreground is darkened, signal orange is a fill rather than text
on paper, primary buttons are dark on orange rather than white, and
the focus ring is tuned per ground. The table is generated from the
tokens and checked by a test, so it cannot drift away from them.

### Fixed — five dashboard dialogs that never appeared

Every confirmation the dashboard opens from a row menu — knowledge-base
delete and reindex, document delete, retry and re-process — was
rendered inside the dropdown menu's React tree. The menu unmounts its
content when it closes, so each dialog appeared for the ~400ms the
menu's exit animation ran and then vanished with it. Nothing was ever
shown, and no action could be taken.

Each dialog is now rendered by the page and the menu item opens it
through a callback. The reference implementation is the topbar's
connect gate, which has always sat next to its dropdown rather than
inside it.

### Fixed — four more contrast failures, and a new token

Measuring the pairs found four failures that axe-core cannot see,
because it cannot evaluate a composited background:

- The destructive text was at 90% and 80% opacity on the destructive
  tint — where every error message sits — at 3.92:1 and 3.39:1,
  against the 4.5:1 that text needs. It is at full strength now.
- The active nav item painted the signal fill on the accent wash,
  which already contains that orange: 2.32:1, and effectively
  invisible. It uses the dim signal now.
- The field's boundary was the brand's rule colour at 1.48:1. An
  input's fill is the page fill, so its rule is the only cue that
  there is a field at all, and WCAG asks 3:1 of that cue. The field
  draws its own `--input` now, and `--border` stays light, because
  the rules around cards and dialogs are decorative.
- The destructive button's hover was the fill at 90% opacity, which
  is lighter than the solid fill; the dark theme's near-black label
  measured 4.38:1 against it. The hover is its own token now,
  darkening in the light theme and lightening in the dark one.

`docs/contrast.md` has no misses left: every pairing the product
renders is measured, and each one clears its threshold.

### Fixed — the dashboard's root 404'd

`/dashboard` redirected to `/dashboard/overview`, with the basePath
already in it. Next prepends the basePath itself, so the reader landed
on `/dashboard/dashboard/overview` — the 404 page. Every visitor to
the dashboard's root got "404: This page could not be found." Three
more links had the same defect.

### Added — `DASHBOARD_ENABLED` does something

It was documented, parsed and ignored. It now switches the dashboard
off, and the router is always mounted so it can answer with a reason
rather than FastAPI's bare 404.

### Added — the live test suite

A second Playwright project runs against the real FastAPI app — the
real resolver, the real store, the real queue and worker — with a stub
embedding endpoint that answers with deterministic vectors. It is the
one that catches a resolver that has drifted away from the export,
which no mocked test can.

It now also checks what the plan asked it to check: that the Overview
numbers on the screen are the numbers the API returns, and that the
durations in the Observability timeline are the durations the server
recorded.

### Fixed — six dashboard source files that were never committed

`.gitignore` had `lib/` — a Python packaging ignore for a root-level
build directory — and an unanchored pattern matches at any depth. It
caught `dashboard/src/lib/`, which is source: the API client, the
query keys, the types, the formatters and `cn()`.

The dashboard could not be built from a fresh clone of the
repository: `next build` failed with "Could not find module
'@/lib/api/client'". The ignore patterns are anchored to the
repository root now, and the files are tracked.

### Fixed — the knowledge-base filter had no per-backend tests

One `ChunkFilter` spec is compiled per backend — into a Qdrant filter
and into a SQL fragment for pgvector. Neither compiler had a test;
the spec was only ever exercised against the local SQLite store. A bug
in either would still pass every test while leaking chunks across
knowledge bases in the two backends people actually deploy.

Both compilers are now covered, and the portable predicate is tested
against Python alone.

### Fixed — accessibility was checked in one theme

The suite ran axe-core over every route in the light theme only. The
dark theme had a real violation: the destructive badge was 4.48:1
against the 4.5:1 that text needs. The dark theme's destructive
colour is `#eb7360` now, and the contrast table measures the
destructive tint over the card as well as over the page, because that
is where the badge sits.

### Fixed — the metadata and key stores shared one connection across threads

Both held a single `sqlite3.Connection` and used it from every
thread: the request threads, and the telemetry writer — the
background thread that flushes spans while the server is answering
requests. `check_same_thread=False` removes sqlite3's thread check
and nothing else, and a statement in flight can be reset by another
thread's use of the same connection.

The local store already keyed its connections by thread id; these two
now do the same.

### Fixed — the stage timeline never drew the request

`STAGE_ORDER` did not list the `http` stage, so a request panel
showed no total, and the timeline's bars were scaled against a
half-millisecond stage rather than against the request. The request's
own duration is the first row now.

## [0.2.1] — 2026-12-26

### Fixed — the xlrd version pin, and the comment that explained it

The dependency read `xlrd>=1.2.0,<2.0` with the comment "2.0+ dropped
.xls support". It is the other way round: xlrd reads the historical
`.xls` format and nothing else, and version 2.0 removed **.xlsx**
support, not `.xls`. The upstream README is explicit — "This library
will no longer read anything other than .xls files."

So the pin held the dependency back for no reason, and the comment —
the thing a reader trusts — stated the opposite of the truth. The error
message told users that `xlrd==1.2.0 is required for legacy .xls
support`, which is not what the package does. The pin now allows 2.x,
and every API the parser uses is present and unchanged in it.

There were no xlrd tests, which is why the comment survived. There are
now: `tests/test_xls_parsing.py` builds a BIFF5 workbook byte by byte
in the test — Excel 5.0 is a flat record stream rather than the OLE2
compound document, so it needs no writer dependency — and checks that
the parser reads it, that the error message names the package rather
than a version, and that the pin and its comment do not drift back.

### Changed — the CI and release actions were bumped

`checkout` v4→v7, `setup-python` v5→v7, `upload-artifact` v4→v7,
`action-gh-release` v2→v3. All are Node 24 runtime migrations, applied
in one commit so CI validates the combination the workflows actually
run.

## [0.2.0] — 2026-12-25

### Fixed — page numbers are no longer fabricated for non-PDF formats

Page numbers were fabricated for every non-PDF format. The parser
counted a document's headings and wrote the count into the page
number, so a three-page document with ten headings reported "page 11",
and a document with 10 001 headings was refused by
`MAX_PAGES_PER_DOCUMENT` as a 10 001-page document. A page number is
now reported only where the file carries a page boundary of its own —
PDF pages, DOCX page breaks, PPTX slides, EPUB chapters. HTML, Markdown,
XLSX, ODT, TXT, CSV and JSON report no page at all; their headings are
numbered into a new `section_index` field, which is carried on the
chunk, in the stored payload, and in the search response next to
`page_number`.

**This is a breaking change for anything that read `page_number` off a
non-PDF chunk.** It is now `null` for those documents, where it used to
carry a heading count. A corpus ingested before this change keeps its
old numbers until it is re-ingested.

### Fixed — the `context_rich` preset kept its section path

The `context_rich` chunking preset stripped the section path from every
searchable chunk. The preset re-chunks a parent's text to make its
children, and that text carries no heading element, so the children
were written with `section_path: []` and an embedding with no heading
context — while the parents kept the correct path. Every hit from a
`context_rich` corpus therefore reported an empty `section_path`, and
the dense ranking lost exactly the signal the preset exists to add. A
child now carries the path of the parent it was cut from, and its
embedding carries the heading breadcrumb: on the 29-document benchmark
corpus the share of `context_rich` chunks carrying a section path goes
from 23% to 92%, and the share whose embedding carries a heading
breadcrumb from 28% to 97%. A corpus ingested before this change keeps
its empty paths until it is re-ingested.

### Fixed — the pgvector backend never built its lexical index

`list_chunks` read `row["payload"]`, but psycopg returns rows as tuples
unless a row factory is set, and none was: the pool is built from a
connection string and nothing else. The read raised `TypeError: tuple
indices must be integers or slices`, the index builder logged "corpus
read failed; no lexical index" and carried on with the dense ranking
alone.

So over pgvector the sparse half of the hybrid path did not exist, and
every search answered with `score_type: "cosine"` while the same route
over Qdrant answered `"rrf"`. The published R@5 is the hybrid number, so
a pgvector deployment was not serving the configuration the benchmark
measured. `POST /search` over pgvector now answers `"hybrid": true`.

### Fixed — the worker reported itself unhealthy for its whole life

The container image carries a healthcheck that probes the API on
`127.0.0.1:8000`, and the worker inherits it because it is built from
the same image. The worker has no HTTP surface, so the probe always
failed and Docker reported the worker as `unhealthy` — on a worker that
had just ingested a document and written its chunks. An orchestrator that
restarts a container on a failed healthcheck would restart it for ever.
The worker's healthcheck is now disabled; the API's covers the shared
queue.

### Fixed — an unreachable embedder no longer fails the document

The worker treated an infrastructure failure as a document failure. The
embedder being down, or the vector store being unreachable, marked the
document as failed — and the document was then not in the corpus. A
document that failed for a reason that has nothing to do with the
document is now retried and then reported as an infrastructure failure,
with the reason attached, instead of being thrown away.

### Fixed — the pgvector backend created no indexes at all

Every search was a sequential scan over the whole table with a full
sort, and every ingest deleted by scanning the whole table. It now
builds an HNSW vector index (cosine), a partial one for the v1 child
filter, and a `doc_id` index, all concurrently so the table stays
readable while they are built.

### Fixed — the pgvector backend read the stored vector dimension wrong

It subtracted a 4-byte header pgvector does not add, so every startup
against an existing corpus aborted with a dimension mismatch. A column
declared as a bare `vector` — which takes any dimension — is now
accepted as it is. The backend also says so, instead of failing, when
the server's pgvector is too old for the vector index (0.5 or newer is
needed).

### Fixed — the live pgvector tests destroyed the corpus they ran against

They dropped the `chunks` table in the server's own schema, which
destroyed the corpus of any server the test suite was run against. They
now work in a schema of their own.

### Fixed — a re-ingest could leave the previous version of a document behind

Two store backends had the wrong order. The Qdrant backend deleted the
old points before writing the new ones, so an upsert that failed half
way through left the document absent with nothing to recover from; it
now writes first and deletes after, and the duplicate window that opens
is bounded because the chunk ids are deterministic. The local store
deleted chunks whose `ingest_run_id` was NULL with a plain inequality,
which in SQL is NULL rather than true, so a row with no run id survived
every re-ingest and stayed in the corpus for ever; the NULL case is now
deleted too.

### Fixed — a job could go from `complete` back to `running`

`JobStore.update` wrote whatever status it was given. Nothing enforced
`pending → running → complete | failed`, so an illegal transition was
applied silently. The allowed transitions are now written down in one
place and enforced.

### Fixed — the sparse ranker could not read Chinese, Japanese or Korean

Its tokenizer treated a run of Han characters as one token, so a query
written in those scripts matched almost nothing. It now segments those
scripts properly. The dense ranking was never affected.

### Fixed — an unreadable upload failed with a traceback

A DOCX, PPTX or XLSX file that could not be read returned a traceback
and a 500. It now returns a 422 that names the file. A CSV with a field
larger than the limit, and a PDF that is password-protected, are
reported the same way rather than as an internal error.

### Added — the ingest has a deadline

A document that wedged the parser held the request open, and a
concurrency slot with it, for as long as it liked. `/ingest` now
answers with a 504 after `INGEST_TIMEOUT_SECONDS` (900 by default). A
request that gives up does not take the slot with it.

### Added — the upload is refused before it is downloaded

The size of a request is now checked from its `Content-Length` header
before the body is read, so an oversize upload is turned away without
the server taking the bytes into memory first. The per-route cap is
applied as the lower of the route's own limit and the global one.

### Added — the OCR call is bounded

An ONNX inference cannot be interrupted, so a pathological page held
the calling thread for ever. The call now runs on a worker thread and
the caller stops waiting once `OCR_TIMEOUT` (30 seconds by default)
passes; the page is recorded as an OCR failure instead of hanging.

### Added — the vision queue is bounded

The queue kept the full-resolution original of every image, so the
memory a document cost was bounded by its page count rather than by a
limit. The queue now holds one downscaled JPEG per image and admits
bytes atomically under `MAX_VISION_QUEUE_BYTES` (64 MB by default), and
the caption cache is evicted least-recently-used past
`MAX_VISION_CACHE_SIZE` (100 entries by default).

### Added — `/preview` runs off the request thread

It parsed a document on the event loop, so one preview blocked every
other request. It now runs on a pool of its own, bounded by
`PREVIEW_CONCURRENCY` (2 by default), and the number of outstanding
previews is capped.

### Added — `trovell doctor` reports on secrets

It now has a panel for the secrets panel: which of the keys the
deployment needs are set, and which are not.

### Fixed — the container image set variables nothing reads

It set `OLLAMA_BASE_URL`, which nothing reads (the product reads
`EMBED_BASE_URL`), so the image's embedding endpoint was inert; and it
set `QDRANT_HOST=qdrant` without `VECTOR_DB`, so a plain `docker run`
used SQLite while carrying a hostname for a service that is not there.
The image now sets `EMBED_BASE_URL` and leaves the vector store to the
deployment, which selects it (and the host it is at) together in
`.env.docker`.

### Changed — the compose stack pins the pgvector image

`pgvector/pgvector:1.0.0-pg16` instead of floating on `latest`. The tag
decides the pgvector version and the PostgreSQL major version. Coming
from the old image is a PostgreSQL 15 → 16 bump: remove the `pg-data`
volume and re-ingest.

### Changed — the benchmark was re-run

The published numbers are measured on the 23 documents of the
`eval_v2` corpus that carry a question set, with the harness run
end-to-end on the current build.

| | before | now |
|---|---|---|
| Trovell R@5 | 0.762 | **0.762** |
| Trovell R@10 | 0.821 | **0.821** |
| Trovell MRR | 0.598 | **0.598** |
| Docling R@5 | 0.688 | 0.691 |
| Unstructured R@5 | 0.622 | 0.621 |

Trovell's retrieval numbers reproduce exactly. The competitors moved by
less than the width of their own intervals. The parse times and the peak
RSS moved by a percent or two, because they are wall-clock and memory
measurements.

**360 of the 700 questions have not been human-reviewed.** They are the
hard, implicit and unanswerable tiers. The numbers above are provisional
until they are, and the README and the website now say so.

The cost measurement was re-run on the same corpus, and it now agrees
with the comparison on the chunk count: 1,102 in both, from two
different code paths. `scripts/measure_performance.py` wires the OCR
adapter the way the service, the worker and the CLI wire it, and
reports how many documents failed — without it, the two scanned
documents in the corpus could not be read and the measurement described
a product that does not ship.

Every number, what it was measured on, and how it was measured are in
[`latest_benchmarks.md`](latest_benchmarks.md).

### Removed — the claim that the harness is public

The README pointed at a `trovell-benchmarks` repository that does not
exist, and at a report file that is not in the tree, to support a claim
that the harness was public and the numbers reproducible. The harness is
not published. The claim is gone rather than re-worded: the corpus, the
configuration and the intervals are in this repository, and the numbers
say what they were measured on.

## [0.1.0] — 2026-12-06

The first release under the new name.

### Changed — the product is now **Trovell**

The product was renamed from Atrium to Trovell. The domain is
`trovell.tech`; the PyPI distribution is `trovell-rag`; the console
script is `trovell`.

**This is a breaking change.** Everything below moved. `pip install
trovell-rag` installs alongside `atrium-rag` rather than upgrading it,
so an existing install keeps working until you remove it.

| Before | After |
| --- | --- |
| `pip install atrium-rag` | `pip install trovell-rag` |
| `atrium` (console script) | `trovell` |
| `import atrium` / `from atrium.x import …` | `import trovell` / `from trovell.x import …` |
| `atrium.AtriumSetupError` | `trovell.TrovellSetupError` |
| `ATRIUM_DATA_DIR`, `ATRIUM_PDF_BACKEND`, `ATRIUM_BIND` | `TROVELL_DATA_DIR`, `TROVELL_PDF_BACKEND`, `TROVELL_BIND` |
| `atrium_local.db` | `trovell_local.db` |
| `atrium-data` (Docker volume) | `trovell-data` |
| `python -m atrium.worker` | `python -m trovell.worker` |
| `python -m atrium.healthcheck` | `python -m trovell.healthcheck` |
| `github.com/yash-0503/atrium-rag` | `github.com/yash-0503/trovell-rag` |
| `security@atrium-rag.space` | `security@trovell.tech` |

**The `atrium` console script still works** for one release and prints
a deprecation notice. It will be removed in the next release.

**Re-ingesting replaces, it does not duplicate.** The chunk id is a
UUID derived from the document, the strategy, the position and the
content, namespaced under the product's name — so the ids changed with
the rename. That is harmless: a re-ingest deletes the previous version
of the document by `doc_id` and writes the new one, so a document
ingested under the old name and re-ingested under the new one holds one
copy, not two. Verified against the local store.

**Existing corpora are migrated, not orphaned.** On first use, an
`atrium_local.db` next to a `trovell_local.db` that does not yet exist
is renamed, along with its WAL and shared-memory sidecars. A corpus
left behind under the old name would otherwise be invisible: the
search would return `[]` with no error, which is indistinguishable from
"nothing matched". A `trovell_local.db` that already exists is never
overwritten, and the old file is left in place rather than deleted.

### Added

- `CHANGELOG.md` — this file.
- A regression test for the corpus migration
  (`tests/test_local_db_migration.py`).
- `docs/PUBLISHING_TO_PYPI.md` — how to publish the package, and how
  to point the old `atrium-rag` release at the new one.
- `docs/DOMAIN_SETUP.md` — the DNS, Vercel and email records for
  `trovell.tech`.

### Changed — the benchmark was re-run

The published numbers were measured on the pre-rename engine, under a
`precise` chunker preset. The corpus, the questions, the embedder and
the competitors are unchanged; the engine and the preset are not.

| | before | now |
|---|---|---|
| Trovell R@5 | 0.700 | **0.762** |
| Trovell R@10 | 0.769 | **0.821** |
| Trovell MRR | 0.574 | **0.599** |
| Trovell parse time | 88 s | **57 s** |
| Trovell peak RSS | 1016 MB | **976 MB** |

The competitors re-ran on the same machine and are within noise of
their previous numbers (Docling 0.688, Unstructured 0.622). The
paired bootstrap still places the difference against Docling inside
the confidence interval at R@5, and outside it at R@10.

### Fixed

- The local store's default file name no longer orphans a corpus across
  the rename (see above).
