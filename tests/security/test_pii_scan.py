"""make pii-scan: clean on this tree; and it catches redaction that runs too late."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

from fastapi.testclient import TestClient

from policy_advisor.security.controls import AdvisorControls
from policy_advisor.security.pii_scan import (
    advisor_for,
    advisor_turn,
    claims_with_identifiers,
    format_report,
    run_scan,
)
from policy_advisor.security.redaction import find_pii
from tests.security.conftest import SECURITY


def test_pii_scan_is_clean(tmp_path: Path) -> None:
    report = run_scan(tmp_path)
    assert report.claims_sent == len(claims_with_identifiers()) > 0
    assert report.advisor_turns == report.claims_sent
    assert report.total == 0, format_report(report)


def test_redaction_after_the_model_leaves_identifiers_in_the_trace(
    make_client: Callable[[Sequence[str] | None], TestClient],
    callers: list[dict[str, object]],
) -> None:
    """What the no-redaction demo shows: the output is clean, the trace is not."""
    client = make_client([SECURITY])
    client.app.state.advisor_controls = AdvisorControls(redact_inputs=False)  # type: ignore[attr-defined]
    item = claims_with_identifiers()[0]
    claim = item["claim"]
    question = f"Customer note: {claim['notes']} Is this claim covered?"
    turn = advisor_turn(
        client.app, item["claim_id"], claim, question, advisor_for(claim["policy_id"], callers)
    )
    assert find_pii(json.dumps(turn["input"]))
    assert not find_pii(turn["output"]["answer"])
