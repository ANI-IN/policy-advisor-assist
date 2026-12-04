"""Entitlement: a caller reaches only the policies it is entitled to.

Two pieces, both registered by ``policy_advisor.security.wiring``:

``entitlement_guard``
    A policy guard (``Registry.policy_guards``). Core runs every guard before it serves
    ``/policies/{policy_id}``, ``/policies/{policy_id}/clauses``, ``/coverage/evaluate`` and the
    audit routes, and any extension route that calls ``check_policy_access`` or depends on
    ``authorize_policy``. Advisors reach the book they are assigned; customers reach only their
    own policies. Both lists come from the caller's token (``Caller.entitled_policy_ids``,
    generated into ``corpus/out/callers.json``). A policy the caller does not hold gets 403,
    whether or not it exists, so the answer does not reveal which policy ids are real.

``PolicyRouteGuard``
    Middleware that runs the same guards for every request under ``/policies/{policy_id}``,
    before any route code. A route added later under that prefix is covered even if its
    author forgot the dependency; that is how the portability-credit endpoint from the section 4
    pull request was exposed. The guard decides; this only makes sure it is asked.
"""

from __future__ import annotations

import re

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from policy_advisor.api.auth import Caller, caller_from_header
from policy_advisor.api.problems import Forbidden, ProblemError, problem_response


def entitlement_guard(caller: Caller, policy_id: str) -> None:
    """Deny unless ``policy_id`` is one of the caller's entitled policies."""
    if policy_id not in caller.entitled_policy_ids:
        raise Forbidden(f"Caller {caller.caller_id} is not entitled to policy {policy_id}.")


_POLICY_PATH = re.compile(r"^/policies/(?P<policy_id>[^/]+)(?:/.*)?$")


def policy_id_from_path(path: str) -> str | None:
    """The ``policy_id`` segment of a ``/policies/{policy_id}[/...]`` path, or None."""
    match = _POLICY_PATH.match(path)
    return match.group("policy_id") if match else None


class PolicyRouteGuard(BaseHTTPMiddleware):
    """Runs the registered policy guards for every route under ``/policies/{policy_id}``.

    No valid token gives 401, a guard that denies gives its problem (403), both as RFC 9457
    problem responses. Everything else passes through to the route unchanged.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        policy_id = policy_id_from_path(request.url.path)
        if policy_id is None:
            return await call_next(request)
        caller = caller_from_header(request)
        if caller is None:
            return problem_response(
                request, 401, "unauthorized", "Unauthorized", "A valid bearer token is required."
            )
        try:
            request.app.state.registry.check_policy_access(caller, policy_id)
        except ProblemError as denied:
            return problem_response(
                request, denied.status, denied.type_slug, denied.title, denied.detail
            )
        return await call_next(request)
