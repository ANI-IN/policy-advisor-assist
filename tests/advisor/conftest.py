from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from policy_advisor.api.testing import seeded_client


@pytest.fixture(scope="module")
def app_client() -> Iterator[TestClient]:
    """A seeded app with the advisor extension, Qdrant in memory, the offline answerer."""
    patch = pytest.MonkeyPatch()
    patch.setenv("PA_QDRANT_PATH", ":memory:")
    patch.setenv("PA_LLM_PROVIDER", "offline")
    try:
        client = seeded_client(extensions=["policy_advisor.advisor.api"])
        yield client
        client.app.state.advisor.close()  # type: ignore[attr-defined]
    finally:
        patch.undo()
