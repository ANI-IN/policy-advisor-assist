"""``make spec``: every acceptance criterion and invariant in the spec has a test."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("spec_coverage", Path("specs/spec_coverage.py"))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


coverage = _module()


def _write(root: Path, spec_text: str, test_text: str) -> tuple[Path, Path]:
    specs, tests = root / "specs", root / "tests"
    specs.mkdir()
    tests.mkdir()
    (specs / "spec.md").write_text(spec_text, encoding="utf-8")
    (tests / "test_x.py").write_text(test_text, encoding="utf-8")
    return specs, tests


def test_the_repository_spec_is_fully_covered(capsys: pytest.CaptureFixture[str]) -> None:
    assert coverage.main([]) == 0
    assert "NO TEST" not in capsys.readouterr().out


def test_an_id_without_a_test_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    specs, tests = _write(
        tmp_path,
        "- **AC-RES-01** one\n- **AC-RES-02** two\n- **INV-3** three\n",
        'import pytest\n\n@pytest.mark.spec("AC-RES-01")\ndef test_one():\n    pass\n'
        '\n@pytest.mark.spec("INV-3")\ndef test_three():\n    pass\n',
    )
    assert coverage.main(["--specs", str(specs), "--tests", str(tests)]) == 1
    out = capsys.readouterr().out
    assert "NO TEST  AC-RES-02" in out
    assert "2 of 3 spec IDs have a test." in out


def test_a_spec_with_no_ids_fails(tmp_path: Path) -> None:
    specs, tests = _write(tmp_path, "# Spec\n\nTo be written in the lab.\n", "")
    assert coverage.main(["--specs", str(specs), "--tests", str(tests)]) == 1
