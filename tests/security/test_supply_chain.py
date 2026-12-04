"""Dependency allow-list, gitleaks configuration, and the two blocked-action demos."""

from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from policy_advisor.security import dependencies, secrets_scan

REPO = Path(".")


def test_dependency_check_passes_on_this_tree() -> None:
    report = dependencies.check(offline=True)
    assert report.findings == []
    assert report.declared > 0
    assert report.locked > 0


def test_allowlist_is_exactly_the_locked_packages(tmp_path: Path) -> None:
    written = tmp_path / "allow.txt"
    dependencies.write_allowlist(path=written)
    assert dependencies.read_allowlist(written) == dependencies.read_allowlist()


def test_a_package_missing_from_the_allowlist_is_blocked(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    original = Path("pyproject.toml").read_text(encoding="utf-8")
    pyproject.write_text(
        original.replace(
            "dependencies = [", 'dependencies = [\n    "policy-advisor-clause-sdk>=1.0",', 1
        ),
        encoding="utf-8",
    )
    report = dependencies.check(pyproject, offline=True)
    assert [f.name for f in report.findings] == ["policy-advisor-clause-sdk"]


def test_a_package_from_outside_pypi_is_blocked(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    text = Path("uv.lock").read_text(encoding="utf-8")
    lock.write_text(
        text.replace(
            'source = { registry = "https://pypi.org/simple" }',
            'source = { git = "https://example.invalid/fork.git" }',
            1,
        ),
        encoding="utf-8",
    )
    report = dependencies.check(lockfile=lock, offline=True)
    assert any("not installed from the PyPI registry" in f.problem for f in report.findings)


def test_normalised_names() -> None:
    assert dependencies.normalise("Typing_Extensions") == "typing-extensions"
    assert dependencies.requirement_name("pydantic[email]>=2") == "pydantic"


def test_gitleaks_config_allows_exactly_the_synthetic_tokens() -> None:
    config = tomllib.loads(Path("security/gitleaks.toml").read_text(encoding="utf-8"))
    assert config["extend"]["useDefault"] is True
    assert secrets_scan.configured_token_regexes() == secrets_scan.expected_token_regexes()
    for pattern in secrets_scan.configured_token_regexes():
        assert pattern.startswith("^")
        assert pattern.endswith("$")
        assert not re.fullmatch(pattern, "synthetic-adv01-0000000000000000")


def test_fake_key_has_the_openai_shape() -> None:
    key = secrets_scan.fake_openai_key()
    assert re.fullmatch(r"sk-[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]{20}", key)


def _docker() -> bool:
    return shutil.which("git") is not None and secrets_scan.docker_available()


@pytest.mark.slow
@pytest.mark.skipif(not _docker(), reason="needs Docker for the gitleaks image")
def test_gitleaks_scan_of_the_working_tree_is_clean() -> None:
    assert secrets_scan.scan(REPO) == 0


@pytest.mark.slow
@pytest.mark.skipif(not _docker(), reason="needs Docker for the gitleaks image and git")
def test_blocked_commit_demo() -> None:
    assert secrets_scan.blocked_commit_demo() == 0


def test_working_tree_scan_skips_only_dotenv(tmp_path: Path) -> None:
    config = tomllib.loads(secrets_scan.write_scan_config(tmp_path).read_text(encoding="utf-8"))
    assert config["extend"]["path"] == "/repo/security/gitleaks.toml"
    (pattern,) = config["allowlists"][0]["paths"]
    assert re.search(pattern, "/repo/.env")
    assert not re.search(pattern, "/repo/.env.example")
    assert not re.search(pattern, "/repo/config/settings.py")


def test_pre_commit_hook_is_executable_in_git() -> None:
    mode = subprocess.run(
        ["git", "ls-files", "-s", "security/git-hooks/pre-commit"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    if not mode:
        pytest.skip("not a git checkout")
    assert mode[0] == "100755"


def test_pre_commit_hook_uses_the_pinned_image_and_config() -> None:
    hook = Path("security/git-hooks/pre-commit").read_text(encoding="utf-8")
    assert "zricethezav/gitleaks:v8.30.1" in hook
    assert "--pre-commit --staged" in hook
    assert "security/gitleaks.toml" in hook
    assert "\r" not in hook
    syntax = subprocess.run(["bash", "-n", "security/git-hooks/pre-commit"], check=False)  # noqa: S607
    assert syntax.returncode == 0
