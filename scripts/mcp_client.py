"""Python MCP client for policy-advisor-assist: start the server over stdio, list, call.

    uv run python scripts/mcp_client.py            # list tools, call each one, read a wording
    uv run python scripts/mcp_client.py --list     # tools and resource templates only
    uv run python scripts/mcp_client.py --call get_clauses_in_force \\
        --args '{"policy_id": "P-2193", "as_of": "2026-03-10"}'
    uv run python scripts/mcp_client.py --read wording://ALD/ALD-BAS/v2
    uv run python scripts/mcp_client.py --raw      # show every line the server writes to stdout

The server's tools call the HTTP API, so start it first (make serve). The client starts the
server itself, as Claude Code does from .mcp.json, with the same environment as this process.

The client is strict about the protocol: if the server writes anything to stdout that is not a
JSON-RPC message, the run fails and prints the offending line. The SDK alone would only log a
parse error and carry on. --raw needs no SDK session and shows the stream line by line, which
is the quickest way to see such a line when the MCP inspector is not at hand.

Day 2's agent and scripts/e2e.py reuse ``connect`` and ``call_json``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult, JSONRPCMessage, TextContent, TextResourceContents
from pydantic import AnyUrl, ValidationError

EXPECTED_TOOLS = ("get_clauses_in_force", "search_clauses", "evaluate_coverage")
EXPECTED_TEMPLATE = "wording://{insurer}/{plan}/{version}"

# One synthetic question used throughout Section 2: policy P-2193 renewed on 20 March 2026, so an
# admission on 10 March 2026 falls in the earlier term and its wording version.
DEMO_POLICY = "P-2193"
DEMO_DATE = "2026-03-10"
DEMO_CLAIM: dict[str, Any] = {
    "policy_id": DEMO_POLICY,
    "admission_date": DEMO_DATE,
    "days": 4,
    "condition_category": "pneumonia",
    "room_category": "single_private",
    "room_tariff_per_day": 6000,
    "billing_practice": "room_category",
    "line_items": [
        {"kind": "room", "description": "Room, 4 days", "amount": 24000},
        {"kind": "associated_medical_expense", "description": "Doctor fees", "amount": 40000},
        {"kind": "pharmacy_consumables", "description": "Medicines", "amount": 8000},
        {"kind": "diagnostics", "description": "Chest X-ray and blood tests", "amount": 6000},
    ],
}
DEMO_CALLS: dict[str, dict[str, Any]] = {
    "get_clauses_in_force": {"policy_id": DEMO_POLICY, "as_of": DEMO_DATE},
    "search_clauses": {"query": "cataract limit", "policy_id": DEMO_POLICY, "as_of": DEMO_DATE},
    "evaluate_coverage": {"claim": DEMO_CLAIM},
}
DEMO_RESOURCE = "wording://ALD/ALD-BAS/v2"


class ProtocolNoise(RuntimeError):
    """The server wrote something to stdout that is not a JSON-RPC message."""


def describe(error: Exception) -> str:
    """The offending stdout line, taken from the SDK's parse error when it carries it."""
    if isinstance(error, ValidationError):
        for detail in error.errors():
            value = detail.get("input")
            if value is not None:
                text = value if isinstance(value, str) else json.dumps(value, default=str)
                return text[:300]
    return str(error)[:300]


def server_parameters(env: dict[str, str] | None = None) -> StdioServerParameters:
    """How to start the server: this interpreter, the package module, this environment."""
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "policy_advisor.mcp_server"],
        env={**os.environ, **(env or {})},
        cwd=os.getcwd(),
    )


@dataclass
class Connection:
    session: ClientSession
    noise: list[Exception] = field(default_factory=list)

    def check(self) -> None:
        if self.noise:
            raise ProtocolNoise(
                f"the server wrote {len(self.noise)} line(s) to stdout that are not JSON-RPC; "
                f"first: {describe(self.noise[0])}"
            )


