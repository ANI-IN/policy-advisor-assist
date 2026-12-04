"""Cross-encoder reranking (ADR 0006).

A cross-encoder reads the question and one chunk together and returns a relevance score:
one model pass per pair, at question time, so it runs only on the top N of the fused list.
It changes the order inside those N and nothing else; recall at N is fixed before it runs.

The model is fastembed's ``TextCrossEncoder`` with ``Xenova/ms-marco-MiniLM-L-6-v2``, run
locally with no key. Scores for the committed question sets are cached so a re-run of the
evaluation computes nothing; latency measurements bypass the cache.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import numpy as np

from policy_advisor.retrieval.cache import ScoreCache

if TYPE_CHECKING:
    from policy_advisor.retrieval.pipeline import Hit


class Reranker(Protocol):
    model: str

    def score(self, query: str, texts: Sequence[str], *, use_cache: bool = True) -> list[float]: ...


class CrossEncoderReranker:
    def __init__(self, model: str, cache: ScoreCache | None = None, models_dir: Path | None = None):
        self.model = model
        self.cache = cache
        self.models_dir = models_dir
        self._encoder = None
        self.computed = 0

    def _load(self):
        if self._encoder is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            self._encoder = TextCrossEncoder(
                self.model, cache_dir=str(self.models_dir) if self.models_dir else None
            )
        return self._encoder

    def score(self, query: str, texts: Sequence[str], *, use_cache: bool = True) -> list[float]:
        cached = [
            self.cache.get(query, t) if (use_cache and self.cache is not None) else None
            for t in texts
        ]
        missing = [i for i, s in enumerate(cached) if s is None]
        if missing:
            fresh = list(self._load().rerank(query, [texts[i] for i in missing]))
            for i, value in zip(missing, fresh, strict=True):
                # Stored as float32 in the cache; round the same way so cached and live agree.
                value = float(np.float32(value))
                cached[i] = value
                if use_cache and self.cache is not None:
                    self.cache.put(query, texts[i], value)
            self.computed += len(missing)
        return [float(s) for s in cached if s is not None]


def rerank_top_n(query: str, hits: Sequence[Hit], top_n: int, reranker: Reranker) -> list[Hit]:
    """Reorder the first ``top_n`` hits by cross-encoder score; keep the rest after them.

    Notebook step 2.5. Score ``[h.chunk.text for h in hits[:top_n]]`` with
    ``reranker.score(query, texts)``, sort those hits by score (highest first; on a tie keep
    the earlier hit first), then append ``hits[top_n:]`` unchanged. Record each score in the
    hit's ``scores["rerank"]`` and return hits with ranks renumbered from 1.
    """
    head, tail = list(hits[:top_n]), list(hits[top_n:])
    scores = reranker.score(query, [h.chunk.text for h in head])
    order = sorted(range(len(head)), key=lambda i: (-scores[i], i))
    reordered = [
        replace(head[i], score=scores[i], scores={**head[i].scores, "rerank": scores[i]})
        for i in order
    ]
    return [replace(hit, rank=rank) for rank, hit in enumerate([*reordered, *tail], start=1)]
