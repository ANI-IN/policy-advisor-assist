"""Offline evaluation of Section 3: every configuration the deck compares, on the committed sets.

    uv run --frozen python -m evals.run                 # everything, writes evals/results/
    uv run --frozen python -m evals.run --no-latency    # skip the live latency pass

Runs without a key: embeddings and reranker scores come from ``evals/cache`` (computed and
saved on a cache miss, which needs ``make models``), and answers come from the offline
extractive answerer. The faithfulness judge and LangSmith run only when their keys are set.

Writes ``evals/results/offline.json`` (every metric, keyed by the slide entry numbers the
facilitator guide quotes) and ``evals/results/offline.md`` (the same as tables).
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals import breakdowns
from policy_advisor.advisor.evaluation import (
    ConfigResult,
    bootstrap_samples,
    evaluate,
    latency_p95,
    paired_bootstrap,
)
from policy_advisor.advisor.llm import live_text_model
from policy_advisor.retrieval.config import CONFIGS, FINAL, RetrievalSettings
from policy_advisor.retrieval.corpus import Corpus, load_questions
from policy_advisor.retrieval.failures import CAUSES, LABELS
from policy_advisor.retrieval.pipeline import BuildOptions, build_retriever, save_caches

GOLD_CONFIGS = (
    "chunk-fixed",
    "chunk-clause",
    "dense",
    "bm25",
    "hybrid",
    "rerank-20",
    "rerank-50",
    "final",
)
VERSION_CONFIGS = ("filter-none", "filter-post", "filter-pre")
LATENCY_CONFIGS = ("dense", "bm25", "hybrid", "rerank-20", "rerank-50")
BOOTSTRAP_SIZES = (15, 60)  # and the full gold set
#: Query expansion (``retrieval.query``) measured on and off for each retrieval method.
TRANSFORM_BASES = ("dense", "bm25", "hybrid")
#: Where the models run, stated with every latency number.
RUNTIME = "fastembed on ONNX Runtime, CPU only (CPUExecutionProvider), one process"
#: Deck slide 47 compares the filters at k=5; the smaller k show where post-filtering loses.
FILTER_KS = (1, 3, 5)


def _entries(
    gold: dict[str, ConfigResult],
    version: dict[str, ConfigResult],
    holdout: ConfigResult,
    latency: dict[str, dict[str, Any]],
    bootstrap: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """The section 3 slide numbers, by entry number (facilitator reference)."""
    final = gold["final"]
    out: dict[str, dict[str, Any]] = {}

    def put(number: int, label: str, value: Any, source: str = "build") -> None:
        out[str(number)] = {"label": label, "value": value, "source": source}

    put(13, "Recall at 5, gold, fixed-size chunks", round(gold["chunk-fixed"].recall(5), 4))
    put(14, "Recall at 5, gold, clause-aware chunks", round(gold["chunk-clause"].recall(5), 4))
    for number, name, label in (
        (15, "dense", "Dense only"),
        (17, "bm25", "BM25 only"),
        (19, "hybrid", "Hybrid (RRF)"),
        (21, "rerank-20", "Rerank top 20"),
        (23, "rerank-50", "Rerank top 50"),
    ):
        put(number, f"MRR, gold, {label}", round(gold[name].mrr, 4))
        put(
            number + 1,
            f"p95 retrieval latency (ms), {label}",
            latency.get(name, {}).get("p95_ms"),
            "build machine; the deck cell is measured at the dry-run",
        )
    for number, name, label in (
        (25, "filter-none", "No filter"),
        (27, "filter-post", "Post-filter the top 5"),
        (29, "filter-pre", "Pre-filter in the vector query"),
    ):
        validity = version[name].citation_validity
        put(number, f"Citation validity, version set, {label}", _r(validity))
        put(number + 1, f"Recall at 5, version set, {label}", round(version[name].recall(5), 4))
    for offset, k in enumerate((1, 3, 5, 10)):
        put(31 + offset, f"Recall at {k}, gold, final", round(final.recall(k), 4))
        put(35 + offset, f"Precision at {k}, gold, final", round(final.precision(k), 4))
    put(39, "MRR, gold, final", round(final.mrr, 4))
    put(40, "Citation validity, gold, final", _r(final.citation_validity))
    misses = final.failures()
    for number, cause in zip(
        range(41, 46),
        (
            "chunk_boundary",
            "vocabulary_mismatch",
            "wrong_version",
            "ranked_too_low",
            "needs_more_than_one_clause",
        ),
        strict=True,
    ):
        put(number, f"Misses: {LABELS[cause]}", misses.get(cause, 0))
    put(46, "Recall at 5, gold, final", round(final.recall(5), 4))
    put(47, "MRR, gold, final", round(final.mrr, 4))
    put(48, "Recall at 5, holdout, single run", round(holdout.recall(5), 4))
    put(49, "MRR, holdout, single run", round(holdout.mrr, 4))
    by_size = {row["sample_size"]: row for row in bootstrap}
    put(50, "Recall at 5 bootstrap interval, 15-question sample", by_size.get(15))
    put(51, "Recall at 5 bootstrap interval, 60-question sample", by_size.get(60))
    post, pre = version["filter-post"], version["filter-pre"]
    put(
        78,
        "ADR 0005: recall at 5 and citation validity, post-filter against pre-filter",
        {
            "post": {"recall@5": round(post.recall(5), 4), "validity": _r(post.citation_validity)},
            "pre": {"recall@5": round(pre.recall(5), 4), "validity": _r(pre.citation_validity)},
        },
    )
    rerank_stage = latency.get("rerank-20", {}).get("stages", {}).get("rerank", {})
    rerank_p95 = rerank_stage.get("p95_ms")
    put(
        79,
        "ADR 0006: MRR gain of rerank top 20 over hybrid, and the reranker stage's own p95",
        {
            "mrr_gain": round(gold["rerank-20"].mrr - gold["hybrid"].mrr, 4),
            "rerank_stage_p50_ms": rerank_stage.get("p50_ms"),
            "rerank_stage_p95_ms": rerank_p95,
        },
        "MRR: build. Stage latency: build machine, ONNX Runtime on CPU; the deck cell is "
        "measured at the dry-run",
    )
    return dict(sorted(out.items(), key=lambda item: int(item[0])))


def _r(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Section 3 offline evaluation",
        "",
        f"Generated {report['generated_at']} by `python -m evals.run` on {report['machine']}.",
        "Offline: cached embeddings and reranker scores, the extractive answerer, no key.",
        "",
        "## Slide entries (facilitator reference)",
        "",
        "| # | Metric | Value | Source |",
        "|---|---|---|---|",
    ]
    for number, entry in report["entries"].items():
        value = entry["value"]
        if isinstance(value, dict):
            value = json.dumps(value)
        lines.append(f"| {number} | {entry['label']} | {value} | {entry['source']} |")
    lines += [
        "",
        "## Every configuration",
        "",
        "| Set | Config | R@1 | R@3 | R@5 | R@10 | P@5 | MRR | Citation validity | "
        "Answered | Faithfulness (offline) | Misses |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in report["configs"]:
        misses = ", ".join(f"{k} {v}" for k, v in sorted(row["misses"].items())) or "none"
        lines.append(
            f"| {row['question_set']} | {row['config']} | {row['recall@1']} | {row['recall@3']} "
            f"| {row['recall@5']} | {row['recall@10']} | {row['precision@5']} | {row['mrr']} "
            f"| {row['citation_validity']} | {row['answered']}/{row['questions']} "
            f"| {row['faithfulness_offline']} | {misses} |"
        )
    lines += [
        "",
        "## Version filter by k (version set, final pipeline)",
        "",
        "| Filter | k | Recall at k | Citation validity |",
        "|---|---|---|---|",
    ]
    for row in report["version_filter_by_k"]:
        lines.append(
            f"| {row['filter']} | {row['k']} | {row['recall']} | {row['citation_validity']} |"
        )
    lines += ["", "## Latency (build machine, caches bypassed)", ""]
    lines += [f"Runtime: {report['tables']['stage_latency']['runtime']}.", ""]
    lines += ["| Config | Stage | p50 ms | p95 ms | n |", "|---|---|---|---|---|"]
    for name, row in report["latency"].items():
        lines.append(f"| {name} | total | {row['p50_ms']} | {row['p95_ms']} | {row['n']} |")
        for stage, timing in row.get("stages", {}).items():
            lines.append(
                f"| {name} | {stage} | {timing['p50_ms']} | {timing['p95_ms']} | {timing['n']} |"
            )
    lines += ["", "## Bootstrap (recall at 5, final, gold)", ""]
    lines += ["| Sample | Recall at 5 | 95% interval | Width |", "|---|---|---|---|"]
    for row in report["bootstrap"]:
        lines.append(
            f"| {row['sample_size']} | {row['recall@5']} | {row['interval_95']} | {row['width']} |"
        )
    lines += ["", "## Remaining gold misses, final pipeline", ""]
    lines += ["| Question | Cause | Evidence |", "|---|---|---|"]
    for miss in report["final_misses"]:
        lines.append(f"| {miss['question_id']} | {LABELS[miss['cause']]} | {miss['evidence']} |")
    lines += ["", "## Timings", ""]
    for key, value in report["timings"].items():
        lines.append(f"- {key}: {value}")
    faith = report["faithfulness"]
    lines += ["", "## Faithfulness", "", f"- offline support check: {faith['offline']}"]
    lines.append(f"- model judge: {faith['judge']}")
    lines += breakdowns.markdown(report["tables"])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("evals/results"))
    parser.add_argument("--no-latency", action="store_true", help="skip the live latency pass")
    parser.add_argument("--judge", action="store_true", help="run the model judge (needs a key)")
    args = parser.parse_args(argv)

    settings = RetrievalSettings()
    timings: dict[str, Any] = {}
    started = time.perf_counter()
    corpus = Corpus.load(settings.corpus_dir)
    retriever = build_retriever(
        corpus.all_versions(),
        BuildOptions(cache_dir=settings.embeddings_cache_dir, models_dir=settings.models_dir),
    )
    cache = retriever.embedder.cache
    timings["index_build_s"] = round(time.perf_counter() - started, 2)
    timings["embedding_cache"] = f"{cache.hits} hits, {cache.misses} computed"

    judge = live_text_model() if args.judge else None
    sets = {
        name: load_questions(settings.corpus_dir, name) for name in ("gold", "holdout", "version")
    }

    def run(name: str, config_name: str) -> ConfigResult:
        t = time.perf_counter()
        result = evaluate(
            retriever, corpus, sets[name], CONFIGS[config_name], question_set=name, judge=judge
        )
        timings[f"eval_{name}_{config_name}_s"] = round(time.perf_counter() - t, 2)
        return result

    gold = {name: run("gold", name) for name in GOLD_CONFIGS}
    transform_configs = {
        **{
            f"{n}+qt": CONFIGS[n].with_(name=f"{n}+qt", transform_query=True)
            for n in TRANSFORM_BASES
        },
        "final-no-qt": FINAL.with_(name="final-no-qt", transform_query=False),
    }
    for name, config in transform_configs.items():
        t = time.perf_counter()
        gold[name] = evaluate(retriever, corpus, sets["gold"], config, judge=judge)
        timings[f"eval_gold_{name}_s"] = round(time.perf_counter() - t, 2)
    version = {name: run("version", name) for name in VERSION_CONFIGS}
    holdout = run("holdout", "final")

    by_k = []
    by_k_results: dict[tuple[str, int], ConfigResult] = {}
    for mode in ("none", "post", "pre"):
        for k in FILTER_KS:
            config = FINAL.with_(name=f"filter-{mode}-k{k}", filter_mode=mode, k=k)
            result = evaluate(retriever, corpus, sets["version"], config, question_set="version")
            by_k_results[(mode, k)] = result
            by_k.append(
                {
                    "filter": mode,
                    "k": k,
                    "recall": round(result.recall(k), 4),
                    "citation_validity": _r(result.citation_validity),
                }
            )

    latency: dict[str, dict[str, Any]] = {}
    if not args.no_latency:
        latency = latency_p95(
            retriever, corpus, sets["gold"], [CONFIGS[name] for name in LATENCY_CONFIGS]
        )
    written = save_caches(retriever)
    timings["total_s"] = round(time.perf_counter() - started, 2)

    bootstrap = bootstrap_samples(gold["final"], (*BOOTSTRAP_SIZES, len(sets["gold"])))
    final_misses = [
        {"question_id": q.question_id, "cause": q.miss.cause, "evidence": q.miss.evidence}
        for q in gold["final"].questions
        if q.miss is not None
    ]
    hybrid_rows = breakdowns.hybrid_by_query_type(gold)
    tables = {
        "query_type_rule": breakdowns.QUERY_TYPE_RULE,
        "hybrid_by_query_type": hybrid_rows,
        "rrf_by_query_type": breakdowns.rrf_verdict(hybrid_rows),
        "miss_taxonomy": breakdowns.miss_taxonomy(
            [
                ("chunk-fixed (dense, fixed-size chunks)", 5, gold["chunk-fixed"]),
                ("dense", 5, gold["dense"]),
                ("bm25", 5, gold["bm25"]),
                ("hybrid", 5, gold["hybrid"]),
                ("final without query expansion", 5, gold["final-no-qt"]),
                ("final", 5, gold["final"]),
                *(
                    ("filter-none (unfiltered, final pipeline)", k, by_k_results[("none", k)])
                    for k in FILTER_KS
                ),
                ("filter-pre (final)", 1, by_k_results[("pre", 1)]),
            ]
        ),
        "adr0005_recall_by_k": breakdowns.recall_by_k(by_k),
        "query_transformation": breakdowns.transformation_table(gold, TRANSFORM_BASES),
        "query_extraction": breakdowns.extraction_table(retriever, sets),
        "paired_bootstrap": [
            paired_bootstrap(gold["hybrid"], gold["rerank-20"], metric="rr"),
            paired_bootstrap(gold["hybrid"], gold["rerank-20"], metric="recall"),
            paired_bootstrap(gold["final-no-qt"], gold["final"], metric="rr"),
            paired_bootstrap(gold["final-no-qt"], gold["final"], metric="recall"),
        ],
        "stage_latency": {"runtime": RUNTIME, "configs": latency},
    }
    report = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": f"{platform.system()} {platform.machine()}, Python {sys.version.split()[0]}",
        "offline": True,
        "entries": _entries(gold, version, holdout, latency, bootstrap),
        "configs": [r.summary() for r in [*gold.values(), *version.values(), holdout]],
        "version_filter_by_k": by_k,
        "tables": tables,
        "latency": latency,
        "bootstrap": bootstrap,
        "final_misses": final_misses,
        "failure_causes": list(CAUSES),
        "faithfulness": {
            "offline": gold["final"].faithfulness("offline"),
            "judge": gold["final"].faithfulness("judge")
            if judge is not None
            else "not run: needs OPENAI_API_KEY or ANTHROPIC_API_KEY and --judge",
        },
        "timings": timings,
        "caches_written": [str(p) for p in written],
        "per_question": {
            r.config.name + "@" + r.question_set: [
                {
                    "question_id": q.question_id,
                    "recall@5": q.recall[5],
                    "rr": round(q.reciprocal_rank, 4),
                    "status": q.status,
                    "retrieved": q.retrieved[:5],
                    "miss": q.miss.cause if q.miss else None,
                }
                for q in r.questions
            ]
            for r in [gold["final"], version["filter-none"], version["filter-pre"], holdout]
        },
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "offline.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (args.out / "offline.md").write_text(_markdown(report), encoding="utf-8")
    print(f"wrote {args.out / 'offline.json'} and {args.out / 'offline.md'}")
    for number, entry in report["entries"].items():
        print(f"  {number:>3}  {entry['label']}: {entry['value']}")

    if os.environ.get("LANGSMITH_API_KEY"):
        from evals.langsmith_sync import sync_and_evaluate

        sync_and_evaluate(retriever, corpus, sets)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
