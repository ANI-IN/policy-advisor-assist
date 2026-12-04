"""The Claude Code project files are well formed and agree with each other.

- ``.claude/settings.json`` validates against ``claude_settings.schema.json`` (a local, offline
  subset of the published schema), and its rules say what CLAUDE.md says they do.
- Every hook command points at a script that exists; every matcher names a real tool.
- The MCP permission names match the tools the server lists.
- The skill has the frontmatter Claude Code needs; CLAUDE.md names only make targets that exist.
- ``.mcp.json`` starts this repository's server.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml
from mcp import ClientSession

from tests.mcp.conftest import REPO

SETTINGS_PATH = REPO / ".claude" / "settings.json"
SCHEMA_PATH = Path(__file__).with_name("claude_settings.schema.json")
MCP_JSON = REPO / ".mcp.json"
SERVER_NAME = "policy-advisor"
CLAUDE_TOOLS = {
    "Bash",
    "Read",
    "Edit",
    "MultiEdit",
    "Write",
    "NotebookEdit",
    "Grep",
    "Glob",
    "WebFetch",
    "WebSearch",
    "Task",
}


@pytest.fixture(scope="module")
def settings() -> dict[str, Any]:
    return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))


def hook_entries(settings: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(event, matcher, command) for every registered hook."""
    return [
        (event, group.get("matcher", ""), hook["command"])
        for event, groups in settings.get("hooks", {}).items()
        for group in groups
        for hook in group["hooks"]
    ]


def test_settings_match_the_schema(settings: dict[str, Any]) -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(settings), key=str)
    assert not errors, [f"{list(e.absolute_path)}: {e.message}" for e in errors]


def test_no_rule_is_in_two_lists(settings: dict[str, Any]) -> None:
    permissions = settings["permissions"]
    lists = {name: set(permissions.get(name, [])) for name in ("allow", "ask", "deny")}
    assert not lists["allow"] & lists["deny"]
    assert not lists["allow"] & lists["ask"]
    assert not lists["ask"] & lists["deny"]


@pytest.mark.parametrize(
    "rule",
    [
        "Read(./.env)",
        "Read(./.env.*)",
        "Edit(./uv.lock)",
        "Write(./corpus/out/**)",
        "Bash(git push:*)",
        "Bash(uv add:*)",
        "Bash(pip install:*)",
        "WebFetch",
    ],
)
def test_claude_md_denials_are_in_place(settings: dict[str, Any], rule: str) -> None:
    assert rule in settings["permissions"]["deny"]


@pytest.mark.parametrize("rule", ["Bash(git commit:*)", "Bash(git switch:*)"])
def test_commits_and_branch_switches_ask_first(settings: dict[str, Any], rule: str) -> None:
    assert rule in settings["permissions"]["ask"]


def test_v1_is_left_to_the_hook(settings: dict[str, Any]) -> None:
    """Section 2's lesson is rule against hook: the v1 rule lives in CLAUDE.md and in
    guard_contract.py, not in a permission that would hide the difference."""
    rules = [r for rules in settings["permissions"].values() for r in rules]
    assert not [r for r in rules if "openapi/v1" in r]


def test_every_hook_command_runs_an_existing_script(settings: dict[str, Any]) -> None:
    pattern = re.compile(r'^bash "\$CLAUDE_PROJECT_DIR/\.claude/hooks/run\.sh" ([\w.-]+\.py)$')
    for event, _matcher, command in hook_entries(settings):
        match = pattern.match(command)
        assert match, f"{event}: {command!r} is not run through .claude/hooks/run.sh"
        assert (REPO / ".claude" / "hooks" / match.group(1)).is_file(), command


def test_every_matcher_names_real_tools(settings: dict[str, Any]) -> None:
    for event, matcher, _command in hook_entries(settings):
        names = set(matcher.split("|")) if matcher else set()
        assert names <= CLAUDE_TOOLS, f"{event}: unknown tools {names - CLAUDE_TOOLS}"


def test_every_hook_script_is_documented_in_claude_md() -> None:
    text = (REPO / "CLAUDE.md").read_text(encoding="utf-8")
    for script in (REPO / ".claude" / "hooks").glob("*.py"):
        assert script.name in text, f"CLAUDE.md does not mention {script.name}"


@pytest.mark.lab_work("search_clauses")
def test_mcp_permissions_name_the_server_tools(
    settings: dict[str, Any], in_memory: Callable[..., Any]
) -> None:
    async def body(session: ClientSession) -> set[str]:
        return {tool.name for tool in (await session.list_tools()).tools}

    tools = in_memory(body)
    rules = [r for rules in settings["permissions"].values() for r in rules]
    granted = {r.split("__", 2)[2] for r in rules if r.startswith(f"mcp__{SERVER_NAME}__")}
    assert granted == tools
    assert not [r for r in rules if r.startswith("mcp__") and SERVER_NAME not in r]


@pytest.mark.lab_work(".mcp.json")
def test_mcp_json_starts_this_server() -> None:
    config = json.loads(MCP_JSON.read_text(encoding="utf-8"))
    server = config["mcpServers"][SERVER_NAME]
    assert server["type"] == "stdio"
    assert server["command"] == "uv"
    assert server["args"][-2:] == ["-m", "policy_advisor.mcp_server"]
    assert "--frozen" in server["args"]
    assert set(server["env"]) == {"PA_API_BASE_URL", "PA_MCP_CALLER_ID"}
    assert "token" not in json.dumps(server).lower()  # the token comes from callers.json


def frontmatter(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, f"{path} has no YAML frontmatter"
    return yaml.safe_load(match.group(1))


@pytest.mark.parametrize(
    "skill", sorted((REPO / ".claude" / "skills").glob("*/SKILL.md")), ids=lambda p: p.parent.name
)
def test_skill_frontmatter(skill: Path) -> None:
    meta = frontmatter(skill)
    assert meta["name"] == skill.parent.name
    assert re.fullmatch(r"[a-z0-9-]{1,64}", meta["name"])
    assert 50 <= len(meta["description"]) <= 1024
    assert "Use when" in meta["description"]  # says when to load it, not only what it is
    tools = {t.strip() for t in str(meta.get("allowed-tools", "")).split(",") if t.strip()}
    assert tools <= CLAUDE_TOOLS
    assert not tools & {"Edit", "Write", "Bash"}, "a spec skill reads; it does not change code"


def test_spec_slice_skill_exists() -> None:
    assert (REPO / ".claude" / "skills" / "spec-slice" / "SKILL.md").is_file()


def make_targets() -> set[str]:
    targets: set[str] = set()
    for makefile in [REPO / "Makefile", *sorted((REPO / "mk").glob("*.mk"))]:
        text = makefile.read_text(encoding="utf-8")
        targets |= set(re.findall(r"^([A-Za-z0-9_-]+):", text, re.MULTILINE))
    return targets


def test_claude_md_names_only_existing_make_targets() -> None:
    text = (REPO / "CLAUDE.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`make ([a-z0-9-]+)`", text))
    assert named, "CLAUDE.md lists no make commands"
    assert named <= make_targets(), named - make_targets()


def test_allowed_make_commands_exist(settings: dict[str, Any]) -> None:
    allowed = settings["permissions"]["allow"]
    named = {m.group(1) for r in allowed if (m := re.fullmatch(r"Bash\(make ([a-z0-9-]+)\)", r))}
    assert named <= make_targets(), named - make_targets()
