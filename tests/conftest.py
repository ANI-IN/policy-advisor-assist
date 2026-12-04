"""Shared fixtures and Hypothesis profiles.

Database: SQLite in a temporary file by default. Set ``PA_TEST_DATABASE_URL`` to a Postgres
URL to run the same tests on Postgres (``make test-postgres``).

Hypothesis: the ``ci`` profile is derandomised so CI runs repeat exactly; ``dev`` draws a
fresh random seed each run. ``CI`` in the environment selects ``ci``; ``HYPOTHESIS_PROFILE``
overrides both.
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

# Tests never call a model provider, even when a key is set for the live demos: every app,
# subprocess and script started from a test uses the offline answerer. Tests of provider
# selection unset this themselves (tests/advisor/test_providers.py).
os.environ["PA_LLM_PROVIDER"] = "offline"


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """In-process settings ignore the repository's ``.env``.

    Learners keep their real keys in ``.env`` for the live demos. A test that needs a key, or
    needs none, sets it itself, so the same tests pass with or without a ``.env``.
    """
    monkeypatch.setitem(Settings.model_config, "env_file", None)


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
