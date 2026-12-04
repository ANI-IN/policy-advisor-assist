from __future__ import annotations

import pytest

from evals.breakdowns import query_type, recall_by_k, rrf_verdict


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("What does Excl15 say in Alder Basic?", "identifier"),
        ("What does clause 5.2 cover?", "identifier"),
        ("Quote ALD-BAS-3.2 for me", "identifier"),
        ("Is ICU covered in full under Alder Basic?", "abbreviation"),
        ("Are IVF costs covered under Alder Plus?", "abbreviation"),
        ("Is maternity covered under Teak Family Floater?", "paraphrase"),
        ("I want to know about my waiting periods", "paraphrase"),
    ],
)
def test_query_type_rule(text: str, expected: str) -> None:
    assert query_type(text) == expected


def test_recall_by_k_pivots_one_row_per_filter() -> None:
    rows = [
        {"filter": "post", "k": 1, "recall": 0.3, "citation_validity": 1.0},
        {"filter": "post", "k": 3, "recall": 0.6, "citation_validity": 1.0},
        {"filter": "pre", "k": 1, "recall": 1.0, "citation_validity": 1.0},
    ]
    assert recall_by_k(rows) == [
        {"filter": "post", "recall@1": 0.3, "recall@3": 0.6},
        {"filter": "pre", "recall@1": 1.0},
    ]


def test_rrf_verdict_compares_with_the_better_single_method() -> None:
    def row(config: str, recall: float, mrr: float) -> dict[str, object]:
        return {"query_type": "t", "config": config, "questions": 2, "recall@5": recall, "mrr": mrr}

    verdict = rrf_verdict([row("dense", 0.5, 0.9), row("bm25", 1.0, 0.4), row("hybrid", 1.0, 0.8)])
    assert verdict == [
        {
            "query_type": "t",
            "questions": 2,
            "rrf_mrr_minus_best_single": -0.1,
            "rrf_recall@5_minus_best_single": 0.0,
            "rrf_helps": False,
        }
    ]
