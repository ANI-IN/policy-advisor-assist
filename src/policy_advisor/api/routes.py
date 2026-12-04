"""HTTP routes of the v1 contract (design section 4.3)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from policy_advisor.api.auth import (
    Caller,
    authorize_policy,
    check_policy_access,
    get_caller,
    require_publisher,
)
from policy_advisor.api.problems import ProblemError, problem_responses
from policy_advisor.api.service import CoverageService
from policy_advisor.domain.audit import AuditRecord, ReplayResult
from policy_advisor.domain.claim import Claim
from policy_advisor.domain.clauses import WordingDocument
from policy_advisor.domain.decision import Outcome, Reason, Resolution
from policy_advisor.domain.errors import DecisionNotFound
from policy_advisor.domain.policy import Policy
from policy_advisor.store.db import Database
from policy_advisor.store.repository import WordingRepository

router = APIRouter()


def get_session(request: Request) -> Iterator[Session]:
    database: Database = request.app.state.db
    with database.session() as session:
        yield session


def get_service(request: Request, session: Session = Depends(get_session)) -> CoverageService:
    return CoverageService(session, request.app.state.registry)


SessionDep = Annotated[Session, Depends(get_session)]
ServiceDep = Annotated[CoverageService, Depends(get_service)]


class IngestResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    wording_id: str
    content_hash: str
    created: bool
    endorsements_created: tuple[str, ...]
    endorsements_unchanged: tuple[str, ...]


class EvaluateResponse(BaseModel):
    """The decision returned to the caller. The full rule trace is in the audit record."""

    model_config = ConfigDict(frozen=True)

    decision_id: str
    policy_id: str
    admission_date: date
    wording_id: str
    term_no: int
    outcome: Outcome
    billed: int
    claim_limit: int
    pre_copay_payable: int
    payable: int
    reasons: tuple[Reason, ...]
    missing_information: tuple[str, ...]


class Health(BaseModel):
    status: str


class Readiness(BaseModel):
    status: str
    checks: dict[str, bool]


@router.post(
    "/wordings",
    response_model=IngestResponse,
    status_code=201,
    tags=["wordings"],
    summary="Ingest a wording version and its endorsements",
    responses={
        200: {
            "description": "Identical content was already stored; nothing changed",
            "model": IngestResponse,
        },
        **problem_responses(401, 403, 409, 422),
    },
)
def ingest_wording(
    document: WordingDocument,
    response: Response,
    session: SessionDep,
    _caller: Caller = Depends(require_publisher),
) -> IngestResponse:
    """Publisher callers only; idempotent on content hash; one transaction, all or nothing."""
    with session.begin():
        result = WordingRepository(session).ingest(document)
    if not result.changed:
        response.status_code = 200
    return IngestResponse(
        wording_id=result.wording_id,
        content_hash=result.content_hash,
        created=result.created,
        endorsements_created=result.endorsements_created,
        endorsements_unchanged=result.endorsements_unchanged,
    )


@router.get(
    "/policies/{policy_id}",
    response_model=Policy,
    tags=["policies"],
    summary="Get a policy with its terms and prior cover",
    responses=problem_responses(401, 403, 404),
)
def get_policy(
    policy_id: str, service: ServiceDep, _caller: Caller = Depends(authorize_policy)
) -> Policy:
    return service.policy(policy_id)


@router.get(
    "/policies/{policy_id}/clauses",
    response_model=Resolution,
    tags=["policies"],
    summary="Resolve the clauses in force for a policy on a date",
    responses=problem_responses(401, 403, 404, 422),
)
def get_clauses(
    policy_id: str,
    service: ServiceDep,
    as_of: Annotated[
        date,
        Query(description="The date to resolve for, such as the admission date. Required."),
    ],
    _caller: Caller = Depends(authorize_policy),
) -> Resolution:
    """The wording version in force at the start of the term containing ``as_of``, with the
    endorsements effective on or before that term start."""
    return service.resolve(service.policy(policy_id), as_of)


@router.post(
    "/coverage/evaluate",
    response_model=EvaluateResponse,
    tags=["coverage"],
    summary="Decide whether a claim is covered and the payable amount",
    responses=problem_responses(401, 403, 404, 422),
)
def evaluate_coverage(
    claim: Claim, request: Request, service: ServiceDep, caller: Caller = Depends(get_caller)
) -> EvaluateResponse:
    """Every reason cites a clause id and version. Every decision writes an audit record."""
    check_policy_access(request, caller, claim.policy_id)
    decision_id, decision = service.evaluate_and_record(claim, caller.caller_id)
    return EvaluateResponse(decision_id=decision_id, **decision.model_dump(exclude={"trace"}))


@router.get(
    "/audit/{decision_id}",
    response_model=AuditRecord,
    tags=["audit"],
    summary="Read the audit record of a decision",
    responses=problem_responses(401, 403, 404),
)
def get_audit(
    decision_id: str, request: Request, service: ServiceDep, caller: Caller = Depends(get_caller)
) -> AuditRecord:
    """A decision the caller may not see answers 404, as an unknown decision id does."""
    return _visible_audit_record(request, service, caller, decision_id)


@router.post(
    "/audit/{decision_id}/replay",
    response_model=ReplayResult,
    tags=["audit"],
    summary="Re-run a recorded decision and compare it with the original",
    responses=problem_responses(401, 403, 404, 422),
)
def replay_audit(
    decision_id: str, request: Request, service: ServiceDep, caller: Caller = Depends(get_caller)
) -> ReplayResult:
    """Denied or unknown decisions answer 404; a record that no longer validates answers 422."""
    _visible_audit_record(request, service, caller, decision_id)
    return service.replay(decision_id)


def _visible_audit_record(
    request: Request, service: CoverageService, caller: Caller, decision_id: str
) -> AuditRecord:
    """The audit record, after the policy guards. A guard's denial becomes the same 404 an
    unknown decision id gets, so the audit routes do not reveal which decision ids exist."""
    try:
        record = service.audit_record(decision_id)
        check_policy_access(request, caller, record.decision.policy_id)
    except ProblemError as denied:
        if denied.status != 403:
            raise
        raise DecisionNotFound(f"decision {decision_id} does not exist") from denied
    return record


@router.get("/healthz", response_model=Health, tags=["operations"], summary="Liveness")
def healthz() -> Health:
    return Health(status="ok")


@router.get(
    "/readyz",
    response_model=Readiness,
    tags=["operations"],
    summary="Readiness: database and registered checks",
    responses=problem_responses(503),
)
def readyz(request: Request) -> Readiness:
    database: Database = request.app.state.db
    checks = {"database": database.ping()}
    for name, check in request.app.state.registry.readiness_checks.items():
        try:
            checks[name] = bool(check())
        except Exception:
            checks[name] = False
    if not all(checks.values()):
        raise ProblemError(
            503, "not-ready", "Not ready", "A readiness check failed.", {"checks": checks}
        )
    return Readiness(status="ready", checks=checks)
