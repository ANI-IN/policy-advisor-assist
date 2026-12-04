"""MCP contract tests, server in memory: tool names, input schemas and responses.

The tools must return what the HTTP API returns for three synthetic policies, because the
server is a thin client of the API (ADR 0004). The date rule is part of the contract: every
tool that takes a date says which date.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession
from mcp.shared.exceptions import McpError
from mcp.types import CallToolResult, TextContent, TextResourceContents, Tool
from pydantic import AnyUrl

from policy_advisor import mcp_server
from policy_advisor.domain.claim import Claim

Run = Callable[..., Any]

TOOLS = {"get_clauses_in_force", "evaluate_coverage", "search_clauses"}

# (policy, as_of, wording in force, term number), from the seeded synthetic corpus.
POLICIES = [
    ("P-2193", "2026-03-10", "ALD-BAS@v2", 4),  # admission before the 20 March 2026 renewal
    ("P-2101", "2026-10-01", "ALD-BAS@v3", 1),  # first term after portability from Teak
    ("P-2103", "2026-01-15", "ALD-PLS@v2", 3),  # Alder Plus, renewal day
]

GENERIC_DATE_NAMES = {"as_of", "date", "on", "when", "at"}


def _tools(run: Run) -> dict[str, Tool]:
    async def body(session: ClientSession) -> list[Tool]:
        return (await session.list_tools()).tools

    return {tool.name: tool for tool in run(body)}


def _call(run: Run, name: str, arguments: dict[str, Any]) -> CallToolResult:
    async def body(session: ClientSession) -> CallToolResult:
        return await session.call_tool(name, arguments)

    return run(body)


def _json(result: CallToolResult) -> Any:
    assert not result.isError, _text(result)
    assert result.structuredContent is not None
    return result.structuredContent


def _text(result: CallToolResult) -> str:
    return " ".join(block.text for block in result.content if isinstance(block, TextContent))


def claim_for(policy_id: str, admission_date: str) -> dict[str, Any]:
    return {
        "policy_id": policy_id,
        "admission_date": admission_date,
        "days": 3,
        "condition_category": "pneumonia",
        "room_category": "single_private",
        "room_tariff_per_day": 6000,
        "billing_practice": "room_category",
        "line_items": [
            {"kind": "room", "description": "Room, 3 days", "amount": 18000},
            {"kind": "associated_medical_expense", "description": "Doctor fees", "amount": 30000},
            {"kind": "pharmacy_consumables", "description": "Medicines", "amount": 6000},
            {"kind": "diagnostics", "description": "Blood tests", "amount": 4000},
        ],
    }


# Tool names and input schemas -----------------------------------------------------------


@pytest.mark.lab_work("search_clauses")
def test_server_lists_exactly_the_three_tools(in_memory: Run) -> None:
    assert set(_tools(in_memory)) == TOOLS


def test_get_clauses_in_force_schema(in_memory: Run) -> None:
    schema = _tools(in_memory)["get_clauses_in_force"].inputSchema
    assert set(schema["properties"]) == {"policy_id", "as_of"}
    assert schema["required"] == ["policy_id"]
    as_of = schema["properties"]["as_of"]
    assert {"format": "date", "type": "string"} in as_of["anyOf"]


def test_evaluate_coverage_takes_the_api_claim_model(in_memory: Run) -> None:
    schema = _tools(in_memory)["evaluate_coverage"].inputSchema
    assert schema["required"] == ["claim"]
    claim_schema = schema["$defs"]["Claim"]
    expected = Claim.model_json_schema()
    assert set(claim_schema["properties"]) == set(expected["properties"])
    assert set(claim_schema["required"]) == set(expected["required"])


@pytest.mark.lab_work("search_clauses")
def test_search_clauses_schema(in_memory: Run) -> None:
    schema = _tools(in_memory)["search_clauses"].inputSchema
    assert set(schema["properties"]) == {"query", "policy_id", "as_of"}
    assert set(schema["required"]) == {"query", "policy_id", "as_of"}
    assert schema["properties"]["as_of"]["format"] == "date"


def _date_fields(schema: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every property typed as a date, in the schema and its $defs."""
    objects = [schema, *schema.get("$defs", {}).values()]
    for obj in objects:
        for name, prop in obj.get("properties", {}).items():
            options = [prop, *prop.get("anyOf", [])]
            if any(option.get("format") == "date" for option in options):
                yield name, prop


