"""The retrieval pipeline: filter, dense and BM25, fuse, rerank, cut to k.

One ``Retriever`` holds an index per chunker (BM25 statistics plus a Qdrant collection) and
runs any ``RetrievalConfig`` against it. The four functions learners write in the notebook are
passed in through ``Components``, so the notebook and the service run the same pipeline.

Every search returns a trace: the filter it used, each retriever's top results with their
payload, the fused and reranked order, what the post-filter dropped, and stage timings. The
trace is what the debug section reads when LangSmith is not available.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from qdrant_client import QdrantClient, models

from policy_advisor.domain.clauses import WordingVersion
from policy_advisor.retrieval.cache import EmbeddingCache, ScoreCache
from policy_advisor.retrieval.chunking import Chunk, Chunker, build_chunks
from policy_advisor.retrieval.config import RetrievalConfig
from policy_advisor.retrieval.corpus import Scope
from policy_advisor.retrieval.dense import DenseIndex, make_client
from policy_advisor.retrieval.embeddings import CachedEmbedder, make_embedder
from policy_advisor.retrieval.filters import plan_filter, post_filter, version_filter
from policy_advisor.retrieval.fusion import reciprocal_rank_fusion
from policy_advisor.retrieval.lexical import BM25Index
from policy_advisor.retrieval.quarantine import ChunkGuard, quarantine
from policy_advisor.retrieval.query import QueryFilters, QueryTransformer
from policy_advisor.retrieval.rerank import CrossEncoderReranker, Reranker, rerank_top_n

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    rank: int
    #: The score that decided this hit's rank (cosine, BM25, RRF or cross-encoder).
    score: float
    #: Every stage's score for this chunk: ``dense``, ``bm25``, ``rrf``, ``rerank``.
    scores: Mapping[str, float] = field(default_factory=dict)


Fuse = Callable[..., list[tuple[str, float]]]
Rerank = Callable[[str, Sequence[Hit], int, Reranker], list[Hit]]
VersionFilter = Callable[[Scope], models.Filter]


@dataclass(frozen=True)
class Components:
    """The functions learners write in the notebook. The defaults are the repository's own."""

    fuse: Fuse = reciprocal_rank_fusion
    rerank: Rerank = rerank_top_n
    version_filter: VersionFilter = version_filter


@dataclass
class RetrievalResult:
    query: str
    scope: Scope
    config: RetrievalConfig
    #: The final ranked list. Metrics read the first k of it.
    hits: list[Hit]
    #: The ranked list before the cut to k and before any post-filter.
    candidates: list[Hit]
    quarantined: list[tuple[Hit, str]] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)

    def top(self, k: int | None = None) -> list[Hit]:
        return self.hits[: k or self.config.k]


@dataclass
class Index:
    """BM25 and Qdrant over every chunk of one chunker."""

    chunker: str
    chunks: list[Chunk]
    bm25: BM25Index
    dense: DenseIndex

    @classmethod
    def build(
        cls,
        chunker: str,
        chunks: Sequence[Chunk],
        embedder: CachedEmbedder,
        client: QdrantClient,
        *,
        payload_indexes: bool = False,
    ) -> Index:
        vectors = embedder.embed_chunks(chunker, [c.text for c in chunks])
        dense = DenseIndex(
            client, f"clauses-{chunker}", chunks, vectors, payload_indexes=payload_indexes
        )
        return cls(chunker, list(chunks), BM25Index(chunks), dense)


def _payload(chunk: Chunk) -> dict[str, Any]:
    return {
        "chunk_id": chunk.chunk_id,
        "clause_id": chunk.clause_id,
        "insurer": chunk.insurer,
        "plan": chunk.plan,
        "version": chunk.version,
        "effective_from": chunk.effective_from.isoformat(),
        "effective_to": chunk.effective_to.isoformat() if chunk.effective_to else None,
        "endorsement_id": chunk.endorsement_id,
    }


def _step(name: str, hits: Iterable[Hit], **detail: Any) -> dict[str, Any]:
    return {
        "step": name,
        **detail,
        "results": [
            {
                "rank": h.rank,
                "score": round(h.score, 6),
                "title": h.chunk.title,
                **_payload(h.chunk),
            }
            for h in hits
        ],
    }


class _Live:
    """A reranker that scores live: a latency run must not read scores from the cache.

    ``rerank_top_n`` (the lab exercise) calls ``score`` with the cache on; this wrapper turns
    it off, so the timed stage is the cross-encoder itself.
    """

    def __init__(self, reranker: Reranker) -> None:
        self.reranker = reranker
        self.model = reranker.model

    def score(self, query: str, texts: Sequence[str], *, use_cache: bool = True) -> list[float]:
        return self.reranker.score(query, texts, use_cache=False)


