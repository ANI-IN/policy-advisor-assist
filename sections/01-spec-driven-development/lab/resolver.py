"""As-of resolution: which clauses governed a policy on a given date (ticket T2).

You write this module in the Section 1 lab. Read your spec slice for ``GET /policies/{id}/clauses``
first, then drive the ticket through plan mode. The signatures below are fixed: the API
(``policy_advisor.api.service``) and the corpus tools import them.

Inputs come from the domain models:

* ``Policy.terms``: one ``PolicyTerm`` per policy year, with ``start``, ``end`` and how the
  term began (``renewal``: new, on_time, grace or late).
* ``WordingVersion``: one stored version of the plan's wording, with ``effective_from``,
  ``effective_to``, its ``clauses`` and the ``endorsements`` published against it.
* ``Endorsement``: ``operation`` (replace, add or replace_exception), ``target_clause_id``,
  ``effective_from`` and the new ``clauses``.

The output is a ``Resolution`` (``policy_advisor.domain.decision``) whose clauses are
``ResolvedClause`` objects built with ``ResolvedClause.from_clause``, so every clause carries
its citation.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from policy_advisor.domain.clauses import Endorsement, WordingVersion
from policy_advisor.domain.decision import Resolution, ResolvedClause
from policy_advisor.domain.policy import Policy


def apply_endorsements(
    version: WordingVersion, endorsements: Sequence[Endorsement]
) -> tuple[ResolvedClause, ...]:
    """Apply ``endorsements``, in the order given, to the clause tree of ``version``."""
    raise NotImplementedError("ticket T2: apply endorsements to the base clause tree")


def resolve_clauses(policy: Policy, versions: Sequence[WordingVersion], as_of: date) -> Resolution:
    """Resolve the clauses in force for ``policy`` on ``as_of``.

    ``versions`` are all stored versions of the policy's plan, each with its endorsements.
    Raise ``policy_advisor.domain.errors.NotInForce`` when no term covers ``as_of``.
    """
    raise NotImplementedError("ticket T2: resolve the clauses in force on a date")
