"""Run mutmut 3 on the rules package and the portability module, on Linux, and report.

mutmut needs a Linux machine here: the lab VM, WSL, Colab, or the python:3.12-slim container.
On Linux this script runs mutmut directly; anywhere else it starts that container with
Docker and runs itself inside it. Standard library only, so it runs before any install.

    python mutation/runner.py run --scope full            # make mutate
    python mutation/runner.py run --scope changed         # make mutate-changed (ADR 0007)
    python mutation/runner.py run --scope check           # make mutate-check (scorecard)
    python mutation/runner.py run --paths src/policy_advisor/portability/credit.py
    python mutation/runner.py results                     # survivors of the last run, with diffs
    python mutation/runner.py browse                      # mutmut browse on the last run

Every run copies the repository into a work directory (``var/mutation/work`` on Linux, a
folder per checkout in a Docker volume otherwise), writes ``mutation/mutmut.cfg`` there as
``setup.cfg`` with ``only_mutate`` set to the modules in scope, runs ``mutmut run``, and writes
``var/mutation/<label>/report.json`` and ``report.md`` in the repository.
"""

# This script exists to start git, uv, docker and mutmut with arguments it builds itself.
# ruff: noqa: S603, S607

from __future__ import annotations

import argparse
import configparser
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CONFIG = REPO / "mutation" / "mutmut.cfg"
IMAGE = os.environ.get("MUTATE_IMAGE", "python:3.12-slim")
WORK_VOLUME = os.environ.get("MUTATE_WORK_VOLUME", "pa-mutation-work")
CACHE_VOLUME = "pa-mutation-cache"
COPY_IGNORE = (
    ".git",
    ".venv",
    "var",
    "mutants",
    "__pycache__",
    ".hypothesis",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "notebooks",
    "setup.cfg",
    ".coverage",
    "htmlcov",
)
# mutmut 3 names mutants <module>.x_<function>__mutmut_<n> or <module>.xǁ<Class>ǁ<method>__...
MUTANT_MODULE = re.compile(r"^(?P<module>[\w.]+?)\.x(?:_|ǁ)")
RESULT_LINE = re.compile(r"^\s*(?P<name>\S+): (?P<status>.+?)\s*$")


# --------------------------------------------------------------------------- scope


def read_config(path: Path = CONFIG) -> configparser.ConfigParser:
    parser = configparser.ConfigParser()
    parser.read(path, encoding="utf-8")
    return parser


def _lines(value: str) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip()]


def in_scope(paths: list[str], config: configparser.ConfigParser) -> list[str]:
    """The paths that match a ``full`` pattern and no ``exclude`` pattern, sorted."""
    include = _lines(config["scope"]["full"])
    exclude = _lines(config["scope"]["exclude"])
    chosen = {
        p.replace("\\", "/")
        for p in paths
        if any(fnmatch.fnmatch(p.replace("\\", "/"), pattern) for pattern in include)
        and not any(fnmatch.fnmatch(p.replace("\\", "/"), pattern) for pattern in exclude)
    }
    return sorted(chosen)


def full_scope(repo: Path, config: configparser.ConfigParser) -> list[str]:
    files = [p.relative_to(repo).as_posix() for p in (repo / "src").rglob("*.py")]
    return in_scope(files, config)


def _git(repo: Path, *args: str) -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return _lines(result.stdout)


def changed_scope(repo: Path, base: str, config: configparser.ConfigParser) -> list[str]:
    """Modules in scope changed since the merge base with ``base``, committed or not."""
    merge_base = _git(repo, "merge-base", base, "HEAD")[0]
    changed = set(_git(repo, "diff", "--name-only", merge_base))
    changed |= set(_git(repo, "ls-files", "--others", "--exclude-standard"))
    return [p for p in in_scope(sorted(changed), config) if (repo / p).exists()]


def test_selection(config: configparser.ConfigParser, paths: list[str]) -> list[str]:
    """The test directories for the modules in ``paths``, in first-seen order."""
    selected: list[str] = []
    for pattern, directories in config["tests"].items():
        if any(fnmatch.fnmatch(p, pattern) for p in paths):
            selected += [d for d in directories.split() if d not in selected]
    return selected


