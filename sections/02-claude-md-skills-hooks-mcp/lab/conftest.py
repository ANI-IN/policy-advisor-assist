"""Fixtures for the MCP server, client, hook and settings tests.

Two ways to reach the server:
- ``in_memory``: the SDK's in-memory transport (``mcp.shared.memory``) connects a client
  session to ``policy_advisor.mcp_server.mcp`` in this process; the tools call the API app
  through ``httpx.ASGITransport``. No ports, no subprocess.
- ``live_api``: the same app served by uvicorn on a free local port, for tests that start the
  server over stdio as Claude Code does.

``lab_work`` marks tests for what you build in Section 2. In this workspace they skip until
the piece exists, with the reason; ``pytest -rs`` lists them. A skipped test keeps the
scorecard row red.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, TypeVar

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from mcp import ClientSession
from mcp.shared.memory import create_connected_server_and_client_session

from policy_advisor import mcp_server
from policy_advisor.api.app import create_app
from policy_advisor.api.testing import make_settings
from policy_advisor.store.seed import seed_database

REPO = Path(__file__).resolve().parents[2]
CORPUS = Path("corpus/out")
CALLER_ID = "advisor-01"

T = TypeVar("T")
SessionBody = Callable[[ClientSession], Awaitable[T]]


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "lab_work(*parts): Section 2 lab work this test needs (see tests/mcp/conftest.py)",
    )


def _built() -> dict[str, bool]:
    settings = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [
        hook.get("command", "")
        for group in settings.get("hooks", {}).get("PreToolUse", [])
        for hook in group.get("hooks", [])
    ]
    return {
        "search_clauses": "search_clauses" in mcp_server.mcp._tool_manager._tools,
        "wording resource": bool(mcp_server.mcp._resource_manager._templates),
        ".mcp.json": (REPO / ".mcp.json").exists(),
        "contract guard registered": any("guard_contract.py" in c for c in commands),
        # A stdio server writes only JSON-RPC to stdout; make mcp-raw shows what this one writes.
        "clean stdio": "sys.stdout" not in Path(mcp_server.__file__).read_text(encoding="utf-8"),
    }


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    built = _built()
    for item in items:
        parts = [part for marker in item.iter_markers("lab_work") for part in marker.args]
        missing = sorted({part for part in parts if not built.get(part, False)})
        if missing:
            reason = f"Section 2 lab, not built yet: {', '.join(missing)}"
            item.add_marker(pytest.mark.skip(reason=reason))


def caller_token(caller_id: str = CALLER_ID) -> str:
    callers = json.loads((REPO / CORPUS / "callers.json").read_text(encoding="utf-8"))["callers"]
    return next(c["token"] for c in callers if c["caller_id"] == caller_id)


def _seeded_app(database: Path, extensions: tuple[str, ...] | None) -> FastAPI:
    settings = make_settings(f"sqlite:///{database.as_posix()}", CORPUS)
    # The advisor extension's vector store stays in memory: nothing is written under var/.
    settings = settings.model_copy(update={"qdrant_path": ":memory:"})
    app = create_app(settings, extensions=extensions)
    app.state.db.create_schema()
    seed_database(app.state.db, CORPUS)
    return app


def _close(app: FastAPI) -> None:
    advisor = getattr(app.state, "advisor", None)
    if advisor is not None:
        advisor.close()
    app.state.db.dispose()


@pytest.fixture(scope="session")
def api_app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[FastAPI]:
    """The service with every installed extension, on a seeded SQLite file. From
    the end of section 3 that includes the advisor's POST /advisor/search."""
    app = _seeded_app(tmp_path_factory.mktemp("mcp") / "api.db", None)
    yield app
    _close(app)


@pytest.fixture(scope="session")
def core_app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[FastAPI]:
    """The core service only, as in sections 1 and 2: no /advisor routes."""
    app = _seeded_app(tmp_path_factory.mktemp("mcp-core") / "api.db", ())
    yield app
    _close(app)


