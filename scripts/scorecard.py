"""The Day 1 scorecard: ``make scorecard`` (design section 7).

Reads every ``scorecard/rows/*.toml`` file, runs each row's command from the repository root,
judges it with the row's ``pass_when`` rule, and prints the rows section by section, green or red.
A row that needs an API key that is not set shows as "needs key" and is not run.
``scorecard/README.md`` describes the row format and the ``pass_when`` rules.

The full output of every row goes to ``var/scorecard/logs/``, and a JSON summary to
``var/scorecard/result.json``. The exit code is 0 whatever the rows say, because a red row on
an early lab workspace is the expected state; ``--strict`` exits 1 when any row is not green.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
ROWS = REPO / "scorecard" / "rows"
OUT = REPO / "var" / "scorecard"

BLOCKS = {
    "B0": "Opening",
    "B1": "Spec-driven development",
    "B2": "CLAUDE.md, skills, hooks and MCP",
    "B3": "RAG and vector databases",
    "B4": "AI-written code evaluation",
    "B5": "Security and OWASP",
    "B6": "Wrap",
}
DEFAULT_TIMEOUT = 1200


class RuleError(ValueError):
    """A ``pass_when`` clause the runner does not understand."""


@dataclass
class Row:
    name: str
    block: str
    command: str
    pass_when: str
    source: str
    needs_key: tuple[str, ...] = ()
    timeout: int = DEFAULT_TIMEOUT

    @property
    def first_block(self) -> str:
        match = re.search(r"B\d", self.block)
        return match.group(0) if match else "B?"

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-")


@dataclass
class Result:
    name: str
    block: str
    status: str  # green, red, needs key
    reason: str
    seconds: float
    command: str
    source: str
    log: str | None = None
    missing_keys: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------------------------
# Reading rows
# --------------------------------------------------------------------------------------------


def dotenv_values(path: Path = Path(".env")) -> dict[str, str]:
    """``KEY=value`` lines of ``.env``, which the rows' commands read through the settings."""
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#"):
            values[key.strip()] = value.strip().strip("'\"")
    return values


def key_is_set(requirement: str, dotenv: dict[str, str] | None = None) -> bool:
    """``A|B`` is met when any one of the variables is set; ``A`` when ``A`` is set.

    A variable counts as set in the environment or in ``.env``, as the rows' commands see it.
    """
    found = dotenv_values() if dotenv is None else dotenv
    names = [name.strip() for name in requirement.split("|")]
    return any(os.environ.get(name) or found.get(name) for name in names)


def _spoken(requirement: str) -> str:
    return " or ".join(name.strip() for name in requirement.split("|"))


