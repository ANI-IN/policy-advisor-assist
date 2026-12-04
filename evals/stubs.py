"""The four functions learners write in the section 3 lab, and their stubbed versions.

One transform serves three places, so they never drift apart:

- the lab wheel in the Colab bundle (``evals/bundle.py``), so the library does not hand out
  the answers;
- the starter files in ``sections/03-rag-and-vector-databases/lab``;
- the learner notebook, which shows the same signature and docstring as an exercise cell.

A stub keeps the signature and the docstring and raises ``NotImplementedError`` naming the
notebook step.
"""

from __future__ import annotations

import ast
import inspect
import textwrap
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Exercise:
    step: str
    module: str
    function: str

    @property
    def path(self) -> Path:
        return Path("src") / Path(*self.module.split(".")).with_suffix(".py")

    @property
    def message(self) -> str:
        return f"Notebook step {self.step}: write {self.function}"


EXERCISES = (
    Exercise("1.2", "policy_advisor.retrieval.chunking", "clause_aware_chunks"),
    Exercise("2.3", "policy_advisor.retrieval.fusion", "reciprocal_rank_fusion"),
    Exercise("2.5", "policy_advisor.retrieval.rerank", "rerank_top_n"),
    Exercise("2.4", "policy_advisor.retrieval.filters", "version_filter"),
)


def _function(tree: ast.Module, name: str) -> ast.FunctionDef:
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise LookupError(f"no top-level function {name}")


def stub_source(source: str, function: str, message: str) -> str:
    """``source`` with the body of ``function`` after its docstring replaced by a raise."""
    node = _function(ast.parse(source), function)
    first = node.body[0]
    has_doc = isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
    keep_until = first.end_lineno if has_doc else node.body[0].lineno - 1
    lines = source.splitlines(keepends=True)
    indent = " " * (node.col_offset + 4)
    body_end = node.end_lineno
    if keep_until is None or body_end is None:
        raise ValueError(f"cannot locate the body of {function}")
    stub = f'{indent}raise NotImplementedError("{message}")\n'
    return "".join([*lines[:keep_until], stub, *lines[body_end:]])


def stub_module(root: Path, exercise: Exercise) -> str:
    """The stubbed text of the exercise's module under ``root``."""
    source = (root / exercise.path).read_text(encoding="utf-8")
    return stub_source(source, exercise.function, exercise.message)


def function_source(root: Path, exercise: Exercise) -> str:
    """The repository's own implementation, as the completed notebook shows it."""
    source = (root / exercise.path).read_text(encoding="utf-8")
    node = _function(ast.parse(source), exercise.function)
    start = (node.decorator_list[0].lineno if node.decorator_list else node.lineno) - 1
    lines = source.splitlines(keepends=True)[start : node.end_lineno]
    return textwrap.dedent("".join(lines))


def exercise_source(root: Path, exercise: Exercise) -> str:
    """Signature and docstring with a raise: the learner notebook's exercise cell."""
    return stub_source(function_source(root, exercise), exercise.function, exercise.message)


def is_stub(function: object) -> bool:
    """Whether a function is still the stub (used by the starter test conftest)."""
    try:
        return "raise NotImplementedError(" in inspect.getsource(function)  # type: ignore[arg-type]
    except (OSError, TypeError):
        return False
