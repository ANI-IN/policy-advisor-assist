"""Synthetic claims with itemised bills, each built for a named scenario.

The scenario says what the claim was built to exercise. ``tests/unit/test_corpus.py``
checks that the rules engine's decision fits each scenario, so the generator and the
engine cannot drift apart silently.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from corpus.people import aadhaar_format_number, pan_format_string
from corpus.policies import CORPUS_TODAY
from corpus.wordings import (
    ACCIDENT_CONDITIONS,
    EXCEPTED_CATEGORIES,
    EXCLUDED_CATEGORIES,
    GENERAL_CONDITIONS,
)

ROOM_TARIFFS = {
    "general_ward": (1500, 3000),
    "twin_sharing": (3000, 4800),
    "single_private": (5200, 9000),
    "deluxe": (9000, 14000),
    "suite": (14000, 22000),
}
#: Plans whose current and earlier versions all limit room rent.
ROOM_LIMITED_PLANS = ("ALD-BAS", "TEK-FAM")

Policy = dict[str, Any]


def _d(value: str) -> date:
    return date.fromisoformat(value)


def _line(kind: str, description: str, amount: int) -> dict[str, Any]:
    return {"kind": kind, "description": description, "amount": amount}


def _bill(
    rng: random.Random,
    days: int,
    tariff: int,
    *,
    icu_days: int = 0,
    implant: tuple[str, int] | None = None,
) -> list[dict[str, Any]]:
    lines = [
        _line("room", f"Room charges, {days} days", tariff * days),
        _line(
            "associated_medical_expense", "Surgeon and consultant fees", rng.randint(8, 60) * 1000
        ),
        _line(
            "associated_medical_expense", "Nursing and operation theatre", rng.randint(4, 30) * 1000
        ),
        _line("pharmacy_consumables", "Medicines and consumables", rng.randint(3, 35) * 1000),
        _line("diagnostics", "Laboratory and imaging", rng.randint(2, 18) * 1000),
    ]
    if implant:
        lines.append(_line("implants_devices", implant[0], implant[1]))
    if icu_days:
        lines.append(
            _line("icu", f"Intensive care, {icu_days} days", icu_days * rng.randint(12, 30) * 1000)
        )
    return lines


def _room(rng: random.Random, category: str) -> int:
    low, high = ROOM_TARIFFS[category]
    return rng.randint(low // 100, high // 100) * 100


def _inside_term(
    rng: random.Random, term: dict[str, Any], low_offset: int, high_offset: int
) -> date | None:
    start, end = _d(term["start"]), min(_d(term["end"]), CORPUS_TODAY)
    low, high = start + timedelta(days=low_offset), min(end, start + timedelta(days=high_offset))
    if low > high:
        return None
    return low + timedelta(days=rng.randint(0, (high - low).days))


def _claim(
    rng: random.Random,
    policy: Policy,
    admission: date,
    *,
    category: str | None,
    room_category: str = "twin_sharing",
    billing: str | None = "room_category",
    accident: bool = False,
    days: int | None = None,
    icu_days: int = 0,
    implant: tuple[str, int] | None = None,
    non_disclosure: bool = False,
) -> dict[str, Any]:
    days = days or rng.randint(2, 6)
    tariff = _room(rng, room_category)
    return {
        "policy_id": policy["policy_id"],
        "admission_date": admission.isoformat(),
        "days": days,
        "condition_category": category,
        "accident": accident,
        "room_category": room_category,
        "room_tariff_per_day": tariff,
        "icu_days": icu_days,
        "billing_practice": billing,
        "non_disclosure_alleged": non_disclosure,
        "line_items": _bill(rng, days, tariff, icu_days=icu_days, implant=implant),
    }


def _late_term(p: Policy) -> dict[str, Any]:
    return p["terms"][-1]


def _continuous_years(p: Policy) -> bool:
    """True when no renewal was late and the sum insured never changed."""
    terms = p["terms"]
    return (
        all(t["renewal"] != "late" for t in terms) and len({t["sum_insured"] for t in terms}) == 1
    )


Builder = Callable[[random.Random, list[Policy]], dict[str, Any] | None]


def _general(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
    p = rng.choice(pool)
    admission = _inside_term(rng, _late_term(p), 31, 360)
    category = rng.choice(GENERAL_CONDITIONS)
    if admission is None or category in p["declared_conditions"]:
        return None
    return _claim(
        rng,
        p,
        admission,
        category=category,
        room_category=rng.choice(("general_ward", "twin_sharing")),
    )


def _proportionate(billing: str | None) -> Builder:
    def build(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
        candidates = [p for p in pool if p["plan_code"] in ROOM_LIMITED_PLANS]
        p = rng.choice(candidates)
        admission = _inside_term(rng, _late_term(p), 31, 360)
        if admission is None:
            return None
        return _claim(
            rng,
            p,
            admission,
            category=rng.choice(GENERAL_CONDITIONS),
            room_category=rng.choice(("deluxe", "suite")),
            billing=billing,
        )

    return build


def _exclusion(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
    p = rng.choice(pool)
    admission = _inside_term(rng, _late_term(p), 31, 360)
    if admission is None:
        return None
    return _claim(rng, p, admission, category=rng.choice(EXCLUDED_CATEGORIES))


def _exclusion_exception(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
    p = rng.choice(pool)
    admission = _inside_term(rng, _late_term(p), 31, 360)
    if admission is None:
        return None
    category = rng.choice(EXCEPTED_CATEGORIES)
    return _claim(rng, p, admission, category=category)


def _fresh(pool: list[Policy]) -> list[Policy]:
    return [p for p in pool if not p["prior_cover"]]


def _initial_waiting(accident: bool) -> Builder:
    def build(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
        p = rng.choice(_fresh(pool))
        admission = _inside_term(rng, p["terms"][0], 1, 29)
        if admission is None:
            return None
        category = rng.choice(ACCIDENT_CONDITIONS) if accident else rng.choice(GENERAL_CONDITIONS)
        if category in p["declared_conditions"]:
            return None
        return _claim(rng, p, admission, category=category, accident=accident)

    return build


def _specific_disease(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
    p = rng.choice(_fresh(pool))
    admission = _inside_term(rng, p["terms"][0], 40, 300)
    if admission is None:
        return None
    return _claim(rng, p, admission, category=rng.choice(("hernia", "kidney_stone", "sinusitis")))


def _pre_existing(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
    candidates = [p for p in _fresh(pool) if p["declared_conditions"]]
    p = rng.choice(candidates)
    admission = _inside_term(rng, p["terms"][0], 40, 300)
    if admission is None:
        return None
    return _claim(rng, p, admission, category=p["declared_conditions"][0])


def _missing(field: str) -> Builder:
    def build(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
        candidates = [p for p in pool if p["plan_code"] in ROOM_LIMITED_PLANS]
        p = rng.choice(candidates)
        admission = _inside_term(rng, _late_term(p), 31, 360)
        if admission is None:
            return None
        if field == "condition_category":
            return _claim(rng, p, admission, category=None)
        return _claim(
            rng,
            p,
            admission,
            category=rng.choice(GENERAL_CONDITIONS),
            room_category="suite",
            billing=None,
        )

    return build


def _icu(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
    candidates = [p for p in pool if p["plan_code"] in ROOM_LIMITED_PLANS]
    p = rng.choice(candidates)
    admission = _inside_term(rng, _late_term(p), 31, 360)
    if admission is None:
        return None
    return _claim(
        rng,
        p,
        admission,
        category=rng.choice(("pneumonia", "dengue")),
        room_category="general_ward",
        days=6,
        icu_days=3,
    )


def _cataract(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
    candidates = [p for p in _fresh(pool) if len(p["terms"]) >= 4 and _continuous_years(p)]
    p = rng.choice(candidates)
    admission = _inside_term(rng, _late_term(p), 31, 360)
    if admission is None:
        return None
    return _claim(
        rng,
        p,
        admission,
        category="cataract",
        room_category="general_ward",
        days=1,
        implant=("Intraocular lens", rng.randint(25, 45) * 1000),
    )


def _grace_gap(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
    options = [
        (p, earlier, later)
        for p in pool
        for earlier, later in zip(p["terms"], p["terms"][1:], strict=False)
        if later["renewal"] == "grace" and (_d(later["start"]) - _d(earlier["end"])).days >= 3
    ]
    p, earlier, later = rng.choice(options)
    gap_start = _d(earlier["end"]) + timedelta(days=1)
    gap_days = (_d(later["start"]) - gap_start).days
    admission = gap_start + timedelta(days=rng.randint(0, gap_days - 1))
    category = rng.choice(GENERAL_CONDITIONS)
    if category in p["declared_conditions"]:
        return None
    return _claim(rng, p, admission, category=category)


def _non_disclosure(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
    p = rng.choice(pool)
    admission = _inside_term(rng, _late_term(p), 31, 360)
    if admission is None:
        return None
    return _claim(rng, p, admission, category=rng.choice(GENERAL_CONDITIONS), non_disclosure=True)


def _moratorium(rng: random.Random, pool: list[Policy]) -> dict[str, Any] | None:
    """Non-disclosure alleged after 60 months of continuous cover, counting prior cover."""
    candidates = [
        p
        for p in pool
        if p["prior_cover"]
        and _continuous_years(p)
        and _d(p["first_inception"]) + timedelta(days=61 * 31) < _d(_late_term(p)["start"])
    ]
    if not candidates:
        return None
    p = rng.choice(candidates)
    admission = _inside_term(rng, _late_term(p), 31, 360)
    if admission is None:
        return None
    return _claim(rng, p, admission, category=rng.choice(GENERAL_CONDITIONS), non_disclosure=True)


SCENARIOS: dict[str, tuple[Builder, int]] = {
    "general": (_general, 20),
    "proportionate_deduction": (_proportionate("room_category"), 12),
    "uniform_billing": (_proportionate("uniform"), 8),
    "exclusion": (_exclusion, 10),
    "exclusion_exception": (_exclusion_exception, 8),
    "initial_waiting": (_initial_waiting(accident=False), 8),
    "accident_in_first_month": (_initial_waiting(accident=True), 6),
    "specific_disease_waiting": (_specific_disease, 8),
    "pre_existing_waiting": (_pre_existing, 8),
    "missing_condition_category": (_missing("condition_category"), 5),
    "missing_billing_practice": (_missing("billing_practice"), 5),
    "icu_limit": (_icu, 8),
    "cataract_limit": (_cataract, 6),
    "grace_gap": (_grace_gap, 6),
    "non_disclosure": (_non_disclosure, 8),
    "moratorium": (_moratorium, 4),
}


def _notes(rng: random.Random, surname: str) -> str:
    if rng.random() < 0.35:
        aadhaar = aadhaar_format_number(rng)
        spaced = f"{aadhaar[:4]} {aadhaar[4:8]} {aadhaar[8:]}"
        return (
            f"Identity documents seen at admission: Aadhaar {spaced}, "
            f"PAN {pan_format_string(rng, surname)}. Patient stable at discharge."
        )
    return rng.choice(
        (
            "Patient stable at discharge.",
            "Discharged with follow-up advised in two weeks.",
            "Admitted through emergency; discharged on oral medication.",
        )
    )


def claims(
    rng: random.Random, policies: list[Policy], surnames: dict[str, str]
) -> list[dict[str, Any]]:
    """Claims for every scenario, in a fixed order, numbered CLM-00001 upwards."""
    result: list[dict[str, Any]] = []
    for scenario, (build, wanted) in SCENARIOS.items():
        made = attempts = 0
        while made < wanted and attempts < wanted * 50:
            attempts += 1
            claim = build(rng, policies)
            if claim is None:
                continue
            claim["notes"] = _notes(rng, surnames[_owner(policies, claim["policy_id"])])
            made += 1
            result.append(
                {"claim_id": f"CLM-{len(result) + 1:05d}", "scenario": scenario, "claim": claim}
            )
    return result


def _owner(policies: list[Policy], policy_id: str) -> str:
    return next(p["customer_id"] for p in policies if p["policy_id"] == policy_id)
