"""Metric definitions (section 3)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from policy_advisor.retrieval.chunking import Chunk, Segment
from policy_advisor.retrieval.corpus import Scope
from policy_advisor.retrieval.metrics import (
    bootstrap_interval,
    citable,
    citation_checks,
    citation_validity,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)

A = ("P-1", "P@v1", None)
B = ("P-2", "P@v1", None)
OLD = ("P-1", "P@v0", None)


def chunk(name: str, *keys: tuple[str, str, None], fraction: float = 1.0) -> Chunk:
    return Chunk(
        chunk_id=name,
        chunker="test",
        text=name,
        insurer="I",
        plan="P",
        plan_name="Plan (synthetic)",
        version="v1",
        wording_id="P@v1",
        effective_from=date(2024, 1, 1),
        effective_to=None,
        endorsement_id=None,
        clause_id=None,
        title=name,
        segments=tuple(Segment(k, 0, 1, fraction) for k in keys),
    )


SCOPE = Scope("I", "P", "v1", "P@v1", date(2024, 6, 1), date(2024, 6, 1), (), frozenset({A, B}))


def test_recall_precision_and_reciprocal_rank() -> None:
    ranked = [chunk("x"), chunk("a", A), chunk("y"), chunk("b", B)]
    assert recall_at_k([A, B], ranked, 1) == 0
    assert recall_at_k([A, B], ranked, 2) == 0.5
    assert recall_at_k([A, B], ranked, 4) == 1
    assert precision_at_k([A, B], ranked, 2) == 0.5
    assert precision_at_k([A], ranked[:2], 5) == pytest.approx(0.2)
    assert reciprocal_rank([A, B], ranked) == 0.5
    assert reciprocal_rank([A], [chunk("x")] * 10 + [chunk("a", A)]) == 0


def test_a_cut_clause_is_not_held() -> None:
    assert recall_at_k([A], [chunk("half", A, fraction=0.4)], 1) == 0
    assert recall_at_k([A], [chunk("most", A, fraction=0.6)], 1) == 1


def test_citation_validity_needs_retrieved_and_in_force() -> None:
    retrieved = [chunk("a", A), chunk("old", OLD)]
    checks = citation_checks([A, OLD, B], retrieved, SCOPE)
    assert checks == [(A, True, True), (OLD, True, False), (B, False, True)]
    assert citation_validity(checks) == pytest.approx(1 / 3)
    assert citation_validity([]) is None


def test_bootstrap_is_seeded_and_narrows_with_more_questions() -> None:
    values = [1.0] * 13 + [0.0] * 2
    assert bootstrap_interval(values) == bootstrap_interval(values)
    small = bootstrap_interval(values)
    large = bootstrap_interval(values * 4)
    assert small[1] - small[0] > large[1] - large[0]
    assert bootstrap_interval([1.0, 1.0]) == (1.0, 1.0)


def test_a_chunk_not_in_force_keeps_its_rank_and_holds_nothing() -> None:
    # A merged chunk: clause A in force, plus an endorsement's sub-clause that is not.
    merged = replace(chunk("merged", A, B), endorsement_id="END-NOT-IN-SCOPE")
    ranked = citable([chunk("x"), merged, chunk("a", A)], SCOPE)
    assert [c.chunk_id for c in ranked] == ["x", "merged", "a"]
    assert ranked[1].holds == set()
    assert reciprocal_rank([A], ranked) == pytest.approx(1 / 3)
    assert citable([chunk("a", A)], SCOPE)[0].holds == {A}
