"""Caller identity from ``Authorization: Bearer <token>``.

Tokens are synthetic and come from ``corpus/out/callers.json``. Core authenticates the
caller and runs the policy guards that extensions register; it does not decide entitlement
itself (``policy_advisor.api.extensions``).

Caller kinds and what core lets them do:

* ``advisor``: read policies and clauses, evaluate claims, read and replay audit records.
* ``customer``: the same reads and evaluations, limited by the policy guards to their own
  policies once Section 5 registers its entitlement guard.
* ``publisher``: publish wordings and endorsements (``POST /wordings``). A publisher holds no
  policies, so the entitlement guard denies it every policy read.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from policy_advisor.api.problems import Forbidden, Unauthorized

logger = logging.getLogger(__name__)

bearer_scheme = HTTPBearer(auto_error=False, description="Synthetic caller token")


CallerKind = Literal["advisor", "customer", "publisher"]


@dataclass(frozen=True)
class Caller:
    token: str
    caller_id: str
    kind: CallerKind
    customer_id: str | None
    entitled_policy_ids: frozenset[str]


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class CallerDirectory:
    """Callers keyed by a hash of their token, so lookups never compare raw tokens."""

    def __init__(self, callers: list[Caller]) -> None:
        self._by_digest = {_digest(c.token): c for c in callers}

    @classmethod
    def load(cls, path: Path) -> CallerDirectory:
        if not path.exists():
            logger.warning(
                "caller file not found; every request will be unauthorized",
                extra={"path": str(path)},
            )
            return cls([])
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            [
                Caller(
                    token=c["token"],
                    caller_id=c["caller_id"],
                    kind=c["kind"],
                    customer_id=c.get("customer_id"),
                    entitled_policy_ids=frozenset(c["entitled_policy_ids"]),
                )
                for c in data["callers"]
            ]
        )

    def lookup(self, token: str) -> Caller | None:
        return self._by_digest.get(_digest(token))


def caller_from_header(request: Request) -> Caller | None:
    """The caller for this request's bearer token, or None."""
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    directory: CallerDirectory = request.app.state.callers
    return directory.lookup(token.strip())


def get_caller(
    request: Request,
    _credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> Caller:
    """FastAPI dependency: the authenticated caller, or a 401 problem."""
    caller = caller_from_header(request)
    if caller is None:
        raise Unauthorized()
    return caller


def require_advisor(caller: Caller = Depends(get_caller)) -> Caller:
    """FastAPI dependency for routes only advisors may call."""
    if caller.kind != "advisor":
        raise Forbidden("Only advisor callers may call this route.")
    return caller


def require_publisher(caller: Caller = Depends(get_caller)) -> Caller:
    """FastAPI dependency for routes that change the clause store (``POST /wordings``)."""
    if caller.kind != "publisher":
        raise Forbidden("Only publisher callers may publish wordings.")
    return caller


def check_policy_access(request: Request, caller: Caller, policy_id: str) -> None:
    """Run every registered policy guard; a guard denies by raising ``Forbidden``."""
    request.app.state.registry.check_policy_access(caller, policy_id)


def authorize_policy(
    policy_id: str, request: Request, caller: Caller = Depends(get_caller)
) -> Caller:
    """FastAPI dependency for routes under ``/policies/{policy_id}``."""
    check_policy_access(request, caller, policy_id)
    return caller
