"""The retrieval pipeline end to end on cached questions."""

from __future__ import annotations

from datetime import date
from typing import Any

from policy_advisor.retrieval.config import CONFIGS, FINAL
from policy_advisor.retrieval.corpus import Corpus
from policy_advisor.retrieval.filters import in_force
from policy_advisor.retrieval.pipeline import Components, Retriever


def _ask(retriever: Retriever, corpus: Corpus, question: dict[str, Any], name: str = "final"):
    return retriever.search(
        question["question"], corpus.scope_for_question(question), CONFIGS[name]
    )


def test_final_pipeline_returns_only_clauses_in_force(
    retriever: Retriever, corpus: Corpus, version_set: list[dict[str, Any]]
) -> None:
    for question in version_set:
        result = _ask(retriever, corpus, question)
        assert result.hits
        assert all(in_force(h.chunk, result.scope) for h in result.top())


def test_no_filter_lets_other_versions_in(
    retriever: Retriever, corpus: Corpus, version_set: list[dict[str, Any]]
) -> None:
    leaked = 0
    for question in version_set:
        result = _ask(retriever, corpus, question, "filter-none")
        leaked += sum(1 for h in result.top() if not in_force(h.chunk, result.scope))
    assert leaked > 0


def test_post_filter_returns_fewer_than_k(
    retriever: Retriever, corpus: Corpus, version_set: list[dict[str, Any]]
) -> None:
    sizes = [len(_ask(retriever, corpus, q, "filter-post").hits) for q in version_set]
    assert max(sizes) <= 5
    assert min(sizes) < 5


def test_the_trace_records_every_stage(
    retriever: Retriever, corpus: Corpus, gold: list[dict[str, Any]]
) -> None:
    result = _ask(retriever, corpus, gold[0])
    steps = [step["step"] for step in result.trace]
    assert steps == ["transform", "filter", "dense", "bm25", "rrf", "rerank"]
    assert result.trace[1]["mode"] == "pre"
    first = result.trace[2]["results"][0]
    assert {"insurer", "plan", "version", "effective_from", "effective_to"} <= set(first)


def test_a_guard_quarantines_a_chunk(
    retriever: Retriever, corpus: Corpus, gold: list[dict[str, Any]]
) -> None:
    question = gold[0]
    plain = _ask(retriever, corpus, question)
    target = plain.hits[0].chunk.chunk_id
    guarded = Retriever(
        retriever.indexes,
        retriever.embedder,
        retriever.reranker,
        guards=[lambda c: "held in test" if c.chunk_id == target else None],
    )
    result = guarded.search(question["question"], plain.scope, FINAL)
    assert target not in [h.chunk.chunk_id for h in result.hits]
    assert [h.chunk.chunk_id for h, _ in result.quarantined] == [target]
    assert result.trace[-1]["step"] == "quarantine"


def test_components_replace_the_pipeline_functions(
    retriever: Retriever, corpus: Corpus, gold: list[dict[str, Any]]
) -> None:
    calls: list[int] = []

    def fuse(rankings, k=60):
        calls.append(k)
        from policy_advisor.retrieval.fusion import reciprocal_rank_fusion

        return reciprocal_rank_fusion(rankings, k=k)

    clone = retriever.with_components(Components(fuse=fuse))
    clone.search(gold[0]["question"], corpus.scope_for_question(gold[0]), FINAL)
    assert calls == [60]


def test_p2207_question_cites_the_governing_version(retriever: Retriever, corpus: Corpus) -> None:
    scope = corpus.scope(as_of=date(2024, 6, 13), policy_id="P-2207")
    question = "For policy P-2207, admitted on 2024-06-13, what is the cataract limit?"
    result = retriever.search(question, scope, FINAL)
    assert result.hits[0].chunk.wording_id == "ALD-BAS@v2"
    assert result.hits[0].chunk.clause_id == "ALD-BAS-5.4"


def test_searches_ran_on_the_caches(retriever: Retriever) -> None:
    assert retriever.embedder.computed == 0
    assert retriever.reranker is not None
    assert retriever.reranker.computed == 0  # type: ignore[attr-defined]
