"""Section 5 security controls, registered through the core extension registry.

``create_app`` imports this module and calls ``register(app, registry)`` (CONTRACT.md section 3,
``policy_advisor.api.extensions.EXTENSIONS``). Everything Section 5 adds to the running service
is switched on here, in one place:

* entitlement: ``entitlement_guard`` in ``registry.policy_guards``, and ``PolicyRouteGuard`` so
  every route under ``/policies/{policy_id}`` runs the guards, including routes added later;
* personal data: ``PiiLogFilter`` in ``registry.log_filters`` and ``redact_audit_record`` in
  ``registry.audit_redactors``;
* the advisor path: ``ADVISOR_CONTROLS`` on ``app.state.advisor_controls``, which
  ``/advisor/ask`` applies on every turn (input redaction before the model call and the trace,
  reads through the read-only connection, output validation with fail-closed replacement);
  and, when the advisor is loaded (it registers first, by the order of ``EXTENSIONS``),
  ``redact_draft`` in Section 3's ``app.state.advisor.output_checks`` and
  ``planted_instruction_guard`` in its ``chunk_guards``, which quarantines a retrieved chunk
  that addresses the model before the model sees it.
"""

from __future__ import annotations

from fastapi import FastAPI

from policy_advisor.api.extensions import Registry
from policy_advisor.security.advisor_hooks import redact_draft
from policy_advisor.security.chunk_guard import planted_instruction_guard
from policy_advisor.security.controls import AdvisorControls
from policy_advisor.security.entitlement import PolicyRouteGuard, entitlement_guard
from policy_advisor.security.redaction import PiiLogFilter, redact_audit_record

#: The advisor-path controls of ADR 0008. ``make injection`` reports the tree's stage from it.
ADVISOR_CONTROLS = AdvisorControls(
    redact_inputs=True,
    validate_output=True,
    tool_allowlist=True,
    read_only=True,
)


def register(app: FastAPI, registry: Registry) -> None:
    registry.policy_guards.append(entitlement_guard)
    app.add_middleware(PolicyRouteGuard)

    registry.log_filters.append(PiiLogFilter())
    registry.audit_redactors.append(redact_audit_record)

    app.state.advisor_controls = ADVISOR_CONTROLS

    advisor = getattr(app.state, "advisor", None)
    if advisor is not None:
        advisor.output_checks.append(redact_draft)
        advisor.chunk_guards.append(planted_instruction_guard)
