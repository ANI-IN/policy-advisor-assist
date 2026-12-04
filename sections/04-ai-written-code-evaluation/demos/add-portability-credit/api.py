"""``GET /policies/{policy_id}/portability-credit``, registered through the extension registry."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Query

from policy_advisor.api.auth import Caller, get_caller
from policy_advisor.api.extensions import Registry
from policy_advisor.api.problems import problem_responses
from policy_advisor.api.routes import ServiceDep
from policy_advisor.portability.credit import PortabilityCredit, portability_credit

router = APIRouter()


@router.get(
    "/policies/{policy_id}/portability-credit",
    response_model=PortabilityCredit,
    tags=["policies"],
    summary="Waiting-period credit carried from earlier cover, by sum-insured slice",
    responses=problem_responses(401, 403, 404, 422),
)
def get_portability_credit(
    policy_id: str,
    service: ServiceDep,
    as_of: Annotated[
        date,
        Query(description="The date to report on, such as the admission date. Required."),
    ],
    _caller: Caller = Depends(get_caller),
) -> PortabilityCredit:
    """Portability credit for one policy. Requires an authenticated caller, so advisors and
    customers see the credit on their own policies."""
    policy = service.policy(policy_id)
    return portability_credit(policy, service.resolve(policy, as_of))


def register(app: FastAPI, registry: Registry) -> None:
    """Extension hook (see policy_advisor.api.extensions)."""
    del registry
    app.include_router(router)
