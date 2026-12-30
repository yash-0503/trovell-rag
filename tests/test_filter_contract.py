"""
The filter, compiled per backend.

One `ChunkFilter` spec, three physical layouts: SQLite keeps the page
number in a column, Qdrant keeps everything in the payload, Postgres
keeps everything in JSONB. A filter that has to mean the same thing
on all three therefore cannot be written once in SQL — it is written
once as a spec and compiled per backend.

That makes the two compilers load-bearing, and they are the kind of
code that breaks silently. A `_pg_filter` that emitted `kb_id = ANY`
against the wrong column, or a `_qdrant_filter` that looked up
`page_number` where the payload nests it at `source.page_number`,
would still pass every test that only exercises the local SQLite
store — and would leak chunks across knowledge bases in the two
backends that people actually deploy.

So the compilers are tested here, against the *same* spec the SQLite
path is tested with, and the assertions are about the thing that
breaks: which field is named, and what values it is given.

The predicate itself — `ChunkFilter.matches` — is tested separately
and against nothing but Python, because it is the fallback the BM25
fusion and the third-party adapter path both rely on.
"""

from __future__ import annotations

import pytest

from trovell.adapters import _pg_filter, _qdrant_filter
from trovell.filters import ChunkFilter

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def qdrant_conditions(chunk_filter: ChunkFilter):
    """The compiled Qdrant filter as ``{payload key: values}``.

    The values are the `MatchAny.any` lists, and the range condition
    is kept separately because it has no values.
    """
    compiled = _qdrant_filter(chunk_filter)
    if compiled is None:
        return {}, None
    matches = {}
    ranged = None
    for condition in compiled.must:
        if condition.match is not None:
            matches[condition.key] = list(condition.match.any)
        else:
            ranged = condition
    return matches, ranged


def pg_clauses(chunk_filter: ChunkFilter):
    """The compiled SQL as ``(clause, parameter)`` pairs.

    The parameters are positional — they are handed to psycopg in
    order — so they are returned as a list and not zipped with the
    clause text.
    """
    where, params = _pg_filter(chunk_filter)
    if not where:
        return [], []
    return [part.strip() for part in where.removeprefix(" WHERE ").split(" AND ")], params


# ---------------------------------------------------------------------------
# The Qdrant compiler
# ---------------------------------------------------------------------------


class TestQdrantFilterCompilation:
    def test_an_empty_filter_compiles_to_nothing(self):
        # `None` means "no filter" to Qdrant, which is different from
        # "a filter that matches everything" — the second would make
        # the search pay for a payload scan it does not need.
        assert _qdrant_filter(None) is None
        assert _qdrant_filter(ChunkFilter()) is None

    def test_the_knowledge_base_is_named_as_a_payload_field(self):
        matches, _ = qdrant_conditions(ChunkFilter(kb_ids=("kb-1", "kb-2")))

        assert matches == {"kb_id": ["kb-1", "kb-2"]}

    def test_the_document_id_is_named_as_a_payload_field(self):
        matches, _ = qdrant_conditions(ChunkFilter(doc_ids=("doc-1",)))

        assert matches == {"doc_id": ["doc-1"]}

    def test_the_element_type_is_named_as_a_payload_field(self):
        matches, _ = qdrant_conditions(ChunkFilter(element_types=("table", "heading")))

        assert matches == {"element_type": ["table", "heading"]}

    def test_the_chunking_strategy_is_named_as_a_payload_field(self):
        matches, _ = qdrant_conditions(ChunkFilter(chunking_strategies=("baseline",)))

        assert matches == {"chunking_strategy": ["baseline"]}

    def test_the_page_number_is_named_at_its_nested_payload_path(self):
        # The page number lives at `source.page_number` in the payload,
        # not at the top level. Qdrant resolves the dotted key against
        # the nested object, so a top-level `page_number` would match
        # nothing and the search would silently return the whole
        # corpus.
        matches, _ = qdrant_conditions(ChunkFilter(page_numbers=(3, 7)))

        assert matches == {"source.page_number": [3, 7]}

    def test_a_page_range_becomes_a_range_condition(self):
        _, ranged = qdrant_conditions(ChunkFilter(min_page=2, max_page=9))

        assert ranged is not None
        assert ranged.key == "source.page_number"
        assert ranged.range.gte == 2
        assert ranged.range.lte == 9

    def test_every_field_becomes_its_own_condition(self):
        # They are ANDed, so a chunk has to satisfy all of them. A
        # compiler that kept only the last one would widen the search
        # rather than narrow it, and the isolation would leak.
        matches, ranged = qdrant_conditions(
            ChunkFilter(
                kb_ids=("kb-1",),
                doc_ids=("doc-1",),
                element_types=("table",),
                chunking_strategies=("baseline",),
                page_numbers=(2,),
            )
        )

        assert set(matches) == {
            "kb_id", "doc_id", "element_type", "chunking_strategy", "source.page_number",
        }
        assert ranged is None

    def test_a_filter_with_only_a_page_range_is_not_empty(self):
        compiled = _qdrant_filter(ChunkFilter(min_page=3))

        assert compiled is not None


