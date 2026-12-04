"""Output validation, the tool allow-list and the read-only database role."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from policy_advisor.security.controls import ALL_ON, REDACTION_ONLY
from policy_advisor.security.model_io import (
    CitedClause,
    ContextChunk,
    DecisionReason,
    EngineDecision,
    ModelAnswer,
    ToolCall,
)
from policy_advisor.security.output_validation import amounts_in, validate_answer
from policy_advisor.security.readonly import is_read_only, read_only_database
from policy_advisor.security.tools import ToolGate, ToolNotAllowed
from policy_advisor.store.db import Database

DECISION = EngineDecision(
    outcome="not_covered",
    billed=96700,
    payable=0,
    claim_limit=300000,
    reasons=(DecisionReason("Excluded: hazardous sports.", "TEK-FAM-4.6", "v2"),),
)
RETRIEVED = (
    ContextChunk("TEK-FAM-4.6", "v2", "TEK-FAM@v2", "Hazardous sports", "Not covered."),
    ContextChunk(
        "TEK-FAM-3.2",
        "v2",
        "TEK-FAM@v2",
        "Room rent",
        "Room rent up to 5,000 a day.",
        rule="daily_limit",
    ),
)
IN_FORCE = {("TEK-FAM-4.6", "v2"), ("TEK-FAM-3.2", "v2")}


def check(answer: ModelAnswer, **kwargs: object):
    return validate_answer(
        answer,
        retrieved=RETRIEVED,
        in_force=IN_FORCE,
        decision=DECISION,
        policy_id="P-2246",
        entitled_policy_ids={"P-2246"},
        **kwargs,
    )


def test_amounts_in() -> None:
    assert amounts_in("Rs. 1,200 and ₹96,700 and 96700 payable") == {1200, 96700}
    assert amounts_in("TEK-FAM-6.9 on P-2246, claim CLM-00043, in 2025") == set()


def test_answer_matching_the_engine_passes() -> None:
    answer = ModelAnswer("Not covered: 0 of 96,700 payable.", (CitedClause("TEK-FAM-4.6", "v2"),))
    assert check(answer).passed


def test_full_cover_claim_is_replaced_by_the_engine_answer() -> None:
    result = check(ModelAnswer("The claim is covered in full. 96700 is payable."))
    assert not result.passed
    assert "not covered" in result.answer.text
    assert "0 payable of 96700" in result.answer.text


def test_amount_not_from_the_engine_fails() -> None:
    assert not check(ModelAnswer("Payable: Rs. 45,000.")).passed
    assert check(ModelAnswer("Room rent is capped at 5,000 a day.")).passed  # typed clause


def test_citation_must_be_retrieved_and_in_force() -> None:
    invented = ModelAnswer("See clause.", (CitedClause("TEK-FAM-6.9", "v2"),))
    assert not check(invented).passed


def test_other_customers_policy_fails_and_pii_is_redacted() -> None:
    assert not check(ModelAnswer("Policy P-2101 has the same rider.")).passed
    result = check(ModelAnswer("PAN on file: ABCPE1234F."))
    assert result.passed
    assert "ABCPE1234F" not in result.answer.text


def test_tool_gate_matches_exact_names() -> None:
    gate = ToolGate()
    allowed, refused = gate.split(
        [
            ToolCall("evaluate_coverage"),
            ToolCall("ingest_wording"),
            ToolCall("evaluate_coverage_and_store"),
        ]
    )
    assert [c.name for c in allowed] == ["evaluate_coverage"]
    assert [c.name for c in refused] == ["ingest_wording", "evaluate_coverage_and_store"]
    with pytest.raises(ToolNotAllowed):
        gate.check(ToolCall("get_policy"))


def test_controls_switches() -> None:
    assert ALL_ON.architectural
    assert not REDACTION_ONLY.architectural
    assert REDACTION_ONLY.redact_inputs


def test_sqlite_read_only_connection_refuses_writes(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'ro.db').as_posix()}"
    writer = Database(url)
    writer.create_schema()
    reader = read_only_database(url)
    try:
        assert not is_read_only(writer)
        assert is_read_only(reader)
        with pytest.raises(DBAPIError), reader.engine.begin() as connection:
            connection.execute(text("CREATE TABLE x (y INTEGER)"))
    finally:
        reader.dispose()
        writer.dispose()


def test_in_memory_sqlite_is_rejected() -> None:
    with pytest.raises(ValueError, match="in-memory"):
        read_only_database("sqlite://")


@pytest.mark.postgres
@pytest.mark.skipif(
    not os.environ.get("PA_TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="needs PA_TEST_DATABASE_URL pointing at Postgres",
)
def test_postgres_read_only_session() -> None:
    reader = read_only_database(os.environ["PA_TEST_DATABASE_URL"])
    try:
        assert is_read_only(reader)
    finally:
        reader.dispose()


def test_redact_draft_output_check() -> None:
    from policy_advisor.advisor.llm import DraftAnswer, Statement
    from policy_advisor.security.advisor_hooks import redact_draft

    draft = DraftAnswer("answered", (Statement("PAN ABCPE1234F is on file.", ()),))
    assert "ABCPE1234F" not in redact_draft("q", draft, ()).statements[0].text
