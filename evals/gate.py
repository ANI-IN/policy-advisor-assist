"""Section 3 scorecard rows: the release gate on one metric family.

    uv run --frozen python -m evals.gate retrieval        # recall at 5 and MRR, gold set
    uv run --frozen python -m evals.gate version-filter   # invalid citations, version set
    uv run --frozen python -m evals.gate faithfulness     # model judge, needs a key

Prints PASS, REVIEW or BLOCK with each metric against ``evals/thresholds.toml``. Exit code 0
on PASS, 1 on REVIEW or BLOCK, 3 when the row needs a key that is not set.
"""

from __future__ import annotations

import argparse
import tomllib
from pathlib import Path

from policy_advisor.advisor.evaluation import evaluate
from policy_advisor.advisor.gate import release_gate
from policy_advisor.advisor.llm import live_text_model
from policy_advisor.retrieval.config import FINAL, RetrievalSettings
from policy_advisor.retrieval.corpus import Corpus, load_questions
from policy_advisor.retrieval.pipeline import BuildOptions, build_retriever

THRESHOLDS = Path(__file__).with_name("thresholds.toml")
NEEDS_KEY = 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("row", choices=["retrieval", "version-filter", "faithfulness"])
    args = parser.parse_args(argv)
    thresholds = tomllib.loads(THRESHOLDS.read_text(encoding="utf-8"))
    section = args.row.replace("-", "_")

    judge = None
    if args.row == "faithfulness":
        judge = live_text_model()
        if judge is None:
            print("NEEDS KEY: the faithfulness judge needs OPENAI_API_KEY or ANTHROPIC_API_KEY")
            return NEEDS_KEY

    settings = RetrievalSettings()
    corpus = Corpus.load(settings.corpus_dir)
    retriever = build_retriever(
        corpus.all_versions(),
        BuildOptions(cache_dir=settings.embeddings_cache_dir, models_dir=settings.models_dir),
    )
    question_set = "version" if args.row == "version-filter" else "gold"
    result = evaluate(
        retriever,
        corpus,
        load_questions(settings.corpus_dir, question_set),
        FINAL,
        question_set=question_set,
        judge=judge,
    )
    invalid = sum(1 for q in result.questions for _, r, f in q.citations if not (r and f))
    metrics = {
        "recall@5": round(result.recall(5), 4),
        "mrr": round(result.mrr, 4),
        "invalid_citations": invalid,
        "faithfulness": result.faithfulness("judge"),
    }
    rules = thresholds.get(section, {})
    if not rules:
        print(f"{args.row}: measured {metrics['faithfulness']}; threshold not set (dry-run)")
        return 1
    verdict, checks = release_gate(metrics, rules)
    for check in checks:
        print(f"  {check.metric}: {check.value} {check.verdict} ({check.rule})")
    print(f"{args.row}: {verdict} on the {question_set} set ({len(result.questions)} questions)")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