def _filters_trace(filters: QueryFilters) -> dict[str, str | None]:
    as_of = filters.as_of.isoformat() if filters.as_of else None
    return {"policy_id": filters.policy_id, "as_of": as_of, "plan_code": filters.plan_code}


class Retriever:
    def __init__(
        self,
        indexes: Mapping[str, Index],
        embedder: CachedEmbedder,
        reranker: Reranker | None = None,
        components: Components | None = None,
        guards: Sequence[ChunkGuard] = (),
        transformer: QueryTransformer | None = None,
    ) -> None:
        self.indexes = dict(indexes)
        self.transformer = transformer
        self.embedder = embedder
        self.reranker = reranker
        self.components = components or Components()
        self.guards: list[ChunkGuard] = list(guards)
        self._allowed: dict[tuple[str, str], set[str]] = {}
        self._lock = threading.Lock()

    def with_components(self, components: Components) -> Retriever:
        """The same indexes with other pipeline functions (the notebook's own)."""
        clone = Retriever(
            self.indexes, self.embedder, self.reranker, components, self.guards, self.transformer
        )
        return clone

    def _allowed_ids(self, index: Index, query_filter: models.Filter) -> set[str]:
        key = (index.chunker, query_filter.model_dump_json())
        if key not in self._allowed:
            self._allowed[key] = index.dense.matching_ids(query_filter)
        return self._allowed[key]

    def search(
        self,
        query: str,
        scope: Scope,
        config: RetrievalConfig,
        *,
        use_cache: bool = True,
    ) -> RetrievalResult:
        with self._lock:
            return self._search(query, scope, config, use_cache=use_cache)

    def _search(
        self, query: str, scope: Scope, config: RetrievalConfig, *, use_cache: bool
    ) -> RetrievalResult:
        index = self.indexes[config.chunker]
        timings: dict[str, float] = {}
        trace: list[dict[str, Any]] = []
        started = time.perf_counter()
        original = query
        if config.transform_query and self.transformer is not None:
            transformed = self.transformer.expand(query)
            query = transformed.text
            trace.append(
                {
                    "step": "transform",
                    "original": original,
                    "query": query,
                    "expansions": [
                        {"term": e.term, "expansion": e.expansion, "rule": e.rule}
                        for e in transformed.expansions
                    ],
                    "extracted": _filters_trace(transformed.filters),
                }
            )

        query_filter = (
            self.components.version_filter(scope)
            if config.filter_mode == "pre"
            else plan_filter(scope)
        )
        trace.append(
            {
                "step": "filter",
                "mode": config.filter_mode,
                "inside_query": query_filter.model_dump(exclude_none=True),
                "scope": {
                    "policy_id": scope.policy_id,
                    "as_of": scope.as_of.isoformat(),
                    "insurer": scope.insurer,
                    "plan": scope.plan,
                    "version": scope.version,
                    "governed_from": scope.governed_from.isoformat(),
                    "endorsements": list(scope.endorsements),
                },
            }
        )
        pool = max(config.candidates, config.rerank_top, config.k)

        dense_hits: list[tuple[Chunk, float]] = []
        bm25_hits: list[tuple[Chunk, float]] = []
        if config.method in ("dense", "hybrid"):
            t = time.perf_counter()
            vector = self.embedder.embed_query(query, use_cache=use_cache)
            timings["embed_query"] = (time.perf_counter() - t) * 1000
            t = time.perf_counter()
            dense_hits = index.dense.search(vector, pool, query_filter)
            timings["dense"] = (time.perf_counter() - t) * 1000
            trace.append(_step("dense", _hits(dense_hits, "dense")[:10]))
        if config.method in ("bm25", "hybrid"):
            t = time.perf_counter()
            allowed = self._allowed_ids(index, query_filter)
            bm25_hits = index.bm25.search(query, pool, allowed)
            timings["bm25"] = (time.perf_counter() - t) * 1000
            trace.append(_step("bm25", _hits(bm25_hits, "bm25")[:10]))

        if config.method == "hybrid":
            t = time.perf_counter()
            ranked = self._fuse(dense_hits, bm25_hits, config.rrf_k)
            timings["fuse"] = (time.perf_counter() - t) * 1000
            trace.append(_step("rrf", ranked[:10], k=config.rrf_k))
        else:
            ranked = _hits(dense_hits if config.method == "dense" else bm25_hits, config.method)

        if config.rerank_top > 0:
            if self.reranker is None:
                raise RuntimeError("this configuration reranks but the retriever has no reranker")
            t = time.perf_counter()
            reranker = self.reranker if use_cache else _Live(self.reranker)
            ranked = self.components.rerank(query, ranked, config.rerank_top, reranker)
            timings["rerank"] = (time.perf_counter() - t) * 1000
            trace.append(_step("rerank", ranked[:10], top_n=config.rerank_top))

        candidates = ranked
        if config.filter_mode == "post":
            kept = post_filter(ranked, scope, config.k)
            dropped = [h for h in ranked[: config.k] if h not in kept]
            trace.append(_step("post_filter", kept, dropped=[_payload(h.chunk) for h in dropped]))
            ranked = kept
        final = [replace(h, rank=i) for i, h in enumerate(ranked, start=1)]

        held: list[tuple[Hit, str]] = []
        if self.guards:
            result = quarantine(final, self.guards)
            final = [replace(h, rank=i) for i, h in enumerate(result.safe, start=1)]
            held = result.quarantined
            if held:
                trace.append(
                    {
                        "step": "quarantine",
                        "held": [{**_payload(h.chunk), "reason": r} for h, r in held],
                    }
                )
        timings["total"] = (time.perf_counter() - started) * 1000
        return RetrievalResult(original, scope, config, final, candidates, held, trace, timings)

    def _fuse(
        self, dense_hits: list[tuple[Chunk, float]], bm25_hits: list[tuple[Chunk, float]], k: int
    ) -> list[Hit]:
        by_id = {c.chunk_id: c for c, _ in [*dense_hits, *bm25_hits]}
        stage = {
            "dense": {c.chunk_id: s for c, s in dense_hits},
            "bm25": {c.chunk_id: s for c, s in bm25_hits},
        }
        fused = self.components.fuse(
            [[c.chunk_id for c, _ in dense_hits], [c.chunk_id for c, _ in bm25_hits]], k=k
        )
        return [
            Hit(
                by_id[chunk_id],
                rank,
                score,
                {
                    **{name: s[chunk_id] for name, s in stage.items() if chunk_id in s},
                    "rrf": score,
                },
            )
            for rank, (chunk_id, score) in enumerate(fused, start=1)
        ]


