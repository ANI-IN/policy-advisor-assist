"""Retrieval over the clause store (Section 3).

Clause-aware chunks, BM25 and dense search in Qdrant, reciprocal rank fusion, a local
cross-encoder reranker, and the version filter that keeps retrieval to the clauses the section 1
resolver says were in force. ``policy_advisor.advisor`` puts this behind ``/advisor/ask``.
"""

from policy_advisor.retrieval.config import CONFIGS, FINAL, RetrievalConfig
from policy_advisor.retrieval.corpus import Corpus, Scope

__all__ = ["CONFIGS", "FINAL", "Corpus", "RetrievalConfig", "Scope"]