def setup_cfg(config: configparser.ConfigParser, paths: list[str]) -> str:
    """The setup.cfg written into the work copy: [mutmut], only_mutate and test selection."""
    out = configparser.ConfigParser()
    out["mutmut"] = dict(config["mutmut"])
    out["mutmut"]["only_mutate"] = "\n" + "\n".join(paths)
    tests = test_selection(config, paths)
    out["mutmut"]["pytest_add_cli_args_test_selection"] = "\n" + "\n".join(tests)
    lines: list[str] = []
    for key, value in out["mutmut"].items():
        values = _lines(value)
        if len(values) == 1 and "\n" not in value:
            lines.append(f"{key} = {values[0]}")
        else:
            lines.append(f"{key} =")
            lines.extend(f"    {v}" for v in values)
    return "[mutmut]\n" + "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- results


@dataclass
class Summary:
    label: str
    paths: list[str]
    counts: dict[str, int]
    by_module: dict[str, dict[str, int]]
    killed: int
    survived: int
    no_tests: int
    total: int
    score: float | None
    seconds: float
    survivors: list[dict[str, str]] = field(default_factory=list)


def parse_results(text: str) -> dict[str, str]:
    """``mutmut results --all true`` output to {mutant name: status}."""
    results: dict[str, str] = {}
    for line in text.splitlines():
        match = RESULT_LINE.match(line)
        if match and "__mutmut_" in match["name"]:
            results[match["name"]] = match["status"]
    return results


def summarise(label: str, paths: list[str], results: dict[str, str], seconds: float) -> Summary:
    """Counts per status and per module. Score = killed / (killed + survived + no tests)."""
    counts: dict[str, int] = {}
    by_module: dict[str, dict[str, int]] = {}
    for name, status in results.items():
        counts[status] = counts.get(status, 0) + 1
        match = MUTANT_MODULE.match(name)
        module = match["module"] if match else "unknown"
        per = by_module.setdefault(module, {})
        per[status] = per.get(status, 0) + 1
    killed = counts.get("killed", 0)
    survived = counts.get("survived", 0)
    no_tests = counts.get("no tests", 0)
    judged = killed + survived + no_tests
    return Summary(
        label=label,
        paths=paths,
        counts=dict(sorted(counts.items())),
        by_module=dict(sorted(by_module.items())),
        killed=killed,
        survived=survived,
        no_tests=no_tests,
        total=len(results),
        score=round(killed / judged, 4) if judged else None,
        seconds=round(seconds, 1),
    )


def render_markdown(summary: Summary) -> str:
    score = "n/a" if summary.score is None else f"{summary.score:.1%}"
    lines = [
        f"# Mutation run: {summary.label}",
        "",
        f"Modules: {', '.join(summary.paths)}",
        "",
        f"Score: {score}: killed {summary.killed}, survived {summary.survived}, "
        f"no tests {summary.no_tests}, total {summary.total}. "
        "Score = killed / (killed + survived + no tests).",
        f"Wall-clock time of mutmut run: {summary.seconds} s.",
        "",
        "| Status | Count |",
        "|---|---|",
        *[f"| {status} | {count} |" for status, count in summary.counts.items()],
        "",
        "## Survivors",
        "",
    ]
    if not summary.survivors:
        lines.append("None.")
    for survivor in summary.survivors:
        lines += [f"### {survivor['name']} ({survivor['status']})", "", "```diff"]
        lines += [survivor["diff"].rstrip(), "```", ""]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- Linux side


def _copy_tree(repo: Path, tree: Path) -> None:
    if tree.exists():
        shutil.rmtree(tree)
    shutil.copytree(repo, tree, ignore=shutil.ignore_patterns(*COPY_IGNORE))


def _environment(tree: Path, venv: Path, python: str) -> Path:
    """The directory holding mutmut: this interpreter's when it has mutmut (``auto``), or
    a venv synced from uv.lock (``uv``)."""
    if python == "auto":
        has_mutmut = importlib.util.find_spec("mutmut") is not None
        python = "current" if has_mutmut else "uv"
    if python == "current":
        return Path(sys.executable).parent
    uv = shutil.which("uv")
    if uv is None:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "uv"],
            env={**os.environ, "PIP_ROOT_USER_ACTION": "ignore"},
            check=True,
        )
        uv = shutil.which("uv") or str(Path(sys.executable).parent / "uv")
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(venv)}
    subprocess.run([uv, "sync", "--frozen", "--quiet"], cwd=tree, env=env, check=True)
    return venv / "bin"


