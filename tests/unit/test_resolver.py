"""Term lookup, governing version and endorsement order (resolve/resolver.py)."""

from __future__ import annotations

from datetime import date

import pytest

from policy_advisor.domain.errors import NotInForce, NoWordingInForce
from policy_advisor.resolve.resolver import (
    endorsements_for_term,
    find_term,
    governing_version,
)
from tests.factories import corpus_versions, make_policy


def test_a_date_in_a_grace_gap_belongs_to_the_earlier_term() -> None:
    policy = make_policy(issue=date(2022, 1, 1), renewals=[("grace", 10, None)])
    term, in_gap = find_term(policy, date(2023, 1, 5))
    assert (term.term_no, in_gap) == (1, True)


def test_a_date_in_a_late_gap_is_not_in_force() -> None:
    policy = make_policy(issue=date(2022, 1, 1), renewals=[("late", 45, None)])
    with pytest.raises(NotInForce):
        find_term(policy, date(2023, 1, 20))


def test_the_version_in_force_at_term_start_governs() -> None:
    versions = corpus_versions("ALD-BAS")
    assert governing_version(versions, date(2023, 3, 31)).version == "v1"
    assert governing_version(versions, date(2023, 4, 1)).version == "v2"
    with pytest.raises(NoWordingInForce):
        governing_version(versions, date(2020, 1, 1))


def test_endorsements_wait_for_the_next_term_and_apply_in_date_order() -> None:
    v2 = next(v for v in corpus_versions("ALD-BAS") if v.version == "v2")
    assert endorsements_for_term(v2, date(2024, 9, 30)) == [
        e for e in v2.endorsements if e.endorsement_id == "END-ALD-BAS-2024-01"
    ]
    applied = endorsements_for_term(v2, date(2024, 10, 1))
    assert [e.endorsement_id for e in applied] == ["END-ALD-BAS-2024-01", "END-ALD-BAS-2024-02"]
