"""The coverage rules engine (ticket T3, ADR 0002).

Built at the end of section 1. In the Section 1 lab you split it into a ticket but do not build it:
``evaluate`` needs the clauses that ticket T2 resolves.
"""

from __future__ import annotations

from policy_advisor.domain.claim import Claim
from policy_advisor.domain.decision import Decision, Resolution
from policy_advisor.domain.policy import Policy


def evaluate(claim: Claim, policy: Policy, resolution: Resolution) -> Decision:
    """Decide coverage and the payable amount for ``claim`` under ``resolution``."""
    raise NotImplementedError("ticket T3: built at the end of section 1")
