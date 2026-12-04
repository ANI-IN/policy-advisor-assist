"""The offline evaluation the deck's numbers come from (evals/run.py)."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from policy_advisor.advisor.evaluation import bootstrap_samples, evaluate, paired_bootstrap
from policy_advisor.retrieval.config import CONFIGS, FINAL
from tests.retrieval import offline

pytestmark = pytest.mark.slow


def test_final_pipeline_meets_the_committed_thresholds() -> None:
    result = evaluate(offline.retriever(), offline.corpus(), offline.questions("gold"), FINAL)
    rules = tomllib.loads(Path("evals/thresholds.toml").read_text(encoding="utf-8"))["retrieval"]
    assert result.recall(5) >= rules["recall@5"]["review_below"]
    assert result.mrr >= rules["mrr"]["review_below"]
    assert result.citation_validity == 1.0
    assert result.faithfulness("offline") == 1.0
    assert result.faithfulness("judge") is None


def test_only_the_filters_keep_wrong_versions_out_of_the_citations() -> None:
    version = offline.questions("version")
    none = evaluate(
        offline.retriever(), offline.corpus(), version, CONFIGS["filter-none"], question_set="v"
    )
    pre = evaluate(
        offline.retriever(), offline.corpus(), version, CONFIGS["filter-pre"], question_set="v"
    )
    assert none.citation_validity is not None
    assert none.citation_validity < 0.5
    assert pre.citation_validity == 1.0
    assert pre.recall(5) == 1.0


def test_bootstrap_rows_have_the_requested_sizes() -> None:
    result = evaluate(
        offline.retriever(), offline.corpus(), offline.questions("gold"), CONFIGS["bm25"]
    )
    rows = bootstrap_samples(result, (15, 60, 84))
    assert [r["sample_size"] for r in rows] == [15, 60, 84]
    assert rows[0]["width"] >= rows[2]["width"]


def test_paired_bootstrap_is_zero_against_itself_and_counts_the_changes() -> None:
    gold = offline.questions("gold")
    hybrid = evaluate(offline.retriever(), offline.corpus(), gold, CONFIGS["hybrid"])
    final = evaluate(offline.retriever(), offline.corpus(), gold, FINAL)
    same = paired_bootstrap(hybrid, hybrid)
    assert same["mean_difference"] == 0
    assert same["interval_95"] == [0, 0]
    assert not same["excludes_zero"]
    row = paired_bootstrap(hybrid, final)
    assert row["questions"] == len(gold)
    low, high = row["interval_95"]
    assert low <= row["mean_difference"] <= high
    assert row["improved"] + row["worsened"] <= len(gold)
    assert row["excludes_zero"] == (low > 0 or high < 0)
