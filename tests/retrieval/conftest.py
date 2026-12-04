from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

import pytest

from policy_advisor.retrieval import chunking, filters, fusion, rerank
from policy_advisor.retrieval.corpus import Corpus
from policy_advisor.retrieval.pipeline import Retriever
from tests.retrieval import offline

#: The functions learners write in the lab (notebook steps 1.2, 2.3, 2.4 and 2.5). In the lab
#: workspace, where they are still stubs, the tests that need them skip with the step to do.
EXERCISES = {
    "clause_aware_chunks": ("1.2", chunking.clause_aware_chunks),
    "reciprocal_rank_fusion": ("2.3", fusion.reciprocal_rank_fusion),
    "rerank_top_n": ("2.5", rerank.rerank_top_n),
    "version_filter": ("2.4", filters.version_filter),
}
NEEDS = {
    "test_fusion.py": ("reciprocal_rank_fusion",),
    "test_chunking.py": ("clause_aware_chunks",),
    "test_cache.py::test_the_committed_cache_covers_every_chunk": ("clause_aware_chunks",),
    "test_filters.py": ("clause_aware_chunks", "version_filter"),
    "test_pipeline.py": tuple(EXERCISES),
    "test_query.py::test_the_final_pipeline_expands_and_traces_it": tuple(EXERCISES),
}


def _is_stub(function: object) -> bool:
    try:
        return "raise NotImplementedError(" in inspect.getsource(function)  # type: ignore[arg-type]
    except (OSError, TypeError):
        return False


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    stubs = {name for name, (_, function) in EXERCISES.items() if _is_stub(function)}
    if not stubs:
        return
    here = Path(__file__).parent
    for item in items:
        if item.path.parent != here:
            continue
        file_name = item.path.name
        needed = [
            name
            for key, names in NEEDS.items()
            if key == file_name or key == f"{file_name}::{item.name}"
            for name in names
            if name in stubs
        ]
        if needed:
            steps = ", ".join(f"step {EXERCISES[n][0]} ({n})" for n in needed)
            item.add_marker(pytest.mark.skip(reason=f"Section 3 lab: notebook {steps} not written"))


@pytest.fixture(scope="session")
def corpus() -> Corpus:
    return offline.corpus()


@pytest.fixture(scope="session")
def retriever() -> Retriever:
    return offline.retriever()


@pytest.fixture(scope="session")
def gold() -> list[dict[str, Any]]:
    return offline.questions("gold")


@pytest.fixture(scope="session")
def version_set() -> list[dict[str, Any]]:
    return offline.questions("version")
