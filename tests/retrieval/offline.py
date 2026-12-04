"""The committed corpus and an offline retriever, shared by the retrieval and advisor tests.

Everything is built from ``corpus/out`` and the committed caches in ``evals/cache``, with an
in-memory Qdrant, so no test downloads a model or needs a key. Tests only search with the
committed questions, whose query embeddings and reranker scores are cached.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

from policy_advisor.retrieval.corpus import Corpus, load_questions
from policy_advisor.retrieval.pipeline import BuildOptions, Retriever, build_retriever

CORPUS_DIR = Path("corpus/out")
CACHE_DIR = Path("evals/cache")


@cache
def corpus() -> Corpus:
    return Corpus.load(CORPUS_DIR)


@cache
def retriever() -> Retriever:
    return build_retriever(
        corpus().all_versions(), BuildOptions(cache_dir=CACHE_DIR, qdrant_path=":memory:")
    )


@cache
def questions(name: str) -> list[dict[str, Any]]:
    return load_questions(CORPUS_DIR, name)
