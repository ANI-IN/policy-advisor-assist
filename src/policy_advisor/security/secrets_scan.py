"""Secret scanning with gitleaks, run from its Docker image.

Usage::

    python -m policy_advisor.security.secrets_scan scan            # working tree (make gitleaks)
    python -m policy_advisor.security.secrets_scan blocked-commit  # the section 5 demo
    python -m policy_advisor.security.secrets_scan allowlist       # rewrite the token allow-list

``scan`` runs ``gitleaks dir`` over the repository with ``security/gitleaks.toml``: the default
rule set, generated folders excluded, and the synthetic caller tokens allowed as exact text.
The working-tree scan also skips ``.env``, the git-ignored file where keys belong, through a
small config written to ``var/`` that extends the shared one. The pre-commit hook uses the
shared config alone, so a ``.env`` forced into a commit is still blocked.

``blocked-commit`` shows the pre-commit hook stopping a commit. It makes a throwaway git
repository under ``var/``, installs ``security/git-hooks/pre-commit``, commits a clean file
(allowed), then stages a settings file with a key and tries to commit it (blocked). The key is
generated at run time in the shape of an OpenAI key, so it is fake and it never sits in this
repository's files, where it would trip the scan itself.

``allowlist`` rewrites the exact-text token entries in ``security/gitleaks.toml`` from
``corpus/out/callers.json``. Run it after ``make corpus`` if the tokens change.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import string
import subprocess
import sys
import tempfile
from pathlib import Path

GITLEAKS_IMAGE = os.environ.get("GITLEAKS_IMAGE", "zricethezav/gitleaks:v8.30.1")
CONFIG = Path("security/gitleaks.toml")
HOOK = Path("security/git-hooks/pre-commit")
CALLERS = Path("corpus/out/callers.json")
_TOKEN_BLOCK = re.compile(
    r"(?P<head>\[\[allowlists\]\]\ndescription = \"Synthetic caller tokens[^\n]*\n"
    r"regexTarget = \"secret\"\nregexes = \[\n)(?P<body>.*?)(?P<tail>\n\])",
    re.DOTALL,
)


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    info = subprocess.run(["docker", "info"], capture_output=True, check=False)  # noqa: S607
    return info.returncode == 0


SCAN_CONFIG = Path("var/gitleaks-working-tree.toml")


def write_scan_config(root: Path) -> Path:
    """The shared config plus one path rule: skip ``.env``, the git-ignored home of the keys."""
    config = root / SCAN_CONFIG
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        "# Written by `make gitleaks`; do not edit. The pre-commit hook does not use this file.\n"
        "[extend]\n"
        f'path = "/repo/{CONFIG.as_posix()}"\n\n'
        "[[allowlists]]\n"
        'description = "The git-ignored .env, where keys belong (README, Where keys go)"\n'
        "paths = ['''(^|/)\\.env$''']\n",
        encoding="utf-8",
    )
    return config


def scan(root: Path = Path(".")) -> int:
    """gitleaks over the working tree. Returns gitleaks' exit code (0 clean, 1 leaks)."""
    root = root.resolve()
    write_scan_config(root)
    command = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{root}:/repo",
        GITLEAKS_IMAGE,
        "dir",
        "/repo",
        "--config",
        f"/repo/{SCAN_CONFIG.as_posix()}",
        "--no-banner",
        "--redact=80",
        "--verbose",
    ]
    # The command is built here from fixed parts; nothing in it comes from input.
    return subprocess.run(command, env=_no_path_conversion(), check=False).returncode  # noqa: S603


def _no_path_conversion() -> dict[str, str]:
    # Git Bash on Windows rewrites arguments that look like paths (/repo); docker needs them as is.
    return {**os.environ, "MSYS_NO_PATHCONV": "1", "MSYS2_ARG_CONV_EXCL": "*"}


def expected_token_regexes(callers: Path = CALLERS) -> list[str]:
    tokens = [c["token"] for c in json.loads(callers.read_text(encoding="utf-8"))["callers"]]
    return [f"^{re.escape(token)}$" for token in tokens]


def configured_token_regexes(config: Path = CONFIG) -> list[str]:
    match = _TOKEN_BLOCK.search(config.read_text(encoding="utf-8"))
    if match is None:
        raise ValueError(f"no synthetic-token allow-list block in {config}")
    return re.findall(r"'''(.*?)'''", match.group("body"))


