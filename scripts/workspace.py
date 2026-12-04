"""Build a section's lab or demo as its own workspace, from this repository and sections/.

    python scripts/workspace.py list
    python scripts/workspace.py lab 03                  # workspaces/03-lab
    python scripts/workspace.py demo 01 naive-deduction # workspaces/01-naive-deduction, then run it
    python scripts/workspace.py run 03-lab -- make test # any command inside a workspace
    python scripts/workspace.py state 2 <dest>          # one state, for checks (no git, no run)
    python scripts/workspace.py clean

The repository's main tree is the finished service. Each sections/NN-*/state.toml says which
paths arrive in that section and which files the section's lab starts from (its lab/ folder),
so the state at the start of any section can be rebuilt from main. State N is the start of
section N; state 6 is the finished service.

A workspace is a plain copy of that state with its own small git repository: the starting
state is the commit tagged `start`, and a demo's change (or the section 4 pull request) is one
commit on top, so `git diff start` shows exactly what the demo changes.

Keys are never copied. Commands run through `run` and `demo` get the variables from the
repository's .env (only those not already set in the shell), and PA_MODELS_DIR points at the
repository's var/models, so the models are downloaded once. Uses only the standard library.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import shutil
import stat
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECTIONS = ROOT / "sections"
WORKSPACES = ROOT / "workspaces"
FINISHED = 6

# Never copied into a workspace: local state, caches, keys, and the files that only make sense
# in the main repository (the section folders and this runner).
SKIP_DIRS = {
    ".venv",
    "var",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".hypothesis",
    "mutants",
    ".ipynb_checkpoints",
    ".mutmut-cache",
    "node_modules",
    "htmlcov",
    ".git",
}
SKIP_TOP = {"sections", "workspaces"}
SKIP_FILES = {".env", ".coverage", "coverage.xml"}
SKIP_PATHS = {"scripts/workspace.py", "mk/sections.mk", "tests/unit/test_workspace.py"}
SKIP_GLOBS = ["*.pyc", "*.pyo", "*.onnx"]

GIT_ID = ("acceler", "build@acceler.invalid")


@dataclass
class Area:
    section: Path
    name: str
    present_from: int
    starter_through: int
    paths: list[str]
    starter: list[dict]


@dataclass
class Demo:
    section: Path
    name: str
    title: str
    base: int
    files: list[dict]
    commands: list[list[str]]
    expect: str
    live: bool = False
    message: str = ""
    body_file: str | None = None
    notes: list[str] = field(default_factory=list)


def section_dirs() -> list[Path]:
    return sorted(p for p in SECTIONS.iterdir() if p.is_dir() and p.name[:2].isdigit())


def find_section(number: str) -> Path:
    number = number.zfill(2)
    for d in section_dirs():
        if d.name.startswith(number + "-"):
            return d
    raise SystemExit(f"no section {number}; see: python scripts/workspace.py list")


def load_areas() -> list[Area]:
    areas = []
    for d in section_dirs():
        data = tomllib.loads((d / "state.toml").read_text(encoding="utf-8"))
        for a in data.get("area", []):
            areas.append(
                Area(
                    d,
                    a["name"],
                    a["present_from"],
                    a["starter_through"],
                    a.get("paths", []),
                    a.get("starter", []),
                )
            )
    return areas


def parse_base(text: str) -> int:
    """'start of 03' is state 3; 'end of 03' is state 4; 'finished' is state 6."""
    text = text.strip().lower()
    if text == "finished":
        return FINISHED
    kind, _, number = text.rpartition(" of ")
    n = int(number)
    if kind == "start":
        return n
    if kind == "end":
        return n + 1
    raise SystemExit(f"base must be 'start of NN', 'end of NN' or 'finished', not {text!r}")


def load_demo(section: Path, name: str) -> Demo:
    path = section / "demos" / name / "demo.toml"
    if not path.exists():
        names = ", ".join(sorted(p.parent.name for p in (section / "demos").glob("*/demo.toml")))
        raise SystemExit(f"no demo {name!r} in {section.name}; demos here: {names or 'none'}")
    d = tomllib.loads(path.read_text(encoding="utf-8"))
    return Demo(
        section,
        name,
        d["title"],
        parse_base(d["base"]),
        d.get("files", []),
        d.get("commands", []),
        d.get("expect", ""),
        d.get("live", False),
        d.get("message", f"Demo: {name}"),
        d.get("body_file"),
        d.get("notes", []),
    )


# --- copying ---------------------------------------------------------------------------------


def _force_remove(function, path, _exc) -> None:
    os.chmod(path, stat.S_IWRITE)
    function(path)


def rmtree(path: Path) -> None:
    shutil.rmtree(path, onexc=_force_remove)


def copy_repo(dest: Path) -> None:
    for root, dirs, files in os.walk(ROOT):
        rel = Path(root).relative_to(ROOT)
        top = rel == Path(".")
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not (top and d in SKIP_TOP)]
        (dest / rel).mkdir(parents=True, exist_ok=True)
        for name in files:
            rel_file = (rel / name).as_posix()
            if (
                name in SKIP_FILES
                or rel_file in SKIP_PATHS
                or any(fnmatch.fnmatch(name, g) for g in SKIP_GLOBS)
            ):
                continue
            shutil.copy2(Path(root) / name, dest / rel / name)


def remove(dest: Path, rel: str) -> None:
    target = dest / rel.rstrip("/")
    if target.is_dir():
        rmtree(target)
    elif target.exists():
        target.unlink()


def apply_entry(dest: Path, folder: Path, entry: dict) -> None:
    if entry.get("delete"):
        remove(dest, entry["path"])
        return
    source = folder / entry["source"]
    if not source.exists():
        raise SystemExit(f"missing file: {source.relative_to(ROOT)}")
    target = dest / entry["path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def materialise(state: int, dest: Path) -> None:
    """Write the repository as it stands at the start of section `state` into `dest`."""
    if not 1 <= state <= FINISHED:
        raise SystemExit(f"state must be 1 to {FINISHED}")
    areas = load_areas()
    copy_repo(dest)
    # Starter files: the section that opens here is applied last, so its files win.
    for area in sorted(areas, key=lambda a: a.starter_through, reverse=True):
        if area.starter_through >= state:
            for entry in area.starter:
                apply_entry(dest, area.section, entry)
    for area in areas:
        if area.present_from > state:
            for rel in area.paths:
                remove(dest, rel)


# --- git inside a workspace ------------------------------------------------------------------


def git(dest: Path, *args: str) -> None:
    exe = shutil.which("git") or "git"
    subprocess.run([exe, *args], cwd=dest, check=True, capture_output=True, text=True)  # noqa: S603


def git_init(dest: Path, message: str) -> None:
    git(dest, "init", "-q", "-b", "main")
    # Your own git identity stays in charge of your commits; only the starting commit and
    # the demo commits are made under the runner's name (see commit()).
    for key, value in (("core.autocrlf", "false"), ("commit.gpgsign", "false")):
        git(dest, "config", key, value)
    commit(dest, message)
    git(dest, "tag", "start")


def commit(dest: Path, message: str, body: str | None = None) -> None:
    git(dest, "add", "-A")
    identity = ["-c", f"user.name={GIT_ID[0]}", "-c", f"user.email={GIT_ID[1]}"]
    args = [*identity, "commit", "-q", "--allow-empty", "-m", message]
    if body:
        args += ["-m", body]
    git(dest, *args)


def apply_demo(dest: Path, demo: Demo) -> None:
    for entry in demo.files:
        apply_entry(dest, demo.section / "demos" / demo.name, entry)
    body = None
    if demo.body_file:
        body_path = dest / demo.body_file
        body = body_path.read_text(encoding="utf-8") if body_path.exists() else None
    commit(dest, demo.message, body)


def fresh(dest: Path, force: bool) -> None:
    if dest.exists():
        if not force:
            raise SystemExit(
                f"{dest.relative_to(ROOT)} exists; add --force to rebuild it "
                "(this deletes your changes there)"
            )
        rmtree(dest)
    dest.mkdir(parents=True)


# --- running ---------------------------------------------------------------------------------


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def run_env() -> dict[str, str]:
    env = dict(os.environ)
    for key, value in read_env_file(ROOT / ".env").items():
        env.setdefault(key, value)
    models = Path(env.get("PA_MODELS_DIR", "var/models"))
    env["PA_MODELS_DIR"] = str(models if models.is_absolute() else ROOT / models)
    env.pop("VIRTUAL_ENV", None)  # uv picks the workspace's own .venv
    return env


# Matches policy_advisor.mcp.dryrun.SETUP_ERROR: a demo step that could not start.
SETUP_ERROR = 78


def run_in(dest: Path, command: list[str]) -> int:
    print(f"\n$ {' '.join(command)}    (in {dest.relative_to(ROOT).as_posix()})", flush=True)
    exe = shutil.which(command[0]) or command[0]
    # The command comes from the section's own demo.toml or from the person at the keyboard.
    return subprocess.run([exe, *command[1:]], cwd=dest, env=run_env()).returncode  # noqa: S603


def uv_run(*args: str) -> list[str]:
    return ["uv", "run", "--frozen", *args]


# --- commands --------------------------------------------------------------------------------


def cmd_list(_: argparse.Namespace) -> int:
    for d in section_dirs():
        print(d.name)
        print(f"  lab:   make lab SECTION={d.name[:2]}")
        for demo_file in sorted((d / "demos").glob("*/demo.toml")):
            demo = load_demo(d, demo_file.parent.name)
            live = "  (live model)" if demo.live else ""
            command = f"make demo SECTION={d.name[:2]} NAME={demo.name}"
            print(f"  demo:  {command:<52}{demo.title}{live}")
    return 0


def cmd_lab(a: argparse.Namespace) -> int:
    section = find_section(a.section)
    n = int(section.name[:2])
    dest = WORKSPACES / f"{section.name[:2]}-lab"
    fresh(dest, a.force)
    materialise(n, dest)
    git_init(dest, f"Start of section {section.name[:2]}")
    conf = tomllib.loads((section / "state.toml").read_text(encoding="utf-8")).get("lab", {})
    if conf.get("apply_demo"):
        apply_demo(dest, load_demo(section, conf["apply_demo"]))
    rel = dest.relative_to(ROOT).as_posix()
    print(f"Lab workspace ready: {rel}")
    print(f"Open it in a terminal (cd {rel}), then: make install && make seed && make test")
    print(f"Instructions: sections/{section.name}/README.md")
    return 0


def cmd_demo(a: argparse.Namespace) -> int:
    section = find_section(a.section)
    demo = load_demo(section, a.name)
    dest = WORKSPACES / f"{section.name[:2]}-{demo.name}"
    fresh(dest, True)
    materialise(demo.base, dest)
    git_init(dest, "Starting state")
    apply_demo(dest, demo)
    print(f"Demo: {demo.title}")
    print(f"Workspace: {dest.relative_to(ROOT).as_posix()}  (git diff start shows the change)")
    if a.no_run:
        return 0
    setup_failed = False
    for command in demo.commands:
        # Planned test failures are the point of most demos; a run that could not start is not.
        setup_failed = run_in(dest, command) == SETUP_ERROR or setup_failed
    print(f"\nWhat to look for: {demo.expect}")
    if setup_failed:
        print("\nThis demo did not run: a step could not start (see the message above).")
        return SETUP_ERROR
    return 0


def cmd_run(a: argparse.Namespace) -> int:
    dest = WORKSPACES / a.workspace
    if not dest.is_dir():
        raise SystemExit(f"no workspace {a.workspace}; build it with lab or demo first")
    command = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not command:
        raise SystemExit("give a command after --")
    return run_in(dest, command)


def cmd_state(a: argparse.Namespace) -> int:
    dest = Path(a.dest).resolve()
    fresh_dest = dest.exists() and any(dest.iterdir())
    if fresh_dest:
        raise SystemExit(f"{dest} is not empty")
    dest.mkdir(parents=True, exist_ok=True)
    materialise(a.state, dest)
    if a.demo:
        section_no, _, name = a.demo.partition("/")
        demo = load_demo(find_section(section_no), name)
        for entry in demo.files:
            apply_entry(dest, demo.section / "demos" / demo.name, entry)
    return 0


def cmd_clean(_: argparse.Namespace) -> int:
    if WORKSPACES.exists():
        rmtree(WORKSPACES)
    print("workspaces/ removed")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="what", required=True)
    sub.add_parser("list", help="every section, its lab and its demos").set_defaults(fn=cmd_list)
    lab = sub.add_parser("lab", help="build workspaces/NN-lab, the section's starting point")
    lab.add_argument("section")
    lab.add_argument("--force", action="store_true", help="rebuild, deleting your changes there")
    lab.set_defaults(fn=cmd_lab)
    demo = sub.add_parser("demo", help="build workspaces/NN-<name> and run the demo")
    demo.add_argument("section")
    demo.add_argument("name")
    demo.add_argument("--no-run", action="store_true", help="build only")
    demo.set_defaults(fn=cmd_demo)
    run = sub.add_parser("run", help="run a command inside a workspace, with the keys from .env")
    run.add_argument("workspace")
    run.add_argument("command", nargs=argparse.REMAINDER)
    run.set_defaults(fn=cmd_run)
    state = sub.add_parser("state", help="write one state (1 to 6) into an empty folder")
    state.add_argument("state", type=int)
    state.add_argument("dest")
    state.add_argument("--demo", help="also apply a demo's files, as NN/name")
    state.set_defaults(fn=cmd_state)
    sub.add_parser("clean", help="delete workspaces/").set_defaults(fn=cmd_clean)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
