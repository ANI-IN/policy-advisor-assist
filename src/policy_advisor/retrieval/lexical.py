"""BM25 over chunk text (rank-bm25, Okapi variant).

Tokens keep codes intact: ``Excl15`` stays ``excl15`` and a clause number such as ``4.5``
stays ``4.5``, so a question by exclusion code matches the clause title exactly.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence

from rank_bm25 import BM25Okapi

from policy_advisor.retrieval.chunking import Chunk

TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)*")

STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "my",
        "of",
        "on",
        "or",
        "our",
        "s",
        "so",
        "than",
        "that",
        "the",
        "their",
        "there",
        "these",
        "this",
        "to",
        "under",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "would",
        "you",
        "your",
    ]
)


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]


class BM25Index:
    """BM25 statistics over every chunk of one chunker; scoring can be limited to a subset."""

    def __init__(self, chunks: Sequence[Chunk]) -> None:
        self.chunks = list(chunks)
        self._bm25 = BM25Okapi([tokenize(c.text) for c in self.chunks])

    def search(
        self, query: str, limit: int, allowed: Collection[str] | None = None
    ) -> list[tuple[Chunk, float]]:
        """Top ``limit`` chunks with a positive score, best first; ties keep corpus order.

        ``allowed`` restricts the result to those chunk ids (the filter, applied before
        ranking so the top ``limit`` is taken from allowed chunks only).
        """
        scores = self._bm25.get_scores(tokenize(query))
        ranked = [
            (i, float(score))
            for i, score in enumerate(scores)
            if score > 0 and (allowed is None or self.chunks[i].chunk_id in allowed)
        ]
        ranked.sort(key=lambda item: (-item[1], item[0]))
        return [(self.chunks[i], score) for i, score in ranked[:limit]]
