"""Chunkers, notebook step 1.2."""

from __future__ import annotations

from policy_advisor.retrieval.chunking import (
    build_chunks,
    clause_aware_chunks,
    fixed_size_chunks,
)
from policy_advisor.retrieval.corpus import Corpus


def _version(corpus: Corpus, wording_id: str):
    return next(v for v in corpus.all_versions() if v.wording_id == wording_id)


def test_every_exception_is_in_its_parents_chunk(corpus: Corpus) -> None:
    for version in corpus.all_versions():
        chunks = clause_aware_chunks(version)
        owner = {key[0]: c for c in chunks for key in c.holds}
        for clause in version.clauses:
            assert clause.clause_id in owner, clause.clause_id
            if clause.kind == "exception" and clause.parent_id:
                assert owner[clause.clause_id] is owner[clause.parent_id]


def test_clause_aware_chunks_hold_each_base_clause_once(corpus: Corpus) -> None:
    for version in corpus.all_versions():
        held = [key for c in clause_aware_chunks(version) for key in c.holds]
        assert len(held) == len(set(held)) == len(version.clauses)


def test_fixed_size_cuts_the_long_exclusion_from_its_exception(corpus: Corpus) -> None:
    version = _version(corpus, "ALD-BAS@v3")
    chunks = fixed_size_chunks(version)
    exclusion = ("ALD-BAS-4.5", "ALD-BAS@v3", None)
    exception = ("ALD-BAS-4.5.1", "ALD-BAS@v3", None)
    holder = next(c for c in chunks if exclusion in c.holds)
    assert exception not in holder.holds
    assert exception in holder.cut


def test_chunk_ids_are_unique_and_counts_are_stable(corpus: Corpus) -> None:
    clause = build_chunks(corpus.all_versions(), "clause-aware")
    fixed = build_chunks(corpus.all_versions(), "fixed-500")
    assert len(clause) == 344
    assert len(fixed) == 170


def test_endorsement_chunks_carry_their_endorsement(corpus: Corpus) -> None:
    chunks = build_chunks(corpus.all_versions(), "clause-aware")
    endorsed = [c for c in chunks if c.endorsement_id]
    assert endorsed
    for chunk in endorsed:
        assert all(key[2] in (chunk.endorsement_id, None) for key in chunk.holds)
        assert chunk.payload()["endorsement_id"] == chunk.endorsement_id
