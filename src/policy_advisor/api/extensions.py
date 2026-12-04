"""How later sections plug into the service without editing core files (CONTRACT.md section 3).

At startup ``create_app`` imports each module in ``EXTENSIONS`` that exists and calls its
``register(app, registry)``. A module that does not exist yet is skipped, which is how a
lab workspace for an earlier section simply lacks a later section's feature.
"""

from __future__ import annotations

import importlib
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI

from policy_advisor.api.auth import Caller

logger = logging.getLogger(__name__)

EXTENSIONS: tuple[str, ...] = (
    "policy_advisor.advisor.api",
    "policy_advisor.portability.api",
    "policy_advisor.security.wiring",
)

PolicyGuard = Callable[[Caller, str], None]
AuditRedactor = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass
class Registry:
    """Hooks that extensions fill in during ``register``."""

    #: Called before serving ``/policies/{policy_id}``, its child routes, and any route that
    #: reads one policy's data. Raise ``policy_advisor.api.problems.Forbidden`` to deny.
    policy_guards: list[PolicyGuard] = field(default_factory=list)
    #: Attached to the root logger and its JSON handler.
    log_filters: list[logging.Filter] = field(default_factory=list)
    #: Applied in order to the audit record (as a JSON-ready dict) before it is stored.
    audit_redactors: list[AuditRedactor] = field(default_factory=list)
    #: Extra checks reported by ``/readyz``; any False makes the service not ready.
    readiness_checks: dict[str, Callable[[], bool]] = field(default_factory=dict)

    def check_policy_access(self, caller: Caller, policy_id: str) -> None:
        for guard in self.policy_guards:
            guard(caller, policy_id)

    def redact_audit(self, record: dict[str, Any]) -> dict[str, Any]:
        for redactor in self.audit_redactors:
            record = redactor(record)
        return record


def load_extensions(app: FastAPI, registry: Registry, modules: Sequence[str]) -> list[str]:
    """Import and register each extension module that exists. Returns the ones loaded."""
    loaded: list[str] = []
    for name in modules:
        try:
            module = importlib.import_module(name)
        except ModuleNotFoundError as error:
            missing = error.name or ""
            if name == missing or name.startswith(missing + "."):
                continue
            raise
        module.register(app, registry)
        loaded.append(name)
        logger.info("extension registered", extra={"extension": name})
    return loaded
