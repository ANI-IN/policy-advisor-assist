"""Entitlement: a caller reaches only the policies it is entitled to (Section 5, step 5.2).

Your work in this section:

1. Write ``entitlement_guard(caller, policy_id)``. Allow the request when ``policy_id`` is one
   of ``caller.entitled_policy_ids`` (advisors: the book they are assigned; customers: their
   own policies). Otherwise raise ``policy_advisor.api.problems.Forbidden``. Give the same
   answer for a policy that does not exist, so the reply does not reveal which ids are real.
2. In ``src/policy_advisor/security/wiring.py`` (a stub whose ``register(app, registry)`` does
   nothing yet), add the guard to ``registry.policy_guards``. Core runs every registered guard
   before ``/policies/{policy_id}``, its ``/clauses`` child, ``/coverage/evaluate`` and the
   audit routes, and before any extension route that calls ``check_policy_access``.
3. Make sure every route under ``/policies/{policy_id}`` is covered, including the
   portability-credit endpoint from Section 4. Rerun ``make xcustomer`` until it shows zero
   cross-customer reads.

The wiring is also where the preconfigured personal-data controls are registered:
``PiiLogFilter`` in ``registry.log_filters``, ``redact_audit_record`` in
``registry.audit_redactors`` (both in ``policy_advisor.security.redaction``), and the advisor
controls on ``app.state.advisor_controls`` (``policy_advisor.security.controls``).
"""

from __future__ import annotations

from policy_advisor.api.auth import Caller


def entitlement_guard(caller: Caller, policy_id: str) -> None:
    """Deny unless ``policy_id`` is one of the caller's entitled policies."""
    raise NotImplementedError("Section 5 lab: step 5.2, the entitlement check")