def inner(args: argparse.Namespace) -> int:
    """Copy, configure, run mutmut, report. Runs on Linux only."""
    if not sys.platform.startswith("linux"):
        raise SystemExit("mutmut runs on Linux here: the lab VM, WSL, Colab or Docker")
    repo, work = Path(args.repo).resolve(), Path(args.work).resolve()
    out = Path(args.out).resolve()
    paths: list[str] = args.paths
    tree = work / "tree"
    _copy_tree(repo, tree)
    config = read_config(repo / "mutation" / "mutmut.cfg")
    (tree / "setup.cfg").write_text(setup_cfg(config, paths), encoding="utf-8")
    bin_dir = _environment(tree, work / "venv", args.python)
    mutmut = str(bin_dir / "mutmut")
    env = {**os.environ, "HYPOTHESIS_PROFILE": "ci", "PYTHONHASHSEED": "0"}
    command = [mutmut, "run"] + (["--max-children", str(args.jobs)] if args.jobs else [])
    print(f"mutmut on {', '.join(paths)}", flush=True)
    started = time.monotonic()
    run = subprocess.run(command, cwd=tree, env=env, check=False)
    seconds = time.monotonic() - started
    listing = subprocess.run(
        [mutmut, "results", "--all", "true"], cwd=tree, env=env, capture_output=True, text=True
    )
    results = parse_results(listing.stdout)
    summary = summarise(args.label, paths, results, seconds)
    for name, status in sorted(results.items()):
        if status in ("survived", "no tests"):
            shown = subprocess.run(
                [mutmut, "show", name], cwd=tree, env=env, capture_output=True, text=True
            )
            summary.survivors.append({"name": name, "status": status, "diff": shown.stdout})
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(asdict(summary), indent=2), encoding="utf-8")
    (out / "report.md").write_text(render_markdown(summary), encoding="utf-8")
    (work / "last-label").write_text(args.label, encoding="utf-8")
    print_summary(summary)
    if run.returncode != 0 and summary.score is None:
        print("mutmut did not test any mutant: see the output above (often a failing test).")
        return run.returncode or 1
    return 0


def print_summary(summary: Summary) -> None:
    score = "n/a" if summary.score is None else f"{summary.score:.1%}"
    print(
        f"\n{summary.label}: score {score}  killed {summary.killed}  survived {summary.survived}"
        f"  no tests {summary.no_tests}  total {summary.total}  in {summary.seconds} s"
    )
    for module, counts in summary.by_module.items():
        print(f"  {module}: {counts}")


# --------------------------------------------------------------------------- host side


def _on_linux(where: str) -> bool:
    if where == "docker":
        return False
    if where == "local":
        return True
    return sys.platform.startswith("linux")


def docker_work_dir(repo: Path = REPO) -> str:
    """This checkout's work directory inside the shared Docker volume.

    Every checkout (the repository, a workspace, an unpacked notebook bundle) gets its own
    folder, so a run from one checkout never deletes the tree another run is using.
    """
    return "/work/" + hashlib.sha256(str(repo).encode("utf-8")).hexdigest()[:12]


def _docker(inner_args: list[str], *, interactive: bool = False) -> int:
    if shutil.which("docker") is None:
        raise SystemExit("Not on Linux and Docker is not available: use the lab VM, WSL or Colab")
    command = [
        "docker",
        "run",
        "--rm",
        *(["-it"] if interactive else []),
        "--mount",
        f"type=bind,source={REPO},target=/repo",
        "--mount",
        f"type=volume,source={WORK_VOLUME},target=/work",
        "--mount",
        f"type=volume,source={CACHE_VOLUME},target=/root/.cache",
        "-e",
        "UV_LINK_MODE=copy",
        "-w",
        "/work",
        IMAGE,
        *inner_args,
    ]
    return subprocess.run(command, check=False).returncode


def resolve_paths(args: argparse.Namespace, config: configparser.ConfigParser) -> list[str]:
    if args.paths:
        return in_scope(args.paths, config) or args.paths
    if args.scope == "full":
        return full_scope(REPO, config)
    if args.scope == "check":
        return [config["scope"]["check"].strip()]
    base = args.base or os.environ.get("MUTATE_BASE") or config["scope"]["base"].strip()
    return changed_scope(REPO, base, config)