def _hits(pairs: Sequence[tuple[Chunk, float]], stage: str) -> list[Hit]:
    return [
        Hit(chunk, rank, score, {stage: score})
        for rank, (chunk, score) in enumerate(pairs, start=1)
    ]


@dataclass(frozen=True)
class BuildOptions:
    """Where the retriever's parts come from. Every default runs offline on the caches."""

    cache_dir: Path = Path("evals/cache")
    #: Where new cache entries are saved; ``None`` writes back into ``cache_dir`` (make evals).
    cache_write_dir: Path | None = None
    models_dir: Path | None = Path("var/models")
    embeddings_provider: str = "fastembed"
    embeddings_model: str = "BAAI/bge-small-en-v1.5"
    reranker_model: str | None = "Xenova/ms-marco-MiniLM-L-6-v2"
    qdrant_url: str | None = None
    qdrant_path: str | None = ":memory:"
    chunkers: tuple[str, ...] = ("clause-aware", "fixed-500")


def build_retriever(
    versions: Iterable[WordingVersion],
    options: BuildOptions | None = None,
    *,
    base_chunkers: Mapping[str, Chunker] | None = None,
    components: Components | None = None,
) -> Retriever:
    """Chunk, embed (from the cache where possible), and index every wording version.

    ``base_chunkers`` swaps in a base-wording chunker by name, for example the notebook's own
    ``clause_aware_chunks``.
    """
    options = options or BuildOptions()
    versions = list(versions)
    embedder = make_embedder(
        options.embeddings_provider,
        options.embeddings_model,
        options.cache_dir,
        options.models_dir,
        write_dir=options.cache_write_dir,
    )
    client = make_client(options.qdrant_url, options.qdrant_path)
    indexes = {
        name: Index.build(
            name,
            build_chunks(versions, name, (base_chunkers or {}).get(name)),
            embedder,
            client,
            payload_indexes=options.qdrant_url is not None,
        )
        for name in options.chunkers
    }
    reranker = None
    if options.reranker_model:
        reranker = CrossEncoderReranker(
            options.reranker_model,
            ScoreCache(options.cache_dir, options.reranker_model, options.cache_write_dir),
            options.models_dir,
        )
    transformer = QueryTransformer.from_versions(versions)
    return Retriever(indexes, embedder, reranker, components, transformer=transformer)


def save_caches(retriever: Retriever) -> list[Path]:
    """Write any embedding or reranker score computed in this process back to the cache.

    A cache that cannot be written (a read-only directory in a container, a full disk) is
    logged as a warning and skipped: the values stay in memory, so no request fails for it.
    """
    caches: list[EmbeddingCache | ScoreCache] = [retriever.embedder.cache]
    reranker = retriever.reranker
    if isinstance(reranker, CrossEncoderReranker) and reranker.cache is not None:
        caches.append(reranker.cache)
    written = []
    for cache in caches:
        try:
            if cache.save():
                written.append(cache.path)
        except OSError as exc:
            logger.warning("cache not saved to %s: %s", cache.path, exc)
    return written
