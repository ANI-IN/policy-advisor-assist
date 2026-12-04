"""Score a retrieval configuration on a question set (section 3, notebook steps 1.7 and 2.3 to 2.8).

For each question: resolve its scope with the section 1 resolver, retrieve, score the ranked list at
several k, answer from the top k with an answer model (the offline extractive one by default),
check the answer's citations and its faithfulness, and classify the miss if there is one.

Citation validity is measured on the answer model's draft, before the advisor drops invalid
citations, so it shows what retrieval let through. ``/advisor/ask`` never returns an invalid
citation whatever this number says.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from policy_advisor.advisor.faithfulness import (
    FaithfulnessResult,
    clause_text_of,
    judge_support,
    offline_support,
)
from policy_advisor.advisor.llm import AnswerModel, OfflineAnswerer, TextModel
from policy_advisor.advisor.passages import passages_from_hits
from policy_advisor.retrieval.chunking import Chunk
from policy_advisor.retrieval.config import RetrievalConfig
from policy_advisor.retrieval.corpus import ClauseKey, Corpus, Scope, key_of
from policy_advisor.retrieval.failures import Miss, classify_miss
from policy_advisor.retrieval.metrics import (
    bootstrap_interval,
    citable,
    citation_checks,
    mean,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from policy_advisor.retrieval.pipeline import Hit, Retriever

KS = (1, 3, 5, 10)


@dataclass
class QuestionResult:
    question_id: str
    question: str
    relevant: tuple[ClauseKey, ...]
    recall: dict[int, float]
    precision: dict[int, float]
    reciprocal_rank: float
    #: (clause, retrieved, in force) for each clause the draft answer cited.
    citations: list[tuple[ClauseKey, bool, bool]]
    status: str
    answer: str
    miss: Miss | None
    retrieved: list[str]
    latency_ms: float
    offline_faithfulness: FaithfulnessResult | None = None
    judge_faithfulness: FaithfulnessResult | None = None


@dataclass
class ConfigResult:
    config: RetrievalConfig
    question_set: str
    questions: list[QuestionResult] = field(default_factory=list)

    def recall(self, k: int = 5) -> float:
        return mean(q.recall[k] for q in self.questions)

    def precision(self, k: int = 5) -> float:
        return mean(q.precision[k] for q in self.questions)

    @property
    def mrr(self) -> float:
        return mean(q.reciprocal_rank for q in self.questions)

    @property
    def citation_validity(self) -> float | None:
        """Valid citations over all citations in the set's draft answers."""
        checks = [c for q in self.questions for c in q.citations]
        if not checks:
            return None
        return sum(1 for _, retrieved, in_force in checks if retrieved and in_force) / len(checks)

    @property
    def citations_total(self) -> int:
        return sum(len(q.citations) for q in self.questions)

    @property
    def answered(self) -> int:
        return sum(1 for q in self.questions if q.status == "answered")

    def faithfulness(self, method: str = "offline") -> float | None:
        scores = [
            r.score
            for q in self.questions
            if (r := q.offline_faithfulness if method == "offline" else q.judge_faithfulness)
            is not None
            and r.score is not None
        ]
        return mean(scores) if scores else None

    def failures(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for q in self.questions:
            if q.miss is not None:
                counts[q.miss.cause] = counts.get(q.miss.cause, 0) + 1
        return counts

    def summary(self) -> dict[str, Any]:
        return {
            "config": self.config.name,
            "question_set": self.question_set,
            "questions": len(self.questions),
            **{f"recall@{k}": round(self.recall(k), 4) for k in KS},
            **{f"precision@{k}": round(self.precision(k), 4) for k in KS},
            "mrr": round(self.mrr, 4),
            "citation_validity": (
                None if self.citation_validity is None else round(self.citation_validity, 4)
            ),
            "citations": self.citations_total,
            "answered": self.answered,
            "faithfulness_offline": _round(self.faithfulness("offline")),
            "faithfulness_judge": _round(self.faithfulness("judge")),
            "misses": self.failures(),
        }


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def relevant_keys(question: Mapping[str, Any]) -> tuple[ClauseKey, ...]:
    return tuple(key_of(a) for a in question["answers"])


def evaluate(
    retriever: Retriever,
    corpus: Corpus,
    questions: Iterable[Mapping[str, Any]],
    config: RetrievalConfig,
    *,
    question_set: str = "gold",
    answerer: AnswerModel | None = None,
    judge: TextModel | None = None,
    use_cache: bool = True,
) -> ConfigResult:
    answerer = answerer or OfflineAnswerer()
    depth = max(max(KS), config.k)
    search_config = config if config.filter_mode == "post" else config.with_(k=depth)
    result = ConfigResult(config, question_set)
    texts = clause_texts(corpus)
    for question in questions:
        scope = corpus.scope_for_question(question)
        found = retriever.search(question["question"], scope, search_config, use_cache=use_cache)
        # Only chunks in force for the scope count (``metrics.citable``).
        ranked = citable((h.chunk for h in found.hits), scope)
        relevant = relevant_keys(question)
        top = found.hits[: config.k]
        passages = passages_from_hits(top)
        draft = answerer.answer(question["question"], passages)
        cited = [key_of(c) for c in draft.citations]
        text = clause_text_of(passages)
        result.questions.append(
            QuestionResult(
                question_id=question["question_id"],
                question=question["question"],
                relevant=relevant,
                recall={k: recall_at_k(relevant, ranked, k) for k in KS},
                precision={k: precision_at_k(relevant, ranked, k) for k in KS},
                reciprocal_rank=reciprocal_rank(relevant, ranked),
                citations=citation_checks(cited, [h.chunk for h in top], scope),
                status=draft.status,
                answer=draft.text,
                miss=_miss(question, relevant, found.candidates, ranked, config.k, scope, texts),
                retrieved=[h.chunk.chunk_id for h in found.hits[:depth]],
                latency_ms=found.timings_ms.get("total", 0.0),
                offline_faithfulness=offline_support(draft, text),
                judge_faithfulness=judge_support(draft, text, judge),
            )
        )
    return result


def clause_texts(corpus: Corpus) -> dict[ClauseKey, str]:
    """Title and text of every clause, base and endorsement, by citation key."""
    texts: dict[ClauseKey, str] = {}
    for version in corpus.all_versions():
        for clause in version.clauses:
            texts[(clause.clause_id, version.wording_id, None)] = f"{clause.title}. {clause.text}"
        for endorsement in version.endorsements:
            for clause in endorsement.clauses:
                key = (clause.clause_id, version.wording_id, endorsement.endorsement_id)
                texts[key] = f"{clause.title}. {clause.text}"
    return texts


def _miss(
    question: Mapping[str, Any],
    relevant: Sequence[ClauseKey],
    candidates: Sequence[Hit],
    ranked: Sequence[Chunk],
    k: int,
    scope: Scope,
    texts: Mapping[ClauseKey, str],
) -> Miss | None:
    """Classify against the list before the cut (and before a post-filter dropped anything)."""
    if recall_at_k(relevant, ranked, k) == 1.0:
        return None
    return classify_miss(
        question["question_id"],
        relevant,
        [h.chunk for h in candidates],
        k,
        scope,
        question=question["question"],
        clause_text=texts,
    )


def latency_p95(
    retriever: Retriever,
    corpus: Corpus,
    questions: Sequence[Mapping[str, Any]],
    configs: Sequence[RetrievalConfig],
    *,
    warmup: int = 3,
    repeats: int = 5,
) -> dict[str, dict[str, Any]]:
    """Retrieval latency per configuration and per stage, with every cache bypassed.

    The query is embedded and reranked live, so this needs the models (``make models``); both
    run as ONNX models on the CPU (fastembed on onnxruntime). The first ``warmup`` questions of
    each configuration load the models and are not counted. The configurations take turns on
    every question, and every question runs ``repeats`` times, so a slow stretch of the machine
    falls on all of them alike. Each stage (``embed_query``, ``dense``, ``bm25``, ``fuse``,
    ``rerank``) is timed on its own, so the reranker's cost is read from its own stage rather
    than from the difference of two noisy totals.
    """
    scopes = [corpus.scope_for_question(q) for q in questions]
    for config in configs:
        for question, scope in zip(questions[:warmup], scopes, strict=False):
            retriever.search(question["question"], scope, config, use_cache=False)
    times: dict[str, dict[str, list[float]]] = {c.name: {} for c in configs}
    for _ in range(repeats):
        for question, scope in zip(questions, scopes, strict=True):
            for config in configs:
                found = retriever.search(question["question"], scope, config, use_cache=False)
                for stage, ms in found.timings_ms.items():
                    times[config.name].setdefault(stage, []).append(ms)
    out: dict[str, dict[str, Any]] = {}
    for name, stages in times.items():
        total = _percentiles(stages["total"])
        out[name] = {
            **total,
            "stages": {s: _percentiles(v) for s, v in stages.items() if s != "total"},
        }
    return out


def _percentiles(values: Sequence[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {
        "p50_ms": round(ordered[len(ordered) // 2], 2),
        "p95_ms": round(ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)], 2),
        "n": len(ordered),
    }


def paired_bootstrap(
    baseline: ConfigResult,
    candidate: ConfigResult,
    *,
    metric: str = "rr",
    k: int = 5,
    resamples: int = 2000,
    seed: int = 7,
) -> dict[str, Any]:
    """The mean per-question difference ``candidate - baseline`` with a 95% interval.

    Pairs each question with itself, so the question-to-question spread both configurations
    share cancels; an interval that excludes 0 says the change moved the metric on this set.
    ``metric`` is ``"rr"`` (reciprocal rank, whose mean is MRR) or ``"recall"`` (at ``k``).
    """

    def value(q: QuestionResult) -> float:
        return q.reciprocal_rank if metric == "rr" else q.recall[k]

    base = {q.question_id: value(q) for q in baseline.questions}
    diffs = [value(q) - base[q.question_id] for q in candidate.questions]
    low, high = bootstrap_interval(diffs, resamples=resamples, seed=seed)
    return {
        "baseline": baseline.config.name,
        "candidate": candidate.config.name,
        "metric": "MRR" if metric == "rr" else f"recall@{k}",
        "questions": len(diffs),
        "mean_difference": round(mean(diffs), 4),
        "interval_95": [round(low, 4), round(high, 4)],
        "excludes_zero": low > 0 or high < 0,
        "improved": sum(1 for d in diffs if d > 0),
        "worsened": sum(1 for d in diffs if d < 0),
    }


def bootstrap_samples(
    result: ConfigResult, sizes: Sequence[int], *, k: int = 5, seed: int = 7
) -> list[dict[str, Any]]:
    """Recall at k with a 95% bootstrap interval on samples of the set of several sizes.

    Each sample is drawn without replacement from the set with ``seed``, so a size equal to the
    set's size is the whole set.
    """
    values = {q.question_id: q.recall[k] for q in result.questions}
    ids = sorted(values)
    rows = []
    for size in sizes:
        sample = sorted(
            random.Random(seed).sample(  # noqa: S311 (a seeded sample, not security)
                ids, min(size, len(ids))
            )
        )
        scores = [values[i] for i in sample]
        low, high = bootstrap_interval(scores)
        rows.append(
            {
                "sample_size": len(sample),
                f"recall@{k}": round(mean(scores), 4),
                "interval_95": [round(low, 4), round(high, 4)],
                "width": round(high - low, 4),
            }
        )
    return rows
