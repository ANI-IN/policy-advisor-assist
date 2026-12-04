"""Advisor questions with the clauses that answer them: gold, holdout and version sets.

Gold and holdout questions are about a plan as it stands on the corpus date. Version-set
questions name a policy and an admission date whose governing wording version (or set of
endorsements) differs from the plan's latest, so an answer from the latest wording is wrong.
The answering clauses are computed with the service's own resolver, never typed by hand.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from corpus.policies import CORPUS_TODAY
from policy_advisor.domain.clauses import Endorsement, WordingDocument, WordingVersion
from policy_advisor.domain.decision import ResolvedClause
from policy_advisor.domain.policy import Policy
from policy_advisor.resolve.resolver import apply_endorsements, resolve_clauses

Template = tuple[str, tuple[str, ...]]

GOLD_TEMPLATES: tuple[Template, ...] = (
    ("What is the waiting period for cataract under {plan}?", ("3.2",)),
    ("What is the waiting period for hernia surgery under {plan}?", ("3.2",)),
    ("How long must I wait before a knee replacement is covered by {plan}?", ("3.2",)),
    ("How long is the pre-existing disease waiting period on {plan}?", ("3.3",)),
    (
        "Is there a waiting period in the first month of {plan}, and does it apply to accidents?",
        ("3.1", "3.1.1"),
    ),
    ("What is the room rent limit on {plan}?", ("5.1",)),
    ("Is ICU covered in full under {plan}?", ("5.2",)),
    ("Does {plan} have a co-payment on claims?", ("5.5",)),
    ("How much is paid for cataract surgery under {plan}?", ("5.4",)),
    (
        "Which charges are reduced proportionately when the room is above the limit under {plan}?",
        ("5.3", "1.2"),
    ),
    ("Is cosmetic surgery covered under {plan}?", ("4.5",)),
    ("Is reconstruction after an accident covered under {plan}?", ("4.5", "4.5.1")),
    ("What does Excl15 say in {plan}?", ("4.12",)),
    ("Is an ectopic pregnancy covered by {plan}?", ("4.15", "4.15.1")),
    ("Is maternity covered under {plan}?", ("4.15",)),
    ("What happens to my waiting periods if I port to {plan} from another insurer?", ("6.4",)),
    ("What is the grace period for renewing {plan}?", ("6.3",)),
    ("After how many years can {plan} no longer contest a claim for non-disclosure?", ("6.5",)),
    ("Does {plan} cover road ambulance charges?", ("2.4",)),
    ("Are injuries from rock climbing covered under {plan}?", ("4.6",)),
    ("Does {plan} pay for weight loss surgery?", ("4.3", "4.3.1")),
    ("Which wording version applies to my renewal under {plan}?", ("6.1",)),
    ("Is treatment for alcohol addiction covered under {plan}?", ("4.9",)),
    ("Are IVF costs covered under {plan}?", ("4.14",)),
)

#: Questions an advisor asks about two things at once, each answered by different clauses.
#: Added after the first 72 gold questions (ids from G-073), so earlier ids do not move; they
#: exercise the "needs more than one clause" failure cause.
GOLD_MULTI_TEMPLATES: tuple[Template, ...] = (
    (
        "If I am admitted for cataract surgery in my first year on {plan}, does a waiting "
        "period apply, and how much is paid?",
        ("3.2", "5.4"),
    ),
    (
        "Is intensive care after an accident in the first month of {plan} covered?",
        ("3.1", "3.1.1", "5.2"),
    ),
    (
        "Does {plan} pay for the ambulance and for the medicines bought after discharge?",
        ("2.4", "2.3"),
    ),
    (
        "Can I still renew {plan} a week after the due date, and is my cover for earlier "
        "illnesses kept?",
        ("6.3", "6.4"),
    ),
)

HOLDOUT_TEMPLATES: tuple[Template, ...] = (
    (
        "My father declared diabetes when we bought {plan}. When will it pay for diabetes "
        "complications?",
        ("3.3",),
    ),
    ("Can I claim for correcting a minus three eye power under {plan}?", ("4.12",)),
    ("We stayed in a deluxe room on {plan}. Will the doctor's fees be cut?", ("5.3", "1.2", "5.1")),
    ("Is a kidney stone operation covered in the first year of {plan}?", ("3.2",)),
    ("Does {plan} cover a stay at a nature cure centre?", ("4.10",)),
    ("Is gender reassignment surgery covered on {plan}?", ("4.4",)),
    ("Are vitamins bought over the counter covered by {plan}?", ("4.11",)),
)

#: Version-set templates: (question, clause numbers, plans where the answer changes by version).
VERSION_TEMPLATES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "For policy {policy}, admitted on {day}, what is the cataract limit?",
        ("5.4",),
        ("ALD-BAS", "ALD-PLS"),
    ),
    ("For policy {policy}, admitted on {day}, is there a co-pay?", ("5.5",), ("TEK-FAM",)),
    (
        "For policy {policy}, admitted on {day}, what is the room rent limit?",
        ("5.1",),
        ("ALD-PLS",),
    ),
    (
        "For policy {policy}, admitted on {day}, is reconstruction after burns covered?",
        ("4.5", "4.5.1"),
        ("ALD-BAS",),
    ),
)


def _versions(documents: list[dict[str, Any]]) -> dict[str, list[WordingVersion]]:
    by_plan: dict[str, list[WordingVersion]] = {}
    for raw in documents:
        doc = WordingDocument.model_validate(raw)
        by_plan.setdefault(doc.plan_code, []).append(
            WordingVersion(
                wording_id=doc.wording_id,
                insurer_code=doc.insurer_code,
                insurer_name=doc.insurer_name,
                plan_code=doc.plan_code,
                plan_name=doc.plan_name,
                version=doc.version,
                effective_from=doc.effective_from,
                effective_to=doc.effective_to,
                content_hash="",
                clauses=doc.clauses,
                endorsements=doc.endorsements,
            )
        )
    return by_plan


def _answers(
    clauses: tuple[ResolvedClause, ...], plan: str, numbers: tuple[str, ...]
) -> list[dict[str, Any]]:
    by_id = {c.clause_id: c for c in clauses}
    answers = []
    for number in numbers:
        clause = by_id.get(f"{plan}-{number}")
        if clause is None:
            raise ValueError(f"{plan}-{number} is not in the resolved wording")
        answers.append(clause.citation.model_dump())
    return answers


def _current(
    versions: list[WordingVersion], day: date
) -> tuple[WordingVersion, tuple[ResolvedClause, ...]]:
    latest = max(versions, key=lambda v: v.effective_from)
    live: list[Endorsement] = sorted(
        (e for e in latest.endorsements if e.effective_from <= day),
        key=lambda e: (e.effective_from, e.endorsement_id),
    )
    return latest, apply_endorsements(latest, live)


def _plan_questions(
    by_plan: dict[str, list[WordingVersion]],
    templates: tuple[Template, ...],
    prefix: str,
    start: int = 0,
) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    for plan, versions in sorted(by_plan.items()):
        latest, clauses = _current(versions, CORPUS_TODAY)
        for text, numbers in templates:
            questions.append(
                {
                    "question_id": f"{prefix}-{start + len(questions) + 1:03d}",
                    "question": text.format(plan=latest.plan_name.removesuffix(" (synthetic)")),
                    "insurer_code": latest.insurer_code,
                    "plan_code": plan,
                    "policy_id": None,
                    "as_of": CORPUS_TODAY.isoformat(),
                    "answers": _answers(clauses, plan, numbers),
                    "answer_type": "single" if len(numbers) == 1 else "multi",
                }
            )
    return questions


def _version_questions(
    by_plan: dict[str, list[WordingVersion]], policies: list[dict[str, Any]], wanted: int
) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    ordered = sorted(policies, key=lambda p: (p["policy_id"] != "P-2207", p["policy_id"]))
    for raw in ordered:
        policy = Policy.model_validate(raw)
        versions = by_plan[policy.plan_code]
        _, latest_clauses = _current(versions, CORPUS_TODAY)
        for term in policy.terms:
            day = min(term.start + timedelta(days=90), term.end)
            if day > CORPUS_TODAY:
                continue
            resolution = resolve_clauses(policy, versions, day)
            for text, numbers, plans in VERSION_TEMPLATES:
                if policy.plan_code not in plans or (policy.policy_id, text) in seen:
                    continue
                answers = _answers(resolution.clauses, policy.plan_code, numbers)
                latest_answers = _answers(latest_clauses, policy.plan_code, numbers)
                in_force = [(a["clause_id"], a["version"], a["endorsement_id"]) for a in answers]
                newest = [
                    (a["clause_id"], a["version"], a["endorsement_id"]) for a in latest_answers
                ]
                texts_differ = any(
                    c.text != n.text
                    for c in resolution.clauses
                    for n in latest_clauses
                    if c.clause_id == n.clause_id
                    and c.clause_id in {a["clause_id"] for a in answers}
                )
                if in_force == newest or not texts_differ:
                    continue
                seen.add((policy.policy_id, text))
                questions.append(
                    {
                        "question_id": f"V-{len(questions) + 1:03d}",
                        "question": text.format(policy=policy.policy_id, day=day.isoformat()),
                        "insurer_code": policy.insurer_code,
                        "plan_code": policy.plan_code,
                        "policy_id": policy.policy_id,
                        "as_of": day.isoformat(),
                        "answers": answers,
                        "latest_version_answers": latest_answers,
                        "answer_type": "single" if len(numbers) == 1 else "multi",
                    }
                )
                if len(questions) >= wanted:
                    return questions
    return questions


def build_questions(
    documents: list[dict[str, Any]], policies: list[dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    """Return ``{"gold": [...], "holdout": [...], "version": [...]}``.

    ``documents`` are the wording bodies with their endorsements, as written to
    ``corpus/out/wordings``.
    """
    by_plan = _versions(documents)
    gold = _plan_questions(by_plan, GOLD_TEMPLATES, "G")
    gold += _plan_questions(by_plan, GOLD_MULTI_TEMPLATES, "G", start=len(gold))
    return {
        "gold": gold,
        "holdout": _plan_questions(by_plan, HOLDOUT_TEMPLATES, "H"),
        "version": _version_questions(by_plan, policies, wanted=20),
    }
