"""Reciprocal rank fusion: merge ranked lists by rank, never by raw score.

Dense scores are cosine similarities and BM25 scores are unbounded sums, so adding them
weights one method by accident. RRF uses ranks only: each list adds ``1 / (k + rank)`` for
every item it ranks, with ranks starting at 1. ``k`` flattens the top of each list, so an
item near the top of two lists beats an item at the top of one. The default ``k = 60`` is a
common starting value; tune it on the gold set, never on the holdout.
"""

from __future__ import annotations

from collections.abc import Hashable, Sequence


def reciprocal_rank_fusion[T: Hashable](
    rankings: Sequence[Sequence[T]], k: int = 60
) -> list[tuple[T, float]]:
    """Fuse ranked lists of ids into one list of ``(id, score)``, best first.

    Notebook step 2.3. Ranks start at 1. An id repeated inside one list counts once, at its
    best rank. Ties are broken by the best rank the id reached in any list, then by the id,
    so the order never depends on dictionary order.
    """
    scores: dict[T, float] = {}
    best: dict[T, int] = {}
    for ranking in rankings:
        seen: set[T] = set()
        for rank, item in enumerate(ranking, start=1):
            if item in seen:
                continue
            seen.add(item)
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
            best[item] = min(best.get(item, rank), rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], best[pair[0]], str(pair[0])))