def test_every_tool_that_takes_a_date_says_which_date(in_memory: Run) -> None:
    """Scorecard row MCP: a date parameter named only "as_of" must say it is the admission
    date, and the tool's description must tell the model to pass it."""
    problems = []
    for tool in _tools(in_memory).values():
        for name, prop in _date_fields(tool.inputSchema):
            if name not in GENERIC_DATE_NAMES:
                continue  # the name says which date, such as admission_date
            description = prop.get("description", "").lower()
            if "admission date" not in description:
                problems.append(f"{tool.name}.{name}: description does not name the date")
            if name not in (tool.description or ""):
                problems.append(f"{tool.name}: description never mentions {name}")
    assert not problems, problems


# Responses for three synthetic policies -------------------------------------------------


@pytest.mark.parametrize(("policy_id", "as_of", "wording_id", "term_no"), POLICIES)
def test_get_clauses_in_force_returns_what_the_api_returns(
    in_memory: Run,
    api_get: Callable[..., Any],
    policy_id: str,
    as_of: str,
    wording_id: str,
    term_no: int,
) -> None:
    result = _json(
        _call(in_memory, "get_clauses_in_force", {"policy_id": policy_id, "as_of": as_of})
    )
    assert result["wording_id"] == wording_id
    assert result["term"]["term_no"] == term_no
    assert all(c["clause_id"] and c["version"] for c in result["clauses"])
    assert result == api_get(f"/policies/{policy_id}/clauses", {"as_of": as_of})


def test_as_of_left_out_means_today(in_memory: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_server, "today", lambda: date(2026, 6, 1))
    result = _json(_call(in_memory, "get_clauses_in_force", {"policy_id": "P-2193"}))
    assert result["as_of"] == "2026-06-01"
    assert result["wording_id"] == "ALD-BAS@v3"  # today's term, not the admission's


@pytest.mark.lab_work("search_clauses")
@pytest.mark.parametrize(("policy_id", "as_of", "wording_id", "term_no"), POLICIES)
def test_search_clauses_searches_only_the_version_in_force(
    in_memory: Run, policy_id: str, as_of: str, wording_id: str, term_no: int
) -> None:
    arguments = {"query": "cataract limit", "policy_id": policy_id, "as_of": as_of}
    result = _json(_call(in_memory, "search_clauses", arguments))
    assert result["wording_id"] == wording_id
    assert result["term_no"] == term_no
    assert result["matches"], "no clause matched 'cataract limit'"
    assert "cataract" in result["matches"][0]["title"].lower()
    assert {m["version"] for m in result["matches"]} == {wording_id.split("@")[1]}
    assert all(m["clause_id"] for m in result["matches"])


@pytest.mark.lab_work("search_clauses")
def test_search_clauses_finds_the_march_cataract_limit(in_memory: Run) -> None:
    """The A/B question: for an admission on 10 March 2026 the cap is Rs 45,000 (v2 with
    END-ALD-BAS-2024-02), not today's Rs 50,000 (v3)."""
    arguments = {"query": "cataract limit", "policy_id": "P-2193", "as_of": "2026-03-10"}
    top = _json(_call(in_memory, "search_clauses", arguments))["matches"][0]
    assert top["clause_id"] == "ALD-BAS-5.4"
    assert "45,000" in top["text"]
    assert top["endorsement_id"] == "END-ALD-BAS-2024-02"


@pytest.mark.parametrize(("policy_id", "as_of", "wording_id", "term_no"), POLICIES)
def test_evaluate_coverage_returns_the_engine_decision(
    in_memory: Run, policy_id: str, as_of: str, wording_id: str, term_no: int
) -> None:
    result = _json(_call(in_memory, "evaluate_coverage", {"claim": claim_for(policy_id, as_of)}))
    assert result["policy_id"] == policy_id
    assert result["wording_id"] == wording_id
    assert result["term_no"] == term_no
    assert result["decision_id"]
    assert result["outcome"] in {"covered", "covered_with_limits", "not_covered"}
    assert 0 <= result["payable"] <= result["billed"]
    if result["payable"] < result["billed"]:
        assert result["reasons"], "an amount was deducted without a reason"
    assert all(r["citation"]["clause_id"] and r["citation"]["version"] for r in result["reasons"])


