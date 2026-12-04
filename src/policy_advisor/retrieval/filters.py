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

from policy_advisor.retrieval.chunking import BASE, Chunk
from policy_advisor.retrieval.corpus import Scope


def _match(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def plan_filter(scope: Scope) -> models.Filter:
    """The question's insurer and plan; every wording version of the plan passes."""
    return models.Filter(must=[_match("insurer", scope.insurer), _match("plan", scope.plan)])


def version_filter(scope: Scope) -> models.Filter:
    """The pre-filter: chunks in force for this question, applied inside the vector query.

    Notebook step 2.4. Keep a chunk when all of these hold:

    - ``insurer``, ``plan`` and ``version`` equal the scope's (the version the resolver chose);
    - ``endorsement_id`` is ``"base"`` or one of ``scope.endorsements``;
    - no value in ``superseded_by`` is one of ``scope.endorsements``.
    """
    must: list[models.Condition] = [
        _match("insurer", scope.insurer),
        _match("plan", scope.plan),
        _match("version", scope.version),
        models.FieldCondition(
            key="endorsement_id", match=models.MatchAny(any=[BASE, *scope.endorsements])
        ),
    ]
    must_not: list[models.Condition] = []
    if scope.endorsements:
        must_not.append(
            models.FieldCondition(
                key="superseded_by", match=models.MatchAny(any=list(scope.endorsements))
            )
        )
    return models.Filter(must=must, must_not=must_not or None)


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
