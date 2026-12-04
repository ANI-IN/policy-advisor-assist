"""List acceptance criteria and invariants that no test claims: ``python specs/spec_coverage.py``.

IDs are defined in ``specs/spec.md`` and in any ``specs/*.spec.md`` that a later block adds,
as list items that start with the bold ID, for example ``- **AC-RES-03** ...``. A test claims
an ID with ``@pytest.mark.spec("AC-RES-03")``. The scan reads test source with ``ast``, so it
runs in a second and needs no database.

Exit status 1 when any ID has no test, or when the spec defines no IDs at all.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections import defaultdict
from pathlib import Path

ID_LINE = re.compile(r"^\s*- \*\*((?:AC-[A-Z]+-\d{2})|(?:INV-\d+))\*\*", re.MULTILINE)


def defined_ids(specs: Path) -> list[str]:
    """IDs in spec order, from spec.md first and then any *.spec.md files."""
    files = [specs / "spec.md", *sorted(specs.glob("*.spec.md"))]
    ids: list[str] = []
    for path in files:
        if path.exists():
            ids.extend(m for m in ID_LINE.findall(path.read_text(encoding="utf-8")) if m not in ids)
    return ids


def _spec_marks(node: ast.AST) -> list[str]:
    """IDs from ``pytest.mark.spec("...")`` decorators on a test function."""
    found = []
    decorators = getattr(node, "decorator_list", [])
    for decorator in decorators:
        if (
            isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Attribute)
            and decorator.func.attr == "spec"
            and decorator.args
            and isinstance(decorator.args[0], ast.Constant)
            and isinstance(decorator.args[0].value, str)
        ):
            found.append(decorator.args[0].value)
    return found


def claimed_ids(tests: Path) -> dict[str, list[str]]:
    """Map each claimed ID to the tests that claim it (``path::function``)."""
    claims: dict[str, list[str]] = defaultdict(list)
    for path in sorted(tests.rglob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                for spec_id in _spec_marks(node):
                    claims[spec_id].append(f"{path.as_posix()}::{node.name}")
    return dict(claims)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="List acceptance criteria and invariants that no test claims."
    )
    parser.add_argument("--specs", type=Path, default=Path("specs"))
    parser.add_argument("--tests", type=Path, default=Path("tests"))
    parser.add_argument("--verbose", action="store_true", help="also list covered IDs")
    args = parser.parse_args(argv)

    ids = defined_ids(args.specs)
    claims = claimed_ids(args.tests)
    if not ids:
        print(f"No acceptance criteria found in {args.specs / 'spec.md'}.")
        return 1
    missing = [i for i in ids if i not in claims]
    unknown = sorted(set(claims) - set(ids))
    for spec_id in ids:
        if spec_id in claims and args.verbose:
            print(f"ok       {spec_id:<11} {', '.join(claims[spec_id])}")
    for spec_id in missing:
        print(f"NO TEST  {spec_id}")
    for spec_id in unknown:
        print(f"unknown  {spec_id:<11} claimed by {', '.join(claims[spec_id])} but not in the spec")
    print(f"{len(ids) - len(missing)} of {len(ids)} spec IDs have a test.")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
