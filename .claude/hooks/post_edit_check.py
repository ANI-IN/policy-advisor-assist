"""PostToolUse hook: after Claude edits a Python file, run ruff and the fast tests for it.

Claude Code sends the finished tool call as JSON on stdin. The edit has already happened, so
this hook cannot undo it; exit 2 returns stderr to Claude, which then sees the lint errors or
failing tests and fixes them in the same turn. Exit 0 means the file is clean.

Which tests run:
- an edited test file: that file;
- an edited module under src/policy_advisor or scripts: the test files that import it;
- anything else (Markdown, YAML, notebooks): nothing.
Property tests (tests/properties) and end-to-end tests (tests/e2e) are left to make test; they
are too slow to run on every edit. Tests marked slow are skipped as well.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EDIT_TOOLS = frozenset({"Edit", "MultiEdit", "Write"})
SLOW_FOLDERS = ("tests/properties/", "tests/e2e/")
MAX_TEST_FILES = 8
OUTPUT_LINES = 60


def edited_file(event: dict[str, object]) -> Path | None:
    if event.get("tool_name") not in EDIT_TOOLS:
        return None
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    raw = tool_input.get("file_path")
    if not isinstance(raw, str) or not raw.endswith(".py"):
        return None
    path = Path(raw)
    if not path.is_absolute():
        cwd = event.get("cwd")
        path = Path(cwd if isinstance(cwd, str) else ROOT) / path
    try:
        relative = path.resolve().relative_to(ROOT)
    except ValueError:
        return None  # outside the repository
    return relative if (ROOT / relative).exists() else None


def import_patterns(relative: Path) -> list[re.Pattern[str]]:
    """Ways a test can refer to this file: policy_advisor.rules.engine, from ... import engine,
    or a path such as scripts/mcp_client.py."""
    parts = list(relative.with_suffix("").parts)
    if parts[0] == "src":
        parts = parts[1:]
    if parts[-1] == "__init__":
        parts = parts[:-1]
    patterns = [re.compile(re.escape(".".join(parts)) + r"\b")]
    if len(parts) > 1:
        parent = re.escape(".".join(parts[:-1]))
        patterns.append(re.compile(rf"from {parent} import [^\n]*\b{re.escape(parts[-1])}\b"))
    if relative.parts[0] == "scripts":
        patterns.append(re.compile(re.escape(relative.as_posix())))
    return patterns


def tests_for(relative: Path) -> list[Path]:
    posix = relative.as_posix()
    if posix.startswith("tests/"):
        if posix.startswith(SLOW_FOLDERS):
            return []
        return [relative] if relative.name.startswith("test_") else []
    if not (posix.startswith("src/policy_advisor/") or posix.startswith("scripts/")):
        return []
    patterns = import_patterns(relative)
    found: list[Path] = []
    for test in sorted((ROOT / "tests").rglob("test_*.py")):
        test_relative = test.relative_to(ROOT)
        if test_relative.as_posix().startswith(SLOW_FOLDERS):
            continue
        text = test.read_text(encoding="utf-8", errors="replace")
        if any(p.search(text) for p in patterns):
            found.append(test_relative)
        if len(found) == MAX_TEST_FILES:
            break
    return found


def tool_python() -> list[str]:
    """This interpreter when it has ruff; otherwise the project's environment through uv.

    run.sh starts the hook with the repository's venv, so the fallback only matters in a copy of
    the repository with no venv of its own, where a bare python3 has neither ruff nor pytest.
    """
    if importlib.util.find_spec("ruff") is not None:
        return [sys.executable]
    uv = shutil.which("uv")
    return [uv, "run", "--frozen", "python"] if uv else [sys.executable]


def run(command: list[str]) -> tuple[int, str]:
    env = {**os.environ, "HYPOTHESIS_PROFILE": "ci"}
    completed = subprocess.run(  # noqa: S603 - fixed argv, no shell
        command, cwd=ROOT, capture_output=True, text=True, env=env, check=False
    )
    output = (completed.stdout + completed.stderr).strip().splitlines()
    return completed.returncode, "\n".join(output[-OUTPUT_LINES:])


def main() -> int:
    try:
        event = json.loads(sys.stdin.buffer.read() or b"{}")
    except ValueError:
        return 0
    relative = edited_file(event) if isinstance(event, dict) else None
    if relative is None:
        return 0
    problems: list[str] = []
    python = tool_python()
    code, output = run([*python, "-m", "ruff", "check", "--force-exclude", str(relative)])
    if code != 0:
        problems.append(f"ruff check {relative.as_posix()} failed:\n{output}")
    tests = tests_for(relative)
    if tests:
        argv = [*python, "-m", "pytest", "-x", "-q", "-m", "not slow"]
        argv += ["-p", "no:cacheprovider"]
        code, output = run(argv + [t.as_posix() for t in tests])
        if code not in (0, 5):  # 5: no tests collected
            names = " ".join(t.as_posix() for t in tests)
            problems.append(f"fast tests failed ({names}):\n{output}")
    if problems:
        print("\n\n".join(problems), file=sys.stderr)
        return 2
    checked = ", ".join(t.as_posix() for t in tests) or "no tests import it"
    print(f"post_edit_check: {relative.as_posix()} passes ruff; tests: {checked}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
