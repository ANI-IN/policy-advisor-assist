"""The coverage rules engine (ticket T3, ADR 0002).

``evaluate`` is a pure function of the claim, the policy and the resolved clauses. It reads
only typed clause parameters, never clause text, so a document cannot talk it into a result.
Rules run in this order, and the first rule that ends the claim stops evaluation:

1. Grace gap: no cover between a term's end and a grace renewal, except instalment premiums.
2. Missing condition category: ``insufficient_information``.
3. Exclusions, unless an exception under the exclusion lists the condition (AC-EVA-05).
4. Waiting periods (initial, specific disease, pre-existing), credited by sum-insured slice
   across renewals, migration and portability (AC-EVA-02 to AC-EVA-04, AC-CRD-01 to 03).
5. Alleged non-disclosure, limited by the moratorium (AC-CRD-04).
6. Missing billing practice when the room is over its limit: ``insufficient_information``.
7. Room and ICU limits and proportionate deduction (AC-EVA-06 to AC-EVA-09).
8. Per-condition claim limits, then the sum insured available (AC-EVA-10).
9. Co-pay on the amount left (AC-EVA-11).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from policy_advisor.domain.claim import Claim
from policy_advisor.domain.clauses import (
    PROPORTIONATE_EXEMPT_KINDS,
    AssociatedExpensesParams,
    ClaimLimitParams,
    CoPayParams,
    DailyLimitParams,
    ExceptionParams,
    ExclusionParams,
    GracePeriodParams,
    MoratoriumParams,
    WaitingPeriodParams,
)
from policy_advisor.domain.decision import (
    Decision,
    Outcome,
    Reason,
    Resolution,
    ResolvedClause,
    TraceStep,
)
from policy_advisor.domain.policy import Policy
from policy_advisor.rules.credits import continuous_chain, credited_sum_insured, grace_days
from policy_advisor.rules.deduction import assess_lines, daily_limit


def rupees(amount: int) -> str:
    return f"Rs {amount:,}"


def _params[P](clause: ResolvedClause, kind: type[P]) -> P:
    """The clause's typed parameters, checked against the rule the engine looked up."""
    params = clause.params
    if not isinstance(params, kind):
        raise TypeError(f"{clause.clause_id} has {type(params).__name__}, not {kind.__name__}")
    return params


class _Stop(Exception):
    """Raised inside evaluation when a rule ends the claim."""

    def __init__(self, outcome: Outcome) -> None:
        super().__init__(outcome)
        self.outcome: Outcome = outcome


@dataclass
class _Evaluation:
    claim: Claim
    policy: Policy
    resolution: Resolution
    reasons: list[Reason] = field(default_factory=list)
    trace: list[TraceStep] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    #: The clause that set the claim's limit below the sum insured, if any.
    limit_clause: ResolvedClause | None = None

    @property
    def category(self) -> str | None:
        return self.claim.condition_category

    def note(
        self,
        step: str,
        result: str,
        clause: ResolvedClause | None = None,
        **detail: object,
    ) -> None:
        self.trace.append(
            TraceStep(
                step=step,
                result=result,
                citation=clause.citation if clause else None,
                detail=dict(detail),
            )
        )

    def reason(
        self, code: str, message: str, clause: ResolvedClause, amount: int | None = None
    ) -> None:
        self.reasons.append(
            Reason(code=code, message=message, citation=clause.citation, amount=amount)
        )

    def first(self, rule: str) -> ResolvedClause | None:
        found = self.resolution.with_rule(rule)
        return found[0] if found else None

    def exception_for(self, parent: ResolvedClause) -> ResolvedClause | None:
        """The first exception under ``parent`` that covers this claim."""
        for child in self.resolution.children(parent.clause_id):
            params = child.params
            if not isinstance(params, ExceptionParams):
                continue
            if self.category in params.categories or (params.accidents and self.claim.accident):
                return child
        return None


