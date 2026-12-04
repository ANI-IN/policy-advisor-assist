"""Portability credit: the waiting-period credit a policy carries from earlier cover (Section 4).

``credit`` holds the rule and the report model; ``api`` adds
``GET /policies/{policy_id}/portability-credit`` through the extension registry.
"""

from policy_advisor.portability.credit import PortabilityCredit, portability_credit

__all__ = ["PortabilityCredit", "portability_credit"]
