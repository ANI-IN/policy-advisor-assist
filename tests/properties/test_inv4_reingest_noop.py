"""INV-4: re-ingesting identical wording content is a no-op."""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from sqlalchemy import select

from policy_advisor.domain.clauses import WordingDocument
from policy_advisor.store.db import Database
from policy_advisor.store.repository import WordingRepository
from policy_advisor.store.tables import Base
from tests.properties.strategies import wording_documents


def _snapshot(database: Database) -> dict[str, list[Any]]:
    with database.session() as session:
        return {
            table.name: sorted(repr(tuple(row)) for row in session.execute(select(table)))
            for table in Base.metadata.sorted_tables
        }


@pytest.mark.spec("INV-4")
@given(document=wording_documents())
def test_reingesting_the_same_wording_changes_nothing(
    shared_database: Database, document: WordingDocument
) -> None:
    shared_database.clear()
    with shared_database.session() as session, session.begin():
        first = WordingRepository(session).ingest(document)
    assert first.changed
    stored = _snapshot(shared_database)
    with shared_database.session() as session, session.begin():
        again = WordingRepository(session).ingest(document)
    assert not again.changed
    assert again.content_hash == first.content_hash
    assert _snapshot(shared_database) == stored
