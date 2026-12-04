"""Text embeddings: fastembed locally by default, OpenAI only when a key exists.

``CachedEmbedder`` looks every text up in the committed cache first and loads the model only
for a text it has not seen, so tests, ``make evals`` and the notebook run on the cache alone.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np

from policy_advisor.retrieval.cache import EmbeddingCache

QUERY = "query"


class Embedder(Protocol):
    provider: str
    model: str

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


class FastEmbedEmbedder:
    """``fastembed.TextEmbedding``, loaded on first use from ``models_dir``."""

    provider = "fastembed"

    def __init__(self, model: str, models_dir: Path | None = None) -> None:
        self.model = model
        self.models_dir = models_dir
        self._model = None

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(
                self.model, cache_dir=str(self.models_dir) if self.models_dir else None
            )
        return self._model

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        vectors = list(self._load().passage_embed(list(texts)))
        return np.asarray(vectors, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return np.asarray(next(iter(self._load().query_embed(text))), dtype=np.float32)


class OpenAIEmbedder:
    """OpenAI embeddings. Used only when ``PA_EMBEDDINGS_PROVIDER=openai`` and a key is set."""

    provider = "openai"

    def __init__(self, model: str = "text-embedding-3-small") -> None:
        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("the openai embeddings provider needs OPENAI_API_KEY")
        self.model = model
        self._client = None

    def _load(self):
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI()
        return self._client

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        response = self._load().embeddings.create(model=self.model, input=list(texts))
        return np.asarray([item.embedding for item in response.data], dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed_documents([text])[0]


class CachedEmbedder:
    """Wraps an embedder with the (provider, model, chunker, text hash) cache."""

    def __init__(self, inner: Embedder, cache: EmbeddingCache) -> None:
        self.inner = inner
        self.cache = cache
        self.provider = inner.provider
        self.model = inner.model
        self.computed = 0

    def embed_chunks(self, chunker: str, texts: Sequence[str]) -> np.ndarray:
        vectors: list[np.ndarray | None] = [self.cache.get(chunker, t) for t in texts]
        missing = [i for i, v in enumerate(vectors) if v is None]
        if missing:
            fresh = self.inner.embed_documents([texts[i] for i in missing])
            for i, vector in zip(missing, fresh, strict=True):
                self.cache.put(chunker, texts[i], vector)
                vectors[i] = vector
            self.computed += len(missing)
        return np.stack([v for v in vectors if v is not None])

    def embed_query(self, text: str, *, use_cache: bool = True) -> np.ndarray:
        if use_cache:
            cached = self.cache.get(QUERY, text)
            if cached is not None:
                return cached
        vector = self.inner.embed_query(text)
        if use_cache:
            self.cache.put(QUERY, text, vector)
            self.computed += 1
        return vector


def make_embedder(
    provider: str,
    model: str,
    cache_dir: Path,
    models_dir: Path | None = None,
    *,
    write_dir: Path | None = None,
) -> CachedEmbedder:
    inner: Embedder
    if provider == "openai":
        inner = OpenAIEmbedder(
            model if model.startswith("text-embedding") else "text-embedding-3-small"
        )
    else:
        inner = FastEmbedEmbedder(model, models_dir)
    return CachedEmbedder(inner, EmbeddingCache(cache_dir, inner.provider, inner.model, write_dir))
