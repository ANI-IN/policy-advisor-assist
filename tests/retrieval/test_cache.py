"""The shipped embedding and reranker caches (CONTRACT section 4)."""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from policy_advisor.retrieval.cache import EmbeddingCache, ScoreCache
from policy_advisor.retrieval.pipeline import Retriever, save_caches


def test_embedding_cache_round_trip(tmp_path: Path) -> None:
    cache = EmbeddingCache(tmp_path, "fastembed", "some/model")
    assert cache.get("clause-aware", "text") is None
    cache.put("clause-aware", "text", np.array([0.5, 0.25], dtype=np.float32))
    assert cache.save()
    again = EmbeddingCache(tmp_path, "fastembed", "some/model")
    vector = again.get("clause-aware", "text")
    assert vector is not None
    assert vector.tolist() == [0.5, 0.25]
    assert again.get("fixed-500", "text") is None, "the chunker is part of the key"
    assert EmbeddingCache(tmp_path, "openai", "some/model").get("clause-aware", "text") is None


def test_score_cache_round_trip(tmp_path: Path) -> None:
    cache = ScoreCache(tmp_path, "some/reranker")
    cache.put("query", "text", 1.5)
    assert cache.save()
    assert ScoreCache(tmp_path, "some/reranker").get("query", "text") == 1.5


def test_the_committed_cache_covers_every_chunk(retriever: Retriever) -> None:
    """A lab re-run embeds nothing: every chunk of both chunkers is in evals/cache."""
    assert retriever.embedder.computed == 0
    assert retriever.embedder.cache.misses == 0
    assert set(retriever.indexes) == {"clause-aware", "fixed-500"}


def test_a_write_directory_leaves_the_seed_untouched(tmp_path: Path) -> None:
    """The service saves under var/cache; evals/cache is the read-only seed it reads first."""
    seed, writable = tmp_path / "seed", tmp_path / "writable"
    committed = EmbeddingCache(seed, "fastembed", "some/model")
    committed.put("clause-aware", "seeded", np.array([1.0], dtype=np.float32))
    assert committed.save()
    seed_bytes = committed.path.read_bytes()

    cache = EmbeddingCache(seed, "fastembed", "some/model", writable)
    assert cache.get("clause-aware", "seeded") is not None
    cache.put("query", "new question", np.array([2.0], dtype=np.float32))
    assert cache.save()
    assert cache.path.parent == writable
    assert committed.path.read_bytes() == seed_bytes

    again = EmbeddingCache(seed, "fastembed", "some/model", writable)
    assert again.get("clause-aware", "seeded") is not None
    assert again.get("query", "new question") is not None

    scores = ScoreCache(seed, "some/reranker", writable)
    scores.put("query", "text", 0.5)
    assert scores.save()
    assert not (seed / scores.path.name).exists()
    assert ScoreCache(seed, "some/reranker", writable).get("query", "text") == 0.5


def test_an_unwritable_cache_is_a_warning_not_an_error(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A read-only cache directory (the API container) must not fail the request."""
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("a file where the cache directory should be", encoding="utf-8")
    cache = EmbeddingCache(tmp_path / "seed", "fastembed", "some/model", blocker / "cache")
    cache.put("query", "text", np.array([0.5], dtype=np.float32))
    retriever = SimpleNamespace(embedder=SimpleNamespace(cache=cache), reranker=None)

    with caplog.at_level(logging.WARNING, logger="policy_advisor.retrieval.pipeline"):
        written = save_caches(retriever)  # type: ignore[arg-type]

    assert written == []
    assert "cache not saved" in caplog.text
    assert cache.get("query", "text") is not None, "the vector stays in memory"
