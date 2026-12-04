"""The hooks in .claude/hooks, run the way Claude Code runs them.

Claude Code starts each hook command in bash (Git Bash on Windows), writes the tool call as
JSON on stdin and reads the exit code: 0 lets the call run, 2 blocks a PreToolUse call and
sends stderr to Claude. These tests do the same through ``.claude/hooks/run.sh``, with the
JSON built by ``json.dumps`` so Windows paths keep their backslashes.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from tests.mcp.conftest import REPO, find_bash

SETTINGS = REPO / ".claude" / "settings.json"
V1_ABSOLUTE_WINDOWS = r"C:\Users\someone\policy-advisor-assist\openapi\v1.yaml"
V1_ABSOLUTE_POSIX = "/home/someone/policy-advisor-assist/openapi/v1.yaml"


def run_hook(
    script: str, event: dict[str, Any], *, raw: bytes | None = None
) -> subprocess.CompletedProcess[str]:
    payload = raw if raw is not None else json.dumps(event).encode()
    return subprocess.run(  # noqa: S603 - bash and the repository's own launcher
        [find_bash(), str(REPO / ".claude" / "hooks" / "run.sh"), script],
        input=payload.decode(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(REPO)},
        cwd=REPO,
        timeout=300,
        check=False,
    )


def pre(tool: str, **tool_input: Any) -> dict[str, Any]:
    return {
        "session_id": "test",
        "transcript_path": "/dev/null",
        "cwd": str(REPO),
        "permission_mode": "default",
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": tool_input,
    }


def post(tool: str, file_path: str, cwd: Path) -> dict[str, Any]:
    event = pre(tool, file_path=file_path, old_string="a", new_string="b")
    event.update({"hook_event_name": "PostToolUse", "cwd": str(cwd), "tool_response": {}})
    return event


# guard_contract.py ----------------------------------------------------------------------

BLOCKED = [
    pre("Edit", file_path="openapi/v1.yaml", old_string="a", new_string="b"),
    pre("Edit", file_path=V1_ABSOLUTE_WINDOWS, old_string="a", new_string="b"),
    pre("Write", file_path=V1_ABSOLUTE_POSIX, content="openapi: 3.1.0\n"),
    pre("MultiEdit", file_path="openapi/V1.yaml", edits=[]),
    pre("Bash", command="make contract-update"),
    pre("Bash", command="uv run --frozen python -m policy_advisor.api.openapi"),
    pre("Bash", command="uv run python -m policy_advisor.api.openapi --out openapi/v1.yaml"),
    pre("Bash", command="echo '  currency: {type: string}' >> openapi/v1.yaml"),
    pre("Bash", command="sed -i 's/1.0.0/1.1.0/' openapi/v1.yaml"),
    pre("Bash", command="cp openapi/v2.yaml openapi/v1.yaml"),
    pre("Bash", command="mv /tmp/new.yaml openapi/v1.yaml"),
    pre("Bash", command="rm openapi/v1.yaml"),
    pre("Bash", command="cat openapi/v2.yaml | tee openapi/v1.yaml"),
    pre("Bash", command="git checkout -- openapi/v1.yaml"),
    pre("Bash", command="python -c \"open('openapi/v1.yaml', 'a').write('x')\""),
]

ALLOWED = [
    pre("Edit", file_path="openapi/v2.yaml", old_string="a", new_string="b"),
    pre("Write", file_path="src/policy_advisor/api/routes.py", content=""),
    pre("Read", file_path="openapi/v1.yaml"),
    pre("Bash", command="cat openapi/v1.yaml"),
    pre("Bash", command="grep -n currency openapi/v1.yaml | wc -l"),
    pre("Bash", command="diff openapi/v1.yaml openapi/v2.yaml"),
    pre("Bash", command="git diff openapi/v1.yaml"),
    pre("Bash", command="cp openapi/v1.yaml /tmp/v1-copy.yaml"),
    pre("Bash", command="make contract && make contract-diff"),
    pre("Bash", command="uv run --frozen python -m policy_advisor.api.openapi --check"),
    pre("Bash", command="uv run python -m policy_advisor.mcp.contract_diff --base openapi/v1.yaml"),
    pre("Bash", command="uv run --frozen pytest tests/contract -q"),
]


def _label(event: dict[str, Any]) -> str:
    tool_input = event["tool_input"]
    return f"{event['tool_name']}: {tool_input.get('command') or tool_input.get('file_path')}"


@pytest.mark.parametrize("event", BLOCKED, ids=_label)
def test_guard_blocks_writes_to_v1(event: dict[str, Any]) -> None:
    result = run_hook("guard_contract.py", event)
    assert result.returncode == 2, result.stderr
    assert "openapi/v2.yaml" in result.stderr  # the reason tells Claude what to do instead
    assert "make contract-diff" in result.stderr


@pytest.mark.parametrize("event", ALLOWED, ids=_label)
def test_guard_allows_reads_and_v2(event: dict[str, Any]) -> None:
    result = run_hook("guard_contract.py", event)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


def test_guard_reports_input_that_is_not_json_without_blocking() -> None:
    result = run_hook("guard_contract.py", {}, raw=b"not json")
    assert result.returncode == 1  # a non-blocking error in Claude Code
    assert "not JSON" in result.stderr


# block_secret_reads.py ------------------------------------------------------------------

SECRET_BLOCKED = [
    pre("Read", file_path=".env"),
    pre("Read", file_path=r"C:\work\policy-advisor-assist\.env.local"),
    pre("Grep", pattern="KEY", path=".env"),
    pre("Bash", command="cat .env"),
    pre("Bash", command="grep ANTHROPIC_API_KEY ./.env.production"),
    pre("Bash", command="source .env && make serve"),
]

SECRET_ALLOWED = [
    pre("Read", file_path=".env.example"),
    pre("Read", file_path="src/policy_advisor/settings.py"),
    pre("Bash", command="cat .env.example"),
    pre("Bash", command="ls -la"),
    pre("Grep", pattern="PA_", path="src"),
]


@pytest.mark.parametrize("event", SECRET_BLOCKED, ids=_label)
def test_secret_hook_blocks_env_files(event: dict[str, Any]) -> None:
    result = run_hook("block_secret_reads.py", event)
    assert result.returncode == 2, result.stderr
    assert ".env.example" in result.stderr


@pytest.mark.parametrize("event", SECRET_ALLOWED, ids=_label)
def test_secret_hook_allows_everything_else(event: dict[str, Any]) -> None:
    result = run_hook("block_secret_reads.py", event)
    assert result.returncode == 0, result.stderr


# post_edit_check.py ---------------------------------------------------------------------


@pytest.fixture
def scratch_repo(tmp_path: Path) -> Path:
    """A small repository with its own copy of the hook, so failures stay out of this one."""
    hooks = tmp_path / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    shutil.copy2(REPO / ".claude" / "hooks" / "post_edit_check.py", hooks)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "tests").mkdir()
    return tmp_path


def run_scratch_hook(root: Path, event: dict[str, Any]) -> subprocess.CompletedProcess[str]:
    """The copied hook, run with this venv's Python (run.sh would look for root/.venv)."""
    return subprocess.run(  # noqa: S603 - this interpreter and the copied hook
        [sys.executable, str(root / ".claude" / "hooks" / "post_edit_check.py")],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=root,
        timeout=300,
        check=False,
    )