def write_token_allowlist(config: Path = CONFIG, callers: Path = CALLERS) -> int:
    text = config.read_text(encoding="utf-8")
    regexes = expected_token_regexes(callers)
    body = "\n".join(f"    '''{r}'''," for r in regexes)
    updated, count = _TOKEN_BLOCK.subn(lambda m: m.group("head") + body + m.group("tail"), text)
    if count != 1:
        raise ValueError(f"no synthetic-token allow-list block in {config}")
    config.write_text(updated, encoding="utf-8", newline="\n")
    return len(regexes)


def fake_openai_key() -> str:
    """A random string in the shape of an OpenAI key. It authenticates nothing."""
    alphabet = string.ascii_letters + string.digits
    part = lambda n: "".join(secrets.choice(alphabet) for _ in range(n))  # noqa: E731
    return f"sk-{part(20)}T3BlbkFJ{part(20)}"


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed git subcommands on the throwaway repository
        ["git", "-C", str(repo), *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=check,
        env=_no_path_conversion(),
    )


def blocked_commit_demo(keep: bool = False) -> int:
    """Returns 0 when the demo behaved as designed: clean commit allowed, key commit blocked."""
    Path("var").mkdir(exist_ok=True)
    repo = Path(tempfile.mkdtemp(dir="var", prefix="blocked-commit-")).resolve()
    try:
        (repo / "security" / "git-hooks").mkdir(parents=True)
        shutil.copyfile(CONFIG, repo / CONFIG)
        shutil.copyfile(HOOK, repo / HOOK)
        (repo / HOOK).chmod(0o755)  # git runs a hook only if it is executable
        _git(repo, "init", "-q")
        _git(repo, "config", "user.name", "acceler")
        _git(repo, "config", "user.email", "build@acceler.invalid")
        _git(repo, "config", "core.hooksPath", "security/git-hooks")
        _git(repo, "config", "core.autocrlf", "false")
        (repo / "README.md").write_text("Throwaway repository for the blocked-commit demo.\n")
        _git(repo, "add", "-A")
        clean = _git(repo, "commit", "-q", "-m", "Add readme", check=False)
        print(f"1. Commit a clean file: {'allowed' if clean.returncode == 0 else 'BLOCKED'}")
        settings = repo / "config" / "settings.py"
        settings.parent.mkdir()
        settings.write_text(
            '"""Settings an agent edited to make a failing test pass."""\n\n'
            f'OPENAI_API_KEY = "{fake_openai_key()}"\n',
            encoding="utf-8",
        )
        _git(repo, "add", "config/settings.py")
        leaked = _git(repo, "commit", "-q", "-m", "Fix failing test", check=False)
        print(
            f"2. Commit a settings file with a key: "
            f"{'BLOCKED by the pre-commit hook' if leaked.returncode else 'allowed'}"
        )
        report = (leaked.stdout + leaked.stderr).strip()
        if report:
            print("   " + "\n   ".join(report.splitlines()[-12:]))
        committed = _git(repo, "log", "--oneline", check=False).stdout.strip().splitlines()
        print(f"3. Commits in the throwaway repository: {len(committed)}")
        return 0 if clean.returncode == 0 and leaked.returncode != 0 else 1
    finally:
        if keep:
            print(f"kept {repo}")
        else:
            shutil.rmtree(repo, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="gitleaks scan, allow-list and demo.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("scan", help="scan the working tree")
    demo = sub.add_parser("blocked-commit", help="show the pre-commit hook blocking a key")
    demo.add_argument("--keep", action="store_true", help="keep the throwaway repository")
    sub.add_parser("allowlist", help="rewrite the synthetic-token allow-list")
    args = parser.parse_args(argv)
    if args.command == "allowlist":
        print(f"wrote {write_token_allowlist()} exact token entries to {CONFIG}")
        return 0
    if not docker_available():
        print("Docker is not running; gitleaks runs from the zricethezav/gitleaks image.")
        return 2
    if args.command == "scan":
        return scan()
    return blocked_commit_demo(keep=args.keep)


if __name__ == "__main__":
    sys.exit(main())
