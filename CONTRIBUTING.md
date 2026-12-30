# Contributing

Thanks for taking a look. This is a small library, so the bar is mostly
"does it work, and does the test prove it".

## Set up

```bash
git clone https://github.com/yash-0503/trovell-rag
cd trovell-rag
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

If you do not have write access, fork the repository first and clone your
fork instead, then open the pull request from a branch on your fork.

## Before you open a pull request

Run the local CI script from the repository root:

```bash
scripts/ci_local.sh
scripts/ci_local.sh --with-docker #for container image
```

It runs the same checks CI runs, in order:

```bash
pytest tests/ -q          # the unit suite
ruff check trovell tests scripts
mypy trovell               # advisory: it reports, it does not fail
make build                # wheel + sdist, then twine check
```

`pytest`, `ruff` and `make build` must pass. `mypy` is advisory: it reports,
it does not fail. `twine check` on both artifacts is the same check CI runs,
so it is worth running before you push.

### Proof for your pull request

Every pull request must include a **screenshot of the terminal after
`scripts/ci_local.sh` finishes**. Paste it into the pull request description.

The screenshot must show:

1. The command you ran (`scripts/ci_local.sh`).
2. The final summary lines of every step: the `pytest` summary
   (for example `N passed in X.XXs`), the `ruff` result, and the
   `make build` / `twine check` result.
3. No cut-off output. If the output is longer than one screen, attach more
   than one screenshot, or also paste the text in a collapsed `<details>`
   block.

A pull request without this screenshot will not be reviewed. A passing run
on your machine is the minimum evidence that the change works.

For a bug fix, also show that the new test **fails without your change**:
stash the fix, run the test, and paste that failing output too. That is
what "does the test prove it" means.

## What a change should look like

* A behaviour change comes with a test. The suite is fast and needs no
  services: no Qdrant, no Ollama, no network. If your change needs one of
  those to be tested, it belongs behind a skip.
* A user-visible change comes with a README edit. The configuration
  table, the API table and the CLI table are all maintained by hand, and
  they are the first thing a reader checks. A new environment variable
  goes in the configuration table.
* Keep the parse path free of model calls. The parser is pure Python
  and heuristic on purpose; it is the reason the product is fast and the
  reason it is MIT-licensed. A pull request that adds a model to the
  parse path needs a very good argument.
* One thing per pull request. A refactor and a behaviour change in the
  same diff are two pull requests.

## The parser

The parsing heuristics live in `trovell/universal_parser.py`, the chunking
strategies in `trovell/smart_chunker.py`. Both are the parts of the system
that most need care, because both are tuned against documents rather than
against tests: a change that looks right on one PDF is often wrong on the
next one. If you touch either, say which documents you checked it against.

## The benchmark

The evaluation harness, the corpus and the results live in a separate
repository, so that the numbers are measured independently of the
library. A change to the parser or the chunker invalidates the published
numbers; say so in the pull request, and the harness has to be re-run
before they are re-published.

The harness is not public. What is public is the corpus, the
configuration and the intervals, and they are all in this repository:
`latest_benchmarks.md` has every number, what it was measured on, and
how it was measured, and `docs/benchmark/headline.json` and
`docs/measurements.json` are the machine-readable versions the website
fetches. If a number in the README disagrees with those two files, the
files are right.

## The dashboard

`dashboard/` is a self-contained sub-project: Next.js, React,
TypeScript, Tailwind. **A Python-only maintainer can ignore it
entirely.** The Python package gains *zero* dependencies from it — Node
is a build-time dependency and nothing else. The static export is
copied into `trovell/static/dashboard/` at build time and shipped
inside the wheel; the FastAPI app serves it at `/dashboard`.

Two rules hold the boundary in place:

* **The dashboard may not add a runtime dependency to the Python
  package.** If a dashboard feature needs something the server does not
  have, the server gets it — as an ordinary Python module, with tests.
* **The export is not committed.** `dashboard/out/`,
  `trovell/static/dashboard/` and `dashboard/.next/` are build output.
  Commit `dashboard/src`, `package.json`, `package-lock.json` and the
  config files.

The Python side of the dashboard is two modules:
`trovell/dashboard.py` (the static resolver) and
`trovell/dashboard_api.py` (the `/api/*` routes).

Working on it:

```bash
cd dashboard
npm install
npm run typecheck      # tsc --noEmit
npm run lint           # eslint
npm run build          # the export, into out/
npm run build:python   # copies out/ into trovell/static/dashboard/
npm run test:e2e       # Playwright, against a mocked API
```

The Playwright suite mocks the API at the network boundary, so it is
fast and needs no Python. There is a second project that runs against
the real app — the real resolver, the real store, the real worker,
with a stub embedding endpoint — and it is the one that catches a
resolver that has drifted away from the export:

```bash
cd dashboard
TROVELL_LIVE=1 npm run test:e2e -- --project=live
```

CI runs the dashboard as its own job, and the release workflow builds
the export before the wheel, so the published wheel always carries a
dashboard.

## Versioning

The version number is in two places, and both have to move together:
`pyproject.toml`, which the build reads, and `trovell/__init__.py`,
which the running package reports. `tests/test_version.py` checks that
they agree, that the changelog has a section for the version, and that
the README does not quote a different one. It fails on a release commit
that bumped one and not the other.

This project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html),
and it is still in `0.x`, which under SemVer means *initial development*:
anything may change in any release. That is the honest description of a
beta, and it is why a breaking change here does not need a major
version.

| From | To | When |
|---|---|---|
| 0.2.0 | 0.2.1 | A bug fix. No behaviour change, no new configuration. |
| 0.2.0 | 0.3.0 | A new feature, a new environment variable, a new endpoint — **or any breaking change**. |
| 0.x | 1.0.0 | Reserved for when the public interface is stable and you are willing to say so. Do not reach for 1.0.0 to feel finished. |
| 0.3.0 | 0.3.0rc1 | A release candidate, when you want the version installed from PyPI before the README says `pip install trovell-rag` gets it. |

A breaking change forces a minor bump even inside `0.x`. The rename
from Atrium was one: `import atrium` became `import trovell`, the
environment variables were renamed, and the console script moved.

### Cutting a release

```bash
# 1. the version, in both places
#    pyproject.toml and trovell/__init__.py

# 2. the changelog: rename [Unreleased] to [x.y.0] and date it

# 3. the tag — the release workflow fires on it and checks that the tag
#    matches the version in pyproject.toml
git tag v0.3.0 && git push origin v0.3.0
```

Step 3 is the only one that publishes anything. Until the tag is
pushed, nothing has shipped, and the version in the tree is a promise
rather than a release. The workflow also needs `PYPI_API_TOKEN` in the
repository's secrets; without it the build succeeds and the upload
fails, which leaves you needing a patch release to fix a release.
