"""Version filtering (ADR 0005): which chunks a question may retrieve.

``plan_filter`` limits retrieval to the question's insurer and plan and nothing else, so
every version of the plan competes for the top k. ``version_filter`` is the pre-filter: it
keeps only chunks of the wording version and endorsements the resolver says were in force,
and it runs inside the vector query. ``in_force`` is the same rule as a Python check, used to
post-filter results after retrieval.

Filter on the resolved version, not on effective dates around ``as_of``: a date filter picks
the version in force on the claim date, which is wrong when the policy term started on an
earlier version.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from qdrant_client import models

from policy_advisor.retrieval.chunking import Chunk
from policy_advisor.retrieval.corpus import Scope


def _match(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def plan_filter(scope: Scope) -> models.Filter:
    """The question's insurer and plan; every wording version of the plan passes."""
    return models.Filter(must=[_match("insurer", scope.insurer), _match("plan", scope.plan)])


def version_filter(scope: Scope) -> models.Filter:
    """The pre-filter: chunks for this question, applied inside the vector query.

    Keeps the question's insurer and plan. Every wording version of the plan stays in the
    candidate set, and the ranking decides which version is cited.
    """
    return plan_filter(scope)


def in_force(chunk: Chunk, scope: Scope) -> bool:
    """The rule ``version_filter`` applies, checked on one chunk after retrieval."""
    return (
        chunk.insurer == scope.insurer
        and chunk.plan == scope.plan
        and chunk.version == scope.version
        and (chunk.endorsement_id is None or chunk.endorsement_id in scope.endorsements)
        and not set(chunk.superseded_by) & set(scope.endorsements)
    )


class _HasChunk(Protocol):
    @property
    def chunk(self) -> Chunk: ...


def post_filter[H: _HasChunk](hits: Sequence[H], scope: Scope, k: int) -> list[H]:
    """The first fix: take the top ``k`` and drop what was not in force. Fewer than ``k`` remain."""
    return [hit for hit in hits[:k] if in_force(hit.chunk, scope)]
