# Changelog

All notable changes to this project are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
- The brand assets, built from the logo by `scripts/trace_mark.py` and
  `scripts/build_brand_assets.py`.

### Fixed

- The local store's default file name no longer orphans a corpus across
  the rename (see above).
