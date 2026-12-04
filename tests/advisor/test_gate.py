"""The release gate: PASS, REVIEW, BLOCK."""

from __future__ import annotations

import tomllib
from pathlib import Path

from policy_advisor.advisor.gate import release_gate

RULES = {
    "recall@5": {"review_below": 0.95, "block_below": 0.9},
    "invalid_citations": {"block_above": 0},
}


def test_verdicts() -> None:
    assert release_gate({"recall@5": 0.96, "invalid_citations": 0}, RULES)[0] == "PASS"
    assert release_gate({"recall@5": 0.92, "invalid_citations": 0}, RULES)[0] == "REVIEW"
    assert release_gate({"recall@5": 0.96, "invalid_citations": 1}, RULES)[0] == "BLOCK"
    assert release_gate({"recall@5": 0.8, "invalid_citations": 0}, RULES)[0] == "BLOCK"


def test_an_unmeasured_metric_never_passes() -> None:
    verdict, checks = release_gate({"recall@5": None, "invalid_citations": 0}, RULES)
    assert verdict == "NEEDS_KEY"
    assert checks[0].verdict == "NEEDS_KEY"


def test_the_committed_thresholds_parse() -> None:
    thresholds = tomllib.loads(Path("evals/thresholds.toml").read_text(encoding="utf-8"))
    assert set(thresholds) == {"retrieval", "version_filter", "faithfulness"}
    assert thresholds["version_filter"]["invalid_citations"] == {"block_above": 0}
