"""Query understanding: short-form expansion and filter extraction (notebook step 2.1)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from policy_advisor.retrieval.config import FINAL
from policy_advisor.retrieval.corpus import Corpus
from policy_advisor.retrieval.pipeline import Retriever
from policy_advisor.retrieval.query import (
    QueryTransformer,
    extract_date,
    extract_policy_id,
    mine_initialisms,
)


@pytest.fixture(scope="module")
def transformer(corpus: Corpus) -> QueryTransformer:
    return QueryTransformer.from_versions(corpus.all_versions())


def test_icu_is_spelled_out_from_the_wordings(transformer: QueryTransformer) -> None:
    found = transformer.expand("Is ICU covered after an accident?")
    assert found.text == "Is ICU (intensive care unit) covered after an accident?"
    assert [(e.term, e.rule) for e in found.expansions] == [("ICU", "initialism")]


def test_a_short_form_of_a_defined_term_is_expanded(transformer: QueryTransformer) -> None:
    found = transformer.expand("Can I port my policy and keep the wait served?")
    terms = {e.term: e.expansion for e in found.expansions}
    assert terms == {"port": "portability", "wait": "waiting"}
    assert all(e.rule == "defined term" for e in found.expansions)


def test_a_short_form_no_wording_spells_out_is_left_alone(transformer: QueryTransformer) -> None:
    found = transformer.expand("Is IVF covered?")
    assert found.text == "Is IVF covered?"
    assert found.expansions == ()


def test_words_the_wordings_use_are_not_expanded(transformer: QueryTransformer) -> None:
    question = "Is cataract surgery covered in the first year?"
    assert transformer.expand(question).text == question


def test_mining_counts_runs_and_skips_stop_word_edges() -> None:
    from policy_advisor.domain.clauses import Clause

    clause = Clause.model_construct(
        clause_id="X-1",
        title="Room rent",
        text="Intensive care unit charges. Intensive care unit days. Care of the unit.",
    )
    mined = mine_initialisms([clause])
    assert mined["ICU"] == "intensive care unit"
    assert mined["RR"] == "room rent"
    assert "COT" not in mined  # "care of the" ends with a stop word


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Admitted on 2024-06-13 under P-2207", date(2024, 6, 13)),
        ("Admitted on 13 June 2024", date(2024, 6, 13)),
        ("Admitted on June 13, 2024", date(2024, 6, 13)),
        ("Admitted on 31 February 2024", None),
        ("No date here", None),
    ],
)
def test_dates_in_three_forms(text: str, expected: date | None) -> None:
    assert extract_date(text) == expected


def test_policy_id_and_plan_extraction(transformer: QueryTransformer, corpus: Corpus) -> None:
    assert extract_policy_id("Is P-2207 covered?") == "P-2207"
    assert extract_policy_id("Is P-22071 covered?") is None
    version = corpus.all_versions()[0]
    name = version.plan_name.replace("(synthetic)", "").strip()
    assert transformer.extract(f"Under {name}, is ICU covered?").plan_code == version.plan_code


def test_extraction_matches_every_version_question(
    transformer: QueryTransformer, version_set: list[dict[str, Any]]
) -> None:
    for q in version_set:
        filters = transformer.extract(q["question"])
        assert filters.policy_id == q["policy_id"]
        assert filters.as_of == date.fromisoformat(q["as_of"])


def test_the_final_pipeline_expands_and_traces_it(
    retriever: Retriever, corpus: Corpus, gold: list[dict[str, Any]]
) -> None:
    question = next(q for q in gold if "ICU" in q["question"])
    result = retriever.search(question["question"], corpus.scope_for_question(question), FINAL)
    step = result.trace[0]
    assert step["step"] == "transform"
    assert "(intensive care unit)" in step["query"]
    assert step["original"] == question["question"]
    off = retriever.search(
        question["question"],
        corpus.scope_for_question(question),
        FINAL.with_(name="final-no-qt", transform_query=False),
    )
    assert off.trace[0]["step"] == "filter"
