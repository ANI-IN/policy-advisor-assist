"""LangSmith: the question sets as datasets and the final pipeline as an experiment.

Runs only when ``LANGSMITH_API_KEY`` is set; ``python -m evals.run`` calls it after the
offline run. Datasets are synced by ``question_id``, so running it twice adds nothing. The
project name comes from ``LANGSMITH_PROJECT`` (default ``acceler-day1-rag-lab``).

Without the key everything in Section 3 still runs: the retrieval trace in
``RetrievalResult.trace`` is what notebook step 2.4 reads instead.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from typing import Any

from policy_advisor.advisor.llm import OfflineAnswerer
from policy_advisor.advisor.passages import passages_from_hits
from policy_advisor.retrieval.config import FINAL, RetrievalConfig
from policy_advisor.retrieval.corpus import Corpus, key_of
from policy_advisor.retrieval.metrics import citation_checks, recall_at_k, reciprocal_rank
from policy_advisor.retrieval.pipeline import Retriever

DEFAULT_PROJECT = "acceler-day1-rag-lab"


def _example(question: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "inputs": {
            "question_id": question["question_id"],
            "question": question["question"],
            "plan_code": question["plan_code"],
            "policy_id": question.get("policy_id"),
            "as_of": question["as_of"],
        },
        "outputs": {"answers": question["answers"]},
        "metadata": {"question_id": question["question_id"], "synthetic": True},
    }


def sync_datasets(client: Any, sets: Mapping[str, Sequence[Mapping[str, Any]]]) -> dict[str, str]:
    """Create or top up one dataset per question set. Returns set name -> dataset name."""
    names = {}
    for set_name, questions in sets.items():
        name = f"{os.environ.get('LANGSMITH_PROJECT', DEFAULT_PROJECT)}-{set_name}"
        if not client.has_dataset(dataset_name=name):
            client.create_dataset(name, description=f"Synthetic {set_name} questions, Section 3")
        present = {
            (e.metadata or {}).get("question_id") for e in client.list_examples(dataset_name=name)
        }
        new = [_example(q) for q in questions if q["question_id"] not in present]
        if new:
            client.create_examples(dataset_name=name, examples=new)
        names[set_name] = name
    return names


def make_target(retriever: Retriever, corpus: Corpus, config: RetrievalConfig = FINAL):
    answerer = OfflineAnswerer()

    def target(inputs: dict[str, Any]) -> dict[str, Any]:
        scope = corpus.scope_for_question(inputs)
        found = retriever.search(inputs["question"], scope, config.with_(k=10))
        top = found.hits[: config.k]
        draft = answerer.answer(inputs["question"], passages_from_hits(top))
        checks = citation_checks(
            [key_of(c) for c in draft.citations], [h.chunk for h in top], scope
        )
        return {
            "retrieved": [sorted(map(list, h.chunk.holds)) for h in found.hits],
            "answer": draft.text,
            "citations_valid": sum(1 for _, r, f in checks if r and f),
            "citations_total": len(checks),
        }

    return target


def _ranked_holds(outputs: Mapping[str, Any]) -> list[set[tuple[Any, ...]]]:
    return [{tuple(k) for k in holds} for holds in outputs["retrieved"]]


class _Held:
    def __init__(self, holds: set[tuple[Any, ...]]) -> None:
        self.holds = holds


def recall_at_5(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
    relevant = [key_of(a) for a in reference_outputs["answers"]]
    ranked = [_Held(h) for h in _ranked_holds(outputs)]
    return {"key": "recall@5", "score": recall_at_k(relevant, ranked, 5)}  # type: ignore[arg-type]


def mrr(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
    relevant = [key_of(a) for a in reference_outputs["answers"]]
    ranked = [_Held(h) for h in _ranked_holds(outputs)]
    return {"key": "reciprocal_rank", "score": reciprocal_rank(relevant, ranked)}  # type: ignore[arg-type]


def citation_validity(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
    total = outputs["citations_total"]
    return {
        "key": "citation_validity",
        "score": None if not total else outputs["citations_valid"] / total,
    }


def sync_and_evaluate(
    retriever: Retriever, corpus: Corpus, sets: Mapping[str, Sequence[Mapping[str, Any]]]
) -> None:
    if not os.environ.get("LANGSMITH_API_KEY"):
        return
    from langsmith import Client, evaluate

    client = Client()
    names = sync_datasets(client, sets)
    for set_name in ("gold", "version"):
        evaluate(
            make_target(retriever, corpus),
            data=names[set_name],
            evaluators=[recall_at_5, mrr, citation_validity],
            experiment_prefix=f"final-{set_name}",
            metadata={"config": FINAL.name, "offline_answerer": True},
            client=client,
        )
    print(f"LangSmith: datasets {sorted(names.values())} synced, experiments recorded")