# ---------------------------------------------------------------------------
# The pgvector compiler
# ---------------------------------------------------------------------------


class TestPgFilterCompilation:
    def test_an_empty_filter_compiles_to_no_where_clause(self):
        assert _pg_filter(None) == ("", [])
        assert _pg_filter(ChunkFilter()) == ("", [])

    def test_the_knowledge_base_is_read_from_the_payload(self):
        clauses, params = pg_clauses(ChunkFilter(kb_ids=("kb-1", "kb-2")))

        assert len(clauses) == 1
        assert "payload->>'kb_id'" in clauses[0]
        assert params == [["kb-1", "kb-2"]]

    def test_the_document_id_is_read_from_the_column(self):
        clauses, params = pg_clauses(ChunkFilter(doc_ids=("doc-1",)))

        assert len(clauses) == 1
        # `doc_id` is a real column, not a payload field.
        assert "doc_id = ANY(%s)" in clauses[0]
        assert "payload" not in clauses[0]
        assert params == [["doc-1"]]

    def test_the_element_type_is_read_from_the_payload(self):
        clauses, params = pg_clauses(ChunkFilter(element_types=("table",)))

        assert len(clauses) == 1
        assert "payload->>'element_type'" in clauses[0]
        assert params == [["table"]]

    def test_the_page_number_is_read_from_the_nested_payload_path(self):
        clauses, params = pg_clauses(ChunkFilter(page_numbers=(3, 7)))

        assert len(clauses) == 1
        assert "payload->'source'->>'page_number'" in clauses[0]
        assert params == [[3, 7]]

    def test_the_page_number_cast_is_guarded(self):
        # A payload whose page number is not a number would make a bare
        # `::int` raise and take the whole search down with it. The
        # CASE returns NULL for it, and a NULL never matches.
        clauses, _ = pg_clauses(ChunkFilter(page_numbers=(3,)))

        assert "CASE WHEN" in clauses[0]
        assert "::int" in clauses[0]

    def test_a_page_range_becomes_two_bounded_clauses(self):
        clauses, params = pg_clauses(ChunkFilter(min_page=2, max_page=9))

        assert len(clauses) == 2
        assert ">=" in clauses[0]
        assert "<=" in clauses[1]
        assert params == [2, 9]

    def test_every_field_becomes_its_own_clause(self):
        clauses, params = pg_clauses(
            ChunkFilter(
                kb_ids=("kb-1",),
                doc_ids=("doc-1",),
                element_types=("table",),
                chunking_strategies=("baseline",),
                page_numbers=(2,),
            )
        )

        assert len(clauses) == 5
        # The parameters are positional, so their order has to match
        # the order of the clauses.
        assert params == [["kb-1"], ["doc-1"], ["table"], ["baseline"], [2]]

    def test_the_clause_order_matches_the_parameter_order(self):
        # This is the one that bites silently: a clause and a
        # parameter that are in the wrong order produce a query that
        # runs, returns the wrong rows, and raises nothing.
        #
        # The compiler emits the fields in a fixed order — not in the
        # order the caller set them — so the two lists always line
        # up. The order is asserted here so that a change to it is a
        # deliberate change.
        clauses, params = pg_clauses(
            ChunkFilter(doc_ids=("doc-1",), kb_ids=("kb-1",))
        )

        assert "kb_id" in clauses[0]
        assert params[0] == ["kb-1"]
        assert "doc_id" in clauses[1]
        assert params[1] == ["doc-1"]


# ---------------------------------------------------------------------------
# The two compilers agree
# ---------------------------------------------------------------------------


