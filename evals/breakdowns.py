"""Breakdowns of the offline evaluation for three deck stories, from the committed sets.

- Hybrid by query type: the committed questions carry no category, so one is derived from the
  question text by a fixed rule (``query_type``), the same on every run.
- Miss taxonomy across configurations: the failure classifier's causes per configuration, with
  one example question per cause.
- Recall at k by filter on the version set: the table the ADR 0005 slide cites.

Nothing here changes a question set; every table is computed from ``ConfigResult`` objects that
``evals.run`` already built.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any

from policy_advisor.advisor.evaluation import ConfigResult
from policy_advisor.retrieval.failures import CAUSES, LABELS
from policy_advisor.retrieval.metrics import mean
from policy_advisor.retrieval.pipeline import Retriever

#: A clause or exclusion code: "Excl15", "Code 12", a clause number such as "5.2", or a clause
#: id such as "ALD-BAS-3.2".
IDENTIFIER = re.compile(
    r"\b(?:Excl|Code|Clause)\s?\d+\b|\b\d+\.\d+\b|\b[A-Z]{2,}-[A-Z]{2,}(?:-\d+(?:\.\d+)*)?\b"
)
#: An abbreviation written in capitals, two to five letters: "ICU", "IVF".
ABBREVIATION = re.compile(r"\b[A-Z]{2,5}\b")
QUERY_TYPES = ("identifier", "abbreviation", "paraphrase")
QUERY_TYPE_RULE = (
    "identifier: the question contains a clause or exclusion code (Excl<n>, Code <n>, "
    "Clause <n>, a clause number such as 5.2, or a clause id such as ALD-BAS-3.2); "
    "abbreviation: otherwise, it contains a capitalised abbreviation of 2 to 5 letters "
    "(ICU, IVF); paraphrase: everything else."
)


def query_type(text: str) -> str:
    if IDENTIFIER.search(text):
        return "identifier"
    if ABBREVIATION.search(text):
        return "abbreviation"
    return "paraphrase"


def hybrid_by_query_type(
    results: Mapping[str, ConfigResult], configs: Sequence[str] = ("dense", "bm25", "hybrid")
) -> list[dict[str, Any]]:
    """Recall at 5 and MRR per derived query type, for each named configuration."""
    rows = []
    for kind in QUERY_TYPES:
        for name in configs:
            questions = [q for q in results[name].questions if query_type(q.question) == kind]
            if not questions:
                continue
            rows.append(
                {
                    "query_type": kind,
                    "config": name,
                    "questions": len(questions),
                    "question_ids": [q.question_id for q in questions],
                    "recall@5": round(mean(q.recall[5] for q in questions), 4),
                    "mrr": round(mean(q.reciprocal_rank for q in questions), 4),
                }
            )
    return rows


def rrf_verdict(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per query type: does RRF beat the better of dense and BM25 on MRR or recall at 5?"""
    by_type: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        by_type.setdefault(row["query_type"], {})[row["config"]] = row
    out = []
    for kind, configs in by_type.items():
        dense, bm25, hybrid = configs["dense"], configs["bm25"], configs["hybrid"]
        best_mrr = max(dense["mrr"], bm25["mrr"])
        best_recall = max(dense["recall@5"], bm25["recall@5"])
        out.append(
            {
                "query_type": kind,
                "questions": hybrid["questions"],
                "rrf_mrr_minus_best_single": round(hybrid["mrr"] - best_mrr, 4),
                "rrf_recall@5_minus_best_single": round(hybrid["recall@5"] - best_recall, 4),
                "rrf_helps": hybrid["mrr"] > best_mrr or hybrid["recall@5"] > best_recall,
            }
        )
    return out


def miss_taxonomy(runs: Iterable[tuple[str, int, ConfigResult]]) -> list[dict[str, Any]]:
    """Misses by cause for each (label, k, result), with the first question id per cause."""
    rows = []
    for label, k, result in runs:
        examples: dict[str, dict[str, str]] = {}
        counts = result.failures()
        for q in result.questions:
            if q.miss is not None and q.miss.cause not in examples:
                examples[q.miss.cause] = {
                    "question_id": q.question_id,
                    "evidence": q.miss.evidence,
                }
        rows.append(
            {
                "config": label,
                "question_set": result.question_set,
                "k": k,
                "questions": len(result.questions),
                "misses": sum(counts.values()),
                "by_cause": {cause: counts.get(cause, 0) for cause in CAUSES},
                "examples": {cause: examples[cause] for cause in CAUSES if cause in examples},
            }
        )
    return rows


def _scores(result: ConfigResult, kind: str | None) -> tuple[int, float, float]:
    questions = [q for q in result.questions if kind is None or query_type(q.question) == kind]
    return (
        len(questions),
        round(mean(q.recall[5] for q in questions), 4) if questions else 0.0,
        round(mean(q.reciprocal_rank for q in questions), 4) if questions else 0.0,
    )


def transformation_table(
    results: Mapping[str, ConfigResult], bases: Sequence[str]
) -> list[dict[str, Any]]:
    """Recall at 5 and MRR without and with query expansion, overall and per query type."""
    pairs = [(b, results[b], results[f"{b}+qt"]) for b in bases]
    pairs.append(("final", results["final-no-qt"], results["final"]))
    rows = []
    for name, off, on in pairs:
        for kind in (None, *QUERY_TYPES):
            n, r_off, m_off = _scores(off, kind)
            if not n:
                continue
            _, r_on, m_on = _scores(on, kind)
            rows.append(
                {
                    "config": name,
                    "query_type": kind or "all",
                    "questions": n,
                    "recall@5_off": r_off,
                    "recall@5_on": r_on,
                    "mrr_off": m_off,
                    "mrr_on": m_on,
                }
            )
    return rows


