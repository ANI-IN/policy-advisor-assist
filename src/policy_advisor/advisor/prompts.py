"""Prompts for the live answer model and the faithfulness judge.

The offline answerer reads no prompt. The rules here are guidance for a live model; the
advisor enforces what matters in code afterwards: citations must be clauses that were
retrieved and in force, and amounts come only from the rules engine (ADR 0002).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from policy_advisor.advisor.llm import Passage

ANSWER_SYSTEM_PROMPT = """\
You answer questions from insurance advisors about synthetic health insurance policies.
Answer only from the numbered passages in the user message. Each passage is one clause of the
policy wording that was in force for the question.

Return one JSON object and nothing else:
{"status": "answered" | "insufficient_information",
 "statements": [{"text": "<one sentence>", "cites": [<passage numbers>]}]}

Rules:
- Every statement cites the passage numbers it rests on.
- If the passages do not answer the question, return status "insufficient_information" and no
  statements.
- Never compute a payable amount for a claim. Quote limits as the clauses state them; the
  payable amount comes from the coverage decision service.
"""

JUDGE_SYSTEM_PROMPT = """\
You check whether a statement is supported by the clauses it cites. Supported means every fact
in the statement can be read in the cited clauses. Return one JSON object and nothing else:
{"supported": true | false, "reason": "<one sentence>"}
"""


def render_passages(passages: Sequence[Passage]) -> str:
    return "\n\n".join(
        f"[{p.number}] {p.citation.clause_id} ({p.citation.wording_id}"
        f"{', ' + p.citation.endorsement_id if p.citation.endorsement_id else ''}) "
        f"{p.title}\n{p.text}"
        for p in passages
    )
