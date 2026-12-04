"""Synthetic policies: issue, renewals (on time, within grace, late), sum-insured changes,
instalment premiums, migration between Alder plans, and portability between the insurers."""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any

from corpus.wordings import PLANS, PRE_EXISTING_CONDITIONS, VERSIONS

#: The generator's notion of "today". Fixed so the corpus is the same on every run.
CORPUS_TODAY = date(2026, 11, 30)
SUM_INSURED_STEPS = (300_000, 500_000, 700_000, 1_000_000, 1_500_000)
FIRST_POLICY_NUMBER = 2101
#: The guides and the Section 3 debugging story use this policy; it is fixed, not random.
STORY_POLICY_ID = "P-2207"


def _first_version_start(plan_code: str) -> date:
    return min(v.effective_from for v in VERSIONS if v.plan_code == plan_code)


def _year_end(start: date) -> date:
    try:
        return start.replace(year=start.year + 1) - timedelta(days=1)
    except ValueError:  # 29 February
        return date(start.year + 1, 2, 28)


def _years_before(day: date, years: int) -> date:
    return date(day.year - years, day.month, min(day.day, 28 if day.month == 2 else day.day))


def _random_day(rng: random.Random, low: date, high: date) -> date:
    return low + timedelta(days=rng.randint(0, (high - low).days))


def _terms(
    rng: random.Random, issue: date, sum_insured: int, instalment: bool
) -> list[dict[str, Any]]:
    terms: list[dict[str, Any]] = []
    start, renewal = issue, "new"
    while start <= CORPUS_TODAY:
        end = _year_end(start)
        terms.append(
            {
                "term_no": len(terms) + 1,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "sum_insured": sum_insured,
                "renewal": renewal,
                "premium_mode": "instalment" if instalment else "annual",
            }
        )
        roll = rng.random()
        if roll < 0.08:
            break
        if roll < 0.75:
            renewal, gap = "on_time", 0
        elif roll < 0.90:
            renewal, gap = "grace", rng.randint(1, 30)
        else:
            renewal, gap = "late", rng.randint(31, 120)
        start = end + timedelta(days=1 + gap)
        if rng.random() < 0.12:
            step = SUM_INSURED_STEPS.index(sum_insured) + rng.choice((-1, 1, 1))
            sum_insured = SUM_INSURED_STEPS[max(0, min(step, len(SUM_INSURED_STEPS) - 1))]
    return terms


def _prior_cover(
    rng: random.Random, plan_code: str, insurer_code: str, issue: date, sum_insured: int
) -> list[dict[str, Any]]:
    roll = rng.random()
    if roll < 0.15:
        source = "portability"
        other = [p for p, (ins, _) in PLANS.items() if ins != insurer_code]
    elif roll < 0.23 and insurer_code == "ALD":
        source = "migration"
        other = [p for p, (ins, _) in PLANS.items() if ins == insurer_code and p != plan_code]
    else:
        return []
    prior_plan = rng.choice(other)
    years = rng.randint(1, 4)
    start = _years_before(issue, years)
    step = SUM_INSURED_STEPS.index(sum_insured) + rng.choice((-1, -1, 0, 1))
    prior_si = SUM_INSURED_STEPS[max(0, min(step, len(SUM_INSURED_STEPS) - 1))]
    return [
        {
            "source": source,
            "insurer_code": PLANS[prior_plan][0],
            "plan_code": prior_plan,
            "policy_ref": f"PRIOR-{prior_plan}-{rng.randint(10000, 99999)}",
            "start": start.isoformat(),
            "end": (issue - timedelta(days=1)).isoformat(),
            "sum_insured": prior_si,
        }
    ]


def _policy(
    rng: random.Random, policy_id: str, customer_id: str, plan_code: str, issue: date
) -> dict[str, Any]:
    insurer_code = PLANS[plan_code][0]
    sum_insured = rng.choice(SUM_INSURED_STEPS)
    prior = _prior_cover(rng, plan_code, insurer_code, issue, sum_insured)
    declared = (
        sorted(rng.sample(PRE_EXISTING_CONDITIONS, rng.randint(1, 2)))
        if rng.random() < 0.25
        else []
    )
    return {
        "policy_id": policy_id,
        "customer_id": customer_id,
        "insurer_code": insurer_code,
        "plan_code": plan_code,
        "first_inception": prior[0]["start"] if prior else issue.isoformat(),
        "issue_date": issue.isoformat(),
        "terms": _terms(rng, issue, sum_insured, instalment=rng.random() < 0.15),
        "prior_cover": prior,
        "declared_conditions": declared,
    }


def story_policy() -> dict[str, Any]:
    """P-2207: Alder Basic issued 15 March 2024 and renewed on time.

    Its second term started on 15 March 2025, two weeks before version v3 took effect, so
    an admission in mid-2025 is governed by v2 (with endorsement END-ALD-BAS-2024-01, which
    took effect before that term started) while the latest version is v3.
    """
    terms = []
    start = date(2024, 3, 15)
    for number in (1, 2, 3):
        terms.append(
            {
                "term_no": number,
                "start": start.isoformat(),
                "end": _year_end(start).isoformat(),
                "sum_insured": 500_000,
                "renewal": "new" if number == 1 else "on_time",
                "premium_mode": "annual",
            }
        )
        start = _year_end(start) + timedelta(days=1)
    return {
        "policy_id": STORY_POLICY_ID,
        "customer_id": "C-0007",
        "insurer_code": "ALD",
        "plan_code": "ALD-BAS",
        "first_inception": "2024-03-15",
        "issue_date": "2024-03-15",
        "terms": terms,
        "prior_cover": [],
        "declared_conditions": [],
    }


def policies(rng: random.Random, customer_ids: list[str], count: int) -> list[dict[str, Any]]:
    result = []
    plan_codes = sorted(PLANS)
    for n in range(count):
        policy_id = f"P-{FIRST_POLICY_NUMBER + n:04d}"
        if policy_id == STORY_POLICY_ID:
            result.append(story_policy())
            continue
        plan_code = rng.choice(plan_codes)
        issue = _random_day(rng, _first_version_start(plan_code), date(2026, 9, 30))
        customer_id = rng.choice(customer_ids)
        result.append(_policy(rng, policy_id, customer_id, plan_code, issue))
    return result