def evaluate(claim: Claim, policy: Policy, resolution: Resolution) -> Decision:
    """Decide coverage and the payable amount for ``claim`` under ``resolution``."""
    ev = _Evaluation(claim=claim, policy=policy, resolution=resolution)
    billed = claim.billed
    try:
        pre_copay, payable, limit = _amounts(ev, _eligibility(ev))
    except _Stop as stop:
        return _decision(ev, stop.outcome, billed, limit=0, pre_copay=0, payable=0)
    outcome: Outcome = "covered" if payable == billed else "covered_with_limits"
    return _decision(ev, outcome, billed, limit=limit, pre_copay=pre_copay, payable=payable)


def _decision(
    ev: _Evaluation, outcome: Outcome, billed: int, *, limit: int, pre_copay: int, payable: int
) -> Decision:
    return Decision(
        policy_id=ev.policy.policy_id,
        admission_date=ev.claim.admission_date,
        wording_id=ev.resolution.wording_id,
        term_no=ev.resolution.term.term_no,
        outcome=outcome,
        billed=billed,
        claim_limit=limit,
        pre_copay_payable=pre_copay,
        payable=payable,
        reasons=tuple(ev.reasons),
        missing_information=tuple(ev.missing),
        trace=tuple(ev.trace),
    )


def _eligibility(ev: _Evaluation) -> int:
    """Rules 1 to 5. Returns the sum insured available to the claim."""
    _grace_gap(ev)
    if ev.category is None:
        _missing_category(ev)
    _exclusions(ev)
    limit = _waiting_periods(ev, ev.resolution.term.sum_insured)
    return _non_disclosure(ev, limit)


def _grace_gap(ev: _Evaluation) -> None:
    if not ev.resolution.in_grace_gap:
        return
    clause = ev.first("grace_period")
    if clause is None:
        term = ev.resolution.term
        benefits = [c for c in ev.resolution.clauses if c.kind == "benefit"]
        cited = (benefits or list(ev.resolution.clauses))[0]
        ev.note("grace_gap", "not covered: the wording has no grace-period clause", cited)
        ev.reason(
            "grace_period",
            f"The admission falls after term {term.term_no} ended on {term.end.isoformat()} "
            "and before the policy was renewed. The wording has no grace-period clause, so "
            "cover applies only within a policy term.",
            cited,
        )
        raise _Stop("not_covered")
    params = _params(clause, GracePeriodParams)
    instalment = ev.resolution.term.premium_mode == "instalment"
    if params.cover_for_instalment_premiums and instalment:
        ev.note("grace_gap", "covered: premium paid in instalments", clause)
        return
    ev.note("grace_gap", "not covered", clause)
    ev.reason(
        "grace_period",
        "The admission falls in the grace period before renewal. Cover during the grace "
        "period applies only to premiums paid in instalments.",
        clause,
    )
    raise _Stop("not_covered")


def _missing_category(ev: _Evaluation) -> None:
    ev.missing.append("condition_category")
    waiting = ev.resolution.with_rule("waiting_period")
    specific = [c for c in waiting if getattr(c.params, "scope", None) == "specific_disease"]
    clause = (specific or waiting or list(ev.resolution.clauses))[0]
    ev.note("condition_category", "missing", clause)
    ev.reason(
        "missing_condition_category",
        "The condition category is needed to apply exclusions and waiting periods.",
        clause,
    )
    _missing_billing_practice(ev)
    raise _Stop("insufficient_information")


def _exclusions(ev: _Evaluation) -> None:
    for clause in ev.resolution.with_rule("exclusion"):
        params = _params(clause, ExclusionParams)
        if ev.category not in params.categories:
            continue
        exception = ev.exception_for(clause)
        if exception is not None:
            ev.note("exclusion", f"{params.code} excepted", exception, category=ev.category)
            ev.reason(
                "exclusion_exception",
                f"{params.code} does not apply: the exception for {ev.category} is in force.",
                exception,
            )
            continue
        ev.note("exclusion", f"{params.code} applies", clause, category=ev.category)
        ev.reason("exclusion", f"Excluded under {params.code} ({clause.title}).", clause)
        raise _Stop("not_covered")


def _waiting_period_applies(ev: _Evaluation, params: WaitingPeriodParams) -> bool:
    if params.scope == "initial":
        return True
    if params.scope == "specific_disease":
        return ev.category in params.categories
    return ev.category in ev.policy.declared_conditions


