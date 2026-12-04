"""Faithfulness: the offline support check and the model judge, kept apart."""

from __future__ import annotations

from policy_advisor.advisor.faithfulness import clause_text_of, judge_support, offline_support
from policy_advisor.advisor.llm import DraftAnswer, Statement
from tests.advisor.test_llm import C1, C2, PASSAGES


def test_extractive_statements_are_supported() -> None:
    draft = DraftAnswer("answered", (Statement(PASSAGES[0].text, (C1,)),))
    result = offline_support(draft, clause_text_of(PASSAGES))
    assert result.score == 1.0


def test_an_added_fact_or_the_wrong_citation_is_unsupported() -> None:
    text = clause_text_of(PASSAGES)
    added = DraftAnswer("answered", (Statement("Cataract is payable up to Rs 90,000.", (C1,)),))
    wrong = DraftAnswer("answered", (Statement(PASSAGES[0].text, (C2,)),))
    assert offline_support(added, text).checks[0].unsupported_terms == ("90",)
    assert offline_support(wrong, text).score == 0.0


def test_no_statements_has_no_score() -> None:
    assert offline_support(DraftAnswer("insufficient_information"), {}).score is None


def test_the_judge_does_not_run_without_a_model() -> None:
    draft = DraftAnswer("answered", (Statement(PASSAGES[0].text, (C1,)),))
    assert judge_support(draft, clause_text_of(PASSAGES), None) is None


class _Judge:
    provider = "fake"
    model = "judge-1"

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def complete(self, system: str, user: str) -> str:
        self.prompts.append(user)
        return '{"supported": false, "reason": "the amount is not in the clause"}'


def test_the_judge_reads_the_cited_clauses() -> None:
    judge = _Judge()
    draft = DraftAnswer("answered", (Statement("Payable up to Rs 90,000.", (C1,)),))
    result = judge_support(draft, clause_text_of(PASSAGES), judge)
    assert result is not None
    assert result.score == 0.0
    assert result.method == "judge:fake:judge-1"
    assert PASSAGES[0].text in judge.prompts[0]