def test_evaluate_coverage_amount_for_the_demo_claim(in_memory: Run) -> None:
    """P-2193, 10 March 2026: room over the Rs 5,000 daily limit, proportionate deduction on
    the associated expenses only, then 5% co-pay (clauses 5.1, 5.3 and 5.5 of ALD-BAS v2)."""
    result = _json(
        _call(in_memory, "evaluate_coverage", {"claim": claim_for("P-2193", "2026-03-10")})
    )
    assert result["outcome"] == "covered_with_limits"
    codes = [r["code"] for r in result["reasons"]]
    assert codes == ["room_rent_limit", "proportionate_deduction", "co_pay"]
    assert [r["citation"]["clause_id"] for r in result["reasons"]] == [
        "ALD-BAS-5.1",
        "ALD-BAS-5.3",
        "ALD-BAS-5.5",
    ]
    assert result["billed"] + sum(r["amount"] for r in result["reasons"]) == result["payable"]


# Errors ---------------------------------------------------------------------------------


def test_api_problems_come_back_as_tool_errors(in_memory: Run, api_problem: Run) -> None:
    """The API's problem reaches the client as a tool error with its status, title and detail.

    The problem for an unknown policy is a 404 until Section 5's guard answers 403 first
    (tests/security/test_entitlement.py covers that case through this tool).
    """
    arguments = {"policy_id": "P-9999", "as_of": "2026-03-10"}
    status, problem = api_problem("/policies/P-9999/clauses", {"as_of": arguments["as_of"]})
    assert status in (403, 404)
    result = _call(in_memory, "get_clauses_in_force", arguments)
    assert result.isError
    assert f"HTTP {status} {problem['title']}: {problem['detail']}" in _text(result)


def test_unreachable_api_says_how_to_start_it(in_memory: Run) -> None:
    mcp_server.use_api(mcp_server.ApiClient("http://127.0.0.1:9", "token", timeout=2))
    result = _call(
        in_memory, "get_clauses_in_force", {"policy_id": "P-2193", "as_of": "2026-03-10"}
    )
    assert result.isError
    assert "make serve" in _text(result)


def test_invalid_claim_is_rejected_before_the_api(in_memory: Run) -> None:
    claim = claim_for("P-2193", "2026-03-10") | {"days": 0}
    result = _call(in_memory, "evaluate_coverage", {"claim": claim})
    assert result.isError


# The wording resource -------------------------------------------------------------------


@pytest.mark.lab_work("wording resource")
def test_wording_resource_template_is_listed(in_memory: Run) -> None:
    async def body(session: ClientSession) -> list[str]:
        return [t.uriTemplate for t in (await session.list_resource_templates()).resourceTemplates]

    assert in_memory(body) == ["wording://{insurer}/{plan}/{version}"]


@pytest.mark.lab_work("wording resource")
def test_wording_resource_returns_the_full_wording(in_memory: Run) -> None:
    async def body(session: ClientSession) -> str:
        result = await session.read_resource(AnyUrl("wording://ALD/ALD-BAS/v2"))
        return next(c.text for c in result.contents if isinstance(c, TextResourceContents))

    text = in_memory(body)
    document = json.loads(Path("corpus/out/wordings/ALD-BAS_v2.json").read_text(encoding="utf-8"))
    assert text.startswith("# Alder Health (synthetic)")
    for clause in document["clauses"]:
        assert f"### {clause['clause_id']} " in text
        assert clause["text"] in text


@pytest.mark.lab_work("wording resource")
@pytest.mark.parametrize(
    "uri", ["wording://ALD/ALD-BAS/v9", "wording://TEK/ALD-BAS/v2", "wording://ALD/ALD-BAS/..%2Fx"]
)
def test_unknown_or_malformed_wording_is_an_error(in_memory: Run, uri: str) -> None:
    async def body(session: ClientSession) -> str:
        try:
            await session.read_resource(AnyUrl(uri))
        except McpError as error:
            return error.error.message
        return "no error"

    assert re.search(r"wording|belongs", in_memory(body))


# ADR 0004 -------------------------------------------------------------------------------


def test_server_never_imports_the_store() -> None:
    """The MCP server reaches data only through the HTTP API (ADR 0004)."""
    source = Path(mcp_server.__file__).read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    forbidden = {m for m in imported if m.startswith(("policy_advisor.store", "sqlalchemy"))}
    assert not forbidden, forbidden