def extraction_table(
    retriever: Retriever, sets: Mapping[str, Sequence[Mapping[str, Any]]]
) -> list[dict[str, Any]]:
    """How often the extracted policy id, date and plan match the question's own fields.

    A plan question names no policy and no date (the plan's current wording applies), so for
    those the right extraction is nothing. Version questions name the policy, not the plan:
    the plan comes from the policy record, so a plan found in their text would be wrong.
    """
    transformer = retriever.transformer
    if transformer is None:
        return []
    rows = []
    for name, questions in sets.items():
        policy = as_of = plan = expanded = 0
        for q in questions:
            found = transformer.expand(q["question"])
            filters = found.filters
            expanded += bool(found.expansions)
            policy += filters.policy_id == q["policy_id"]
            wanted_date = date.fromisoformat(q["as_of"]) if q["policy_id"] else None
            as_of += filters.as_of == wanted_date
            wanted_plan = None if q["policy_id"] else q["plan_code"]
            plan += filters.plan_code == wanted_plan
        rows.append(
            {
                "set": name,
                "questions": len(questions),
                "policy_id_correct": policy,
                "as_of_correct": as_of,
                "plan_correct": plan,
                "questions_expanded": expanded,
            }
        )
    return rows


def markdown(tables: Mapping[str, Any]) -> list[str]:
    lines = ["", "## Hybrid by query type (gold set)", "", f"Rule: {QUERY_TYPE_RULE}", ""]
    lines += ["| Query type | Questions | Config | Recall at 5 | MRR |", "|---|---|---|---|---|"]
    for row in tables["hybrid_by_query_type"]:
        lines.append(
            f"| {row['query_type']} | {row['questions']} | {row['config']} "
            f"| {row['recall@5']} | {row['mrr']} |"
        )
    lines += ["", "| Query type | RRF MRR minus best single | RRF R@5 minus best single | "]
    lines[-1] += "RRF helps |"
    lines.append("|---|---|---|---|")
    for row in tables["rrf_by_query_type"]:
        lines.append(
            f"| {row['query_type']} | {row['rrf_mrr_minus_best_single']} "
            f"| {row['rrf_recall@5_minus_best_single']} | {'yes' if row['rrf_helps'] else 'no'} |"
        )
    lines += ["", "## Miss taxonomy across configurations", ""]
    header = " | ".join(LABELS[c] for c in CAUSES)
    lines += [f"| Config | Set | k | Misses | {header} |"]
    lines.append("|---|---|---|---|" + "---|" * len(CAUSES))
    for row in tables["miss_taxonomy"]:
        cells = []
        for cause in CAUSES:
            count = row["by_cause"][cause]
            example = row["examples"].get(cause)
            cells.append(f"{count} ({example['question_id']})" if example else str(count))
        lines.append(
            f"| {row['config']} | {row['question_set']} | {row['k']} | {row['misses']} | "
            + " | ".join(cells)
            + " |"
        )
    lines += ["", "Example evidence, first question per cause:", ""]
    for row in tables["miss_taxonomy"]:
        for cause, example in row["examples"].items():
            lines.append(
                f"- {row['config']} (k={row['k']}), {LABELS[cause]}: "
                f"{example['question_id']}, {example['evidence']}"
            )
    lines += ["", "## Query transformation: expansion off and on (gold set)", ""]
    lines += [
        "| Config | Query type | Questions | R@5 off | R@5 on | MRR off | MRR on |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in tables["query_transformation"]:
        lines.append(
            f"| {row['config']} | {row['query_type']} | {row['questions']} "
            f"| {row['recall@5_off']} | {row['recall@5_on']} | {row['mrr_off']} | {row['mrr_on']} |"
        )
    lines += ["", "## Query extraction (policy id, date, plan) against the question fields", ""]
    lines += [
        "| Set | Questions | Policy id | Date | Plan | Expanded |",
        "|---|---|---|---|---|---|",
    ]
    for row in tables["query_extraction"]:
        lines.append(
            f"| {row['set']} | {row['questions']} | {row['policy_id_correct']} "
            f"| {row['as_of_correct']} | {row['plan_correct']} | {row['questions_expanded']} |"
        )
    lines += ["", "## Paired bootstrap of per-question differences (gold set)", ""]
    lines += [
        "| Baseline | Candidate | Metric | Mean difference | 95% interval | Excludes 0 | "
        "Better / worse |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in tables["paired_bootstrap"]:
        lines.append(
            f"| {row['baseline']} | {row['candidate']} | {row['metric']} "
            f"| {row['mean_difference']} | {row['interval_95']} "
            f"| {'yes' if row['excludes_zero'] else 'no'} | {row['improved']} / {row['worsened']} |"
        )
    lines += ["", "## ADR 0005: recall at k by filter (version set)", ""]
    lines += ["| Filter | Recall at 1 | Recall at 3 | Recall at 5 |", "|---|---|---|---|"]
    for row in tables["adr0005_recall_by_k"]:
        lines.append(
            f"| {row['filter']} | {row['recall@1']} | {row['recall@3']} | {row['recall@5']} |"
        )
    return lines


def recall_by_k(by_k: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The version-filter-by-k rows pivoted to one row per filter."""
    table: dict[str, dict[str, Any]] = {}
    for row in by_k:
        table.setdefault(row["filter"], {"filter": row["filter"]})[f"recall@{row['k']}"] = row[
            "recall"
        ]
    return list(table.values())