def _call_api(app: FastAPI, method: str, path: str, **kwargs: Any) -> Any:
    async def main() -> Any:
        transport = httpx.ASGITransport(app=app)
        headers = {"Authorization": f"Bearer {caller_token()}"}
        async with httpx.AsyncClient(
            transport=transport, base_url="http://api.test", headers=headers
        ) as client:
            response = await client.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()

    return asyncio.run(main())


@pytest.fixture(scope="session")
def api_get(api_app: FastAPI) -> Callable[[str, dict[str, str] | None], Any]:
    """Call the API directly (no MCP), to compare with what the tools return."""

    def get(path: str, params: dict[str, str] | None = None) -> Any:
        return _call_api(api_app, "GET", path, params=params)

    return get


@pytest.fixture(scope="session")
def api_post(api_app: FastAPI) -> Callable[[str, dict[str, Any]], Any]:
    def post(path: str, body: dict[str, Any]) -> Any:
        return _call_api(api_app, "POST", path, json=body)

    return post


@pytest.fixture(scope="session")
def api_problem(api_app: FastAPI) -> Callable[[str, dict[str, str] | None], tuple[int, Any]]:
    """The API's own status and problem body for a GET that fails, to compare with what a
    tool reports. Which problem it is depends on the tree (404 for an unknown policy
    until Section 5's guard answers 403 first), so tests ask the API instead of assuming."""

    def get(path: str, params: dict[str, str] | None = None) -> tuple[int, Any]:
        async def main() -> tuple[int, Any]:
            transport = httpx.ASGITransport(app=api_app)
            headers = {"Authorization": f"Bearer {caller_token()}"}
            async with httpx.AsyncClient(
                transport=transport, base_url="http://api.test", headers=headers
            ) as client:
                response = await client.get(path, params=params)
                return response.status_code, response.json()

        return asyncio.run(main())

    return get


@contextmanager
def _session_runner(app: FastAPI) -> Iterator[Callable[[SessionBody[Any]], Any]]:
    def run(body: SessionBody[Any]) -> Any:
        async def main() -> Any:
            async with create_connected_server_and_client_session(mcp_server.mcp) as session:
                return await body(session)

        return asyncio.run(main())

    transport = httpx.ASGITransport(app=app)
    mcp_server.use_api(mcp_server.ApiClient("http://api.test", caller_token(), transport=transport))
    try:
        yield run
    finally:
        mcp_server.use_api(None)


@pytest.fixture
def in_memory(api_app: FastAPI) -> Iterator[Callable[[SessionBody[Any]], Any]]:
    """Run ``body(session)`` against the server in memory and return its result."""
    with _session_runner(api_app) as run:
        yield run


@pytest.fixture
def in_memory_core(core_app: FastAPI) -> Iterator[Callable[[SessionBody[Any]], Any]]:
    """The same, against the core API only (no advisor extension)."""
    with _session_runner(core_app) as run:
        yield run


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="session")
def live_api(api_app: FastAPI) -> Iterator[str]:
    """The API served over HTTP on a free local port, for the stdio tests."""
    port = _free_port()
    config = uvicorn.Config(
        api_app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            pytest.fail("the API did not start for the stdio tests")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def server_env(live_api: str) -> dict[str, str]:
    """Environment for a server started over stdio: this one, pointed at the live API."""
    env = {key: value for key, value in os.environ.items() if key != "PA_MCP_TOKEN"}
    env.update({"PA_API_BASE_URL": live_api, "PA_MCP_CALLER_ID": CALLER_ID, "PA_LOG_LEVEL": "INFO"})
    return env


def find_bash() -> str:
    """The bash Claude Code uses: Git Bash on Windows (never the WSL launcher), else bash."""
    configured = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if configured and Path(configured).exists():
        return configured
    if sys.platform == "win32":
        git = shutil.which("git")
        if git:
            for candidate in (Path(git).parents[1] / "bin" / "bash.exe",):
                if candidate.exists():
                    return str(candidate)
        default = Path(r"C:\Program Files\Git\bin\bash.exe")
        if default.exists():
            return str(default)
    bash = shutil.which("bash")
    if bash is None:
        pytest.fail("bash is needed to run the hooks as Claude Code does")
    return bash
