"""The failure classifier, notebook step 2.8."""

from __future__ import annotations

from policy_advisor.retrieval.corpus import ClauseKey
from policy_advisor.retrieval.failures import CAUSES, LABELS, classify_miss
from tests.retrieval.test_metrics import OLD, SCOPE, A, B, chunk


def test_a_hit_is_not_a_miss() -> None:
    assert classify_miss("q", [A], [chunk("a", A)], 5, SCOPE) is None


def test_wrong_version_comes_first() -> None:
    miss = classify_miss("q", [A], [chunk("old", OLD), chunk("cut", A, fraction=0.3)], 5, SCOPE)
    assert miss is not None
    assert miss.cause == "wrong_version"


def test_chunk_boundary() -> None:
    miss = classify_miss("q", [A], [chunk("cut", A, fraction=0.3)], 5, SCOPE)
    assert miss is not None
    assert miss.cause == "chunk_boundary"


def test_ranked_too_low() -> None:
    ranked = [chunk(f"x{i}") for i in range(5)] + [chunk("a", A)]
    miss = classify_miss("q", [A], ranked, 5, SCOPE)
    assert miss is not None
    assert miss.cause == "ranked_too_low"
    assert "rank 6" in miss.evidence


def test_needs_more_than_one_clause() -> None:
    miss = classify_miss("q", [A, B], [chunk("a", A)], 5, SCOPE)
    assert miss is not None
    assert miss.cause == "needs_more_than_one_clause"


def test_vocabulary_mismatch() -> None:
    miss = classify_miss("q", [A], [chunk("x")], 5, SCOPE)
    assert miss is not None
    assert miss.cause == "vocabulary_mismatch"


def test_every_cause_has_the_deck_label() -> None:
    assert set(LABELS) == set(CAUSES)


def test_a_clause_sharing_no_word_is_vocabulary_even_when_retrieved() -> None:
    ranked = [chunk(f"x{i}") for i in range(5)] + [chunk("a", A)]
    texts: dict[ClauseKey, str] = {A: "Intensive care unit charges are paid in full"}
    miss = classify_miss("q", [A], ranked, 5, SCOPE, question="Is ICU covered?", clause_text=texts)
    assert miss is not None
    assert miss.cause == "vocabulary_mismatch"
    assert "shares no content word" in miss.evidence


def test_a_shared_word_leaves_the_rank_as_the_cause() -> None:
    ranked = [chunk(f"x{i}") for i in range(5)] + [chunk("a", A)]
    texts: dict[ClauseKey, str] = {A: "Intensive care unit charges are paid in full"}
    miss = classify_miss(
        "q", [A], ranked, 5, SCOPE, question="Are intensive care charges paid?", clause_text=texts
    )
    assert miss is not None
    assert miss.cause == "ranked_too_low"


def test_one_of_two_clauses_found_is_needs_more_even_if_the_other_is_ranked_low() -> None:
    ranked = [chunk("a", A)] + [chunk(f"x{i}") for i in range(4)] + [chunk("b", B)]
    miss = classify_miss("q", [A, B], ranked, 5, SCOPE)
    assert miss is not None
    assert miss.cause == "needs_more_than_one_clause"
    assert "P-2 at rank 6" in miss.evidence