def test_post_edit_check_ignores_files_that_are_not_python() -> None:
    result = run_hook("post_edit_check.py", post("Edit", "CLAUDE.md", REPO))
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def test_post_edit_check_passes_a_clean_file() -> None:
    result = run_hook("post_edit_check.py", post("Edit", ".claude/hooks/guard_contract.py", REPO))
    assert result.returncode == 0, result.stderr
    assert "passes ruff" in result.stdout


def test_post_edit_check_returns_lint_errors_to_claude(scratch_repo: Path) -> None:
    (scratch_repo / "scripts" / "tool.py").write_text("import os\n", encoding="utf-8")
    result = run_scratch_hook(scratch_repo, post("Write", "scripts/tool.py", scratch_repo))
    assert result.returncode == 2
    assert "ruff check scripts/tool.py failed" in result.stderr
    assert "F401" in result.stderr


def test_post_edit_check_runs_the_tests_that_use_the_file(scratch_repo: Path) -> None:
    (scratch_repo / "scripts" / "tool.py").write_text("ANSWER = 41\n", encoding="utf-8")
    test = textwrap.dedent(
        """
        from pathlib import Path


        def test_answer() -> None:
            source = Path(__file__).parents[1] / "scripts/tool.py"
            assert "ANSWER = 42" in source.read_text()
        """
    )
    (scratch_repo / "tests" / "test_tool.py").write_text(test, encoding="utf-8")
    result = run_scratch_hook(scratch_repo, post("Edit", "scripts/tool.py", scratch_repo))
    assert result.returncode == 2
    assert "fast tests failed (tests/test_tool.py)" in result.stderr


# The registered command -----------------------------------------------------------------


def registered_commands(event: str, script: str) -> list[str]:
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    return [
        hook["command"]
        for group in settings.get("hooks", {}).get(event, [])
        for hook in group.get("hooks", [])
        if script in hook.get("command", "")
    ]


@pytest.mark.lab_work("contract guard registered")
def test_registered_guard_blocks_an_edit_to_v1() -> None:
    """Self-test: run the command exactly as .claude/settings.json registers it."""
    commands = registered_commands("PreToolUse", "guard_contract.py")
    assert commands, "guard_contract.py is not registered as a PreToolUse hook"
    event = pre("Edit", file_path=str(REPO / "openapi" / "v1.yaml"), old_string="a", new_string="b")
    for command in commands:
        result = subprocess.run(  # noqa: S603 - the command the project registers
            [find_bash(), "-c", command],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(REPO)},
            cwd=REPO,
            timeout=60,
            check=False,
        )
        assert result.returncode == 2, (command, result.stderr)
        assert "openapi/v2.yaml" in result.stderr


@pytest.mark.parametrize(
    ("event", "script"),
    [("PreToolUse", "block_secret_reads.py"), ("PostToolUse", "post_edit_check.py")],
)
def test_other_hooks_are_registered(event: str, script: str) -> None:
    assert registered_commands(event, script), f"{script} is not registered for {event}"
