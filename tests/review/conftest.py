"""Fixtures for the Section 4 tests: a client with the portability extension loaded."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from policy_advisor.api.app import create_app
from policy_advisor.settings import Settings
from policy_advisor.store.db import Database
from policy_advisor.store.seed import seed_database
from tests.conftest import CORPUS

PORTABILITY = "policy_advisor.portability.api"


@pytest.fixture
def credit_client(app_settings: Settings, database: Database) -> Iterator[TestClient]:
    """Core plus the portability extension, corpus loaded, no policy guards registered."""
    with TestClient(create_app(app_settings, extensions=[PORTABILITY])) as test_client:
        seed_database(database, CORPUS)
        yield test_client
