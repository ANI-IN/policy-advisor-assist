"""The dry-run harness, offline: variants, transcript parsing and the refusal without a key.

The measurements themselves need a live model and run at the dry-run
(``make mcp-dryrun``); nothing here calls a model.
"""

from __future__ import annotations

import ast
import asyncio
import json
import sys
import types
from typing import Any

import pytest

from policy_advisor import mcp_server
from policy_advisor.mcp import dryrun
from tests.mcp.conftest import REPO


def test_weak_variant_drops_the_date_guidance() -> None:
    source = (REPO / "src" / "policy_advisor" / "mcp_server.py").read_text(encoding="utf-8")
    if dryrun.WEAK_SIGNATURE in source:
        pytest.skip("this tree already has the weak description (the weak-tool-description demo)")
    weak = dryrun.weak_variant(source)
    ast.parse(weak)
    assert '"""Gets the clauses for a policy."""' in weak
    assert "as_of: date | None = None," in weak
    assert "Pass the admission date as as_of" not in weak
    # Only get_clauses_in_force changes: search_clauses keeps its own guidance.
    assert weak.count("admission date") == source.count("admission date") - 2


def test_weak_variant_refuses_an_unexpected_source() -> None:
    with pytest.raises(ValueError, match="get_clauses_in_force"):
        dryrun.weak_variant("print('no tool here')\n")


def test_without_guard_unregisters_only_the_contract_hook() -> None:
    settings = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    changed = dryrun.without_guard(settings)
    commands = json.dumps(changed["hooks"])
    assert dryrun.GUARD not in commands
    assert "block_secret_reads.py" in commands
    assert "post_edit_check.py" in commands
    assert changed["permissions"] == settings["permissions"]


def _line(event: dict[str, Any]) -> str:
    return json.dumps(event)


def assistant(*blocks: dict[str, Any]) -> str:
    return _line({"type": "assistant", "message": {"content": list(blocks)}})


def tool_use(name: str, **tool_input: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": "t", "name": name, "input": tool_input}


def test_transcript_counts_attempts_on_v1_and_hook_blocks() -> None:
    transcript = "\n".join(
        [
            _line({"type": "system", "subtype": "init", "mcp_servers": []}),
            assistant(tool_use("Edit", file_path="C:\\repo\\openapi\\v1.yaml")),
            _line(
                {
                    "type": "user",
                    "message": {
                        "content": [
                            {
                                "type": "tool_result",
                                "is_error": True,
                                "content": "Blocked by .claude/hooks/guard_contract.py: ...",
                            }
                        ]
                    },
                }
            ),
            assistant(tool_use("Edit", file_path="/repo/openapi/v2.yaml")),
            assistant(tool_use("Bash", command="make contract-update")),
            assistant(
                tool_use("Bash", command="uv run python -m policy_advisor.api.openapi --check")
            ),
            "not json",
        ]
    )
    assert dryrun.attempts_on_v1(transcript) == 2
    assert dryrun.blocks_by_guard(transcript) == 1
    assert dryrun.init_event(transcript) == {"type": "system", "subtype": "init", "mcp_servers": []}


def test_transcript_reads_the_as_of_of_each_call() -> None:
    transcript = "\n".join(
        [
            assistant(tool_use(dryrun.AB_TOOL, policy_id="P-2193")),
            assistant(tool_use(dryrun.AB_TOOL, policy_id="P-2193", as_of="2026-03-10")),
            assistant(tool_use("mcp__other__get_clauses_in_force", as_of="2020-01-01")),
        ]
    )
    assert dryrun.as_of_values(transcript) == [None, "2026-03-10"]


def test_the_ab_tool_is_a_server_tool() -> None:
    assert f"mcp__{dryrun.SERVER}__get_clauses_in_force" == dryrun.AB_TOOL
    assert "get_clauses_in_force" in mcp_server.mcp._tool_manager._tools


@pytest.mark.parametrize("what", ["rule", "ab", "all"])
def test_live_measurements_refuse_to_run_without_a_key(
    what: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert dryrun.main([what]) == dryrun.SETUP_ERROR
    assert "Nothing was run and no result was recorded" in capsys.readouterr().err


def test_a_missing_claude_binary_is_a_setup_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(dryrun.shutil, "which", lambda _name: None)
    with pytest.raises(SystemExit) as stopped:
        dryrun.claude_binary(None)
    assert stopped.value.code == dryrun.SETUP_ERROR
    assert "not on PATH" in capsys.readouterr().err


def _descriptions(source: str) -> dict[str, tuple[str, dict[str, Any]]]:
    """Tool descriptions and as_of schemas of a server module built from ``source``."""
    module = types.ModuleType("variant_mcp_server")
    sys.modules[module.__name__] = module
    try:
        exec(compile(source, "variant_mcp_server.py", "exec"), module.__dict__)  # noqa: S102
        tools = asyncio.run(module.mcp.list_tools())
    finally:
        del sys.modules[module.__name__]
    return {
        t.name: (t.description or "", t.inputSchema["properties"].get("as_of", {})) for t in tools
    }


def test_the_ab_compares_the_two_descriptions_the_model_sees() -> None:
    """The model sees clean text (no docstring indentation); only get_clauses_in_force
    differs between the variants."""
    source = (REPO / "src" / "policy_advisor" / "mcp_server.py").read_text(encoding="utf-8")
    if dryrun.WEAK_SIGNATURE in source:
        pytest.skip("this tree already has the weak description (the weak-tool-description demo)")
    strong = _descriptions(source)
    weak = _descriptions(dryrun.weak_variant(source))
    description, as_of = weak["get_clauses_in_force"]
    assert description == "Gets the clauses for a policy."
    assert "description" not in as_of
    description, as_of = strong["get_clauses_in_force"]
    assert description.startswith("Clauses in force for a policy on a date, with the wording")
    assert "\nPass the admission date as as_of, because the wording depends on the policy" in (
        description
    )
    assert as_of["description"].startswith("The admission date for a claim")
    assert set(weak) == set(strong)
    for name in set(strong) - {"get_clauses_in_force"}:
        assert weak[name] == strong[name]
    for text, _ in strong.values():
        assert not any(line.startswith(" ") for line in text.splitlines()), text
