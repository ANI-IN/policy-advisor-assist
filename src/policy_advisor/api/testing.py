"""Helpers for tests in every section: a test client over a seeded database, and caller headers.

from policy_advisor.api.testing import auth_headers, seeded_client

client = seeded_client()                     # in-memory SQLite, corpus loaded, core only
client.get("/policies/P-2207", headers=auth_headers("advisor"))
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from fastapi.testclient import TestClient

from policy_advisor.api.app import create_app
from policy_advisor.settings import Settings
from policy_advisor.store.seed import seed_database

DEFAULT_CORPUS = Path("corpus/out")


def make_settings(database_url: str = "sqlite://", corpus: Path = DEFAULT_CORPUS) -> Settings:
    return Settings(database_url=database_url, callers_path=corpus / "callers.json")


def seeded_client(
    database_url: str = "sqlite://",
    *,
    extensions: Sequence[str] | None = (),
    corpus: Path = DEFAULT_CORPUS,
) -> TestClient:
    """A client over a fresh schema with the corpus loaded.

    ``extensions=()`` (the default) runs core only; pass ``None`` for every installed
    extension, or a list of module paths.
    """
    app = create_app(make_settings(database_url, corpus), extensions=extensions)
    app.state.db.create_schema()
    seed_database(app.state.db, corpus)
    return TestClient(app)


def caller_tokens(corpus: Path = DEFAULT_CORPUS) -> list[dict[str, object]]:
    return json.loads((corpus / "callers.json").read_text(encoding="utf-8"))["callers"]


def auth_headers(
    kind: str = "advisor", index: int = 0, corpus: Path = DEFAULT_CORPUS
) -> dict[str, str]:
    """``Authorization`` header for the ``index``-th caller of ``kind`` in callers.json."""
    callers = [c for c in caller_tokens(corpus) if c["kind"] == kind]
    return {"Authorization": f"Bearer {callers[index]['token']}"}
