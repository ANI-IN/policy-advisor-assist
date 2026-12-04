"""Section 3's metrics, defined once.

All retrieval metrics are clause-level: a question's relevant set is the clauses that answer
it, and a retrieved chunk counts for every clause it holds.

Only a chunk that can be cited counts: one in force for the question's scope (the rule
``filters.in_force``). A chunk from another version or an endorsement not in force keeps its
rank but holds nothing (``citable``), even when part of its text is the clause in force: the
advisor cannot cite it, so it cannot support the answer.

- Recall at k: of the clauses that answer the question, the share held by the top k chunks.
- Precision at k: of the top k chunks, the share that hold a relevant clause. With one or two
  relevant clauses, precision at 5 cannot exceed 0.2 or 0.4, so it is reported, not gated.
- MRR: the mean over questions of 1 / rank of the first chunk holding a relevant clause, within
  the top 10, and 0 when there is none.
- Citation validity: of the clauses an answer cites, the share that were retrieved and were in
  force on ``as_of``. Deterministic; no model judge.
"""

from __future__ import annotations

import random
from collections.abc import Collection, Iterable, Sequence
from dataclasses import replace
from statistics import fmean

from policy_advisor.retrieval.chunking import Chunk
from policy_advisor.retrieval.corpus import ClauseKey, Scope
from policy_advisor.retrieval.filters import in_force

MRR_DEPTH = 10


def citable(chunks: Iterable[Chunk], scope: Scope) -> list[Chunk]:
    """The ranked list as scored: a chunk not in force keeps its rank and holds nothing."""
    return [c if in_force(c, scope) else replace(c, segments=()) for c in chunks]


def held(chunks: Iterable[Chunk]) -> set[ClauseKey]:
    found: set[ClauseKey] = set()
    for chunk in chunks:
        found |= chunk.holds
    return found


def recall_at_k(relevant: Collection[ClauseKey], ranked: Sequence[Chunk], k: int) -> float:
    if not relevant:
        return 0.0
    return len(set(relevant) & held(ranked[:k])) / len(set(relevant))


def precision_at_k(relevant: Collection[ClauseKey], ranked: Sequence[Chunk], k: int) -> float:
    """Divides by ``k`` even when fewer than ``k`` chunks came back (a post-filter can do that)."""
    relevant = set(relevant)
    return sum(1 for chunk in ranked[:k] if chunk.holds & relevant) / k


def reciprocal_rank(
    relevant: Collection[ClauseKey], ranked: Sequence[Chunk], depth: int = MRR_DEPTH
) -> float:
    relevant = set(relevant)
    for rank, chunk in enumerate(ranked[:depth], start=1):
        if chunk.holds & relevant:
            return 1.0 / rank
    return 0.0


def citation_checks(
    cited: Iterable[ClauseKey], retrieved: Iterable[Chunk], scope: Scope
) -> list[tuple[ClauseKey, bool, bool]]:
    """For each cited clause: (clause, was retrieved, was in force on ``as_of``)."""
    found = held(retrieved)
    return [(key, key in found, scope.allows(key)) for key in cited]


def citation_validity(checks: Iterable[tuple[ClauseKey, bool, bool]]) -> float | None:
    """Share of citations that were retrieved and in force; ``None`` when nothing was cited."""
    checks = list(checks)
    if not checks:
        return None
    return sum(1 for _, retrieved, in_force in checks if retrieved and in_force) / len(checks)


def mean(values: Iterable[float]) -> float:
    values = list(values)
    return fmean(values) if values else 0.0


def bootstrap_interval(
    values: Sequence[float], *, resamples: int = 2000, confidence: float = 0.95, seed: int = 7
) -> tuple[float, float]:
    """Percentile bootstrap interval of the mean of ``values``.

    Resamples the questions with replacement, so the width shows how much the score could move
    with a different draw of questions of the same size.
    """
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)  # noqa: S311 (seeded resampling, not security)
    n = len(values)
    means = sorted(fmean(rng.choices(values, k=n)) for _ in range(resamples))
    low = means[int((1 - confidence) / 2 * resamples)]
    high = means[min(resamples - 1, int((1 + confidence) / 2 * resamples))]
    return (low, high)
