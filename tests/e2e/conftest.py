"""Fixtures for the end-to-end session run in process (``scripts/e2e.py`` runs it over HTTP)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from policy_advisor.api.app import create_app
from policy_advisor.api.testing import make_settings
from policy_advisor.store.db import Database
from policy_advisor.store.seed import seed_database, seed_demo_decision
from scripts.e2e import Callers, Context, Corpus, detect_features

CORPUS = Path("corpus/out")


@pytest.fixture
def session_app(tmp_path: Path) -> Iterator[tuple[TestClient, Database]]:
    """Every installed extension over an empty database (Postgres when PA_TEST_DATABASE_URL)."""
    url = os.environ.get("PA_TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'e2e.db').as_posix()}"
    app = create_app(make_settings(url, CORPUS))
    database: Database = app.state.db
    database.create_schema()
    database.clear()
    with TestClient(app) as client:
        yield client, database
    database.clear()


def in_process_context(client: TestClient, database: Database) -> Context:
    """The session context without HTTP-only stages (MCP client, latency, make injection)."""

    def after_ingest() -> None:
        seed_database(database, CORPUS)
        seed_demo_decision(database, CORPUS)

    openapi = client.get("/openapi.json").json()
    return Context(
        client=client,
        callers=Callers(CORPUS),
        corpus=Corpus(CORPUS),
        features=detect_features(openapi),
        after_ingest=after_ingest,
        logs=lambda: None,
        openapi=openapi,
        latency_requests=0,
    )
