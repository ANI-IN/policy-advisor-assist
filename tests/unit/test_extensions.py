"""Extension loading: absent modules are skipped, broken ones fail loudly."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI

from policy_advisor.api.extensions import Registry, load_extensions


@pytest.fixture
def extension_dir(tmp_path: Path) -> Iterator[Path]:
    sys.path.insert(0, str(tmp_path))
    yield tmp_path
    sys.path.remove(str(tmp_path))
    for name in [m for m in sys.modules if m.startswith("pa_test_ext")]:
        del sys.modules[name]


def test_a_missing_extension_is_skipped() -> None:
    assert load_extensions(FastAPI(), Registry(), ["policy_advisor.not_built_yet.api"]) == []


def test_a_present_extension_registers_its_hooks(extension_dir: Path) -> None:
    (extension_dir / "pa_test_ext_ok.py").write_text(
        "def register(app, registry):\n    registry.readiness_checks['ext'] = lambda: True\n",
        encoding="utf-8",
    )
    registry = Registry()
    assert load_extensions(FastAPI(), registry, ["pa_test_ext_ok"]) == ["pa_test_ext_ok"]
    assert registry.readiness_checks["ext"]()


def test_an_extension_with_a_broken_import_is_not_silently_skipped(extension_dir: Path) -> None:
    (extension_dir / "pa_test_ext_broken.py").write_text(
        "import pa_test_ext_dependency_that_does_not_exist\n", encoding="utf-8"
    )
    with pytest.raises(ModuleNotFoundError):
        load_extensions(FastAPI(), Registry(), ["pa_test_ext_broken"])