def _waiting_periods(ev: _Evaluation, limit: int) -> int:
    chain = continuous_chain(ev.policy, ev.resolution.term, grace=grace_days(ev.resolution))
    credit_clause = ev.first("continuity_credit")
    for clause in ev.resolution.with_rule("waiting_period"):
        params = _params(clause, WaitingPeriodParams)
        if not _waiting_period_applies(ev, params):
            continue
        exception = ev.exception_for(clause)
        if exception is not None:
            ev.note("waiting_period", f"{params.code} excepted", exception)
            ev.reason(
                "waiting_period_exception",
                f"The {params.code} waiting period does not apply to this claim.",
                exception,
            )
            continue
        credited = credited_sum_insured(
            chain, ev.claim.admission_date, months=params.months, days=params.days
        )
        period = f"{params.months} months" if params.months else f"{params.days} days"
        ev.note("waiting_period", f"{params.code} credited {credited}", clause, period=period)
        if credited == 0:
            ev.reason(
                "waiting_period",
                f"The {period} waiting period under {params.code} has not been served.",
                clause,
            )
            raise _Stop("not_covered")
        if credited < limit:
            ev.limit_clause = credit_clause or clause
            ev.reason(
                "waiting_period_partial",
                f"The {period} waiting period under {params.code} has been served only for "
                f"the first {rupees(credited)} of sum insured; the increase serves its own "
                "waiting period.",
                ev.limit_clause,
            )
            limit = credited
    return limit


def _non_disclosure(ev: _Evaluation, limit: int) -> int:
    if not ev.claim.non_disclosure_alleged:
        return limit
    clause = ev.first("moratorium")
    if clause is None:
        return limit
    params = _params(clause, MoratoriumParams)
    chain = continuous_chain(ev.policy, ev.resolution.term, grace=grace_days(ev.resolution))
    protected = credited_sum_insured(chain, ev.claim.admission_date, months=params.months)
    ev.note("moratorium", f"protected {protected}", clause, months=params.months)
    if protected == 0:
        ev.reason(
            "non_disclosure",
            f"Non-disclosure is alleged and {params.months} months of continuous cover "
            "have not been completed, so the moratorium does not protect this claim.",
            clause,
        )
        raise _Stop("not_covered")
    if protected < limit:
        ev.limit_clause = clause
        ev.reason(
            "moratorium_partial",
            f"The moratorium protects only the first {rupees(protected)} of sum insured.",
            clause,
        )
        return protected
    ev.reason(
        "moratorium",
        f"{params.months} months of continuous cover are complete; alleged non-disclosure "
        "cannot reduce this claim.",
        clause,
    )
    return limit


def _limit_for(ev: _Evaluation, applies_to: str) -> tuple[ResolvedClause | None, int | None]:
    for clause in ev.resolution.with_rule("daily_limit"):
        params = _params(clause, DailyLimitParams)
        if params.applies_to == applies_to:
            return clause, daily_limit(params, ev.resolution.term.sum_insured)
    return None, None


def _missing_billing_practice(ev: _Evaluation) -> None:
    _, room_limit = _limit_for(ev, "room")
    deduction = ev.first("proportionate_deduction")
    if room_limit is None or deduction is None or ev.claim.billing_practice is not None:
        return
    if ev.claim.room_tariff_per_day > room_limit:
        ev.missing.append("billing_practice")
        ev.note("billing_practice", "missing", deduction)
        ev.reason(
            "missing_billing_practice",
            f"The room tariff of {rupees(ev.claim.room_tariff_per_day)} a day is above the "
            f"limit of {rupees(room_limit)}; whether the hospital bills by room category "
            "decides whether proportionate deduction applies.",
            deduction,
        )


