"""MCP server for policy-advisor-assist, over stdio.

Claude Code starts it from ``.mcp.json``; ``scripts/mcp_client.py`` starts it the same way.
Run it by hand with ``uv run python -m policy_advisor.mcp_server``.

Every tool calls the service's HTTP API at ``PA_API_BASE_URL`` with a caller token, never the
database (ADR 0004), so validation and entitlement live in one place. Start the API first
(``make serve``). The token is ``PA_MCP_TOKEN`` when set; otherwise the server looks up the
synthetic caller ``PA_MCP_CALLER_ID`` (default ``advisor-01``) in ``corpus/out/callers.json``.
That caller is entitled to a fixed set of policies, which is what scopes the token.

A stdio server owns stdout: the client reads it as a stream of JSON-RPC messages. Anything
else written there, a log line or a stray ``print()``, is a malformed message. Logs go to
stderr.
"""

from __future__ import annotations

import inspect
import json
import logging
import sys
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path
from typing import Annotated, Any

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from policy_advisor.domain.claim import Claim
from policy_advisor.logging import configure_logging
from policy_advisor.settings import get_settings

logger = logging.getLogger("policy_advisor.mcp_server")

SERVER_NAME = "policy-advisor"


class McpSettings(BaseSettings):
    """Settings for this server only (prefix ``PA_MCP_``). The API URL is ``PA_API_BASE_URL``."""

    model_config = SettingsConfigDict(env_prefix="PA_MCP_", env_file=".env", extra="ignore")

    token: SecretStr | None = None
    caller_id: str = "advisor-01"
    timeout_seconds: float = 15.0
    wordings_dir: Path = Path("corpus/out/wordings")


class ApiError(ToolError):
    """An API problem response, as a tool error that also keeps the status and problem type."""

    def __init__(self, message: str, status: int, problem_type: str | None) -> None:
        super().__init__(message)
        self.status = status
        self.problem_type = problem_type


