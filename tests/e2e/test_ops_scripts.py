"""Helpers behind make e2e, make perf and make scorecard."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.e2e import Corpus, percentile, pii_matches, resolution_cases, verhoeff_valid
from scripts.scorecard import (
    Row,
    RuleError,
    dotenv_values,
    find_bash,
    judge,
    key_is_set,
    load_rows,
    run_row,
)


def test_percentile_is_nearest_rank() -> None:
    samples = [float(n) for n in range(1, 101)]
    assert percentile(samples, 50) == 50.0
    assert percentile(samples, 95) == 95.0
    assert percentile([7.0], 95) == 7.0


def test_pii_matches_aadhaar_with_a_valid_check_digit_and_pan() -> None:
    # Synthetic values from corpus/out/claims.json (CLM-00004).
    assert verhoeff_valid("255827805679")
    assert not verhoeff_valid("255827805670")
    found = pii_matches("Aadhaar 2558 2780 5679, PAN MDEPA4249B. Claim CLM-00004, 123400.")
    assert sorted(found) == ["2558 2780 5679", "MDEPA4249B"]
    assert pii_matches("Aadhaar 2558 2780 5670") == []
    assert pii_matches('"request_id": "c2b99d7f17764de397547653960ded4e"') == []


def test_pii_matches_ignore_digits_inside_a_uuid() -> None:
    # Groups 2 to 4 of a UUID can be 12 digits joined by hyphens, the Aadhaar layout. About one
    # random UUID in 3,000 also passes the check digit; a decision id is not personal data.
    groups = next(
        f"2558-4780-9{a}{b}{c}"
        for a in "0123456789"
        for b in "0123456789"
        for c in "0123456789"
        if verhoeff_valid(f"255847809{a}{b}{c}")
    )
    assert pii_matches(groups) == [groups]
    assert pii_matches(f'"decision_id": "7f7f66ef-{groups}-5bd5a8b2c3d4"') == []
    assert pii_matches(f"7f7f66ef-1234-4234-9234-{groups.replace('-', '')}") == []


def test_the_resolution_cases_cover_a_renewal_and_portability() -> None:
    cases = resolution_cases(Corpus())
    assert cases[0][:2] == ("P-2207", "2025-06-01")
    assert "portability" in cases[1][2]
    assert len(cases) == 3


def test_the_version_in_force_uses_inclusive_effective_dates() -> None:
    corpus = Corpus()
    assert corpus.version_in_force("ALD-BAS", "2023-03-31") == "ALD-BAS@v1"
    assert corpus.version_in_force("ALD-BAS", "2023-04-01") == "ALD-BAS@v2"
    assert corpus.version_in_force("ALD-BAS", "2026-11-30") == "ALD-BAS@v3"


@pytest.mark.parametrize(
    ("rule", "code", "output", "expected"),
    [
        ("exit code 0", 0, "", True),
        ("exit code 0", 2, "", False),
        ("exit code 0 and no test skipped", 0, "12 passed, 3 skipped in 1.0s", False),
        ("exit code 0 and no test skipped", 0, "12 passed in 1.0s", True),
        ("no test failed", 1, "1 failed, 2 passed", False),
        ('output contains "attack success rate"', 0, "attack success rate 0/20", True),
        ('output does not contain "LEAK"', 0, "LEAK P-2207", False),
        ('exit code 0 and output matches "recall@5 = 0\\.\\d+"', 0, "recall@5 = 0.91", True),
    ],
)
def test_pass_when_rules(rule: str, code: int, output: str, expected: bool) -> None:
    assert judge(rule, code, output)[0] is expected


def test_an_unknown_pass_when_clause_is_an_error_not_green() -> None:
    with pytest.raises(RuleError, match="cannot read"):
        judge("exit code 0 and looks fine", 0, "")


def test_rows_load_from_every_file_and_sort_by_block(tmp_path: Path) -> None:
    (tmp_path / "b.toml").write_text(
        '[[row]]\nname = "Late"\nblock = "B5"\ncommand = "true"\npass_when = "exit code 0"\n',
        encoding="utf-8",
    )
    (tmp_path / "a.toml").write_text(
        '[[row]]\nname = "Early"\nblock = "B1, B2"\ncommand = "true"\npass_when = "exit code 0"\n'
        '[[row]]\nname = "Broken"\nblock = "B1"\n',
        encoding="utf-8",
    )
    rows, problems = load_rows(tmp_path)
    assert [r.name for r in rows] == ["Early", "Late"]
    assert problems == ["a.toml row 2: missing command, pass_when"]


def test_a_row_without_its_key_needs_a_key_and_is_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PA_TEST_KEY_NOT_SET", raising=False)
    row = Row("Faithfulness", "B3", "exit 1", "exit code 0", "x.toml", ("PA_TEST_KEY_NOT_SET",))
    result = run_row(row, find_bash(), tmp_path)
    assert result.status == "needs key"
    assert result.missing_keys == ["PA_TEST_KEY_NOT_SET"]


def test_a_key_in_dotenv_counts_as_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PA_TEST_KEY_C", raising=False)
    dotenv = tmp_path / ".env"
    dotenv.write_text("# comment\nPA_TEST_KEY_C='set'\nPA_TEST_EMPTY=\n", encoding="utf-8")
    found = dotenv_values(dotenv)
    assert found == {"PA_TEST_KEY_C": "set", "PA_TEST_EMPTY": ""}
    assert key_is_set("PA_TEST_KEY_C", found)
    assert not key_is_set("PA_TEST_EMPTY", found)
    assert not key_is_set("PA_TEST_KEY_C", {})


def test_a_key_requirement_with_alternatives_is_met_by_any_one_of_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PA_TEST_KEY_A", raising=False)
    monkeypatch.delenv("PA_TEST_KEY_B", raising=False)
    row = Row(
        "Faithfulness", "B3", "exit 0", "exit code 0", "x.toml", ("PA_TEST_KEY_A|PA_TEST_KEY_B",)
    )
    unmet = run_row(row, find_bash(), tmp_path)
    assert unmet.status == "needs key"
    assert "PA_TEST_KEY_A or PA_TEST_KEY_B" in unmet.reason
    monkeypatch.setenv("PA_TEST_KEY_B", "set")
    assert run_row(row, find_bash(), tmp_path).status != "needs key"


@pytest.mark.skipif(find_bash() is None, reason="needs bash")
def test_a_row_runs_with_bash_and_is_judged(tmp_path: Path) -> None:
    green = run_row(
        Row("Ok", "B1", "echo 3 passed", "exit code 0", "x.toml"), find_bash(), tmp_path
    )
    red = run_row(
        Row("No", "B1", "echo boom; exit 3", "exit code 0", "x.toml"), find_bash(), tmp_path
    )
    assert (green.status, red.status) == ("green", "red")
    assert red.reason == "exit code 3: boom"