@asynccontextmanager
async def connect(
    params: StdioServerParameters | None = None, *, timeout: float = 30.0
) -> AsyncIterator[Connection]:
    """An initialised session with the server over stdio. ``check()`` raises on stdout noise."""
    noise: list[Exception] = []

    async def on_message(message: Any) -> None:
        if isinstance(message, Exception):
            noise.append(message)

    async with (
        stdio_client(params or server_parameters()) as (read, write),
        ClientSession(
            read,
            write,
            read_timeout_seconds=timedelta(seconds=timeout),
            message_handler=on_message,
        ) as session,
    ):
        await session.initialize()
        connection = Connection(session, noise)
        connection.check()
        yield connection


def result_json(result: CallToolResult) -> Any:
    """The tool's structured result, or its first text block parsed as JSON when possible."""
    if result.structuredContent is not None:
        return result.structuredContent.get("result", result.structuredContent)
    for block in result.content:
        if isinstance(block, TextContent):
            try:
                return json.loads(block.text)
            except ValueError:
                return block.text
    return None


async def call_json(connection: Connection, name: str, arguments: dict[str, Any]) -> Any:
    """Call a tool; raise with the server's message if the tool reports an error."""
    result = await connection.session.call_tool(name, arguments)
    connection.check()
    if result.isError:
        text = " ".join(b.text for b in result.content if isinstance(b, TextContent))
        raise RuntimeError(f"{name} failed: {text}")
    return result_json(result)


def summarise(name: str, value: Any) -> str:
    if name == "get_clauses_in_force":
        return (
            f"{value['policy_id']} on {value['as_of']}: wording {value['wording_id']}, term "
            f"{value['term']['term_no']} from {value['term']['start']}, "
            f"{len(value['clauses'])} clauses, endorsements {value['endorsements_applied']}"
        )
    if name == "search_clauses":
        top = value["matches"][:3]
        found = "; ".join(f"{m['clause_id']} {m['title']} ({m['version']})" for m in top)
        return f"{value['wording_id']} for {value['policy_id']} on {value['as_of']}: {found}"
    if name == "evaluate_coverage":
        return (
            f"{value['outcome']}: billed Rs {value['billed']}, payable Rs {value['payable']}, "
            f"{len(value['reasons'])} cited reasons, decision {value['decision_id']}"
        )
    return json.dumps(value, default=str)[:300]


async def demo(connection: Connection) -> int:
    session = connection.session
    tools = (await session.list_tools()).tools
    templates = (await session.list_resource_templates()).resourceTemplates
    connection.check()
    print(f"server tools ({len(tools)}):")
    for tool in tools:
        first_line = (tool.description or "").strip().splitlines()[0] if tool.description else ""
        print(f"  {tool.name}: {first_line}")
    print("resource templates:", ", ".join(t.uriTemplate for t in templates) or "none")
    names = {tool.name for tool in tools}
    failures = [f"missing tool {name}" for name in EXPECTED_TOOLS if name not in names]
    if EXPECTED_TEMPLATE not in {t.uriTemplate for t in templates}:
        failures.append(f"missing resource {EXPECTED_TEMPLATE}")
    for name in EXPECTED_TOOLS:
        if name not in names:
            continue
        try:
            value = await call_json(connection, name, DEMO_CALLS[name])
        except (RuntimeError, KeyError, TypeError) as error:
            failures.append(f"{name}: {error}")
            continue
        print(f"call {name}: {summarise(name, value)}")
    if EXPECTED_TEMPLATE in {t.uriTemplate for t in templates}:
        contents = (await session.read_resource(AnyUrl(DEMO_RESOURCE))).contents
        connection.check()
        text = next((c.text for c in contents if isinstance(c, TextResourceContents)), "")
        print(
            f"read {DEMO_RESOURCE}: {text.splitlines()[0] if text else 'empty'} ({len(text)} chars)"
        )
    if failures:
        print("FAILED: " + "; ".join(failures), file=sys.stderr)
        return 1
    print("OK: every tool listed and called over stdio")
    return 0


