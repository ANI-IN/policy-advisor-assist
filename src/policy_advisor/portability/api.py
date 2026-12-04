"""``GET /policies/{policy_id}/portability-credit``, registered through the extension registry.

The route depends on ``authorize_policy`` like every other ``/policies/{policy_id}`` route, so
whatever policy guards are registered run before it answers. Core registers none: the
entitlement guard is Section 5's (``policy_advisor.security.wiring``).
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Query

from policy_advisor.api.auth import Caller, authorize_policy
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
    _caller: Caller = Depends(authorize_policy),
) -> PortabilityCredit:
    """Credit from portability or migration counts only up to the earlier cover's sum insured;
    any increase serves fresh waiting periods (wording clauses 6.3 and 6.4)."""
    policy = service.policy(policy_id)
    return portability_credit(policy, service.resolve(policy, as_of))


def register(app: FastAPI, registry: Registry) -> None:
    """Extension hook (see policy_advisor.api.extensions); the route needs no registry hook."""
    del registry
    app.include_router(router)