def _as_keys(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(str(v) for v in value)


def load_rows(folder: Path = ROWS) -> tuple[list[Row], list[str]]:
    """Every row from ``folder/*.toml`` sorted by block, then file order. Returns problems too."""
    rows: list[Row] = []
    problems: list[str] = []
    for path in sorted(folder.glob("*.toml")):
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as error:
            problems.append(f"{path.name}: not valid TOML ({error})")
            continue
        entries = data.get("row", data.get("rows", []))
        if not entries and "name" in data:
            entries = [data]
        for number, entry in enumerate(entries, start=1):
            missing = [k for k in ("name", "block", "command", "pass_when") if k not in entry]
            if missing:
                problems.append(f"{path.name} row {number}: missing {', '.join(missing)}")
                continue
            rows.append(
                Row(
                    name=str(entry["name"]),
                    block=str(entry["block"]),
                    command=str(entry["command"]),
                    pass_when=str(entry["pass_when"]),
                    source=path.name,
                    needs_key=_as_keys(entry.get("needs_key")),
                    timeout=int(entry.get("timeout", DEFAULT_TIMEOUT)),
                )
            )
    order = {name: i for i, name in enumerate(BLOCKS)}
    rows.sort(key=lambda r: order.get(r.first_block, len(order)))
    return rows, problems


# --------------------------------------------------------------------------------------------
# Judging a row
# --------------------------------------------------------------------------------------------

_QUOTED = r"[\"'](.+)[\"']"
_SKIPPED = re.compile(r"(\d+) skipped")
_FAILED = re.compile(r"(\d+) (failed|error|errors)\b")


def judge(rule: str, exit_code: int, output: str) -> tuple[bool, str]:
    """Apply every ``and``-joined clause of ``rule``. Returns (passed, reason if not)."""
    clauses = [c.strip() for c in re.split(r"\s+and\s+", rule.strip(), flags=re.IGNORECASE)]
    for clause in clauses:
        text = clause.lower()
        if match := re.fullmatch(r"exit (?:code|status)(?: is)? (\d+)", text):
            if exit_code != int(match.group(1)):
                return False, f"exit code {exit_code}"
        elif re.fullmatch(r"no tests? (?:were )?skipped|nothing skipped", text):
            skipped = sum(int(n) for n in _SKIPPED.findall(output))
            if skipped:
                return False, f"{skipped} test{'s' if skipped > 1 else ''} skipped (not built yet)"
        elif re.fullmatch(r"no tests? failed", text):
            failed = sum(int(n) for n, _ in _FAILED.findall(output))
            if failed:
                return False, f"{failed} failed"
        elif match := re.fullmatch(rf"output does not contain {_QUOTED}", clause, re.IGNORECASE):
            if match.group(1) in output:
                return False, f"output contains {match.group(1)!r}"
        elif match := re.fullmatch(rf"output contains {_QUOTED}", clause, re.IGNORECASE):
            if match.group(1) not in output:
                return False, f"output lacks {match.group(1)!r}"
        elif match := re.fullmatch(rf"output matches {_QUOTED}", clause, re.IGNORECASE):
            if not re.search(match.group(1), output, re.MULTILINE):
                return False, f"output does not match {match.group(1)!r}"
        else:
            raise RuleError(f"cannot read pass_when clause {clause!r}")
    return True, ""


def find_bash() -> str | None:
    """Git Bash on Windows (never the WSL launcher in System32), bash elsewhere."""
    if os.name != "nt":
        return shutil.which("bash") or "/bin/bash"
    candidates = [shutil.which("bash")]
    for root in (os.environ.get("PROGRAMFILES", r"C:\Program Files"), r"C:\Program Files"):
        candidates += [rf"{root}\Git\bin\bash.exe", rf"{root}\Git\usr\bin\bash.exe"]
    for candidate in candidates:
        if not candidate or not Path(candidate).exists():
            continue
        lowered = candidate.lower()
        if "system32" in lowered or "windowsapps" in lowered:
            continue
        return candidate
    return None


def last_line(output: str) -> str:
    lines = [ln.strip() for ln in output.strip().splitlines() if ln.strip()]
    return lines[-1][:160] if lines else ""


def run_row(row: Row, bash: str | None, logs: Path) -> Result:
    missing = [k for k in row.needs_key if not key_is_set(k)]
    if missing:
        return Result(
            row.name,
            row.block,
            "needs key",
            f"set {', '.join(_spoken(k) for k in missing)} to run it",
            0.0,
            row.command,
            row.source,
            missing_keys=missing,
        )
    if bash is None:
        return Result(
            row.name,
            row.block,
            "red",
            "bash not found; run from Git Bash or WSL",
            0.0,
            row.command,
            row.source,
        )
    started = time.perf_counter()
    try:
        completed = subprocess.run(  # noqa: S603 - rows are repository files, run like make
            [bash, "-c", row.command],
            cwd=REPO,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=row.timeout,
            check=False,
        )
        exit_code, output = completed.returncode, completed.stdout + completed.stderr
    except subprocess.TimeoutExpired as expired:
        exit_code, output = -1, f"timed out after {row.timeout} s\n{expired.stdout or ''}"
    seconds = round(time.perf_counter() - started, 1)
    log = logs / f"{row.slug}.log"
    log.write_text(f"$ {row.command}\n{output}\nexit code {exit_code}\n", encoding="utf-8")
    try:
        passed, reason = judge(row.pass_when, exit_code, output)
    except RuleError as error:
        passed, reason = False, str(error)
    if exit_code == -1:
        passed, reason = False, f"timed out after {row.timeout} s"
    if not passed and exit_code not in (0, -1) and (tail := last_line(output)):
        reason = f"{reason}: {tail}"
    rel = log.relative_to(REPO).as_posix() if log.is_relative_to(REPO) else str(log)
    return Result(
        row.name,
        row.block,
        "green" if passed else "red",
        reason,
        seconds,
        row.command,
        row.source,
        rel,
    )


# --------------------------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------------------------

COLORS = {"green": "32", "red": "31", "needs key": "33"}


def paint(text: str, status: str, enabled: bool) -> str:
    return f"\033[{COLORS[status]}m{text}\033[0m" if enabled else text


def tree_name() -> str:
    """main, or the workspace folder name (workspaces/04-lab and so on)."""
    if REPO.parent.name == "workspaces":
        return f"workspaces/{REPO.name}"
    git = shutil.which("git")
    if git is None:
        return "working tree"
    result = subprocess.run(  # noqa: S603 - fixed command
        [git, "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    branch = result.stdout.strip()
    return branch if result.returncode == 0 and branch else "working tree"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the scorecard rows and print the result.")
    parser.add_argument("--block", action="append", help="only rows of this section, B1 to B6")
    parser.add_argument("--row", action="append", help="only the row with this name")
    parser.add_argument("--list", action="store_true", help="list the rows without running them")
    parser.add_argument("--strict", action="store_true", help="exit 1 unless every row is green")
    parser.add_argument("--json", type=Path, default=OUT / "result.json")
    args = parser.parse_args(argv)

    rows, problems = load_rows()
    if args.block:
        rows = [r for r in rows if any(b.upper() in r.block.upper() for b in args.block)]
    if args.row:
        wanted = {n.lower() for n in args.row}
        rows = [r for r in rows if r.name.lower() in wanted]
    for problem in problems:
        print(f"scorecard: skipped a row definition: {problem}")
    if args.list:
        for row in rows:
            needs = ", ".join(_spoken(k) for k in row.needs_key)
            keys = f"  (needs {needs})" if row.needs_key else ""
            print(f"{row.block:<8} {row.name:<24} {row.command}{keys}")
        return 0

    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    logs = OUT / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    bash = find_bash()
    branch = tree_name()
    stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    print(f"Scorecard for {branch}, {stamp}")
    results: list[Result] = []
    current = None
    for row in rows:
        if row.first_block != current:
            current = row.first_block
            print(f"\n{current} {BLOCKS.get(current, '')}")
        result = run_row(row, bash, logs)
        results.append(result)
        label = paint(f"{result.status:<9}", result.status, color)
        shared = f" ({row.block})" if row.block != row.first_block else ""
        timing = f"{result.seconds:6.1f}s" if result.status != "needs key" else "       "
        line = f"  {label} {row.name + shared:<30}{timing}"
        if result.reason:
            line += f"  {result.reason}"
        print(line, flush=True)

    counts = {s: sum(r.status == s for r in results) for s in ("green", "red", "needs key")}
    print(
        f"\n{counts['green']} green, {counts['red']} red, {counts['needs key']} need a key, "
        f"of {len(results)} rows. Logs in {logs.relative_to(REPO).as_posix()}/"
    )
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(
        json.dumps(
            {
                "tree": branch,
                "run_at": stamp,
                "counts": counts,
                "problems": problems,
                "rows": [asdict(r) for r in results],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    if args.strict and counts["green"] != len(results):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