async def run(args: argparse.Namespace) -> int:
    async with connect(timeout=args.timeout) as connection:
        session = connection.session
        if args.list:
            for tool in (await session.list_tools()).tools:
                print(f"{tool.name}\n  {tool.description}\n  input: {json.dumps(tool.inputSchema)}")
            for template in (await session.list_resource_templates()).resourceTemplates:
                print(f"{template.uriTemplate}\n  {template.description}")
            connection.check()
            return 0
        if args.call:
            value = await call_json(connection, args.call, json.loads(args.args))
            print(json.dumps(value, indent=2, ensure_ascii=False, default=str))
            return 0
        if args.read:
            contents = (await session.read_resource(AnyUrl(args.read))).contents
            connection.check()
            for item in contents:
                print(item.text if isinstance(item, TextResourceContents) else item)
            return 0
        return await demo(connection)


def raw(timeout: float) -> int:
    """Send initialize and tools/list by hand and label every line the server writes."""
    params = server_parameters()
    process = subprocess.Popen(  # noqa: S603 - fixed argv: this interpreter and the module
        [params.command, *params.args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=params.env,
        cwd=params.cwd,
    )
    if process.stdin is None or process.stdout is None or process.stderr is None:
        raise RuntimeError("could not open pipes to the server")
    stdin, stdout, stderr = process.stdin, process.stdout, process.stderr
    stderr_lines: list[bytes] = []
    threading.Thread(target=lambda: stderr_lines.extend(stderr), daemon=True).start()
    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "mcp_client.py --raw", "version": "1"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    for request in requests:
        stdin.write((json.dumps(request) + "\n").encode())
    stdin.flush()
    bad = 0
    deadline = time.monotonic() + timeout
    lines: list[bytes] = []
    reader = threading.Thread(target=lambda: lines.extend(stdout), daemon=True)
    reader.start()
    shown = 0
    done = False
    while time.monotonic() < deadline and not done:
        time.sleep(0.05)
        while shown < len(lines):
            text = lines[shown].decode("utf-8", errors="replace").rstrip("\r\n")
            shown += 1
            try:
                message = JSONRPCMessage.model_validate_json(text).root
            except ValidationError:
                bad += 1
                print(f"stdout  NOT JSON-RPC  {text[:200]}")
                continue
            message_id = getattr(message, "id", None)
            kind = getattr(message, "method", None) or f"response id={message_id}"
            print(f"stdout  JSON-RPC      {kind}: {text[:120]}")
            done = message_id == 2
    process.terminate()
    process.wait(timeout=10)
    print(f"stderr  {len(stderr_lines)} line(s) of logs (stderr is the right place for them)")
    if not done:
        print("no tools/list response before the timeout", file=sys.stderr)
        return 1
    if bad:
        print(
            f"{bad} line(s) on stdout are not JSON-RPC: the server writes to stdout",
            file=sys.stderr,
        )
        return 1
    print("stdout carries only JSON-RPC messages")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Python MCP client for policy-advisor-assist.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="list tools and resource templates")
    group.add_argument("--call", metavar="TOOL", help="call one tool with --args")
    group.add_argument("--read", metavar="URI", help="read one resource")
    group.add_argument("--raw", action="store_true", help="show the raw stdout stream")
    parser.add_argument("--args", default="{}", help="JSON arguments for --call")
    parser.add_argument("--timeout", type=float, default=30.0, help="seconds per request")
    args = parser.parse_args(argv)
    if args.raw:
        return raw(args.timeout)
    try:
        return asyncio.run(run(args))
    except Exception as error:  # report any failure in one line, then exit 1
        cause = innermost(error)
        print(f"FAILED: {type(cause).__name__}: {cause}", file=sys.stderr)
        if isinstance(cause, ProtocolNoise):
            print(
                "A stdio MCP server must write only JSON-RPC to stdout. Log to stderr.",
                file=sys.stderr,
            )
        return 1


def innermost(error: BaseException) -> BaseException:
    """The first leaf of nested exception groups (anyio task groups wrap failures)."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return error


if __name__ == "__main__":
    raise SystemExit(main())
