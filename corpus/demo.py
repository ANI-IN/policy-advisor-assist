"""Fixtures for the ADR 0001 replay demo: a decision recorded three months before the lab, and
an endorsement published after it.

The seed command stores the decision with a fixed id. Posting the endorsement document to
``POST /wordings`` then appends one endorsement to Alder Basic v3. On the versioned store the
endorsement waits for P-2207's next term, so replaying the old decision matches. On a store
that edits clauses in place, the replay no longer matches and the old text is gone.
"""

from __future__ import annotations

import uuid
from typing import Any

from corpus.policies import STORY_POLICY_ID

DEMO_DECISION_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, "https://acceler.example/demo/decision/1"))
DEMO_RECORDED_AT = "2026-09-01T10:30:00+00:00"
DEMO_ENDORSEMENT_ID = "END-ALD-BAS-2026-01"


def audit_decision() -> dict[str, Any]:
    """P-2207, third term (Alder Basic v3), a room above its limit billed by room category."""
    return {
        "decision_id": DEMO_DECISION_ID,
        "recorded_at": DEMO_RECORDED_AT,
        "caller_id": "advisor-02",
        "claim": {
            "policy_id": STORY_POLICY_ID,
            "admission_date": "2026-08-20",
            "days": 4,
            "condition_category": "infection_fever",
            "accident": False,
            "room_category": "single_private",
            "room_tariff_per_day": 6500,
            "icu_days": 0,
            "billing_practice": "room_category",
            "non_disclosure_alleged": False,
            "line_items": [
                {"kind": "room", "description": "Room charges, 4 days", "amount": 26000},
                {
                    "kind": "associated_medical_expense",
                    "description": "Consultant fees",
                    "amount": 18000,
                },
                {"kind": "pharmacy_consumables", "description": "Medicines", "amount": 9500},
                {"kind": "diagnostics", "description": "Blood tests and imaging", "amount": 7200},
            ],
        },
    }


def endorsement_after_audit(v3: dict[str, Any]) -> dict[str, Any]:
    """Alder Basic v3 as stored, plus an endorsement raising co-pay from 1 November 2026."""
    co_pay = next(c for c in v3["clauses"] if c["clause_id"] == "ALD-BAS-5.5")
    endorsement = {
        "endorsement_id": DEMO_ENDORSEMENT_ID,
        "title": "Co-pay raised to 10%",
        "text": "With effect from 1 November 2026 clause 5.5 is replaced as follows.",
        "effective_from": "2026-11-01",
        "operation": "replace",
        "target_clause_id": "ALD-BAS-5.5",
        "clauses": [
            {
                **co_pay,
                "text": "The insured person bears 10% of every admissible claim.",
                "params": {"rule": "co_pay", "percent": 10},
            }
        ],
    }
    return {**v3, "endorsements": [*v3["endorsements"], endorsement]}
