"""Builders for policies, claims and wordings used across the core test suites."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from policy_advisor.domain.claim import Claim
from policy_advisor.domain.clauses import WordingDocument, WordingVersion
from policy_advisor.domain.policy import Policy, PolicyTerm, PriorCover
from policy_advisor.store.db import Database
from policy_advisor.store.repository import PolicyRepository, content_hash

CORPUS = Path("corpus/out")


def year_end(start: date) -> date:
    try:
        return start.replace(year=start.year + 1) - timedelta(days=1)
    except ValueError:
        return date(start.year + 1, 2, 28)


def make_policy(
    policy_id: str = "P-9001",
    plan: str = "ALD-BAS",
    issue: date = date(2022, 6, 1),
    *,
    sum_insured: int = 500_000,
    renewals: Sequence[tuple[str, int, int | None]] | None = None,
    prior: list[tuple[str, date, date, int]] | None = None,
    declared: tuple[str, ...] = (),
    premium_mode: str = "annual",
) -> Policy:
    """A policy issued on ``issue``.

    ``renewals`` lists (renewal kind, gap in days, new sum insured or None) for each renewal.
    ``prior`` lists (source, start, end, sum insured) of prior cover.
    """
    steps: list[tuple[str, int, int | None]] = [("new", 0, sum_insured), *(renewals or [])]
    terms = []
    start, si = issue, sum_insured
    for number, (kind, gap, new_si) in enumerate(steps, start=1):
        if number > 1:
            start = year_end(start) + timedelta(days=1 + gap)
        si = new_si or si
        terms.append(
            PolicyTerm.model_validate(
                {
                    "term_no": number,
                    "start": start,
                    "end": year_end(start),
                    "sum_insured": si,
                    "renewal": kind,
                    "premium_mode": premium_mode,
                }
            )
        )
    priors = tuple(
        PriorCover(
            source=source,  # type: ignore[arg-type]
            insurer_code="TEK",
            plan_code="TEK-FAM",
            policy_ref=f"PRIOR-{n}",
            start=p_start,
            end=p_end,
            sum_insured=p_si,
        )
        for n, (source, p_start, p_end, p_si) in enumerate(prior or [])
    )
    return Policy(
        policy_id=policy_id,
        customer_id="C-9001",
        insurer_code=plan[:3],
        plan_code=plan,
        first_inception=priors[0].start if priors else issue,
        issue_date=issue,
        terms=tuple(terms),
        prior_cover=priors,
        declared_conditions=declared,
    )


def line(kind: str, amount: int, description: str = "item") -> dict[str, Any]:
    return {"kind": kind, "description": description, "amount": amount}


def claim_body(
    policy_id: str = "P-9001",
    admission: date = date(2023, 9, 1),
    *,
    category: str | None = "infection_fever",
    lines: list[dict[str, Any]] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """A JSON body for ``POST /coverage/evaluate``; within every limit unless overridden."""
    body: dict[str, Any] = {
        "policy_id": policy_id,
        "admission_date": admission.isoformat(),
        "days": 3,
        "condition_category": category,
        "accident": False,
        "room_category": "twin_sharing",
        "room_tariff_per_day": 3000,
        "icu_days": 0,
        "billing_practice": "room_category",
        "line_items": lines
        or [
            line("room", 9000, "Room, 3 days"),
            line("associated_medical_expense", 20000, "Surgeon"),
            line("pharmacy_consumables", 6000, "Medicines"),
            line("diagnostics", 4000, "Tests"),
        ],
    }
    body.update(fields)
    return body


def make_claim(**kwargs: Any) -> Claim:
    return Claim.model_validate(claim_body(**kwargs))


@cache
def wording_json(plan: str, version: str) -> dict[str, Any]:
    return json.loads((CORPUS / "wordings" / f"{plan}_{version}.json").read_text(encoding="utf-8"))


def wording_document(plan: str, version: str, **changes: Any) -> WordingDocument:
    data = {**wording_json(plan, version), **changes}
    return WordingDocument.model_validate(data)


def as_version(document: WordingDocument) -> WordingVersion:
    """The stored form of a document, without going through a database."""
    return WordingVersion(
        wording_id=document.wording_id,
        insurer_code=document.insurer_code,
        insurer_name=document.insurer_name,
        plan_code=document.plan_code,
        plan_name=document.plan_name,
        version=document.version,
        effective_from=document.effective_from,
        effective_to=document.effective_to,
        content_hash=content_hash(document, exclude={"endorsements"}),
        clauses=document.clauses,
        endorsements=document.endorsements,
    )


@cache
def corpus_versions(plan: str) -> tuple[WordingVersion, ...]:
    paths = sorted((CORPUS / "wordings").glob(f"{plan}_v*.json"))
    return tuple(
        as_version(WordingDocument.model_validate_json(p.read_text(encoding="utf-8")))
        for p in paths
    )


def add_policy(database: Database, policy: Policy) -> None:
    with database.session() as session, session.begin():
        PolicyRepository(session).add(policy)


def evaluate(client: TestClient, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    """POST /coverage/evaluate and return the decision, failing on any non-200 status."""
    response = client.post("/coverage/evaluate", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def codes(decision: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The decision's reasons keyed by reason code."""
    return {r["code"]: r for r in decision["reasons"]}
