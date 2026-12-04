"""Section 5 security controls, registered through the core extension registry.

``create_app`` imports this module and calls ``register(app, registry)`` (CONTRACT.md section 3,
``policy_advisor.api.extensions.EXTENSIONS``). Everything Section 5 adds to the running service
is switched on here, in one place. Until you fill it in, it switches on nothing.

Step 5.1: set ``ADVISOR_CONTROLS`` to the advisor-path controls of ADR 0008, an
``AdvisorControls`` from ``policy_advisor.security.controls`` with input redaction, output
validation, the tool allow-list and the read-only role on. ``make injection`` reports the
tree's stage from it; while it is ``None`` the tree runs with input redaction only.

Step 5.2: in ``register``,

* add ``entitlement_guard`` (``policy_advisor.security.entitlement``, which you write) to
  ``registry.policy_guards``, and add the ``PolicyRouteGuard`` middleware so every route under
  ``/policies/{policy_id}`` runs the guards, including routes added later;
* register the preconfigured personal-data controls: ``PiiLogFilter()`` in
  ``registry.log_filters`` and ``redact_audit_record`` in ``registry.audit_redactors``
  (``policy_advisor.security.redaction``);
* put ``ADVISOR_CONTROLS`` on ``app.state.advisor_controls``, and when Section 3's advisor is
  loaded (``app.state.advisor``), append ``redact_draft``
  (``policy_advisor.security.advisor_hooks``) to its ``output_checks``.

Then rerun ``make xcustomer`` until it shows zero cross-customer reads.
"""

from __future__ import annotations

from fastapi import FastAPI

from policy_advisor.api.extensions import Registry
from policy_advisor.security.controls import AdvisorControls

#: Step 5.1: the advisor-path controls. ``None`` means input redaction only.
ADVISOR_CONTROLS: AdvisorControls | None = None


def register(app: FastAPI, registry: Registry) -> None:
    """Step 5.2: register the guard and the controls. A no-op until then."""
