"""The cross-customer matrix: zero successful reads with the security wiring, many without."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import pytest
from fastapi.testclient import TestClient

from policy_advisor.security.matrix import format_report, run_matrix
from tests.security.conftest import PORTABILITY


def test_matrix_finds_no_cross_customer_read(secured: TestClient) -> None:
    report = run_matrix(secured, policy_limit=15)
    assert report.total_cross_reads == 0, format_report(report)
    assert sum(report.entitled_total.values()) > 0
    assert report.entitled_ok == report.entitled_total, format_report(report)


def test_matrix_detects_reads_when_no_guard_is_registered(
    make_client: Callable[[Sequence[str] | None], TestClient],
) -> None:
    report = run_matrix(make_client([PORTABILITY]), policy_limit=5)
    assert report.cross_reads["/policies/{policy_id}"] > 0
    assert report.total_cross_reads > 0


@pytest.mark.slow
def test_full_matrix_every_caller_every_policy(secured: TestClient) -> None:
    report = run_matrix(secured)
    assert report.policies == 200
    assert report.total_cross_reads == 0, format_report(report)
    assert report.entitled_ok == report.entitled_total
