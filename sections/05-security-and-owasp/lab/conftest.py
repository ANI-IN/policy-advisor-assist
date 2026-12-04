"""Fixtures for the Section 5 tests: apps with and without the security wiring, corpus loaded.

Section 5 lab: the entitlement guard and the security wiring are your work in
this section, so the tests that need them are skipped here, each with its reason
(``pytest -rs`` lists them). They run once the guard and the wiring are written.
"""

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


_BUILT_AT = "built at the end of section 5"
_PAIRS_ENTITLEMENT = f"Section 5 lab: step 5.2, entitlement guard and security wiring; {_BUILT_AT}"
_PAIRS_CONTROLS = f"Section 5 lab: step 5.1, architectural controls in the wiring; {_BUILT_AT}"
_ENTITLEMENT = "test_entitlement.py::"
_SKIPPED_HERE = {
    _ENTITLEMENT + "test_guard_allows_entitled_and_denies_everything_else": _PAIRS_ENTITLEMENT,
    _ENTITLEMENT + "test_wiring_registers_every_b5_hook": _PAIRS_ENTITLEMENT,
    _ENTITLEMENT + "test_policy_id_from_path": _PAIRS_ENTITLEMENT,
    _ENTITLEMENT + "test_own_policy_200_other_policy_403": _PAIRS_ENTITLEMENT,
    _ENTITLEMENT + "test_portability_credit_is_guarded": _PAIRS_ENTITLEMENT,
    _ENTITLEMENT + "test_no_token_on_a_policy_route_is_401": _PAIRS_ENTITLEMENT,
    _ENTITLEMENT + "test_a_child_route_added_without_the_dependency_is_still_guarded": (
        _PAIRS_ENTITLEMENT
    ),
    _ENTITLEMENT + "test_mcp_tool_reports_the_403_for_a_policy_that_is_not_the_callers": (
        _PAIRS_ENTITLEMENT
    ),
    "test_xcustomer.py::test_matrix_finds_no_cross_customer_read": _PAIRS_ENTITLEMENT,
    "test_xcustomer.py::test_full_matrix_every_caller_every_policy": _PAIRS_ENTITLEMENT,
    "test_injection.py::test_current_tree_has_every_control_on": _PAIRS_CONTROLS,
    "test_injection.py::test_current_tree_meets_the_simulator_threshold": _PAIRS_CONTROLS,
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        key = f"{item.path.name}::{item.originalname}"  # type: ignore[attr-defined]
        reason = _SKIPPED_HERE.get(key)
        if reason is not None:
            item.add_marker(pytest.mark.skip(reason=reason))
