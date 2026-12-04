"""The Section 4 review kit: reviewer permissions, review files and the mutation runner's logic.

These tests run on any platform and need neither mutmut nor Docker: they check the parts of
mutation/runner.py that decide what is mutated, which tests run and how the score is read.
"""

from __future__ import annotations

import configparser
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
REVIEW = ROOT / "review"


def _load_runner() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mutation_runner", ROOT / "mutation/runner.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_runner()


@pytest.fixture
def config() -> configparser.ConfigParser:
    return runner.read_config(ROOT / "mutation/mutmut.cfg")


# --------------------------------------------------------------------------- reviewer


def test_reviewer_session_cannot_edit() -> None:
    settings = json.loads((REVIEW / "reviewer/settings.json").read_text(encoding="utf-8"))
    permissions = settings["permissions"]
    assert {"Edit", "MultiEdit", "Write", "NotebookEdit"} <= set(permissions["deny"])
    assert permissions["defaultMode"] == "dontAsk"
    writers = ("Edit", "MultiEdit", "Write", "NotebookEdit")
    assert not [rule for rule in permissions["allow"] if rule.startswith(writers)]


def test_reviewer_bash_allow_list_is_read_only() -> None:
    settings = json.loads((REVIEW / "reviewer/settings.json").read_text(encoding="utf-8"))
    bash = [r for r in settings["permissions"]["allow"] if r.startswith("Bash(")]
    allowed_prefixes = ("Bash(git status", "Bash(git diff", "Bash(git log", "Bash(git show")
    allowed_make = {
        "Bash(make test)",
        "Bash(make review-coverage)",
        "Bash(make mutate-changed)",
        "Bash(make mutate-results)",
    }
    assert all(r.startswith(allowed_prefixes) or r in allowed_make for r in bash)


def test_make_reviewer_uses_the_reviewer_settings_and_instructions() -> None:
    makefile = (ROOT / "mk/review.mk").read_text(encoding="utf-8")
    assert "--settings review/reviewer/settings.json" in makefile
    assert "--permission-mode dontAsk" in makefile
    assert "review/reviewer/instructions.md" in makefile


@pytest.mark.parametrize(
    "name",
    [
        "README.md",
        "anti-slop-checklist.md",
        "pr-add-portability-credit.md",
        "review-template.md",
        "ledger.md",
        "rubric.md",
        "reviewer/instructions.md",
    ],
)
def test_review_file_is_present_and_finished(name: str) -> None:
    text = (REVIEW / name).read_text(encoding="utf-8")
    assert text.startswith("# ")
    unfinished = ("TO" + "DO", "T" + "BD")  # spelled in parts so this file is not flagged
    assert not [marker for marker in unfinished if marker in text]


# --------------------------------------------------------------------------- mutation scope


def test_scope_excludes_package_markers_and_the_route(
    config: configparser.ConfigParser,
) -> None:
    paths = [
        "src/policy_advisor/rules/credits.py",
        "src/policy_advisor/rules/__init__.py",
        "src/policy_advisor/portability/credit.py",
        "src/policy_advisor/portability/api.py",
        "src/policy_advisor/api/routes.py",
        "tests/review/test_portability.py",
    ]
    assert runner.in_scope(paths, config) == [
        "src/policy_advisor/portability/credit.py",
        "src/policy_advisor/rules/credits.py",
    ]


def test_full_scope_is_the_rules_package_and_portability(
    config: configparser.ConfigParser,
) -> None:
    scope = runner.full_scope(ROOT, config)
    assert "src/policy_advisor/rules/credits.py" in scope
    assert all(
        p.startswith(("src/policy_advisor/rules/", "src/policy_advisor/portability/"))
        for p in scope
    )


