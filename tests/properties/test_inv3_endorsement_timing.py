"""INV-3: publishing an endorsement never changes a decision for a policy term that started
before the endorsement's effective date.

The wording goes through the real store, so the property also fails if the store edits
clauses in place instead of keeping endorsements beside the version they amend (ADR 0001).
"""

from __future__ import annotations

import pytest
from hypothesis import given

from policy_advisor.domain.clauses import WordingDocument
from policy_advisor.domain.decision import Decision
from policy_advisor.resolve import resolve_clauses
from policy_advisor.rules import evaluate
from policy_advisor.store.db import Database
from policy_advisor.store.repository import WordingRepository
from tests.properties.strategies import EndorsementScenario, endorsement_scenarios


def _publish_and_decide(
    database: Database, scenario: EndorsementScenario, document: WordingDocument
) -> Decision:
    with database.session() as session, session.begin():
        repository = WordingRepository(session)
        repository.ingest(document)
        versions = repository.versions(document.plan_code)
    resolution = resolve_clauses(scenario.policy, versions, scenario.admission_date)
    return evaluate(scenario.claim, scenario.policy, resolution)


@pytest.mark.spec("INV-3")
@given(scenario=endorsement_scenarios())
def test_mid_term_endorsement_does_not_change_the_decision(
    shared_database: Database, scenario: EndorsementScenario
) -> None:
    shared_database.clear()
    before = _publish_and_decide(shared_database, scenario, scenario.wording)
    after = _publish_and_decide(shared_database, scenario, scenario.endorsed_wording)
    assert after.model_dump() == before.model_dump()
