"""The version filter agrees with the section 1 resolver (ADR 0005), notebook step 2.4."""

from __future__ import annotations

from datetime import date, timedelta

from policy_advisor.retrieval.corpus import Corpus, Scope
from policy_advisor.retrieval.filters import in_force, plan_filter, post_filter, version_filter
from policy_advisor.retrieval.metrics import held
from policy_advisor.retrieval.pipeline import Hit, Retriever


def _dates(corpus: Corpus, plan: str) -> list[date]:
    days: set[date] = set()
    for version in corpus.versions[plan]:
        days |= {version.effective_from, version.effective_from + timedelta(days=1)}
        for endorsement in version.endorsements:
            day = endorsement.effective_from
            days |= {day - timedelta(days=1), day, day + timedelta(days=1)}
    days.add(date(2026, 11, 30))
    return sorted(days)


def _scopes(corpus: Corpus) -> list[Scope]:
    scopes = []
    for plan in corpus.versions:
        first = corpus.versions[plan][0].effective_from
        scopes += [
            corpus.scope(as_of=day, plan_code=plan) for day in _dates(corpus, plan) if day >= first
        ]
    for policy in corpus.policies.values():
        for term in policy.terms:
            scopes.append(corpus.scope(as_of=term.start, policy_id=policy.policy_id))
    return scopes


def test_the_pre_filter_returns_exactly_the_clauses_in_force(
    corpus: Corpus, retriever: Retriever
) -> None:
    index = retriever.indexes["clause-aware"]
    scopes = _scopes(corpus)
    assert len(scopes) > 200
    for scope in scopes:
        ids = index.dense.matching_ids(version_filter(scope))
        chunks = [index.dense.by_id[i] for i in ids]
        assert held(chunks) == scope.in_force, (scope.plan, scope.as_of, scope.policy_id)
        assert all(in_force(c, scope) for c in chunks)


def test_the_python_rule_matches_the_qdrant_filter(corpus: Corpus, retriever: Retriever) -> None:
    index = retriever.indexes["clause-aware"]
    for scope in _scopes(corpus)[:60]:
        inside = index.dense.matching_ids(version_filter(scope))
        plan = index.dense.matching_ids(plan_filter(scope))
        assert inside == {i for i in plan if in_force(index.dense.by_id[i], scope)}


def test_p2207_term_two_is_governed_by_v2_not_the_latest(corpus: Corpus) -> None:
    scope = corpus.scope(as_of=date(2025, 6, 10), policy_id="P-2207")
    assert scope.version == "v2"
    assert scope.governed_from == date(2025, 3, 15)
    assert "END-ALD-BAS-2024-01" in scope.endorsements


def test_post_filter_keeps_at_most_k_and_only_in_force(
    corpus: Corpus, retriever: Retriever
) -> None:
    scope = corpus.scope(as_of=date(2024, 6, 13), policy_id="P-2207")
    chunks = retriever.indexes["clause-aware"].chunks
    hits = [Hit(c, i, 0.0) for i, c in enumerate(chunks, start=1) if c.plan == "ALD-BAS"]
    kept = post_filter(hits, scope, 5)
    assert len(kept) <= 5
    assert all(in_force(h.chunk, scope) for h in kept)
