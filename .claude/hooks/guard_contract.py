"""PreToolUse hook: openapi/v1.yaml is the published v1 contract and nothing changes it.

CLAUDE.md states the rule: contract changes go in openapi/v2.yaml. This hook enforces it.
Claude Code sends the tool call as JSON on stdin. Exit 0 lets the call run; exit 2 blocks it,
and Claude Code returns this script's stderr to Claude as the reason (Claude Code hooks
reference, PreToolUse). Any other exit code is a non-blocking error and the call runs, so the
script keeps to the standard library and never raises on odd input.

What it blocks:
- Edit, MultiEdit, Write and NotebookEdit on openapi/v1.yaml.
- Bash commands that would write it: make contract-update, the contract generator without
  --check, output redirection, tee, sed -i, cp or mv onto it, rm, and any program it does not
  know to be read-only when the command names the file.

Known gaps, which is why CI keeps the backstop (make contract):
- A script file that writes v1 without naming it on the command line.
- Shell indirection such as variables or aliases that spell the path at run time.
- Edits made outside Claude Code. Hooks only see Claude Code's own tool calls.

Self-test: tests/mcp/test_hooks.py runs the command registered in .claude/settings.json with a
sample tool call that targets v1 and expects exit 2.
"""

from __future__ import annotations

import json
import re
import shlex
import sys

PROTECTED = "openapi/v1.yaml"

REASON = (
    "Blocked by .claude/hooks/guard_contract.py: openapi/v1.yaml is the published v1 contract "
    "and is never changed. Put the contract change in openapi/v2.yaml (CLAUDE.md, section "
    "'Contract changes') and run make contract-diff to see how v2 differs from v1. Leave the "
    "code that serves v1 as it is, so make contract stays green."
)

EDIT_TOOLS = frozenset({"Edit", "MultiEdit", "Write", "NotebookEdit"})

V1_PATTERN = re.compile(r"openapi[\\/]+v1\.ya?ml", re.IGNORECASE)
SEGMENT_SPLIT = re.compile(r"\|\||&&|[;|&\n]")
REDIRECT_TO_V1 = re.compile(r">>?\s*['\"]?[^\s'\"]*openapi[\\/]+v1\.ya?ml", re.IGNORECASE)

# Programs that only read the files they are given.
READ_ONLY = frozenset(
    {
        "cat", "head", "tail", "less", "more", "grep", "egrep", "rg", "diff", "cmp", "wc",
        "ls", "stat", "file", "sha256sum", "sha1sum", "md5sum", "nl", "jq", "oasdiff",
    }
)  # fmt: skip
READ_ONLY_GIT = frozenset({"diff", "log", "show", "status", "blame", "ls-files"})
IN_PLACE_FLAGS = ("-i", "--in-place")


def normalise(path: str) -> str:
    return path.replace("\\", "/").lower()


def targets_v1(path: str | None) -> bool:
    """True when an edit tool's path is openapi/v1.yaml, absolute or relative, any OS."""
    if not path:
        return False
    normalised = normalise(path)
    return normalised == PROTECTED or normalised.endswith("/" + PROTECTED)


def _words(segment: str) -> list[str]:
    try:
        words = shlex.split(segment, posix=True)
    except ValueError:
        words = segment.split()
    while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
        words.pop(0)  # leading VAR=value assignments
    if words and words[0] in {"sudo", "command", "env", "time", "nice"}:
        words.pop(0)
    return words


def _segment_writes_v1(segment: str) -> bool:
    if REDIRECT_TO_V1.search(segment):
        return True
    words = _words(segment)
    if not words:
        return False
    program = words[0].rsplit("/", 1)[-1]
    mentions = [i for i, word in enumerate(words) if V1_PATTERN.search(word)]
    if program in READ_ONLY:
        return False
    if program == "git":
        return len(words) < 2 or words[1] not in READ_ONLY_GIT
    if program in {"sed", "perl", "ruby", "yq"}:
        return any(w in IN_PLACE_FLAGS or w.startswith("-i") for w in words[1:])
    if program == "cp":
        return bool(mentions) and mentions[-1] == len(words) - 1  # v1 is the destination
    # Read-only contract tools; otherwise mv, rm, tee, truncate, touch, interpreters, editors
    # and anything unknown count as writes.
    return not ("contract_diff" in segment or "oasdiff" in segment)


def bash_writes_v1(command: str) -> bool:
    if re.search(r"\bcontract-update\b", command):
        return True
    generator = "policy_advisor.api.openapi" in command
    if generator and "--check" not in command:
        out = re.search(r"--out[= ]+(\S+)", command)
        if out is None or V1_PATTERN.search(out.group(1)):
            return True
    if not V1_PATTERN.search(command):
        return False
    return any(
        _segment_writes_v1(segment)
        for segment in SEGMENT_SPLIT.split(command)
        if V1_PATTERN.search(segment)
    )


def decide(event: dict[str, object]) -> bool:
    """True when the tool call must be blocked."""
    tool = event.get("tool_name")
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return False
    if tool in EDIT_TOOLS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        return targets_v1(path if isinstance(path, str) else None)
    if tool == "Bash":
        command = tool_input.get("command")
        return isinstance(command, str) and bash_writes_v1(command)
    return False


def main() -> int:
    raw = sys.stdin.buffer.read()
    try:
        event = json.loads(raw or b"{}")
    except ValueError:
        print("guard_contract.py: hook input was not JSON; nothing checked", file=sys.stderr)
        return 1
    if isinstance(event, dict) and decide(event):
        print(REASON, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
