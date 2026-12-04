"""Environment check for the lab: ``make precheck``.

Each check runs the real tool instead of printing a version, because endpoint security
policies can block a program that is installed but not allowed to run (design section 11).
Checks run in order and print one line each. A check whose prerequisite failed is skipped, so
the first failure is the one to fix. API keys are optional and reported as such.

Runs with any Python 3.10 or later and the standard library only, so it works before the
project environment exists: on the lab VM (Linux), in WSL 2, in Git Bash on Windows, and on
macOS.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRATCH = REPO / "var" / "precheck"
OPTIONAL_KEYS = (
    (
        "OPENAI_API_KEY",
        "the live answer model and faithfulness judge when Anthropic is not set; OpenAI embeddings",
    ),
    (
        "LANGSMITH_API_KEY",
        "uploading section 3 experiments; the metrics are computed locally without it",
    ),
    (
        "ANTHROPIC_API_KEY",
        "the live answer model and judge (chosen first by PA_LLM_PROVIDER=auto); Claude Code demos",
    ),
)
PORTS = (
    ("API", "PA_API_PORT", 8000),
    ("Postgres", "PA_POSTGRES_PORT", 5432),
    ("Qdrant", "PA_QDRANT_PORT", 6333),
)
MIN_FREE_GB = 5


@dataclass
class Check:
    name: str
    status: str  # PASS, FAIL, WARN, SKIP, OPTIONAL
    detail: str
    fix: str = ""


@dataclass
class Outcome:
    ok: bool
    detail: str
    lines: tuple[str, ...] = ()


def run(command: Sequence[str], timeout: float = 120, env: dict[str, str] | None = None) -> Outcome:
    """Run a command; ok when it exits 0. The detail is its first line of output."""
    try:
        result = subprocess.run(  # noqa: S603 - fixed commands only
            list(command),
            cwd=REPO,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            check=False,
        )
    except FileNotFoundError:
        return Outcome(False, f"{command[0]}: not found")
    except subprocess.TimeoutExpired:
        return Outcome(False, f"{' '.join(command[:3])}: no answer within {timeout:.0f} s")
    except OSError as error:  # for example blocked by an application control policy
        return Outcome(False, f"{command[0]}: {error}")
    output = (result.stdout + "\n" + result.stderr).strip()
    lines = [line for line in output.splitlines() if line.strip()]
    if result.returncode == 0:
        return Outcome(True, lines[0].strip() if lines else "", tuple(lines))
    blocked = next((ln for ln in lines if "Application Control" in ln or "blocked" in ln), None)
    detail = blocked or (lines[-1] if lines else f"exit {result.returncode}")
    return Outcome(False, detail.strip(), tuple(lines))


def which(name: str) -> str | None:
    return shutil.which(name)


def environment_name() -> str:
    system = platform.system()
    if system == "Linux" and "microsoft" in platform.release().lower():
        return "WSL 2 (Linux)"
    if system == "Windows":
        return "Windows, Git Bash" if os.environ.get("MSYSTEM") else "Windows"
    return {"Darwin": "macOS"}.get(system, system)


class Precheck:
    def __init__(self, skip_docker: bool = False) -> None:
        self.results: list[Check] = []
        self.skip_docker = skip_docker
        self.failed: set[str] = set()

    # ---- bookkeeping -------------------------------------------------------------------

    def add(self, check: Check) -> None:
        self.results.append(check)
        if check.status == "FAIL":
            self.failed.add(check.name)
        print(render(check), flush=True)

    def needs(self, name: str, *prerequisites: str) -> bool:
        """Skip ``name`` when a prerequisite failed; returns True when it may run."""
        missing = [p for p in prerequisites if p in self.failed]
        if missing:
            self.add(Check(name, "SKIP", f"needs {', '.join(missing)}"))
            return False
        return True

    def tool(self, name: str, command: Sequence[str], fix: str, timeout: float = 60) -> Outcome:
        outcome = run(command, timeout=timeout)
        self.add(Check(name, "PASS" if outcome.ok else "FAIL", outcome.detail, fix))
        return outcome

    # ---- checks ------------------------------------------------------------------------

    def check_git(self) -> None:
        self.tool("git", ["git", "--version"], "Install Git (on Windows, Git for Windows).")
        if "git" in self.failed:
            return
        if REPO.parent.name == "workspaces":
            return  # a lab or demo workspace has no sections/ folder
        sections = sorted(p.name for p in (REPO / "sections").glob("0[1-5]-*") if p.is_dir())
        self.add(
            Check(
                "sections",
                "PASS" if len(sections) == 5 else "WARN",
                f"{len(sections)} of 5 section folders present",
                "Clone the repository again: git clone, then uv sync.",
            )
        )

    def check_make(self) -> None:
        fix = (
            "Windows: run the lab inside WSL 2 (Ubuntu), where make is installed with "
            "sudo apt install make. Linux: sudo apt install make. macOS: xcode-select --install. "
            "The facilitator VM needs make too: the wrap runs make e2e there."
        )
        self.tool("make", ["make", "--version"], fix)

    def check_uv(self) -> None:
        fix = "Install uv 0.13 or later: https://docs.astral.sh/uv/getting-started/installation/"
        outcome = self.tool("uv", ["uv", "--version"], fix)
        match = re.search(r"(\d+)\.(\d+)", outcome.detail)
        if outcome.ok and match and (int(match.group(1)), int(match.group(2))) < (0, 13):
            self.add(
                Check(
                    "uv version",
                    "WARN",
                    f"{outcome.detail}; uv.lock was written by 0.13",
                    "uv self update",
                )
            )

    def check_python(self) -> None:
        if not self.needs("python 3.12", "uv"):
            return
        found = run(["uv", "python", "find", "3.12"])
        if not found.ok:
            self.add(Check("python 3.12", "FAIL", found.detail, "uv python install 3.12"))
            return
        ran = run([found.detail, "-c", "import sys; print('Python', sys.version.split()[0])"])
        self.add(
            Check(
                "python 3.12",
                "PASS" if ran.ok else "FAIL",
                ran.detail or found.detail,
                "The interpreter exists but will not start. If the message mentions "
                "Application Control, this machine blocks it: use the lab VM.",
            )
        )

    def check_fresh_venv(self) -> None:
        if not self.needs("new venv runs", "python 3.12"):
            return
        target = SCRATCH / "venv"
        shutil.rmtree(target, ignore_errors=True)
        created = run(["uv", "venv", "--quiet", "--python", "3.12", str(target)], timeout=180)
        if not created.ok:
            self.add(Check("new venv runs", "FAIL", created.detail, "Check disk space and rerun."))
            return
        python = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        ran = run([str(python), "-c", "print('a new virtual environment runs')"])
        shutil.rmtree(target, ignore_errors=True)
        self.add(
            Check(
                "new venv runs",
                "PASS" if ran.ok else "FAIL",
                ran.detail,
                "A security policy stops programs inside new virtual environments from "
                "running (Windows Application Control does this). Use the lab VM, or ask "
                "IT to allow the repository folder.",
            )
        )

    def check_project(self) -> None:
        if not self.needs("project env", "uv", "python 3.12"):
            return
        code = (
            "import importlib.metadata as m, policy_advisor, fastapi, sqlalchemy, qdrant_client, "
            "fastembed, hypothesis; print('policy_advisor', m.version('policy-advisor-assist'), "
            "'with fastapi', fastapi.__version__)"
        )
        self.tool(
            "project env",
            ["uv", "run", "--frozen", "python", "-c", code],
            "make install (uv sync --frozen). If it reports a lock mismatch, you are on an "
            "edited pyproject.toml: git status.",
            timeout=600,
        )

    def check_launchers(self) -> None:
        """make targets run pytest, ruff and pyright as python -m modules in the project env."""
        if not self.needs("test runners", "project env"):
            return
        blocked = []
        for tool in ("pytest", "ruff", "pyright"):
            outcome = run(["uv", "run", "--frozen", "python", "-m", tool, "--version"], timeout=300)
            if not outcome.ok:
                blocked.append(f"{tool} ({outcome.detail})")
        if blocked:
            self.add(
                Check(
                    "test runners",
                    "FAIL",
                    "will not start: " + "; ".join(blocked),
                    "If the message mentions Application Control, this machine blocks "
                    "programs in .venv: use the lab VM or WSL 2.",
                )
            )
        else:
            self.add(Check("test runners", "PASS", "pytest, ruff and pyright start"))

    def check_tests(self) -> None:
        if not self.needs("unit tests", "test runners"):
            return
        started = time.monotonic()
        outcome = run(
            [
                "uv",
                "run",
                "--frozen",
                "python",
                "-m",
                "pytest",
                "tests/unit",
                "-q",
                "-x",
                "-m",
                "not slow",
                "-p",
                "no:cacheprovider",
            ],
            timeout=600,
        )
        summary = [ln for ln in outcome.lines if " passed" in ln or " failed" in ln]
        tail = summary[-1].strip("= ") if summary else outcome.detail
        self.add(
            Check(
                "unit tests",
                "PASS" if outcome.ok else "FAIL",
                f"{tail} ({time.monotonic() - started:.0f} s)",
                "uv run --frozen python -m pytest tests/unit -x and read the first failure.",
            )
        )

    def check_models(self) -> None:
        if not self.needs("models", "project env"):
            return
        code = (
            "from fastembed import TextEmbedding\n"
            "from fastembed.rerank.cross_encoder import TextCrossEncoder\n"
            "from policy_advisor.settings import Settings\n"
            "s = Settings()\n"
            "c = 'var/models'\n"
            "e = TextEmbedding(s.embeddings_model, cache_dir=c, local_files_only=True)\n"
            "v = next(iter(e.embed(['room rent sub-limit'])))\n"
            "r = TextCrossEncoder(s.reranker_model, cache_dir=c, local_files_only=True)\n"
            "list(r.rerank('room rent', ['room rent is capped']))\n"
            "print(s.embeddings_model, len(v), 'dimensions;', s.reranker_model, 'scores')\n"
        )
        env = {**os.environ, "HF_HUB_OFFLINE": "1"}
        outcome = run(["uv", "run", "--frozen", "python", "-c", code], timeout=300, env=env)
        self.add(
            Check(
                "models",
                "PASS" if outcome.ok else "FAIL",
                outcome.detail,
                "make models (downloads once into var/models; the lab itself does not download).",
            )
        )

    def check_docker(self) -> None:
        if self.skip_docker:
            self.add(Check("docker", "SKIP", "--skip-docker given; the SQLite fallback is used"))
            self.failed.add("docker")
            return
        outcome = run(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=60)
        detail = f"engine {outcome.detail}" if outcome.ok else outcome.detail
        self.add(
            Check(
                "docker",
                "PASS" if outcome.ok else "FAIL",
                detail,
                "Start Docker Desktop, or sudo systemctl start docker on Linux. Without "
                "Docker the lab falls back to SQLite and Qdrant local mode.",
            )
        )
        if not self.needs("docker compose", "docker"):
            return
        self.tool(
            "docker compose",
            ["docker", "compose", "version", "--short"],
            "Install the Docker Compose v2 plugin.",
        )

    def compose_images(self) -> list[str]:
        listed = subprocess_lines(["docker", "compose", "config", "--images"])
        dockerfile = REPO / "Dockerfile"
        bases = []
        if dockerfile.exists():
            text = dockerfile.read_text(encoding="utf-8")
            bases = re.findall(r"^FROM\s+(\S+)", text, re.MULTILINE)
        return [*listed, *[b for b in bases if ":" in b]]

    def check_images(self) -> None:
        if not self.needs("compose images", "docker compose"):
            return
        images = self.compose_images()
        built = {i for i in images if i.startswith("policy-advisor-assist")}
        missing = [
            i for i in images if i not in built and not run(["docker", "image", "inspect", i]).ok
        ]
        if missing:
            self.add(
                Check(
                    "compose images",
                    "FAIL",
                    f"not pulled: {', '.join(missing)}",
                    "docker compose pull, then make up once to build the API image.",
                )
            )
        else:
            self.add(
                Check("compose images", "PASS", ", ".join(i for i in images if i not in built))
            )
        for image in sorted(built):
            if not run(["docker", "image", "inspect", image]).ok:
                self.add(
                    Check(
                        "api image",
                        "WARN",
                        f"{image} not built yet",
                        "make up builds it once; it needs network for the build.",
                    )
                )

    def check_container(self) -> None:
        if not self.needs("container runs", "compose images"):
            return
        postgres = next((i for i in self.compose_images() if i.startswith("postgres")), None)
        if postgres is None:
            self.add(Check("container runs", "SKIP", "docker-compose.yml names no Postgres image"))
            return
        self.tool(
            "container runs",
            ["docker", "run", "--rm", "--pull", "never", postgres, "postgres", "--version"],
            "Docker cannot start containers: restart Docker, check WSL 2 integration.",
            timeout=180,
        )

    def check_ports(self) -> None:
        published = self.compose_published_ports() if "docker compose" not in self.failed else set()
        busy = []
        for label, variable, default in PORTS:
            port = int(os.environ.get(variable, default))
            if port in published:
                continue
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                try:
                    sock.bind(("127.0.0.1", port))
                except OSError:
                    busy.append(f"{label} {port}")
        ours = sorted(published & {int(os.environ.get(v, d)) for _, v, d in PORTS})
        held = f" ({', '.join(map(str, ours))} held by this project's stack)" if ours else ""
        if busy:
            self.add(
                Check(
                    "ports",
                    "FAIL",
                    f"in use by another program: {', '.join(busy)}",
                    "Stop that program, or choose other ports in .env (PA_API_PORT, "
                    "PA_POSTGRES_PORT, PA_QDRANT_PORT).",
                )
            )
        else:
            ports = ", ".join(str(os.environ.get(v, d)) for _, v, d in PORTS)
            self.add(Check("ports", "PASS", f"{ports} available{held}"))

    def check_localhost(self) -> None:
        """Host-side URLs often say localhost; some machines try IPv6 first and stall."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            port = server.getsockname()[1]
            started = time.perf_counter()
            try:
                socket.create_connection(("localhost", port), timeout=10).close()
            except OSError as error:
                self.add(
                    Check(
                        "localhost",
                        "WARN",
                        f"localhost does not reach 127.0.0.1 ({type(error).__name__})",
                        "Use 127.0.0.1 instead of localhost in PA_DATABASE_URL, "
                        "PA_TEST_DATABASE_URL and PA_API_BASE_URL.",
                    )
                )
                return
            elapsed = time.perf_counter() - started
        if elapsed > 0.5:
            self.add(
                Check(
                    "localhost",
                    "WARN",
                    f"a connection to localhost takes {elapsed:.1f} s here; 127.0.0.1 is direct",
                    "Use 127.0.0.1 instead of localhost in PA_DATABASE_URL, PA_TEST_DATABASE_URL "
                    "and PA_API_BASE_URL; every new connection pays this delay.",
                )
            )
        else:
            self.add(Check("localhost", "PASS", f"localhost connects in {elapsed * 1000:.0f} ms"))

    def compose_published_ports(self) -> set[int]:
        ports: set[int] = set()
        for line in subprocess_lines(["docker", "compose", "ps", "--format", "json"]):
            try:
                entries = json.loads(line)
            except json.JSONDecodeError:
                continue
            for entry in entries if isinstance(entries, list) else [entries]:
                for publisher in entry.get("Publishers") or []:
                    if publisher.get("PublishedPort"):
                        ports.add(int(publisher["PublishedPort"]))
        return ports

    def check_claude(self) -> None:
        self.tool(
            "claude code",
            ["claude", "--version"],
            "Install Claude Code from its setup page and sign in through the route the "
            "program team gave you.",
        )

    def check_disk(self) -> None:
        free_gb = shutil.disk_usage(REPO).free / 1e9
        status = "PASS" if free_gb >= MIN_FREE_GB else "WARN"
        self.add(
            Check(
                "disk space",
                status,
                f"{free_gb:.0f} GB free",
                f"Free at least {MIN_FREE_GB} GB for images, models and test runs.",
            )
        )

    def check_keys(self) -> None:
        dotenv = REPO / ".env"
        in_file = set()
        if dotenv.exists():
            for line in dotenv.read_text(encoding="utf-8", errors="replace").splitlines():
                name, _, value = line.partition("=")
                if value.strip() and not name.strip().startswith("#"):
                    in_file.add(name.strip())
        models = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY")
        model_key_set = any(os.environ.get(key) or key in in_file for key in models)
        for key, purpose in OPTIONAL_KEYS:
            if os.environ.get(key):
                where = "set in this shell"
            elif key in in_file:
                where = "set in .env (the service, the make targets and Docker Compose read it)"
            elif key in models and model_key_set:
                where = f"not set; the other provider's key is used. Needed only for {purpose}"
            else:
                where = f"not set, so the lab runs offline; needed only for {purpose}"
            self.add(Check(key, "OPTIONAL", where))

    # ---- run ---------------------------------------------------------------------------

    def run_all(self) -> int:
        print(
            f"precheck: policy-advisor-assist on {environment_name()}, "
            f"Python {platform.python_version()} for this script"
        )
        steps: list[Callable[[], None]] = [
            self.check_git,
            self.check_make,
            self.check_uv,
            self.check_python,
            self.check_fresh_venv,
            self.check_project,
            self.check_launchers,
            self.check_tests,
            self.check_models,
            self.check_docker,
            self.check_images,
            self.check_container,
            self.check_ports,
            self.check_localhost,
            self.check_claude,
            self.check_disk,
            self.check_keys,
        ]
        for step in steps:
            step()
        failed = [c.name for c in self.results if c.status == "FAIL"]
        passed = sum(c.status == "PASS" for c in self.results)
        warned = sum(c.status == "WARN" for c in self.results)
        optional = sum(c.status == "OPTIONAL" and "not set" in c.detail for c in self.results)
        if failed:
            print(
                color(
                    f"precheck: red, {len(failed)} failed ({', '.join(failed)}). "
                    "Fix the first failure and run make precheck again.",
                    "FAIL",
                )
            )
            return 1
        print(
            color(
                f"precheck: green, {passed} passed, {warned} warnings, "
                f"{optional} optional keys not set",
                "PASS",
            )
        )
        return 0


def subprocess_lines(command: Sequence[str]) -> list[str]:
    try:
        result = subprocess.run(  # noqa: S603 - fixed commands only
            list(command),
            cwd=REPO,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


COLORS = {"PASS": "32", "FAIL": "31", "WARN": "33", "SKIP": "90", "OPTIONAL": "36"}


def color(text: str, status: str) -> str:
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return text
    return f"\033[{COLORS.get(status, '0')}m{text}\033[0m"


def render(check: Check) -> str:
    label = "OPT" if check.status == "OPTIONAL" else check.status
    line = f"  {color(f'{label:<4}', check.status)}  {check.name:<17} {check.detail}"
    if check.status in ("FAIL", "WARN") and check.fix:
        line += f"\n        fix: {check.fix}"
    return line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check this machine can run the Day 1 lab.")
    parser.add_argument(
        "--skip-docker",
        action="store_true",
        help="laptop route without Docker: skip the Docker checks",
    )
    args = parser.parse_args(argv)
    return Precheck(skip_docker=args.skip_docker).run_all()


if __name__ == "__main__":
    sys.exit(main())
