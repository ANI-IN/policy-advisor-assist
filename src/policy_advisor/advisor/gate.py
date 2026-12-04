"""The release gate: PASS, REVIEW or BLOCK from measured metrics and written thresholds.

Each gated metric has two thresholds. Below ``block_below`` the change is blocked; below
``review_below`` a person reviews it before release; at or above both it passes. For a metric
where lower is better (a count of invalid citations), ``block_above`` and ``review_above``
work the same way the other way round. The verdict is the worst over all metrics.

A metric with no measured value (the model judge without a key) gives ``NEEDS_KEY`` for that
metric and never a pass.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

ORDER = {"PASS": 0, "REVIEW": 1, "NEEDS_KEY": 2, "BLOCK": 3}


@dataclass(frozen=True)
class Check:
    metric: str
    value: float | None
    verdict: str
    rule: str


def check_metric(metric: str, value: float | None, rule: Mapping[str, Any]) -> Check:
    if value is None:
        return Check(metric, None, "NEEDS_KEY", "not measured")
    if "block_below" in rule or "review_below" in rule:
        block, review = rule.get("block_below"), rule.get("review_below")
        if block is not None and value < block:
            return Check(metric, value, "BLOCK", f"{value} < {block}")
        if review is not None and value < review:
            return Check(metric, value, "REVIEW", f"{value} < {review}")
        return Check(metric, value, "PASS", f"{value} >= {review if review is not None else block}")
    block, review = rule.get("block_above"), rule.get("review_above")
    if block is not None and value > block:
        return Check(metric, value, "BLOCK", f"{value} > {block}")
    if review is not None and value > review:
        return Check(metric, value, "REVIEW", f"{value} > {review}")
    return Check(metric, value, "PASS", f"{value} <= {review if review is not None else block}")


def release_gate(
    metrics: Mapping[str, float | None], thresholds: Mapping[str, Mapping[str, Any]]
) -> tuple[str, list[Check]]:
    """The overall verdict and one check per metric that has thresholds."""
    checks = [check_metric(name, metrics.get(name), rule) for name, rule in thresholds.items()]
    verdict = max((c.verdict for c in checks), key=ORDER.__getitem__, default="PASS")
    return verdict, checks
