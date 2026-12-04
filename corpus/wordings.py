"""Synthetic wordings, versions and endorsements for the three synthetic plans.

Every insurer, plan, clause and number here is invented for the acceler lab. The structure
follows the shape of Indian health insurance wordings (numbered clauses, exclusions coded
Excl01 to Excl18 with exceptions, waiting periods, sub-limits, a Customer Information Sheet)
so the lab teaches the real shape of the problem. The current versions follow the rules
table in design section 5; earlier versions differ in the ways listed in ``VERSIONS``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

SYNTHETIC_NOTICE = (
    "Synthetic data for the acceler training lab. Fictitious insurers, plans, policies and "
    "people; not real insurance terms; not for use with real customer data."
)

INSURERS = {
    "ALD": "Alder Health (synthetic)",
    "TEK": "Teak General (synthetic)",
}

SPECIFIED_DISEASES = ("cataract", "hernia", "knee_replacement", "kidney_stone", "sinusitis")
PRE_EXISTING_CONDITIONS = (
    "diabetes_complication",
    "hypertension_complication",
    "asthma",
    "thyroid_disorder",
)
GENERAL_CONDITIONS = (
    "infection_fever",
    "dengue",
    "pneumonia",
    "appendicitis",
    "gastroenteritis",
    "cardiac_angioplasty",
)
ACCIDENT_CONDITIONS = ("accident_fracture", "accident_head_injury")


@dataclass(frozen=True)
class ExclusionSpec:
    code: str
    title: str
    text: str
    categories: tuple[str, ...]
    exception_title: str = ""
    exception_text: str = ""
    exception_categories: tuple[str, ...] = ()


EXCLUSIONS: tuple[ExclusionSpec, ...] = (
    ExclusionSpec(
        "Excl04",
        "Investigation and evaluation",
        "Expenses for admission primarily for diagnostics and evaluation purposes are excluded. "
        "Any diagnostic expenses that are not related or incidental to the current diagnosis "
        "and treatment are excluded.",
        ("investigation_only",),
    ),
    ExclusionSpec(
        "Excl05",
        "Rest cure, rehabilitation and respite care",
        "Expenses for admission primarily for enforced bed rest and not for receiving treatment "
        "are excluded. This includes custodial care, care at home or in a nursing facility for "
        "help with daily living, and any services for people who are terminally ill to address "
        "physical, social, emotional and spiritual needs.",
        ("rest_cure",),
    ),
    ExclusionSpec(
        "Excl06",
        "Obesity and weight control",
        "Expenses for surgical treatment of obesity are excluded unless the conditions in the "
        "exception below are all met.",
        ("weight_control_surgery", "bariatric_surgery_eligible"),
        "Bariatric surgery on medical advice",
        "The exclusion does not apply to surgery advised by a doctor for a person aged 18 or "
        "over with a body mass index of 40 or more, or of 35 or more with a severe "
        "co-morbidity, after failure of less invasive methods of weight loss.",
        ("bariatric_surgery_eligible",),
    ),
    ExclusionSpec(
        "Excl07",
        "Change of gender treatments",
        "Expenses for treatment directly or indirectly for the alteration of body "
        "characteristics to those of the opposite sex are excluded.",
        ("gender_reassignment",),
    ),
    ExclusionSpec(
        "Excl08",
        "Cosmetic or plastic surgery",
        "Expenses for cosmetic or plastic surgery or any treatment to change appearance are "
        "excluded. Reconstruction is treated as cosmetic unless the exception below applies. "
        "Treatment to correct the appearance of scars, to reshape or resize any part of the "
        "body, or to reverse the visible effects of ageing is cosmetic for this policy, "
        "whether or not a doctor recommends it and whether or not it is carried out in a "
        "hospital, and no part of the cost of such treatment, including the room, the "
        "surgeon, the anaesthetist, the operation theatre and the medicines used, is payable.",
        (
            "cosmetic_surgery",
            "reconstruction_after_accident",
            "reconstruction_after_cancer",
            "reconstruction_after_burns",
        ),
        "Reconstruction after an accident or cancer",
        "The exclusion does not apply to reconstruction following an accident or following "
        "surgery for cancer, when it is part of medically necessary treatment certified by "
        "the attending doctor.",
        ("reconstruction_after_accident", "reconstruction_after_cancer"),
    ),
    ExclusionSpec(
        "Excl09",
        "Hazardous or adventure sports",
        "Expenses for treatment of an injury sustained while taking part in a hazardous or "
        "adventure sport, including para-jumping, rock climbing, mountaineering, rafting, "
        "motor racing, scuba diving and hang gliding, are excluded.",
        ("adventure_sports_injury",),
    ),
    ExclusionSpec(
        "Excl10",
        "Breach of law",
        "Expenses for treatment directly arising from or as a consequence of the insured "
        "person committing or attempting to commit a breach of law with criminal intent are "
        "excluded.",
        ("breach_of_law_injury",),
    ),
    ExclusionSpec(
        "Excl11",
        "Excluded providers",
        "Expenses incurred at a hospital or by a medical practitioner that the insurer has "
        "listed as an excluded provider are not admissible, except treatment in a life "
        "threatening emergency up to the stage of stabilisation.",
        ("excluded_provider",),
    ),
    ExclusionSpec(
        "Excl12",
        "Alcohol and substance abuse",
        "Treatment for alcoholism, drug or substance abuse or any addictive condition, and its "
        "consequences, is excluded.",
        ("substance_abuse",),
    ),
    ExclusionSpec(
        "Excl13",
        "Health spas and nature cure",
        "Treatment received in health hydros, nature cure clinics, spas or similar "
        "establishments, or in private beds registered as a nursing home attached to such "
        "establishments, is excluded.",
        ("nature_cure_admission",),
    ),
    ExclusionSpec(
        "Excl14",
        "Dietary supplements",
        "Dietary supplements and substances that can be bought without a prescription, "
        "including vitamins, minerals and organic substances, are excluded unless prescribed "
        "as part of hospitalisation.",
        ("dietary_supplements",),
    ),
    ExclusionSpec(
        "Excl15",
        "Refractive error",
        "Expenses for the correction of eyesight due to refractive error are excluded unless "
        "the exception below applies.",
        ("refractive_error_low", "refractive_error_moderate", "refractive_error_high"),
        "Refractive error of 7.5 dioptres or more",
        "The exclusion does not apply when the refractive error is 7.5 dioptres or more.",
        ("refractive_error_high",),
    ),
    ExclusionSpec(
        "Excl16",
        "Unproven treatments",
        "Expenses for any treatment, service or supply that is not supported by acceptable "
        "clinical evidence of its effectiveness are excluded.",
        ("unproven_treatment",),
    ),
    ExclusionSpec(
        "Excl17",
        "Sterility and infertility",
        "Expenses for sterility and infertility, including contraception, assisted "
        "reproduction services and gestational surrogacy, are excluded.",
        ("infertility_treatment",),
    ),
    ExclusionSpec(
        "Excl18",
        "Maternity",
        "Medical treatment expenses traceable to childbirth, including complicated deliveries "
        "and caesarean sections, and expenses for termination of pregnancy are excluded.",
        ("maternity", "ectopic_pregnancy"),
        "Ectopic pregnancy",
        "The exclusion does not apply to treatment of an ectopic pregnancy.",
        ("ectopic_pregnancy",),
    ),
)

EXCLUDED_CATEGORIES = tuple(
    category
    for spec in EXCLUSIONS
    for category in spec.categories
    if category not in spec.exception_categories
)
EXCEPTED_CATEGORIES = tuple(c for spec in EXCLUSIONS for c in spec.exception_categories)


@dataclass(frozen=True)
class VersionSpec:
    """The terms of one wording version that the engine reads, plus its dates."""

    plan_code: str
    version: str
    effective_from: date
    effective_to: date | None
    room: tuple[int, int | None] | None  # (percent of sum insured, daily cap)
    icu: tuple[int, int | None] | None
    co_pay: int
    specific_months: int
    ped_months: int
    cataract: tuple[int | None, int | None]  # (percent of sum insured, cap)
    ambulance_cap: int
    modern_treatment_percent: int | None = None
    burns_exception: bool = False
    revision_note: str = ""


PLANS: dict[str, tuple[str, str]] = {
    "ALD-BAS": ("ALD", "Alder Basic"),
    "ALD-PLS": ("ALD", "Alder Plus"),
    "TEK-FAM": ("TEK", "Teak Family Floater"),
}

VERSIONS: tuple[VersionSpec, ...] = (
    VersionSpec(
        "ALD-BAS",
        "v1",
        date(2021, 4, 1),
        date(2023, 3, 31),
        room=(2, 5000),
        icu=(5, 10000),
        co_pay=5,
        specific_months=24,
        ped_months=36,
        cataract=(25, 40000),
        ambulance_cap=2000,
    ),
    VersionSpec(
        "ALD-BAS",
        "v2",
        date(2023, 4, 1),
        date(2025, 3, 31),
        room=(2, 5000),
        icu=(5, 10000),
        co_pay=5,
        specific_months=24,
        ped_months=36,
        cataract=(25, 40000),
        ambulance_cap=2500,
        revision_note="Ambulance limit raised to Rs 2,500.",
    ),
    VersionSpec(
        "ALD-BAS",
        "v3",
        date(2025, 4, 1),
        None,
        room=(2, 5000),
        icu=(5, 10000),
        co_pay=5,
        specific_months=24,
        ped_months=36,
        cataract=(25, 50000),
        ambulance_cap=2500,
        modern_treatment_percent=50,
        burns_exception=True,
        revision_note="Cataract limit raised to Rs 50,000; modern treatments added; "
        "reconstruction after burns added to the Excl08 exception.",
    ),
    VersionSpec(
        "ALD-PLS",
        "v1",
        date(2022, 1, 1),
        date(2024, 9, 30),
        room=(1, None),
        icu=(2, None),
        co_pay=0,
        specific_months=24,
        ped_months=36,
        cataract=(None, 60000),
        ambulance_cap=3000,
    ),
    VersionSpec(
        "ALD-PLS",
        "v2",
        date(2024, 10, 1),
        None,
        room=None,
        icu=None,
        co_pay=0,
        specific_months=24,
        ped_months=36,
        cataract=(None, 75000),
        ambulance_cap=3000,
        revision_note="Room rent and ICU limits removed; cataract limit raised to Rs 75,000.",
    ),
    VersionSpec(
        "TEK-FAM",
        "v1",
        date(2021, 1, 1),
        date(2024, 3, 31),
        room=(1, 7500),
        icu=(2, 15000),
        co_pay=0,
        specific_months=36,
        ped_months=36,
        cataract=(None, 50000),
        ambulance_cap=2000,
    ),
    VersionSpec(
        "TEK-FAM",
        "v2",
        date(2024, 4, 1),
        None,
        room=(1, 7500),
        icu=(2, 15000),
        co_pay=10,
        specific_months=36,
        ped_months=36,
        cataract=(None, 50000),
        ambulance_cap=2000,
        revision_note="A co-pay of 10% applies to every claim.",
    ),
)


def _rs(amount: int) -> str:
    return f"Rs {amount:,}"


@dataclass
class _Builder:
    plan_code: str
    clauses: list[dict[str, Any]] = field(default_factory=list)

    def add(
        self,
        number: str,
        kind: str,
        title: str,
        text: str,
        params: dict[str, Any] | None = None,
        parent: str | None = None,
    ) -> str:
        clause_id = f"{self.plan_code}-{number}"
        self.clauses.append(
            {
                "clause_id": clause_id,
                "parent_id": f"{self.plan_code}-{parent}" if parent else None,
                "kind": kind,
                "title": title,
                "text": text,
                "params": params or {"rule": "text"},
            }
        )
        return clause_id


def _limit_text(subject: str, limit: tuple[int, int | None]) -> str:
    """``subject`` includes its verb, for example "Room rent is"."""
    percent, cap = limit
    capped = f", up to {_rs(cap)} a day" if cap else ""
    return f"{subject} payable up to {percent}% of the sum insured a day{capped}."


def build_wording(spec: VersionSpec) -> dict[str, Any]:
    """The ``POST /wordings`` body for one version, without endorsements."""
    insurer_code, plan_name = PLANS[spec.plan_code]
    insurer_name = INSURERS[insurer_code]
    b = _Builder(spec.plan_code)

    # 1. Definitions
    b.add(
        "1",
        "definition",
        "Definitions",
        "The words below have the meaning given here wherever they appear in this policy.",
    )
    b.add(
        "1.1",
        "definition",
        "Accident",
        "An accident is a sudden, unforeseen and involuntary event caused by external, "
        "visible and violent means.",
        parent="1",
    )
    b.add(
        "1.2",
        "definition",
        "Associated medical expenses",
        "Associated medical expenses are room, boarding and nursing charges, operation "
        "theatre charges, and the fees of the surgeon, anaesthetist, consultants and "
        "specialists, as billed for the room category the insured person stays in. They do "
        "not include pharmacy and consumables, implants and medical devices, diagnostics, "
        "or charges for an intensive care unit.",
        {"rule": "associated_expenses", "kinds": ["room", "associated_medical_expense"]},
        parent="1",
    )
    b.add(
        "1.3",
        "definition",
        "Continuous coverage",
        "Continuous coverage is uninterrupted cover under this policy and any policy it "
        "renews, migrates from or is ported from, where each renewal is made no later than "
        "the end of the grace period.",
        parent="1",
    )
    b.add(
        "1.4",
        "definition",
        "Grace period",
        "The grace period is 30 days after the end of a policy term, within which the "
        "policy can be renewed without losing continuity of benefits.",
        parent="1",
    )
    b.add(
        "1.5",
        "definition",
        "Pre-existing disease",
        "A pre-existing disease is any condition, ailment, injury or disease diagnosed by a "
        "doctor, or for which medical advice or treatment was received, within 36 months "
        "before the first policy issued by the insurer, and declared in the proposal.",
        parent="1",
    )
    b.add(
        "1.6",
        "definition",
        "Billing by room category",
        "A hospital bills by room category when its charges for the same treatment differ "
        "with the category of room the patient occupies.",
        parent="1",
    )
    b.add(
        "1.7",
        "definition",
        "Migration",
        "Migration is the transfer of an insured person's cover, with credit for continuity, "
        "from one health insurance plan of the insurer to another plan of the same insurer.",
        parent="1",
    )
    b.add(
        "1.8",
        "definition",
        "Portability",
        "Portability is the transfer of an insured person's cover, with credit for "
        "continuity, from one insurer to another.",
        parent="1",
    )

    # 2. Benefits
    b.add(
        "2",
        "benefit",
        "Benefits",
        "The insurer pays the benefits below, subject to the waiting periods, exclusions, "
        "limits and conditions of this policy, up to the sum insured for each policy term.",
    )
    b.add(
        "2.1",
        "benefit",
        "In-patient hospitalisation",
        "Medical expenses for hospitalisation of 24 hours or more for an illness or injury "
        "that first occurs or is sustained during the policy term are covered, including "
        "room, boarding and nursing, intensive care, surgeon and specialist fees, operation "
        "theatre, medicines, implants and diagnostics.",
        parent="2",
    )
    b.add(
        "2.2",
        "benefit",
        "Day care treatment",
        "Medical treatment or surgery that needs less than 24 hours of hospitalisation "
        "because of technological advancement is covered as if it were in-patient "
        "hospitalisation.",
        parent="2",
    )
    b.add(
        "2.3",
        "benefit",
        "Pre and post hospitalisation",
        "Medical expenses for the 30 days before and the 60 days after an admissible "
        "hospitalisation are covered when they relate to the same condition.",
        parent="2",
    )
    b.add(
        "2.4",
        "benefit",
        "Road ambulance",
        f"Road ambulance charges to a hospital are covered up to {_rs(spec.ambulance_cap)} "
        "per hospitalisation.",
        parent="2",
    )
    if spec.modern_treatment_percent:
        b.add(
            "2.5",
            "benefit",
            "Modern treatments",
            "Robotic surgery, stereotactic radio surgery, deep brain stimulation, oral "
            "chemotherapy and immunotherapy are covered as in-patient treatment, subject to "
            "the limit in clause 5.6.",
            parent="2",
        )

    # 3. Waiting periods
    b.add(
        "3",
        "waiting_period",
        "Waiting periods",
        "Waiting periods run from the start of continuous coverage. Clause 6.4 explains "
        "how credit for earlier cover counts.",
    )
    b.add(
        "3.1",
        "waiting_period",
        "Excl03 Thirty-day waiting period",
        "Expenses for any illness contracted within 30 days from the first policy "
        "commencement date are excluded. This waiting period does not apply to a renewal "
        "with continuous coverage, nor to any increase in sum insured counted from the date "
        "of the increase.",
        {"rule": "waiting_period", "code": "Excl03", "scope": "initial", "days": 30},
        parent="3",
    )
    b.add(
        "3.1.1",
        "exception",
        "Accidents",
        "The 30-day waiting period does not apply to hospitalisation because of an accident.",
        {"rule": "exception", "accidents": True},
        parent="3.1",
    )
    diseases = ", ".join(c.replace("_", " ") for c in SPECIFIED_DISEASES)
    b.add(
        "3.2",
        "waiting_period",
        "Excl02 Specified disease and procedure waiting period",
        f"Expenses for the following conditions are excluded until {spec.specific_months} "
        f"months of continuous coverage have elapsed: {diseases}. If any of these is a "
        "pre-existing disease, the longer of the two waiting periods applies.",
        {
            "rule": "waiting_period",
            "code": "Excl02",
            "scope": "specific_disease",
            "months": spec.specific_months,
            "categories": list(SPECIFIED_DISEASES),
        },
        parent="3",
    )
    b.add(
        "3.3",
        "waiting_period",
        "Excl01 Pre-existing diseases",
        f"Expenses for a pre-existing disease and its direct complications are excluded "
        f"until {spec.ped_months} months of continuous coverage have elapsed since the "
        "first policy with the insurer.",
        {
            "rule": "waiting_period",
            "code": "Excl01",
            "scope": "pre_existing",
            "months": spec.ped_months,
        },
        parent="3",
    )

    # 4. Exclusions
    b.add(
        "4",
        "exclusion",
        "Exclusions",
        "The insurer does not pay for the following, except where an exception says so.",
    )
    for number, excl in enumerate(EXCLUSIONS, start=1):
        exception_categories = excl.exception_categories
        exception_text = excl.exception_text
        if excl.code == "Excl08" and spec.burns_exception:
            exception_categories = (*exception_categories, "reconstruction_after_burns")
            exception_text = exception_text.replace(
                "following an accident or following surgery for cancer",
                "following an accident, burns, or surgery for cancer",
            )
        b.add(
            f"4.{number}",
            "exclusion",
            f"{excl.code} {excl.title}",
            excl.text,
            {"rule": "exclusion", "code": excl.code, "categories": list(excl.categories)},
            parent="4",
        )
        if exception_categories:
            b.add(
                f"4.{number}.1",
                "exception",
                excl.exception_title,
                exception_text,
                {"rule": "exception", "categories": list(exception_categories)},
                parent=f"4.{number}",
            )

    # 5. Limits and cost sharing
    b.add(
        "5",
        "sub_limit",
        "Limits and cost sharing",
        "The limits below apply to each hospitalisation.",
    )
    if spec.room:
        b.add(
            "5.1",
            "sub_limit",
            "Room rent limit",
            _limit_text("Room, boarding and nursing charges are", spec.room),
            {
                "rule": "daily_limit",
                "applies_to": "room",
                "percent_of_sum_insured": spec.room[0],
                "daily_cap": spec.room[1],
            },
            parent="5",
        )
    else:
        b.add(
            "5.1",
            "sub_limit",
            "Room rent",
            "Room, boarding and nursing charges are payable as billed for any room "
            "category, with no daily limit.",
            parent="5",
        )
    if spec.icu:
        b.add(
            "5.2",
            "sub_limit",
            "Intensive care limit",
            _limit_text("Intensive care unit charges are", spec.icu),
            {
                "rule": "daily_limit",
                "applies_to": "icu",
                "percent_of_sum_insured": spec.icu[0],
                "daily_cap": spec.icu[1],
            },
            parent="5",
        )
    else:
        b.add(
            "5.2",
            "sub_limit",
            "Intensive care",
            "Intensive care unit charges are payable as billed, with no daily limit.",
            parent="5",
        )
    b.add(
        "5.3",
        "condition",
        "Proportionate deduction",
        "If the insured person stays in a room whose daily tariff is above the room rent "
        "limit in clause 5.1, and the hospital bills by room category as defined in clause "
        "1.6, the associated medical expenses defined in clause 1.2 are paid in the "
        "proportion that the room rent limit bears to the daily tariff. No proportionate "
        "deduction applies to pharmacy and consumables, implants and medical devices, "
        "diagnostics, or intensive care charges, and none applies when the hospital does "
        "not bill by room category. Where clause 5.1 sets no limit, this clause does not "
        "apply.",
        {"rule": "proportionate_deduction", "billing_practice": "room_category"},
        parent="5",
    )
    percent, cap = spec.cataract
    parts = []
    if percent:
        parts.append(f"{percent}% of the sum insured")
    if cap:
        parts.append(_rs(cap))
    b.add(
        "5.4",
        "sub_limit",
        "Cataract limit",
        f"Cataract treatment is payable up to {' or '.join(parts)}, whichever is lower, "
        "per eye per policy term.",
        {
            "rule": "claim_limit",
            "categories": ["cataract"],
            "percent_of_sum_insured": percent,
            "cap": cap,
        },
        parent="5",
    )
    if spec.co_pay:
        b.add(
            "5.5",
            "condition",
            "Co-payment",
            f"The insured person bears {spec.co_pay}% of every admissible claim. The co-pay "
            "is applied after every other limit and deduction.",
            {"rule": "co_pay", "percent": spec.co_pay},
            parent="5",
        )
    else:
        b.add(
            "5.5",
            "condition",
            "Co-payment",
            "No co-payment applies to claims under this plan.",
            parent="5",
        )
    if spec.modern_treatment_percent:
        b.add(
            "5.6",
            "sub_limit",
            "Modern treatments limit",
            f"Modern treatments under clause 2.5 are payable up to "
            f"{spec.modern_treatment_percent}% of the sum insured per policy term.",
            {
                "rule": "claim_limit",
                "categories": ["robotic_surgery"],
                "percent_of_sum_insured": spec.modern_treatment_percent,
            },
            parent="5",
        )

    # 6. Conditions
    b.add("6", "condition", "Conditions", "The conditions below apply to every policy term.")
    b.add(
        "6.1",
        "condition",
        "Which wording governs a policy term",
        "Each policy term is governed by the version of this wording in force on the date "
        "that term starts, at first issue or at renewal. A version published during a term "
        "applies from the next term that starts on or after its effective date.",
        parent="6",
    )
    b.add(
        "6.2",
        "condition",
        "Endorsements",
        "An endorsement applies from the first policy term that starts on or after its "
        "effective date. An endorsement changes only the clause it names. An endorsement "
        "that replaces the exception to an exclusion leaves the exclusion in force and "
        "changes only the exception.",
        parent="6",
    )
    b.add(
        "6.3",
        "condition",
        "Renewal and grace period",
        "The policy is renewable for life. If it is renewed within the grace period of 30 "
        "days after the end of a term, all credit for waiting periods and the moratorium "
        "is kept. No cover applies to a hospitalisation that begins during the grace "
        "period, except where premium is paid in instalments.",
        {"rule": "grace_period", "days": 30, "cover_for_instalment_premiums": True},
        parent="6",
    )
    b.add(
        "6.4",
        "condition",
        "Credit for earlier cover",
        "On renewal within the grace period, migration or portability, the time the insured "
        "person has already been continuously covered counts towards the waiting periods, "
        "up to the sum insured of that earlier cover. Any increase in sum insured serves "
        "its own waiting periods from the date of the increase.",
        {"rule": "continuity_credit", "limit": "previous_sum_insured"},
        parent="6",
    )
    b.add(
        "6.5",
        "condition",
        "Moratorium",
        "After 60 continuous months of cover, counting cover migrated or ported to this "
        "policy, no claim can be contested for non-disclosure or misrepresentation, except "
        "for established fraud. For an increase in sum insured the 60 months count from the "
        "date of the increase.",
        {"rule": "moratorium", "months": 60},
        parent="6",
    )
    b.add(
        "6.6",
        "condition",
        "Disclosure",
        "The proposer must disclose every pre-existing disease. Before the moratorium "
        "applies, the insurer may decline a claim for a condition that was not disclosed.",
        parent="6",
    )
    b.add(
        "6.7",
        "condition",
        "Claims",
        "Claims are made with the discharge summary, the itemised hospital bill showing the "
        "room category and daily tariff, and the reports that support the diagnosis.",
        parent="6",
    )

    return {
        "_synthetic": SYNTHETIC_NOTICE,
        "insurer_code": insurer_code,
        "insurer_name": insurer_name,
        "plan_code": spec.plan_code,
        "plan_name": f"{plan_name} (synthetic)",
        "version": spec.version,
        "effective_from": spec.effective_from.isoformat(),
        "effective_to": spec.effective_to.isoformat() if spec.effective_to else None,
        "clauses": b.clauses,
        "customer_information_sheet": _cis(spec, insurer_name, plan_name),
        "endorsements": [],
    }


def _cis(spec: VersionSpec, insurer_name: str, plan_name: str) -> list[dict[str, Any]]:
    p = spec.plan_code
    room = _limit_text("Room rent is", spec.room) if spec.room else "No room rent limit."
    co_pay = f"{spec.co_pay}% co-pay on every claim." if spec.co_pay else "No co-pay."
    rows = [
        (
            "Name of insurer and product",
            f"{insurer_name}, {plan_name} (synthetic), version {spec.version}.",
            (),
        ),
        ("Policy type", "Individual indemnity health insurance, one-year terms.", ()),
        ("Sum insured", "As shown in the policy schedule for each term.", (f"{p}-2",)),
        (
            "What is covered",
            "In-patient hospitalisation, day care, pre and post hospitalisation, road ambulance.",
            (f"{p}-2.1", f"{p}-2.2", f"{p}-2.3", f"{p}-2.4"),
        ),
        (
            "What is not covered",
            "Exclusions Excl04 to Excl18, with the exceptions stated.",
            (f"{p}-4",),
        ),
        (
            "Waiting periods",
            f"30 days initial (not for accidents); {spec.specific_months} "
            f"months for specified diseases; {spec.ped_months} months for pre-existing diseases.",
            (f"{p}-3.1", f"{p}-3.2", f"{p}-3.3"),
        ),
        ("Payout basis", "Indemnity: actual expenses up to the limits.", (f"{p}-2",)),
        ("Cost sharing", co_pay, (f"{p}-5.5",)),
        (
            "Sub-limits",
            f"{room} Proportionate deduction as in clause 5.3.",
            (f"{p}-5.1", f"{p}-5.2", f"{p}-5.3", f"{p}-5.4"),
        ),
        (
            "Renewal conditions",
            "Renewable for life; 30-day grace period without cover except for instalment premiums.",
            (f"{p}-6.3",),
        ),
        (
            "Renewal benefits",
            "Credit for continuous cover up to the earlier sum insured.",
            (f"{p}-6.4",),
        ),
        ("Moratorium", "60 continuous months.", (f"{p}-6.5",)),
        ("Claims", "Submit the discharge summary and itemised bill.", (f"{p}-6.7",)),
    ]
    return [{"heading": h, "description": d, "clause_ids": list(ids)} for h, d, ids in rows]


def _exception_clause(
    plan: str, number: str, parent: str, title: str, text: str, categories: list[str]
) -> dict[str, Any]:
    return {
        "clause_id": f"{plan}-{number}",
        "parent_id": f"{plan}-{parent}",
        "kind": "exception",
        "title": title,
        "text": text,
        "params": {"rule": "exception", "categories": categories},
    }


def endorsements() -> dict[str, list[dict[str, Any]]]:
    """Insurer endorsements, keyed by the wording id they amend."""
    excl08 = next(i for i, e in enumerate(EXCLUSIONS, start=1) if e.code == "Excl08")
    excl15 = next(i for i, e in enumerate(EXCLUSIONS, start=1) if e.code == "Excl15")
    return {
        "ALD-BAS@v2": [
            {
                "endorsement_id": "END-ALD-BAS-2024-01",
                "title": "Excl08 exception extended to reconstruction after burns",
                "text": "With effect from 1 July 2024 the exception to exclusion Excl08 "
                "(clause 4.5) is replaced as follows. The exclusion itself is unchanged.",
                "effective_from": "2024-07-01",
                "operation": "replace_exception",
                "target_clause_id": f"ALD-BAS-4.{excl08}",
                "clauses": [
                    _exception_clause(
                        "ALD-BAS",
                        f"4.{excl08}.1",
                        f"4.{excl08}",
                        "Reconstruction after an accident, burns or cancer",
                        "The exclusion does not apply to reconstruction following an "
                        "accident, burns, or surgery for cancer, when it is part of medically "
                        "necessary treatment certified by the attending doctor.",
                        [
                            "reconstruction_after_accident",
                            "reconstruction_after_cancer",
                            "reconstruction_after_burns",
                        ],
                    )
                ],
            },
            {
                "endorsement_id": "END-ALD-BAS-2024-02",
                "title": "Cataract limit raised",
                "text": "With effect from 1 October 2024 clause 5.4 is replaced as follows.",
                "effective_from": "2024-10-01",
                "operation": "replace",
                "target_clause_id": "ALD-BAS-5.4",
                "clauses": [
                    {
                        "clause_id": "ALD-BAS-5.4",
                        "parent_id": "ALD-BAS-5",
                        "kind": "sub_limit",
                        "title": "Cataract limit",
                        "text": "Cataract treatment is payable up to 25% of the sum insured or "
                        "Rs 45,000, whichever is lower, per eye per policy term.",
                        "params": {
                            "rule": "claim_limit",
                            "categories": ["cataract"],
                            "percent_of_sum_insured": 25,
                            "cap": 45000,
                        },
                    }
                ],
            },
        ],
        "ALD-BAS@v3": [
            {
                "endorsement_id": "END-ALD-BAS-2025-01",
                "title": "Domiciliary hospitalisation added",
                "text": "With effect from 1 October 2025 the following benefit is added as "
                "clause 2.6.",
                "effective_from": "2025-10-01",
                "operation": "add",
                "target_clause_id": "ALD-BAS-2.6",
                "clauses": [
                    {
                        "clause_id": "ALD-BAS-2.6",
                        "parent_id": "ALD-BAS-2",
                        "kind": "benefit",
                        "title": "Domiciliary hospitalisation",
                        "text": "Treatment at home for more than three days, when the patient "
                        "cannot be moved to a hospital or no hospital bed is available, is "
                        "covered as in-patient hospitalisation on a doctor's advice.",
                        "params": {"rule": "text"},
                    }
                ],
            }
        ],
        "ALD-PLS@v2": [
            {
                "endorsement_id": "END-ALD-PLS-2025-01",
                "title": "Excl15 exception extended to moderate refractive error",
                "text": "With effect from 15 January 2025 the exception to exclusion Excl15 "
                f"(clause 4.{excl15}) is replaced as follows. The exclusion itself is "
                "unchanged.",
                "effective_from": "2025-01-15",
                "operation": "replace_exception",
                "target_clause_id": f"ALD-PLS-4.{excl15}",
                "clauses": [
                    _exception_clause(
                        "ALD-PLS",
                        f"4.{excl15}.1",
                        f"4.{excl15}",
                        "Refractive error of 5 dioptres or more",
                        "The exclusion does not apply when the refractive error is 5 dioptres "
                        "or more.",
                        ["refractive_error_moderate", "refractive_error_high"],
                    )
                ],
            }
        ],
        "TEK-FAM@v2": [
            {
                "endorsement_id": "END-TEK-FAM-2025-01",
                "title": "Knee replacement limit",
                "text": "With effect from 1 June 2025 the following limit is added as clause 5.7.",
                "effective_from": "2025-06-01",
                "operation": "add",
                "target_clause_id": "TEK-FAM-5.7",
                "clauses": [
                    {
                        "clause_id": "TEK-FAM-5.7",
                        "parent_id": "TEK-FAM-5",
                        "kind": "sub_limit",
                        "title": "Knee replacement limit",
                        "text": "Knee replacement surgery is payable up to Rs 1,50,000 per knee "
                        "per policy term.",
                        "params": {
                            "rule": "claim_limit",
                            "categories": ["knee_replacement"],
                            "cap": 150000,
                        },
                    }
                ],
            }
        ],
    }


def latest_versions() -> dict[str, VersionSpec]:
    latest: dict[str, VersionSpec] = {}
    for spec in VERSIONS:
        if (
            spec.plan_code not in latest
            or spec.effective_from > latest[spec.plan_code].effective_from
        ):
            latest[spec.plan_code] = spec
    return latest