def _amounts(ev: _Evaluation, limit: int) -> tuple[int, int, int]:
    """Rules 6 to 9. Returns (pre-co-pay payable, payable, claim limit)."""
    _missing_billing_practice(ev)
    if ev.missing:
        raise _Stop("insufficient_information")
    claim = ev.claim
    room_clause, room_limit = _limit_for(ev, "room")
    icu_clause, icu_limit = _limit_for(ev, "icu")
    deduction = ev.first("proportionate_deduction")
    definition = ev.first("associated_expenses")
    over_limit = room_limit is not None and claim.room_tariff_per_day > room_limit
    proportionate = (
        over_limit
        and deduction is not None
        and definition is not None
        and claim.billing_practice == "room_category"
    )
    kinds: frozenset[str] = frozenset()
    if proportionate and definition is not None:
        params = _params(definition, AssociatedExpensesParams)
        # The params validator already rejects exempt kinds; a definition built without
        # validation (model_construct, a hand-edited row) still never reaches them.
        kinds = frozenset(params.kinds) - PROPORTIONATE_EXEMPT_KINDS
    assessed = assess_lines(
        claim, room_limit=room_limit, icu_limit=icu_limit, proportionate_kinds=kinds
    )

    by_rule: dict[str, int] = {}
    for line in assessed:
        if line.rule and line.reduction:
            by_rule[line.rule] = by_rule.get(line.rule, 0) + line.reduction
    if room_clause is not None and "room_rent_limit" in by_rule:
        ev.reason(
            "room_rent_limit",
            f"Room charges are paid up to {rupees(room_limit or 0)} a day.",
            room_clause,
            amount=-by_rule["room_rent_limit"],
        )
    if icu_clause is not None and "icu_limit" in by_rule:
        ev.reason(
            "icu_limit",
            f"ICU charges are paid up to {rupees(icu_limit or 0)} a day.",
            icu_clause,
            amount=-by_rule["icu_limit"],
        )
    if deduction is not None and over_limit:
        if proportionate:
            ev.note("proportionate_deduction", "applied", deduction, kinds=sorted(kinds))
            ev.reason(
                "proportionate_deduction",
                f"The room tariff of {rupees(claim.room_tariff_per_day)} a day is above the "
                f"limit of {rupees(room_limit or 0)}, so associated medical expenses are paid "
                "in the same proportion. Pharmacy, implants, diagnostics and ICU charges are "
                "not reduced.",
                deduction,
                amount=-by_rule.get("proportionate_deduction", 0),
            )
        else:
            ev.note("proportionate_deduction", "not applied: uniform billing", deduction)
            ev.reason(
                "no_proportionate_deduction",
                "The hospital does not bill by room category, so no proportionate deduction "
                "applies; only the room charges are limited.",
                deduction,
            )

    allowed = sum(line.allowed for line in assessed)
    limit = _claim_limits(ev, limit)
    pre_copay = min(allowed, limit)
    ev.note("amounts", "assessed", allowed=allowed, limit=limit, pre_copay=pre_copay)
    if allowed > limit:
        benefits = [c for c in ev.resolution.clauses if c.kind == "benefit"]
        clause = ev.limit_clause or (benefits or list(ev.resolution.clauses))[0]
        ev.reason(
            "claim_limit",
            f"The claim is limited to {rupees(limit)}.",
            clause,
            amount=limit - allowed,
        )
    return pre_copay, _co_pay(ev, pre_copay), limit


def _claim_limits(ev: _Evaluation, limit: int) -> int:
    sum_insured = ev.resolution.term.sum_insured
    for clause in ev.resolution.with_rule("claim_limit"):
        params = _params(clause, ClaimLimitParams)
        if ev.category not in params.categories:
            continue
        caps = [params.cap] if params.cap is not None else []
        if params.percent_of_sum_insured is not None:
            caps.append(sum_insured * params.percent_of_sum_insured // 100)
        cap = min(caps)
        ev.note("claim_limit", f"cap {cap}", clause, category=ev.category)
        if cap < limit:
            ev.limit_clause = clause
            limit = cap
    return limit


def _co_pay(ev: _Evaluation, pre_copay: int) -> int:
    clause = ev.first("co_pay")
    if clause is None:
        return pre_copay
    params = _params(clause, CoPayParams)
    payable = pre_copay * (100 - params.percent) // 100
    ev.note("co_pay", f"{params.percent}%", clause, pre_copay=pre_copay, payable=payable)
    if payable < pre_copay:
        ev.reason(
            "co_pay",
            f"A co-pay of {params.percent}% applies to every claim.",
            clause,
            amount=payable - pre_copay,
        )
    return payable
