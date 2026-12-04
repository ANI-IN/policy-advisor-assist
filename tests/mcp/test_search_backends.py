"""search_clauses behind the same tool: hybrid search when the API has it, keywords otherwise.

From the end of section 3 the API has ``POST /advisor/search`` (the advisor extension) and the
tool calls it. Before that the route is absent, the API answers 404, and the tool ranks the
resolved clauses by keywords. Either way the tool returns the same shape, so Claude Code and
the Python client never change (ADR 0004).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.types import CallToolResult

from policy_advisor import mcp_server

Run = Callable[..., Any]

ARGUMENTS = {"query": "cataract limit", "policy_id": "P-2193", "as_of": "2026-03-10"}
SHAPE = {"policy_id", "as_of", "wording_id", "version", "term_no", "search", "matches"}
MATCH_SHAPE = {"clause_id", "version", "endorsement_id", "kind", "title", "text", "score"}

pytestmark = pytest.mark.lab_work("search_clauses")


def search(run: Run, arguments: dict[str, Any] = ARGUMENTS) -> dict[str, Any]:
    async def body(session: ClientSession) -> CallToolResult:
        return await session.call_tool("search_clauses", arguments)

    result = run(body)
    assert not result.isError, result.content
    assert result.structuredContent is not None
    return result.structuredContent


def has_advisor_search(app: FastAPI) -> bool:
    return "/advisor/search" in app.openapi()["paths"]


def test_without_the_advisor_the_tool_ranks_by_keywords(in_memory_core: Run) -> None:
    result = search(in_memory_core)
    assert set(result) == SHAPE
    assert result["search"] == "keyword"
    assert result["wording_id"] == "ALD-BAS@v2"
    assert result["term_no"] == 4
    top = result["matches"][0]
    assert set(top) == MATCH_SHAPE
    assert top["clause_id"] == "ALD-BAS-5.4"
    assert "45,000" in top["text"]
    assert {m["version"] for m in result["matches"]} == {"v2"}


def test_with_the_advisor_the_tool_returns_its_hybrid_ranking(
    api_app: FastAPI, in_memory: Run, api_post: Callable[[str, dict[str, Any]], Any]
) -> None:
    if not has_advisor_search(api_app):
        pytest.skip("no advisor extension in this tree (section 3 adds it)")
    result = search(in_memory)
    assert set(result) == SHAPE
    assert result["search"] == "hybrid"
    assert result["wording_id"] == "ALD-BAS@v2"
    assert result["term_no"] == 4
    expected = api_post("/advisor/search", {**ARGUMENTS, "k": 5})
    assert [m["clause_id"] for m in result["matches"]] == [
        r["clause_id"] or r["citations"][0]["clause_id"] for r in expected["results"]
    ]
    assert all(set(m) == MATCH_SHAPE for m in result["matches"])
    assert {m["version"] for m in result["matches"]} == {"v2"}
    assert all(m["clause_id"] and m["text"] for m in result["matches"])


def test_the_core_api_has_no_advisor_route(core_app: FastAPI) -> None:
    """The fallback test above really exercises the 404 path."""
    assert not has_advisor_search(core_app)


@pytest.mark.parametrize(
    ("status", "problem_type", "missing"),
    [
        (404, "https://acceler.example/problems/not-found", True),  # no such route
        (404, None, True),  # a plain 404 from a proxy or another server
        (404, "https://acceler.example/problems/policy-not-found", False),
        (404, "https://acceler.example/problems/plan-not-found", False),
        (403, "https://acceler.example/problems/forbidden", False),
        (422, "https://acceler.example/problems/validation-error", False),
    ],
)
def test_only_a_missing_route_falls_back(
    status: int, problem_type: str | None, missing: bool
) -> None:
    error = mcp_server.ApiError("problem", status, problem_type)
    assert mcp_server._route_missing(error) is missing


def test_entitlement_errors_still_reach_the_model(in_memory: Run, api_problem: Run) -> None:
    """A policy problem (403 with Section 5's guard, 404 before it) is a tool error with the
    API's status, not a fallback to keyword ranking."""

    async def body(session: ClientSession) -> CallToolResult:
        return await session.call_tool("search_clauses", {**ARGUMENTS, "policy_id": "P-9999"})

    status, problem = api_problem("/policies/P-9999/clauses", {"as_of": ARGUMENTS["as_of"]})
    result = in_memory(body)
    assert result.isError
    assert f"HTTP {status} {problem['title']}" in str(result.content)
