"""Embedding and reranker-score caches, committed with the repository and the data bundle.

Embeddings are keyed by (provider, model, chunker, text hash): the same text embedded by
the same model is never computed twice, and a lab re-run computes nothing. Queries use the
chunker name ``query``. Cross-encoder scores are keyed by (model, query hash, text hash).

Each cache is one ``.npz`` file per provider and model with a string key array and a float32
array. No pickled objects are stored, so loading never runs code from the file.

The committed directory (``evals/cache``) is the read-only seed. A running service passes a
separate ``write_directory`` (``PA_CACHE_WRITE_DIR``, under ``var/``): entries saved there are
loaded on top of the seed, and the seed itself is never written.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from pathlib import Path

import numpy as np


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()


def _sources(seed: Path, writable: Path) -> list[Path]:
    """The files to load, seed first so entries saved by this service win."""
    return [p for p in dict.fromkeys((seed, writable)) if p.exists()]


class EmbeddingCache:
    """Vectors for one provider and model, keyed by chunker and text hash."""

    def __init__(
        self,
        directory: Path,
        provider: str,
        model: str,
        write_directory: Path | None = None,
    ) -> None:
        name = f"embeddings__{_slug(provider)}__{_slug(model)}.npz"
        #: Where ``save`` writes: the write directory when given, otherwise the seed directory.
        self.path = (write_directory or directory) / name
        self.provider = provider
        self.model = model
        self._vectors: dict[str, np.ndarray] = {}
        self._dirty = False
        self.hits = 0
        self.misses = 0
        for path in _sources(directory / name, self.path):
            with np.load(path, allow_pickle=False) as data:
                keys = data["keys"]
                vectors = data["vectors"]
            self._vectors.update({str(k): vectors[i] for i, k in enumerate(keys)})

    @staticmethod
    def key(chunker: str, text: str) -> str:
        return f"{chunker}:{text_hash(text)}"

    def get(self, chunker: str, text: str) -> np.ndarray | None:
        vector = self._vectors.get(self.key(chunker, text))
        if vector is None:
            self.misses += 1
        else:
            self.hits += 1
        return vector

    def put(self, chunker: str, text: str, vector: Sequence[float] | np.ndarray) -> None:
        self._vectors[self.key(chunker, text)] = np.asarray(vector, dtype=np.float32)
        self._dirty = True

    def __len__(self) -> int:
        return len(self._vectors)

    def save(self) -> bool:
        """Write the cache if anything was added. Keys are sorted so the file is stable."""
        if not self._dirty:
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        keys = sorted(self._vectors)
        vectors = np.stack([self._vectors[k] for k in keys]).astype(np.float32)
        np.savez_compressed(self.path, keys=np.array(keys), vectors=vectors)
        self._dirty = False
        return True


class ScoreCache:
    """Cross-encoder scores for (query, text) pairs."""

    def __init__(self, directory: Path, model: str, write_directory: Path | None = None) -> None:
        name = f"rerank__{_slug(model)}.npz"
        self.path = (write_directory or directory) / name
        self._scores: dict[str, float] = {}
        self._dirty = False
        for path in _sources(directory / name, self.path):
            with np.load(path, allow_pickle=False) as data:
                self._scores.update(
                    {str(k): float(v) for k, v in zip(data["keys"], data["scores"], strict=True)}
                )

    @staticmethod
    def key(query: str, text: str) -> str:
        return f"{text_hash(query)}:{text_hash(text)}"

    def get(self, query: str, text: str) -> float | None:
        return self._scores.get(self.key(query, text))

    def put(self, query: str, text: str, score: float) -> None:
        self._scores[self.key(query, text)] = float(score)
        self._dirty = True

    def __len__(self) -> int:
        return len(self._scores)

    def save(self) -> bool:
        if not self._dirty:
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        keys = sorted(self._scores)
        scores = np.array([self._scores[k] for k in keys], dtype=np.float32)
        np.savez_compressed(self.path, keys=np.array(keys), scores=scores)
        self._dirty = False
        return True
