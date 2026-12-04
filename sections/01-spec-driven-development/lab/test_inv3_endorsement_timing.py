"""INV-3: publishing an endorsement never changes a decision for a policy term that started
before the endorsement's effective date.

The strategy is given (``tests/properties/strategies.py``). It draws a policy, an admission
inside one of its terms, and an endorsement that takes effect after that term began. The test
stores the wording, resolves the clauses, publishes the endorsement and resolves again.

A decision is a pure function of the claim, the policy and the resolved clauses, so if the
clauses are the same, the decision is the same. Your job:

1. Implement ``resolve_clauses`` (ticket T2).
2. Write the assertion at the end of the test.
3. Remove the skip mark and run ``make test``. If the property fails, read the shrunk
   counterexample and find the spec line it breaks before you change any code.
"""

from __future__ import annotations

import pytest
from hypothesis import given

from policy_advisor.domain.clauses import WordingDocument
from policy_advisor.domain.decision import Resolution
from policy_advisor.resolve import resolve_clauses
from policy_advisor.store.db import Database
from policy_advisor.store.repository import WordingRepository
from tests.properties.strategies import EndorsementScenario, endorsement_scenarios


def _publish_and_resolve(
    database: Database, scenario: EndorsementScenario, document: WordingDocument
) -> Resolution:
    with database.session() as session, session.begin():
        repository = WordingRepository(session)
        repository.ingest(document)
        versions = repository.versions(document.plan_code)
    return resolve_clauses(scenario.policy, versions, scenario.admission_date)


@pytest.mark.spec("INV-3")
@pytest.mark.skip(reason="Section 1 lab: build ticket T2, write the assertion, remove this mark")
@given(scenario=endorsement_scenarios())
def test_mid_term_endorsement_does_not_change_the_clauses(
    shared_database: Database, scenario: EndorsementScenario
) -> None:
    shared_database.clear()
    before = _publish_and_resolve(shared_database, scenario, scenario.wording)
    after = _publish_and_resolve(shared_database, scenario, scenario.endorsed_wording)
    # Replace the next line with the INV-3 assertion, comparing ``before`` and ``after``.
    del before, after
