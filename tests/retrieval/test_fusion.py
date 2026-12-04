"""Reciprocal rank fusion, notebook step 2.3."""

from __future__ import annotations

import pytest

from policy_advisor.retrieval.fusion import reciprocal_rank_fusion


def test_the_deck_example_with_k_60() -> None:
    # Deck slide "Reciprocal rank fusion, worked on four chunks".
    dense = ["c1", "c2", "c3"]
    bm25 = ["c3", "c4", "x", "y", "c2"]
    fused = dict(reciprocal_rank_fusion([dense, bm25], k=60))
    order = [c for c, _ in reciprocal_rank_fusion([dense, bm25], k=60)]
    assert order[:4] == ["c3", "c2", "c1", "c4"]
    assert round(fused["c3"] * 1000, 1) == 32.3
    assert round(fused["c2"] * 1000, 1) == 31.5
    assert round(fused["c1"] * 1000, 1) == 16.4
    assert round(fused["c4"] * 1000, 1) == 16.1


def test_score_is_the_sum_of_one_over_k_plus_rank() -> None:
    fused = dict(reciprocal_rank_fusion([["a", "b"], ["b"]], k=10))
    assert fused["a"] == pytest.approx(1 / 11)
    assert fused["b"] == pytest.approx(1 / 12 + 1 / 11)


def test_agreement_beats_a_single_first_place() -> None:
    order = [c for c, _ in reciprocal_rank_fusion([["solo", "both"], ["both"]], k=60)]
    assert order[0] == "both"


def test_ties_break_by_best_rank_then_id() -> None:
    first = reciprocal_rank_fusion([["a", "b"], ["b", "a"]], k=60)
    second = reciprocal_rank_fusion([["b", "a"], ["a", "b"]], k=60)
    assert [c for c, _ in first] == [c for c, _ in second] == ["a", "b"]


def test_a_repeated_item_counts_once_per_list() -> None:
    fused = dict(reciprocal_rank_fusion([["a", "a", "b"]], k=60))
    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["b"] == pytest.approx(1 / 63)


def test_empty_lists() -> None:
    assert reciprocal_rank_fusion([[], []]) == []
