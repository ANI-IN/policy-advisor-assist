"""Fixtures for the Section 5 tests: apps with and without the security wiring, corpus loaded."""

from __future__ import annotations

import itertools
import json
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from policy_advisor.api.app import create_app
from policy_advisor.security.local_app import close_app, isolated_settings
from policy_advisor.store.seed import seed_database, seed_demo_decision
from tests.conftest import CORPUS

SECURITY = "policy_advisor.security.wiring"
PORTABILITY = "policy_advisor.portability.api"

#: Every extension the service loads, in the service's order (core's EXTENSIONS).
ALL_EXTENSIONS: Sequence[str] | None = None


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[Callable[[Sequence[str] | None], TestClient]]:
    """Build a seeded client with the given extensions (None: every installed extension)."""
    numbers = itertools.count()
    with ExitStack() as stack:

        def build(extensions: Sequence[str] | None) -> TestClient:
            url = f"sqlite:///{(tmp_path / f'b5-{next(numbers)}.db').as_posix()}"
            settings = isolated_settings(url, log_level="WARNING")
            app = create_app(settings, extensions=extensions)
            app.state.db.create_schema()
            seed_database(app.state.db, CORPUS)
            seed_demo_decision(app.state.db, CORPUS)
            stack.callback(close_app, app)
            return stack.enter_context(TestClient(app))

        yield build


@pytest.fixture
def secured(make_client: Callable[[Sequence[str] | None], TestClient]) -> TestClient:
    """The service as deployed: every installed extension, security wiring included."""
    return make_client(ALL_EXTENSIONS)


@pytest.fixture(scope="session")
def callers() -> list[dict[str, Any]]:
    return json.loads((CORPUS / "callers.json").read_text(encoding="utf-8"))["callers"]


def bearer(caller: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {caller['token']}"}