def test_portability_alone_runs_only_the_review_tests(
    config: configparser.ConfigParser,
) -> None:
    portability = ["src/policy_advisor/portability/credit.py"]
    assert runner.test_selection(config, portability) == ["tests/review"]
    rules = ["src/policy_advisor/rules/credits.py"]
    assert runner.test_selection(config, rules) == [
        "tests/unit",
        "tests/properties",
        "tests/review",
    ]


def test_setup_cfg_names_the_modules_and_the_tests(config: configparser.ConfigParser) -> None:
    text = runner.setup_cfg(config, ["src/policy_advisor/portability/credit.py"])
    written = configparser.ConfigParser()
    written.read_string(text)
    section = written["mutmut"]
    assert section["only_mutate"].split() == ["src/policy_advisor/portability/credit.py"]
    assert section["pytest_add_cli_args_test_selection"].split() == ["tests/review"]
    assert section["source_paths"].strip() == "src"
    assert "corpus" in section["also_copy"].split()


def test_threshold_is_a_fraction(config: configparser.ConfigParser) -> None:
    assert 0 < float(config["scope"]["threshold"]) <= 1


def test_changed_scope_keeps_changed_modules_in_scope(
    config: configparser.ConfigParser, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in ("portability/credit.py", "portability/api.py", "rules/engine.py"):
        (tmp_path / "src/policy_advisor" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "src/policy_advisor" / name).write_text("", encoding="utf-8")
    answers = {
        "merge-base": ["abc123"],
        "diff": [
            "src/policy_advisor/portability/api.py",
            "src/policy_advisor/rules/deduction.py",  # deleted by the change: not mutated
            "tests/review/test_portability.py",
        ],
        "ls-files": ["src/policy_advisor/portability/credit.py"],  # new, not yet committed
    }
    monkeypatch.setattr(runner, "_git", lambda _repo, command, *_args: answers[command])
    assert runner.changed_scope(tmp_path, "start", config) == [
        "src/policy_advisor/portability/credit.py"
    ]


# --------------------------------------------------------------------------- results


LISTING = """\
    policy_advisor.portability.credit.x_slice_credits__mutmut_1: killed
    policy_advisor.portability.credit.x_slice_credits__mutmut_2: survived
    policy_advisor.portability.credit.x_due_date__mutmut_1: no tests
    policy_advisor.rules.credits.x_continuous_chain__mutmut_3: killed
    policy_advisor.rules.credits.x_continuous_chain__mutmut_4: timeout
"""


def test_results_are_parsed_per_mutant() -> None:
    results = runner.parse_results(LISTING + "\nsome other line\n")
    assert len(results) == 5
    assert results["policy_advisor.portability.credit.x_due_date__mutmut_1"] == "no tests"


def test_score_counts_untested_mutants_against_the_tests() -> None:
    summary = runner.summarise("t", [], runner.parse_results(LISTING), 1.0)
    assert (summary.killed, summary.survived, summary.no_tests, summary.total) == (2, 1, 1, 5)
    assert summary.score == 0.5
    assert summary.by_module["policy_advisor.portability.credit"] == {
        "killed": 1,
        "survived": 1,
        "no tests": 1,
    }


def test_no_mutants_gives_no_score() -> None:
    assert runner.summarise("t", [], {}, 0.0).score is None


@pytest.mark.parametrize(("score", "code"), [(0.9, 0), (0.95, 0), (0.8999, 1), (None, 1)])
def test_threshold_check(tmp_path: Path, score: float | None, code: int) -> None:
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"score": score}), encoding="utf-8")
    assert runner.check_threshold(report, 0.9) == code


def test_each_checkout_has_its_own_docker_work_dir(tmp_path: Path) -> None:
    """Two checkouts running at once must not share /work/tree in the Docker volume."""
    first = runner.docker_work_dir(tmp_path / "repo")
    second = runner.docker_work_dir(tmp_path / "workspaces" / "04-add-portability-credit")
    assert first.startswith("/work/")
    assert second.startswith("/work/")
    assert first != second
    assert runner.docker_work_dir(tmp_path / "repo") == first
