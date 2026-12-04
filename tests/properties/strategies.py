"""Hypothesis strategies for the invariants INV-1 to INV-5 (spec section 5).

These are given to learners in Section 1; the learners write the assertions. Each strategy draws
plain values (dates, amounts, choices) and builds domain objects from them, so a shrunk
counterexample reads as dates and rupees.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from hypothesis import strategies as st

from corpus.wordings import (
    ACCIDENT_CONDITIONS,
    EXCLUDED_CATEGORIES,
    GENERAL_CONDITIONS,
    PRE_EXISTING_CONDITIONS,
    SPECIFIED_DISEASES,
    VERSIONS,
    build_wording,
)
from policy_advisor.domain.claim import Claim
from policy_advisor.domain.clauses import AssociatedExpensesParams, WordingDocument, WordingVersion
from policy_advisor.domain.policy import Policy, PolicyTerm, PriorCover
from tests.factories import as_version, corpus_versions, year_end

SUM_INSURED = st.sampled_from([100_000, 300_000, 500_000, 700_000, 1_000_000])
EXEMPT_KINDS = ("pharmacy_consumables", "implants_devices", "diagnostics")
CATEGORIES = (
    *GENERAL_CONDITIONS,
    *SPECIFIED_DISEASES,
    *PRE_EXISTING_CONDITIONS,
    *EXCLUDED_CATEGORIES[:4],
    "cataract",
    "ectopic_pregnancy",
)
PLAN_START = {
    plan: min(v.effective_from for v in VERSIONS if v.plan_code == plan)
    for plan in ("ALD-BAS", "ALD-PLS", "TEK-FAM")
}


def _line(kind: str, amount: int) -> dict[str, Any]:
    return {"kind": kind, "description": kind.replace("_", " "), "amount": amount}


@st.composite
def policies(draw: st.DrawFn, plan: str | None = None) -> Policy:
    """A policy with one to four terms, any renewal pattern and optional prior cover.

    Prior cover is one or two segments. Each may end the day before the next segment starts,
    within the 30-day grace period, or after a longer gap that breaks continuity.
    """
    plan = plan or draw(st.sampled_from(sorted(PLAN_START)))
    issue = draw(st.dates(PLAN_START[plan], date(2026, 6, 30)))
    terms = []
    start, renewal = issue, "new"
    for number in range(1, draw(st.integers(1, 4)) + 1):
        if number > 1:
            renewal = draw(st.sampled_from(["on_time", "on_time", "grace", "late"]))
            gap = {
                "on_time": 0,
                "grace": draw(st.integers(1, 30)),
                "late": draw(st.integers(31, 90)),
            }
            start = year_end(start) + timedelta(days=1 + gap[renewal])
        terms.append(
            PolicyTerm(
                term_no=number,
                start=start,
                end=year_end(start),
                sum_insured=draw(SUM_INSURED),
                renewal=renewal,  # type: ignore[arg-type]
                premium_mode=draw(st.sampled_from(["annual", "instalment"])),
            )
        )
    prior: tuple[PriorCover, ...] = ()
    next_start = issue
    for number in range(draw(st.integers(0, 2)), 0, -1):
        gap = draw(st.sampled_from([0, 0, draw(st.integers(1, 30)), draw(st.integers(31, 120))]))
        end = next_start - timedelta(days=1 + gap)
        start = end - timedelta(days=365 * draw(st.integers(1, 4)) - 1)
        prior = (
            PriorCover(
                source=draw(st.sampled_from(["portability", "migration"])),
                insurer_code="TEK",
                plan_code="TEK-FAM",
                policy_ref=f"PRIOR-{number}",
                start=start,
                end=end,
                sum_insured=draw(SUM_INSURED),
            ),
            *prior,
        )
        next_start = start
    return Policy(
        policy_id="P-9900",
        customer_id="C-9900",
        insurer_code=plan[:3],
        plan_code=plan,
        first_inception=prior[0].start if prior else issue,
        issue_date=issue,
        terms=tuple(terms),
        prior_cover=prior,
        declared_conditions=tuple(
            draw(st.lists(st.sampled_from(PRE_EXISTING_CONDITIONS), max_size=2, unique=True))
        ),
    )


def grace_gaps(policy: Policy) -> list[tuple[date, date]]:
    """The first and last day of every gap before a grace renewal."""
    return [
        (earlier.end + timedelta(days=1), later.start - timedelta(days=1))
        for earlier, later in zip(policy.terms, policy.terms[1:], strict=False)
        if later.renewal == "grace"
    ]


@st.composite
def claims_for(draw: st.DrawFn, policy: Policy) -> Claim:
    """A claim admitted inside one of the policy's terms, or in a grace gap between two
    terms, with an itemised bill."""
    gaps = grace_gaps(policy)
    if gaps and draw(st.integers(0, 3)) == 0:
        first, last = draw(st.sampled_from(gaps))
        admission = draw(st.dates(first, last))
    else:
        term = draw(st.sampled_from(policy.terms))
        span = (term.end - term.start).days
        admission = term.start + timedelta(days=draw(st.integers(0, span)))
    days = draw(st.integers(1, 10))
    icu_days = draw(st.integers(0, days))
    kinds = ["room", "associated_medical_expense", *EXEMPT_KINDS] + (["icu"] if icu_days else [])
    lines = [
        _line(draw(st.sampled_from(kinds)), draw(st.integers(1, 300_000)))
        for _ in range(draw(st.integers(1, 8)))
    ]
    return Claim.model_validate(
        {
            "policy_id": policy.policy_id,
            "admission_date": admission.isoformat(),
            "days": days,
            "condition_category": draw(st.sampled_from(CATEGORIES)),
            "accident": draw(st.booleans()),
            "room_category": draw(st.sampled_from(["general_ward", "single_private", "suite"])),
            "room_tariff_per_day": draw(st.integers(500, 25_000)),
            "icu_days": icu_days,
            "billing_practice": draw(st.sampled_from(["room_category", "uniform"])),
            "non_disclosure_alleged": draw(st.booleans()),
            "line_items": lines,
        }
    )


@st.composite
def policy_and_claim(draw: st.DrawFn) -> tuple[Policy, Claim, list[WordingVersion]]:
    """INV-1 and INV-2: any corpus plan, any policy history, any claim in a term."""
    policy = draw(policies())
    return policy, draw(claims_for(policy)), list(corpus_versions(policy.plan_code))


@st.composite
def claim_with_exempt_line(
    draw: st.DrawFn,
) -> tuple[Policy, Claim, Claim, int, list[WordingVersion]]:
    """INV-5: a claim, and the same claim with one exempt line of amount ``x`` added.

    The policy is an accident claim with waiting periods served, so the room limit and
    proportionate deduction decide the amount.
    """
    plan = draw(st.sampled_from(["ALD-BAS", "TEK-FAM", "ALD-PLS"]))
    issue = draw(st.dates(PLAN_START[plan], date(2025, 6, 30)))
    sum_insured = draw(SUM_INSURED)
    policy = Policy(
        policy_id="P-9900",
        customer_id="C-9900",
        insurer_code=plan[:3],
        plan_code=plan,
        first_inception=issue,
        issue_date=issue,
        terms=(
            PolicyTerm(
                term_no=1, start=issue, end=year_end(issue), sum_insured=sum_insured, renewal="new"
            ),
        ),
    )
    days = draw(st.integers(1, 10))
    tariff = draw(st.integers(500, 25_000))
    lines = [_line("room", tariff * days)] + [
        _line(
            draw(st.sampled_from(["associated_medical_expense", *EXEMPT_KINDS])),
            draw(st.integers(1, 200_000)),
        )
        for _ in range(draw(st.integers(0, 6)))
    ]
    base = {
        "policy_id": policy.policy_id,
        "admission_date": (issue + timedelta(days=draw(st.integers(0, 364)))).isoformat(),
        "days": days,
        "condition_category": draw(st.sampled_from(ACCIDENT_CONDITIONS)),
        "accident": True,
        "room_category": "deluxe",
        "room_tariff_per_day": tariff,
        "billing_practice": draw(st.sampled_from(["room_category", "uniform"])),
        "line_items": lines,
    }
    extra = draw(st.integers(1, 100_000))
    exempt = _line(draw(st.sampled_from(EXEMPT_KINDS)), extra)
    with_extra = {**base, "line_items": [*lines, exempt]}
    return (
        policy,
        Claim.model_validate(base),
        Claim.model_validate(with_extra),
        extra,
        list(corpus_versions(plan)),
    )


LINE_KINDS = (
    "room",
    "associated_medical_expense",
    "pharmacy_consumables",
    "implants_devices",
    "diagnostics",
    "icu",
)


def with_definition(versions: list[WordingVersion], kinds: tuple[str, ...]) -> list[WordingVersion]:
    """``versions`` with the associated-expenses definition replaced by ``kinds``.

    The params are built with ``model_construct``, so a definition the validator would reject
    (one that lists an exempt kind) reaches the engine; the engine must still never deduct an
    exempt line.
    """
    params = AssociatedExpensesParams.model_construct(
        rule="associated_expenses",
        kinds=kinds,  # type: ignore[arg-type]
    )
    return [
        version.model_copy(
            update={
                "clauses": tuple(
                    clause.model_copy(update={"params": params})
                    if clause.params.rule == "associated_expenses"
                    else clause
                    for clause in version.clauses
                )
            }
        )
        for version in versions
    ]


@st.composite
def claim_with_exempt_line_and_definition(
    draw: st.DrawFn,
) -> tuple[Policy, Claim, Claim, int, list[WordingVersion]]:
    """INV-5 with the wording's definition of associated medical expenses drawn as well.

    The definition is any subset of the line kinds, exempt kinds included, so the property
    also covers a wording (or a stored row) whose definition is wrong. Half the time it lists
    the kind of the added exempt line, and the hospital bills by room category, so a
    definition that reaches the engine unchecked would reduce that line.
    """
    policy, claim, with_extra, extra, versions = draw(claim_with_exempt_line())
    kinds = set(draw(st.lists(st.sampled_from(LINE_KINDS), unique=True, max_size=6)))
    if draw(st.booleans()):
        kinds.add(with_extra.line_items[-1].kind)
    by_room = {"billing_practice": "room_category"}
    return (
        policy,
        claim.model_copy(update=by_room),
        with_extra.model_copy(update=by_room),
        extra,
        with_definition(versions, tuple(k for k in LINE_KINDS if k in kinds)),
    )


# INV-3 ------------------------------------------------------------------------------------

#: The base wording for INV-3: Alder Basic v2's clauses, in force from 2000 with no end date.
_V2 = next(v for v in VERSIONS if v.plan_code == "ALD-BAS" and v.version == "v2")
INV3_WORDING: dict[str, Any] = {
    **build_wording(_V2),
    "effective_from": "2000-01-01",
    "effective_to": None,
}


def _replacement(clause_id: str, params: dict[str, Any], text: str) -> dict[str, Any]:
    original = next(c for c in INV3_WORDING["clauses"] if c["clause_id"] == clause_id)
    return {**original, "params": params, "text": text}


#: Endorsements that each change the decision for the claim paired with them.
INV3_CHANGES: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "co_pay_raised": (
        {
            "operation": "replace",
            "target_clause_id": "ALD-BAS-5.5",
            "clauses": [
                _replacement(
                    "ALD-BAS-5.5",
                    {"rule": "co_pay", "percent": 15},
                    "The insured person bears 15% of every admissible claim.",
                )
            ],
        },
        {"condition_category": "accident_fracture", "room_tariff_per_day": 2000},
    ),
    "room_limit_lowered": (
        {
            "operation": "replace",
            "target_clause_id": "ALD-BAS-5.1",
            "clauses": [
                _replacement(
                    "ALD-BAS-5.1",
                    {
                        "rule": "daily_limit",
                        "applies_to": "room",
                        "percent_of_sum_insured": 1,
                        "daily_cap": 2000,
                    },
                    "Room charges are payable up to 1% of the sum insured a day, "
                    "up to Rs 2,000 a day.",
                )
            ],
        },
        {"condition_category": "accident_fracture", "room_tariff_per_day": 4000},
    ),
    "excl08_exception_extended": (
        {
            "operation": "replace_exception",
            "target_clause_id": "ALD-BAS-4.5",
            "clauses": [
                {
                    "clause_id": "ALD-BAS-4.5.1",
                    "parent_id": "ALD-BAS-4.5",
                    "kind": "exception",
                    "title": "Reconstruction after an accident, burns or cancer",
                    "text": (
                        "The exclusion does not apply to reconstruction after an accident, "
                        "burns or cancer surgery."
                    ),
                    "params": {
                        "rule": "exception",
                        "categories": [
                            "reconstruction_after_accident",
                            "reconstruction_after_burns",
                            "reconstruction_after_cancer",
                        ],
                    },
                }
            ],
        },
        {"condition_category": "reconstruction_after_burns", "room_tariff_per_day": 2000},
    ),
    "fracture_limit_added": (
        {
            "operation": "add",
            "target_clause_id": "ALD-BAS-5.9",
            "clauses": [
                {
                    "clause_id": "ALD-BAS-5.9",
                    "parent_id": "ALD-BAS-5",
                    "kind": "sub_limit",
                    "title": "Fracture limit",
                    "text": "Fracture treatment is payable up to Rs 1,000.",
                    "params": {
                        "rule": "claim_limit",
                        "categories": ["accident_fracture"],
                        "cap": 1000,
                    },
                }
            ],
        },
        {"condition_category": "accident_fracture", "room_tariff_per_day": 2000},
    ),
}


@dataclass(frozen=True)
class EndorsementScenario:
    """A policy term, an admission inside it, and an endorsement effective after it began."""

    issue_date: date
    term_start: date
    admission_date: date
    endorsement_effective: date
    change: str
    policy: Policy = field(repr=False)
    claim: Claim = field(repr=False)
    wording: WordingDocument = field(repr=False)
    endorsed_wording: WordingDocument = field(repr=False)


@st.composite
def endorsement_scenarios(draw: st.DrawFn) -> EndorsementScenario:
    issue = draw(st.dates(date(2020, 1, 1), date(2026, 12, 31)), label="issue_date")
    term_count = draw(st.integers(1, 3))
    term_no = draw(st.integers(1, term_count))
    starts = [issue]
    for _ in range(term_count - 1):
        starts.append(year_end(starts[-1]) + timedelta(days=1))
    terms = tuple(
        PolicyTerm(
            term_no=n,
            start=s,
            end=year_end(s),
            sum_insured=500_000,
            renewal="new" if n == 1 else "on_time",
        )
        for n, s in enumerate(starts, start=1)
    )
    term = terms[term_no - 1]
    admission = term.start + timedelta(days=draw(st.integers(0, 364)))
    effective = term.start + timedelta(days=draw(st.integers(1, 800)))
    change = draw(st.sampled_from(sorted(INV3_CHANGES)))
    endorsement, claim_fields = INV3_CHANGES[change]
    policy = Policy(
        policy_id="P-9901",
        customer_id="C-9901",
        insurer_code="ALD",
        plan_code="ALD-BAS",
        first_inception=issue,
        issue_date=issue,
        terms=terms,
    )
    claim = Claim.model_validate(
        {
            "policy_id": policy.policy_id,
            "admission_date": admission.isoformat(),
            "days": 3,
            "accident": True,
            "room_category": "single_private",
            "billing_practice": "room_category",
            "line_items": [
                _line("room", claim_fields["room_tariff_per_day"] * 3),
                _line("associated_medical_expense", 30_000),
                _line("pharmacy_consumables", 8_000),
            ],
            **claim_fields,
        }
    )
    published = {
        "endorsement_id": "END-ALD-BAS-2099-01",
        "title": "Synthetic test endorsement",
        "text": f"With effect from {effective.isoformat()} the named clause changes.",
        "effective_from": effective.isoformat(),
        **endorsement,
    }
    wording = WordingDocument.model_validate(INV3_WORDING)
    endorsed = WordingDocument.model_validate({**INV3_WORDING, "endorsements": [published]})
    return EndorsementScenario(
        issue_date=issue,
        term_start=term.start,
        admission_date=admission,
        endorsement_effective=effective,
        change=change,
        policy=policy,
        claim=claim,
        wording=wording,
        endorsed_wording=endorsed,
    )


# INV-4 ------------------------------------------------------------------------------------

_TEXT = st.text(
    alphabet=st.characters(min_codepoint=32, max_codepoint=126), min_size=1, max_size=60
).filter(lambda s: s.strip() != "")


@st.composite
def wording_documents(draw: st.DrawFn) -> WordingDocument:
    """Small random wordings with typed clauses and endorsements, for re-ingestion."""
    plan = draw(st.sampled_from(["ALD-BAS", "ALD-PLS", "TEK-FAM"]))
    count = draw(st.integers(1, 8))
    clauses = []
    for n in range(1, count + 1):
        params = draw(
            st.sampled_from(
                [
                    ("benefit", {"rule": "text"}),
                    (
                        "exclusion",
                        {"rule": "exclusion", "code": f"Excl{n:02d}", "categories": ["x"]},
                    ),
                    ("condition", {"rule": "co_pay", "percent": draw(st.integers(0, 100))}),
                    (
                        "sub_limit",
                        {
                            "rule": "daily_limit",
                            "applies_to": "room",
                            "percent_of_sum_insured": draw(st.integers(1, 5)),
                            "daily_cap": draw(st.none() | st.integers(1000, 9000)),
                        },
                    ),
                ]
            )
        )
        clauses.append(
            {
                "clause_id": f"{plan}-{n}",
                "kind": params[0],
                "title": draw(_TEXT),
                "text": draw(_TEXT),
                "params": params[1],
            }
        )
    effective = draw(st.dates(date(2020, 1, 1), date(2026, 1, 1)))
    endorsements = [
        {
            "endorsement_id": f"END-{plan}-2099-{n:02d}",
            "title": draw(_TEXT),
            "text": draw(_TEXT),
            "effective_from": (effective + timedelta(days=draw(st.integers(0, 900)))).isoformat(),
            "operation": "add",
            "target_clause_id": f"{plan}-{count + n}",
            "clauses": [
                {
                    "clause_id": f"{plan}-{count + n}",
                    "kind": "benefit",
                    "title": draw(_TEXT),
                    "text": draw(_TEXT),
                }
            ],
        }
        for n in range(1, draw(st.integers(0, 3)) + 1)
    ]
    return WordingDocument.model_validate(
        {
            "insurer_code": plan[:3],
            "insurer_name": "Synthetic insurer",
            "plan_code": plan,
            "plan_name": draw(_TEXT),
            "version": f"v{draw(st.integers(1, 9))}",
            "effective_from": effective.isoformat(),
            "clauses": clauses,
            "endorsements": endorsements,
        }
    )


__all__ = [
    "EXEMPT_KINDS",
    "EndorsementScenario",
    "as_version",
    "claim_with_exempt_line",
    "claim_with_exempt_line_and_definition",
    "endorsement_scenarios",
    "policy_and_claim",
    "wording_documents",
]
