"""The advisor: retrieve the clauses in force, answer from them, check every citation.

``AdvisorRuntime`` lives on ``app.state.advisor`` for the life of the app. It holds the
retriever (built on first use from the wordings in the database, and rebuilt when a wording
or endorsement is added), the answer model, and two lists later sections extend without editing
this module:

- ``chunk_guards``: run on every retrieved chunk before the answer model sees it; a guard
  returns a reason to quarantine the chunk, or ``None`` (``retrieval.quarantine``).
- ``output_checks``: run on the draft answer before its citations are checked; each returns
  the draft, changed or not.

The rules this module enforces in code, whatever the model does:

1. Every statement cites a clause, and every cited clause was retrieved for this question and
   was in force on ``as_of``. Other citations are dropped and reported; a statement left with
   none is dropped.
2. When no statement survives, the answer is "insufficient information".
3. Amounts come only from the rules engine. A claim in the request goes to the coverage
   service; a money question without one gets a note pointing to ``POST /coverage/evaluate``.

Input controls: when a later block puts an object with a ``before_model(request)`` method on
``app.state.advisor_controls``, the question and the passages go through it before the model
call (``prepare_model_input``), so whatever it removes never reaches the model provider or a
trace. Without it nothing is called. This module does not import that block.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.engine import make_url

from policy_advisor.advisor.llm import AnswerModel, DraftAnswer, Passage, get_answer_model
from policy_advisor.advisor.llm import Statement as DraftStatement
from policy_advisor.advisor.passages import citation_for
from policy_advisor.advisor.prompts import ANSWER_SYSTEM_PROMPT
from policy_advisor.advisor.schemas import (
    DroppedCitation,
    RetrievedClause,
    ScopeOut,
    Statement,
)
from policy_advisor.domain.clauses import WordingVersion
from policy_advisor.domain.policy import Policy
from policy_advisor.retrieval.config import FINAL, RetrievalConfig, RetrievalSettings
from policy_advisor.retrieval.corpus import Scope, key_of, scope_for_plan, scope_for_policy
from policy_advisor.retrieval.metrics import held
from policy_advisor.retrieval.pipeline import (
    BuildOptions,
    Hit,
    Retriever,
    build_retriever,
    save_caches,
)
from policy_advisor.retrieval.quarantine import ChunkGuard
from policy_advisor.settings import Settings
from policy_advisor.store import WordingRepository
from policy_advisor.store.db import Database

OutputCheck = Callable[[str, DraftAnswer, Sequence[Passage]], DraftAnswer]


@dataclass(frozen=True)
class ModelInput:
    """Everything the answer model receives for one question.

    The field names match the model request the advisor controls take (``question``,
    ``context`` of items with ``title`` and ``text``, ``claim_notes``, ``tool_results``), so a
    ``before_model`` hook that rebuilds those fields with ``dataclasses.replace`` returns a
    ``ModelInput``. The advisor sends no claim notes and calls no tools; both stay empty. The
    engine's decision is not model input: the output controls compare the answer with it
    after the model call.
    """

    system_prompt: str
    question: str
    context: tuple[Passage, ...]
    tools: tuple[str, ...] = ()
    claim_notes: str | None = None
    tool_results: tuple[object, ...] = ()


def prepare_model_input(
    controls: object | None, question: str, passages: Sequence[Passage]
) -> ModelInput:
    """The model input, passed through ``controls.before_model`` when the controls exist."""
    request = ModelInput(ANSWER_SYSTEM_PROMPT, question, tuple(passages))
    before_model = getattr(controls, "before_model", None)
    if before_model is None:
        return request
    prepared = before_model(request)
    return ModelInput(
        system_prompt=prepared.system_prompt,
        question=prepared.question,
        context=tuple(prepared.context),
    )


MONEY = re.compile(
    r"\b(how much|amount|payable|pay out|paid out|reimburse\w*|rupees|rs\.?|inr)\b|₹",
    re.IGNORECASE,
)
MONEY_NOTE = (
    "Amounts come only from the rules engine: send the claim with this question, or call "
    "POST /coverage/evaluate. This answer quotes the clauses and computes no amount."
)


def _fingerprint(
    versions: Sequence[WordingVersion],
) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    return tuple(
        (v.wording_id, v.content_hash, tuple(e.endorsement_id for e in v.endorsements))
        for v in versions
    )


@dataclass
class AdvisorRuntime:
    settings: Settings
    retrieval: RetrievalSettings = field(default_factory=RetrievalSettings)
    config: RetrievalConfig = FINAL
    answer_model: AnswerModel | None = None
    chunk_guards: list[ChunkGuard] = field(default_factory=list)
    output_checks: list[OutputCheck] = field(default_factory=list)
    _retriever: Retriever | None = None
    _fingerprint: tuple[object, ...] | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _read_database: Database | None = None
    #: False when the controls asked for a read-only connection and none could be opened
    #: (an in-memory SQLite database is private to its one connection); reads then use the
    #: main database and ``/advisor/ask`` reports ``read_only: false``.
    read_only_applied: bool | None = None

    def read_database(self, open_read_only: Callable[[str], Database], main: Database) -> Database:
        """The advisor's read path, opened once through the controls' ``advisor_database``."""
        with self._lock:
            if self._read_database is None:
                url = self.settings.advisor_read_url
                if _in_memory_sqlite(url):
                    self.read_only_applied = False
                    return main
                self._read_database = open_read_only(url)
                self.read_only_applied = True
            return self._read_database

    def close_read_database(self) -> None:
        if self._read_database is not None:
            self._read_database.dispose()
            self._read_database = None

    def model(self) -> AnswerModel:
        if self.answer_model is None:
            self.answer_model = get_answer_model(
                self.settings.resolved_llm_provider(), self.settings.llm_model, self.settings
            )
        return self.answer_model

    def build_options(self) -> BuildOptions:
        return BuildOptions(
            cache_dir=self.retrieval.embeddings_cache_dir,
            cache_write_dir=self.retrieval.cache_write_dir,
            models_dir=self.retrieval.models_dir,
            embeddings_provider=self.settings.embeddings_provider,
            embeddings_model=self.settings.embeddings_model,
            reranker_model=self.settings.reranker_model,
            qdrant_url=self.settings.qdrant_url,
            qdrant_path=self.settings.qdrant_path,
            chunkers=(self.config.chunker,),
        )

    def retriever(self, versions: Sequence[WordingVersion]) -> Retriever:
        """The retriever over ``versions``, rebuilt only when the stored wordings changed."""
        fingerprint = _fingerprint(versions)
        with self._lock:
            if self._retriever is None or fingerprint != self._fingerprint:
                self.close()
                self._retriever = build_retriever(versions, self.build_options())
                self._fingerprint = fingerprint
                save_caches(self._retriever)
            self._retriever.guards = self.chunk_guards
            return self._retriever

    def close(self) -> None:
        if self._retriever is not None:
            for index in self._retriever.indexes.values():
                index.dense.client.close()
            self._retriever = None

    def ready(self) -> bool:
        """Qdrant is reachable (server mode) or local; the retriever itself builds on use."""
        if self._retriever is not None or not self.settings.qdrant_url:
            return True
        try:
            from qdrant_client import QdrantClient

            QdrantClient(url=self.settings.qdrant_url, timeout=2).get_collections()
        except Exception:
            return False
        return True


def _in_memory_sqlite(url: str) -> bool:
    parsed = make_url(url)
    return parsed.get_backend_name() == "sqlite" and parsed.database in (None, "", ":memory:")


def resolve_scope(
    repository: WordingRepository,
    *,
    as_of: date,
    policy: Policy | None = None,
    plan_code: str | None = None,
) -> Scope:
    """The scope of a policy question (the term containing ``as_of``) or a plan question."""
    if policy is not None:
        return scope_for_policy(policy, repository.versions(policy.plan_code), as_of)
    if plan_code is None:
        raise ValueError("a question needs a policy or a plan_code")
    return scope_for_plan(repository.versions(plan_code), as_of)


def scope_out(scope: Scope) -> ScopeOut:
    return ScopeOut(
        insurer=scope.insurer,
        plan=scope.plan,
        version=scope.version,
        wording_id=scope.wording_id,
        as_of=scope.as_of,
        governed_from=scope.governed_from,
        endorsements=list(scope.endorsements),
        policy_id=scope.policy_id,
    )


def retrieved_out(hits: Sequence[Hit], *, with_text: bool = False) -> list[RetrievedClause]:
    return [
        RetrievedClause(
            rank=h.rank,
            chunk_id=h.chunk.chunk_id,
            clause_id=h.chunk.clause_id,
            title=h.chunk.title,
            version=h.chunk.version,
            wording_id=h.chunk.wording_id,
            endorsement_id=h.chunk.endorsement_id,
            score=round(h.score, 6),
            citations=[citation_for(k) for k in sorted(h.chunk.holds, key=str)],
            text=h.chunk.text if with_text else None,
        )
        for h in hits
    ]


def validate_citations(
    draft: DraftAnswer, hits: Sequence[Hit], scope: Scope
) -> tuple[list[Statement], list[DroppedCitation]]:
    """Keep citations that were retrieved and in force; drop statements left with none."""
    retrieved = held(h.chunk for h in hits)
    statements: list[Statement] = []
    dropped: list[DroppedCitation] = []
    seen_dropped: set[tuple[str, str, str | None]] = set()
    for statement in draft.statements:
        keep = []
        for citation in statement.citations:
            key = key_of(citation)
            if key in retrieved and scope.allows(key):
                keep.append(citation)
            elif key not in seen_dropped:
                seen_dropped.add(key)
                reason = "not_retrieved" if key not in retrieved else "not_in_force"
                dropped.append(DroppedCitation(citation=citation, reason=reason))
        if keep:
            statements.append(Statement(text=statement.text, citations=keep))
    return statements, dropped


def answer_text(statements: Sequence[Statement]) -> str:
    draft = DraftAnswer(
        "answered",
        tuple(DraftStatement(s.text, tuple(s.citations)) for s in statements),
    )
    return draft.text
