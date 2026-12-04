"""Retrieval settings and the named pipeline configurations the block compares.

Settings use the ``PA_`` prefix like the core settings (``policy_advisor.settings``). The core
``Settings`` already fixes the embedding model, the reranker model and the Qdrant location;
this module adds only what retrieval needs on top: where the corpus, the embedding cache and
the downloaded models live.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

Method = Literal["dense", "bm25", "hybrid"]
FilterMode = Literal["none", "post", "pre"]


class RetrievalSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PA_", env_file=".env", extra="ignore")

    #: Committed corpus written by ``corpus/generate.py``.
    corpus_dir: Path = Path("corpus/out")
    #: Cached embeddings and reranker scores, committed with the repository. Read-only seed.
    embeddings_cache_dir: Path = Path("evals/cache")
    #: Where the running service saves embeddings and scores it computed (git-ignored).
    cache_write_dir: Path = Path("var/cache")
    #: Where ``make models`` puts the fastembed models.
    models_dir: Path = Path("var/models")


@dataclass(frozen=True)
class RetrievalConfig:
    """One retrieval setup. Every metric in the block is reported against one of these.

    ``candidates`` is how many results each retriever contributes before fusion, and the
    pool the failure classifier treats as "retrieved". ``rerank_top`` is how many fused
    results the cross-encoder reorders (0 means no reranker). ``filter_mode`` decides where
    the version filter runs: not at all, on the top ``k`` after retrieval, or inside the query.
    """

    name: str
    chunker: str = "clause-aware"
    method: Method = "hybrid"
    rerank_top: int = 20
    filter_mode: FilterMode = "pre"
    candidates: int = 20
    rrf_k: int = 60
    k: int = 5
    #: Expand short forms from the wordings' own terms before retrieval (``retrieval.query``).
    transform_query: bool = False

    def with_(self, **changes: object) -> RetrievalConfig:
        return replace(self, **changes)  # type: ignore[arg-type]


#: The pipeline behind ``/advisor/ask`` and ``/advisor/search``: the question's short forms
#: expanded from the wordings' own terms, clause-aware chunks, hybrid retrieval fused with RRF,
#: the cross-encoder on the top 20, and the version filter inside the query (ADR 0005). The
#: component configurations below leave the expansion off, so each measures one component.
FINAL = RetrievalConfig(name="final", transform_query=True)

#: Every configuration the deck compares, by name.
CONFIGS: dict[str, RetrievalConfig] = {
    c.name: c
    for c in (
        RetrievalConfig(name="chunk-fixed", chunker="fixed-500", method="dense", rerank_top=0),
        RetrievalConfig(name="chunk-clause", chunker="clause-aware", method="dense", rerank_top=0),
        RetrievalConfig(name="dense", method="dense", rerank_top=0),
        RetrievalConfig(name="bm25", method="bm25", rerank_top=0),
        RetrievalConfig(name="hybrid", method="hybrid", rerank_top=0),
        RetrievalConfig(name="rerank-20", method="hybrid", rerank_top=20),
        RetrievalConfig(name="rerank-50", method="hybrid", rerank_top=50, candidates=50),
        FINAL.with_(name="filter-none", filter_mode="none"),
        FINAL.with_(name="filter-post", filter_mode="post"),
        FINAL.with_(name="filter-pre", filter_mode="pre"),
        FINAL,
    )
}