class ApiClient:
    """A thin async client of the HTTP API. Problems come back as readable tool errors."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._token = token
        self._timeout = timeout
        self._transport = transport

    async def get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        return await self._request("GET", path, params=params)

    async def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", path, json=body)

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                response = await client.request(method, path, **kwargs)
        except httpx.TransportError as error:
            raise ToolError(
                f"The policy-advisor API is not reachable at {self.base_url} ({error}). "
                "Start it with make serve, or set PA_API_BASE_URL."
            ) from error
        if response.status_code >= 400:
            raise ApiError(_problem_text(response), response.status_code, _problem_type(response))
        return response.json()


def _problem_type(response: httpx.Response) -> str | None:
    try:
        problem = response.json()
    except ValueError:
        return None
    return problem.get("type") if isinstance(problem, dict) else None


def _problem_text(response: httpx.Response) -> str:
    """One line from an RFC 9457 problem body, falling back to the raw status."""
    try:
        problem = response.json()
    except ValueError:
        return f"HTTP {response.status_code} from the API"
    title = problem.get("title", "Error")
    detail = problem.get("detail", "")
    return f"HTTP {response.status_code} {title}: {detail}".strip()


def caller_token(settings: McpSettings, callers_path: Path) -> str:
    """``PA_MCP_TOKEN`` if set, else the synthetic token of ``PA_MCP_CALLER_ID``."""
    if settings.token is not None:
        return settings.token.get_secret_value()
    if not callers_path.exists():
        raise ToolError(
            f"No caller token: set PA_MCP_TOKEN, or run from the repository root so "
            f"{callers_path} can be read."
        )
    callers = json.loads(callers_path.read_text(encoding="utf-8"))["callers"]
    for caller in callers:
        if caller["caller_id"] == settings.caller_id:
            return caller["token"]
    raise ToolError(f"Caller {settings.caller_id!r} is not in {callers_path}.")


_api: ApiClient | None = None


def use_api(client: ApiClient | None) -> None:
    """Point the tools at a different API client (tests do this); ``None`` resets."""
    global _api
    _api = client


def api() -> ApiClient:
    global _api
    if _api is None:
        settings = McpSettings()
        core = get_settings()
        _api = ApiClient(
            core.api_base_url,
            caller_token(settings, core.callers_path),
            timeout=settings.timeout_seconds,
        )
    return _api


def today() -> date:
    return date.today()


mcp = FastMCP(
    SERVER_NAME,
    instructions=(
        "Tools over the policy-advisor-assist API for synthetic health insurance policies. "
        "Clauses depend on the date: pass the admission date as as_of. Amounts come only from "
        "evaluate_coverage. Cite clause_id and version for every clause you rely on."
    ),
)


def tool[F: Callable[..., Awaitable[Any]]](function: F) -> F:
    """Register ``function`` as a tool. Its docstring, without the source indentation, is the
    description the model reads."""
    mcp.tool(description=inspect.cleandoc(function.__doc__ or ""))(function)
    return function


@tool
async def get_clauses_in_force(
    policy_id: Annotated[str, Field(description="Policy id, such as P-2193.")],
    as_of: Annotated[
        date | None,
        Field(
            description=(
                "The admission date for a claim, or the date the question is about, as "
                "YYYY-MM-DD. It decides which policy term and wording version apply. Leave it "
                "out only for questions about today."
            )
        ),
    ] = None,
) -> dict[str, Any]:
    """Clauses in force for a policy on a date, with the wording version, the policy term and
    the endorsements applied.

    Pass the admission date as as_of, because the wording depends on the policy term that
    contains it: each term follows the wording version in force when the term started, so an
    admission last March can fall under an older version than today's. Without as_of the
    server uses today's date, which is right only for questions about today.

    Every clause carries clause_id and version; cite both. For whether a claim is covered and
    how much is payable, call evaluate_coverage instead.
    """
    day = as_of or today()
    return await api().get(f"/policies/{policy_id}/clauses", params={"as_of": day.isoformat()})


@tool
async def evaluate_coverage(
    claim: Annotated[
        Claim,
        Field(
            description=(
                "The hospitalisation claim. admission_date is the date the patient was "
                "admitted (YYYY-MM-DD); amounts are whole rupees; each line item has a kind."
            )
        ),
    ],
) -> dict[str, Any]:
    """Decide whether a hospitalisation claim is covered and how much is payable, in rupees.

    The rules engine applies the wording in force for the policy term that contains the
    claim's admission_date. Returns the outcome (covered, covered_with_limits, not_covered or
    insufficient_information), billed, payable and reasons; every reason cites a clause_id and
    version. This is the only source for amounts: never work out a payable amount from clause
    text. Each call writes an audit record and returns its decision_id.
    """
    return await api().post("/coverage/evaluate", claim.model_dump(mode="json"))


# Section 2 lab: search_clauses.
# Add a tool search_clauses(query, policy_id, as_of) that returns the clauses in force for the
# policy on as_of that best match the query, best match first, each with clause_id, version,
# title and text. Keyword matching over GET /policies/{policy_id}/clauses is enough for now;
# Section 3 puts hybrid search behind the same tool. as_of is required, and its description says
# which date it is. tests/mcp/test_server_contract.py says what the tool must return.


# Section 2 lab: the wording resource.
# Add a resource template wording://{insurer}/{plan}/{version} (mime type text/markdown) that
# returns one published wording, rendered with render_wording below. v1 has no read route for a
# wording, so read corpus/out/wordings/{plan}_{version}.json (McpSettings().wordings_dir);
# GET /wordings/{plan_code}/{version} is specified in openapi/v2.yaml for later. Unknown or
# malformed codes raise ResourceError with a message that says what is available.


def render_wording(document: dict[str, Any]) -> str:
    """Markdown for people and models: header, clauses in order, then endorsements."""
    lines = [
        f"# {document['insurer_name']}: {document['plan_name']} ({document['version']})",
        "",
        f"Plan {document['plan_code']}, effective from {document['effective_from']}"
        + (f" to {document['effective_to']}" if document.get("effective_to") else "")
        + ".",
    ]
    notice = document.get("_synthetic")
    if notice:
        lines += ["", f"_{notice}_"]
    lines += ["", "## Clauses", ""]
    for clause in document["clauses"]:
        lines.append(f"### {clause['clause_id']} {clause['title']} ({clause['kind']})")
        lines += ["", clause["text"], ""]
    endorsements = document.get("endorsements") or []
    if endorsements:
        lines += ["## Endorsements", ""]
        for endorsement in endorsements:
            lines.append(
                f"### {endorsement['endorsement_id']} {endorsement['title']} "
                f"(effective {endorsement['effective_from']}, {endorsement['operation']} "
                f"{endorsement['target_clause_id']})"
            )
            lines += ["", endorsement["text"], ""]
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    settings = get_settings()
    logging.getLogger().handlers.clear()
    configure_logging(settings.log_level, stream=sys.stdout)
    logger.info("policy-advisor MCP server starting", extra={"api_base_url": settings.api_base_url})
    mcp.run()


if __name__ == "__main__":
    main()
