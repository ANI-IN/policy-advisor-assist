"""PreToolUse hook: keep .env files out of the agent's context.

.env holds local settings and any provider keys a developer adds. The permission rules in
.claude/settings.json deny the Read tool on .env and .env.*, but a permission sees only the
tool and the path: ``cat .env`` through Bash or a Grep aimed at the file gets past it. This
hook covers those routes. .env.example has no secrets and stays readable.

Exit 0 lets the call run; exit 2 blocks it and sends stderr to Claude.

Known gaps: a program that opens .env without naming it on the command line (for example a
script that loads it), and shell indirection. gitleaks in pre-commit and CI is the backstop
for keys that reach a commit.
"""

from __future__ import annotations

import json
import re
import sys

REASON = (
    "Blocked by .claude/hooks/block_secret_reads.py: .env files hold local secrets and stay out "
    "of the agent's context. Variable names are in .env.example; code reads settings through "
    "policy_advisor.settings."
)

ENV_NAME = re.compile(r"^\.env(\.[A-Za-z0-9_.-]+)?$")
ENV_IN_COMMAND = re.compile(r"(?:^|[\s/\\'\"=<>(])(\.env(?:\.[A-Za-z0-9_.-]+)?)(?=$|[\s'\";|&)<>])")
ALLOWED = frozenset({".env.example"})


def is_secret_file(path: str) -> bool:
    name = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    return bool(ENV_NAME.match(name)) and name not in ALLOWED


def decide(event: dict[str, object]) -> bool:
    tool = event.get("tool_name")
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return False
    if tool == "Read":
        path = tool_input.get("file_path")
        return isinstance(path, str) and is_secret_file(path)
    if tool in {"Grep", "Glob"}:
        values = [tool_input.get(key) for key in ("path", "glob", "pattern")]
        if tool == "Grep":
            values = [tool_input.get("path"), tool_input.get("glob")]
        return any(isinstance(v, str) and is_secret_file(v) for v in values)
    if tool == "Bash":
        command = tool_input.get("command")
        if not isinstance(command, str):
            return False
        return any(match not in ALLOWED for match in ENV_IN_COMMAND.findall(command))
    return False


def main() -> int:
    try:
        event = json.loads(sys.stdin.buffer.read() or b"{}")
    except ValueError:
        print("block_secret_reads.py: hook input was not JSON; nothing checked", file=sys.stderr)
        return 1
    if isinstance(event, dict) and decide(event):
        print(REASON, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
