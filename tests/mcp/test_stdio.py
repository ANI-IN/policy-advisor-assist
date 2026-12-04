"""The server over stdio, started as a subprocess the way Claude Code starts it.

The in-memory tests cannot see stdout. These can: a server that prints or logs to stdout
corrupts the JSON-RPC stream, and the strict client in ``scripts/mcp_client.py`` fails on
the first line that is not a protocol message.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from typing import Any

import pytest

from scripts import mcp_client
from tests.mcp.conftest import REPO

TIMEOUT = 120

pytestmark = [pytest.mark.slow, pytest.mark.lab_work("clean stdio")]  # each starts a server


def run_client(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - this interpreter and the repository's own script
        [sys.executable, "scripts/mcp_client.py", *args],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=TIMEOUT,
        check=False,
    )


def test_stdio_session_lists_and_calls_without_stdout_noise(server_env: dict[str, str]) -> None:
    async def main() -> dict[str, Any]:
        params = mcp_client.server_parameters(server_env)
        async with mcp_client.connect(params, timeout=60) as connection:
            tools = {tool.name for tool in (await connection.session.list_tools()).tools}
            assert set(mcp_client.EXPECTED_TOOLS) <= tools
            arguments = {"policy_id": "P-2193", "as_of": "2026-03-10"}
            value = await mcp_client.call_json(connection, "get_clauses_in_force", arguments)
            connection.check()
            return value

    value = asyncio.run(main())
    assert value["wording_id"] == "ALD-BAS@v2"
    assert value["term"]["term_no"] == 4


@pytest.mark.lab_work("search_clauses", "wording resource")
def test_client_demo_lists_and_calls_every_tool(server_env: dict[str, str]) -> None:
    """What ``make mcp-client`` runs."""
    result = run_client(server_env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OK: every tool listed and called over stdio" in result.stdout
    assert "call evaluate_coverage: covered_with_limits: billed Rs 78000, payable Rs 63966" in (
        result.stdout
    )


def test_raw_stream_is_only_json_rpc(server_env: dict[str, str]) -> None:
    """What ``make mcp-raw`` runs: every stdout line is a JSON-RPC message, logs on stderr."""
    result = run_client(server_env, "--raw")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "NOT JSON-RPC" not in result.stdout
    assert "stdout carries only JSON-RPC messages" in result.stdout
    logs = next(line for line in result.stdout.splitlines() if line.startswith("stderr"))
    assert int(logs.split()[1]) >= 1, "the server should log its start to stderr"


def test_client_call_mode_prints_the_tool_result(server_env: dict[str, str]) -> None:
    arguments = '{"policy_id": "P-2101", "as_of": "2026-10-01"}'
    result = run_client(server_env, "--call", "get_clauses_in_force", "--args", arguments)
    assert result.returncode == 0, result.stdout + result.stderr
    assert '"wording_id": "ALD-BAS@v3"' in result.stdout


def test_client_reports_an_unreachable_api(server_env: dict[str, str]) -> None:
    env = server_env | {"PA_API_BASE_URL": "http://127.0.0.1:9"}
    arguments = '{"policy_id": "P-2193", "as_of": "2026-03-10"}'
    result = run_client(env, "--call", "get_clauses_in_force", "--args", arguments)
    assert result.returncode == 1
    assert "make serve" in result.stderr
