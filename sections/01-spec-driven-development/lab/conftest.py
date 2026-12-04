"""Shared fixtures and Hypothesis profiles.

Database: SQLite in a temporary file by default. Set ``PA_TEST_DATABASE_URL`` to a Postgres
URL to run the same tests on Postgres (``make test-postgres``).

Hypothesis: the ``ci`` profile is derandomised so CI runs repeat exactly; ``dev`` draws a
fresh random seed each run. ``CI`` in the environment selects ``ci``; ``HYPOTHESIS_PROFILE``
overrides both.

Section 1 lab: tests for code that is not built yet are skipped with the reason shown by
``pytest -rs``. Resolution (ticket T2) is your work in Section 1; the rules engine and the
audit trail that depend on it arrive at the end of section 1.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import settings

from policy_advisor.api.app import create_app
from policy_advisor.api.testing import auth_headers, make_settings
from policy_advisor.settings import Settings
from policy_advisor.store.db import Database
from policy_advisor.store.seed import seed_database

settings.register_profile("ci", derandomize=True, max_examples=100, deadline=None, print_blob=True)
settings.register_profile("dev", max_examples=100, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci" if os.environ.get("CI") else "dev"))

CORPUS = Path("corpus/out")
POSTGRES_URL = os.environ.get("PA_TEST_DATABASE_URL")

#: Spec IDs whose code is the learner's ticket T2 in Section 1.
PAIRS_WORK = ("AC-RES-",)
#: Spec IDs that need the rules engine or the audit trail, or the committed contract
#: (openapi/v1.yaml is generated and committed at the end of section 1).
BUILT_LATER = (
    "AC-EVA-",
    "AC-CRD-",
    "AC-AUD-",
    "AC-API-02",
    "AC-API-03",
    "AC-API-07",
    "AC-API-10",
    "AC-CON-",
    "INV-1",
    "INV-2",
    "INV-5",
)
#: Tests without a spec ID that need the resolver, the engine or a written spec.
BUILT_LATER_TESTS = {
    "test_generation_is_deterministic_and_matches_the_committed_output",
    "test_each_claim_scenario_produces_the_outcome_it_was_built_for",
    "test_the_repository_spec_is_fully_covered",
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        ids = [str(mark.args[0]) for mark in item.iter_markers("spec") if mark.args]
        if any(i.startswith(PAIRS_WORK) for i in ids):
            item.add_marker(pytest.mark.skip(reason="Section 1 lab: ticket T2 (as-of resolution)"))
        elif any(i.startswith(BUILT_LATER) for i in ids) or item.name in BUILT_LATER_TESTS:
            item.add_marker(pytest.mark.skip(reason="built at the end of section 1"))


@pytest.fixture(scope="session")
def shared_database() -> Iterator[Database]:
    """One database for property tests; call ``clear()`` at the start of each example."""
    database = Database(POSTGRES_URL or "sqlite://")
    database.create_schema()
    yield database
    database.clear()
    database.dispose()


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    database = Database(POSTGRES_URL or f"sqlite:///{(tmp_path / 'pa.db').as_posix()}")
    database.create_schema()
    database.clear()
    yield database
    database.clear()
    database.dispose()


@pytest.fixture
def app_settings(database: Database) -> Settings:
    return make_settings(database.url, CORPUS)


@pytest.fixture
def client(app_settings: Settings) -> Iterator[TestClient]:
    """Core only (no extensions), empty database."""
    with TestClient(create_app(app_settings, extensions=())) as test_client:
        yield test_client


@pytest.fixture
def seeded(client: TestClient, database: Database) -> TestClient:
    """Core only, corpus loaded."""
    seed_database(database, CORPUS)
    return client


@pytest.fixture
def advisor() -> dict[str, str]:
    return auth_headers("advisor", 0, CORPUS)


@pytest.fixture
def customer() -> dict[str, str]:
    return auth_headers("customer", 0, CORPUS)


@pytest.fixture
def publisher() -> dict[str, str]:
    """The caller that may publish wordings (``POST /wordings``)."""
    return auth_headers("publisher", 0, CORPUS)