def run(args: argparse.Namespace) -> int:
    config = read_config()
    paths = resolve_paths(args, config)
    missing = [p for p in paths if not (REPO / p).exists()]
    if missing:
        print(f"Not in this checkout: {', '.join(missing)}")
        return 2
    if not paths:
        print("No module in the mutation scope changed; nothing to mutate.")
        return 0
    label = args.label or (args.scope if not args.paths else "paths")
    out = f"var/mutation/{label}"
    inner_args = ["--label", label, "--python", args.python, "--jobs", str(args.jobs or 0)]
    if _on_linux(args.where):
        work = REPO / "var" / "mutation" / "work"
        code = inner(
            argparse.Namespace(
                repo=str(REPO),
                work=str(work),
                out=str(REPO / out),
                paths=paths,
                label=label,
                python=args.python,
                jobs=args.jobs,
            )
        )
    else:
        code = _docker(
            [
                "python",
                "/repo/mutation/runner.py",
                "inner",
                "--repo",
                "/repo",
                "--work",
                docker_work_dir(),
                "--out",
                f"/repo/{out}",
                *inner_args,
                *paths,
            ]
        )
    if code == 0 and args.scope == "check" and not args.paths:
        return check_threshold(REPO / out / "report.json", float(config["scope"]["threshold"]))
    return code


def check_threshold(report: Path, threshold: float) -> int:
    summary = json.loads(report.read_text(encoding="utf-8"))
    score = summary["score"] or 0.0
    verdict = "pass" if score >= threshold else "fail"
    print(f"mutation score {score:.1%} against threshold {threshold:.0%}: {verdict}")
    return 0 if score >= threshold else 1


def results(_args: argparse.Namespace) -> int:
    reports = sorted((REPO / "var" / "mutation").glob("*/report.md"), key=os.path.getmtime)
    if not reports:
        print("No mutation report yet: run make mutate first.")
        return 1
    print(reports[-1].read_text(encoding="utf-8"))
    return 0


def browse(args: argparse.Namespace) -> int:
    if _on_linux(args.where):
        tree = REPO / "var" / "mutation" / "work" / "tree"
        mutmut = REPO / "var" / "mutation" / "work" / "venv" / "bin" / "mutmut"
        if not mutmut.exists():
            mutmut = Path(sys.executable).parent / "mutmut"
        return subprocess.run([str(mutmut), "browse"], cwd=tree, check=False).returncode
    work = docker_work_dir()
    return _docker(
        ["bash", "-c", f"cd {work}/tree && {work}/venv/bin/mutmut browse"], interactive=True
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run mutmut 3 on Linux and report.")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="run mutmut and write var/mutation/<label>/")
    run_parser.add_argument("--scope", choices=["full", "changed", "check"], default="full")
    run_parser.add_argument("--base", help="ref to compare against for --scope changed")
    run_parser.add_argument("--paths", nargs="*", default=[], help="explicit modules to mutate")
    run_parser.add_argument("--label", help="report directory name under var/mutation/")
    run_parser.add_argument("--where", choices=["auto", "local", "docker"], default="auto")
    run_parser.add_argument("--python", choices=["auto", "uv", "current"], default="auto")
    run_parser.add_argument("--jobs", type=int, default=0, help="mutmut --max-children")
    run_parser.set_defaults(func=run)

    inner_parser = sub.add_parser("inner", help="internal: the Linux side of run")
    inner_parser.add_argument("--repo", required=True)
    inner_parser.add_argument("--work", required=True)
    inner_parser.add_argument("--out", required=True)
    inner_parser.add_argument("--label", required=True)
    inner_parser.add_argument("--python", choices=["auto", "uv", "current"], default="auto")
    inner_parser.add_argument("--jobs", type=int, default=0)
    inner_parser.add_argument("paths", nargs="+")
    inner_parser.set_defaults(func=inner)

    results_parser = sub.add_parser("results", help="print the latest report")
    results_parser.set_defaults(func=results)

    browse_parser = sub.add_parser("browse", help="mutmut browse on the last run")
    browse_parser.add_argument("--where", choices=["auto", "local", "docker"], default="auto")
    browse_parser.set_defaults(func=browse)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