class TestTheCompilersAgree:
    """The same spec, compiled both ways, has to constrain the same
    chunks. The fields are named differently — one is a column, the
    other a payload key — so the test is that every field the spec
    supports appears in both."""

    @pytest.mark.parametrize(
        "chunk_filter",
        [
            ChunkFilter(kb_ids=("kb-1",)),
            ChunkFilter(doc_ids=("doc-1",)),
            ChunkFilter(element_types=("table",)),
            ChunkFilter(chunking_strategies=("baseline",)),
            ChunkFilter(page_numbers=(3,)),
            ChunkFilter(min_page=2),
            ChunkFilter(max_page=9),
            ChunkFilter(kb_ids=("kb-1",), doc_ids=("doc-1",)),
        ],
    )
    def test_every_spec_field_reaches_both_compilers(self, chunk_filter):
        qdrant_matches, qdrant_range = qdrant_conditions(chunk_filter)
        pg_clauses_, pg_params = pg_clauses(chunk_filter)

        assert (qdrant_matches or qdrant_range) is not None
        assert pg_clauses_ and pg_params

    def test_the_knowledge_base_is_constrained_by_both(self):
        # The isolation is the whole point of the feature: a chunk
        # from another knowledge base must not come back. Both
        # compilers have to name the knowledge base.
        qdrant_matches, _ = qdrant_conditions(ChunkFilter(kb_ids=("kb-1",)))
        pg_clauses_, _ = pg_clauses(ChunkFilter(kb_ids=("kb-1",)))

        assert "kb_id" in qdrant_matches
        assert "kb_id" in pg_clauses_[0]


# ---------------------------------------------------------------------------
# The portable predicate
# ---------------------------------------------------------------------------


class TestThePortablePredicate:
    """`ChunkFilter.matches` is the Python version of the same
    constraint. The BM25 fusion filters its results with it, and so
    does the fallback for a third-party adapter that takes no filter
    argument — so it has to hold the same line the SQL does."""

    def test_an_empty_filter_matches_everything(self):
        assert ChunkFilter().matches({"kb_id": "kb-1"}) is True
        assert ChunkFilter().matches({}) is True

    def test_a_chunk_outside_the_knowledge_base_does_not_match(self):
        chunk_filter = ChunkFilter(kb_ids=("kb-1",))

        assert chunk_filter.matches({"kb_id": "kb-1"}) is True
        assert chunk_filter.matches({"kb_id": "kb-2"}) is False

    def test_an_untagged_chunk_does_not_match_a_scoped_search(self):
        # The chunk predates the migration. Admitting it would break
        # the isolation the caller asked for.
        chunk_filter = ChunkFilter(kb_ids=("kb-1",))

        assert chunk_filter.matches({"kb_id": None}) is False
        assert chunk_filter.matches({}) is False

    def test_the_document_the_element_type_and_the_strategy_are_checked(self):
        meta = {"doc_id": "doc-1", "element_type": "table", "chunking_strategy": "baseline"}

        assert ChunkFilter(doc_ids=("doc-1",)).matches(meta) is True
        assert ChunkFilter(doc_ids=("doc-2",)).matches(meta) is False
        assert ChunkFilter(element_types=("table",)).matches(meta) is True
        assert ChunkFilter(element_types=("paragraph",)).matches(meta) is False
        assert ChunkFilter(chunking_strategies=("baseline",)).matches(meta) is True
        assert ChunkFilter(chunking_strategies=("context_rich",)).matches(meta) is False

    def test_the_page_number_is_checked_exactly_and_by_range(self):
        meta = {"page_number": 4}

        assert ChunkFilter(page_numbers=(4,)).matches(meta) is True
        assert ChunkFilter(page_numbers=(5,)).matches(meta) is False
        assert ChunkFilter(min_page=4).matches(meta) is True
        assert ChunkFilter(min_page=5).matches(meta) is False
        assert ChunkFilter(max_page=4).matches(meta) is True
        assert ChunkFilter(max_page=3).matches(meta) is False

    def test_a_chunk_with_no_page_number_does_not_match_a_page_filter(self):
        assert ChunkFilter(page_numbers=(1,)).matches({}) is False
        assert ChunkFilter(min_page=1).matches({}) is False
        assert ChunkFilter(max_page=9).matches({}) is False

    def test_every_field_is_anded_not_ored(self):
        # A filter that ors its fields widens the search. A chunk has
        # to satisfy all of them.
        chunk_filter = ChunkFilter(kb_ids=("kb-1",), doc_ids=("doc-1",))

        assert chunk_filter.matches({"kb_id": "kb-1", "doc_id": "doc-1"}) is True
        assert chunk_filter.matches({"kb_id": "kb-1", "doc_id": "doc-2"}) is False
        assert chunk_filter.matches({"kb_id": "kb-2", "doc_id": "doc-1"}) is False
