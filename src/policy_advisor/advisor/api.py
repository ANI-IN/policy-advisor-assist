"""``/advisor/ask`` and ``/advisor/search``, registered through ``api/extensions.py``.

Both routes resolve the scope with the section 1 resolver first, so retrieval only ever sees the
clauses that were in force for the policy or plan on ``as_of``. Neither route changes a v1
operation (AC-CON-02).

When Section 5's controls are on ``app.state.advisor_controls`` (ADR 0008), ``/advisor/ask``
applies them on every turn: ``before_model`` on the question and passages, the advisor's reads
through ``advisor_database`` (read-only), and ``after_model`` on the answer, which replaces a
failing answer with the fail-closed one. The coverage decision for an attached claim is
recorded through the main database: that audit write is the one write this route makes.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Request
from sqlalchemy.orm import Session

from policy_advisor.advisor.llm import DraftAnswer, Named
from policy_advisor.advisor.passages import passages_from_hits
from policy_advisor.advisor.schemas import (
    AskRequest,
    AskResponse,
    ModelCallOut,
    SearchRequest,
    SearchResponse,
    Statement,
)
from policy_advisor.advisor.service import (
    MONEY,
    MONEY_NOTE,
    AdvisorRuntime,
    answer_text,
    prepare_model_input,
    resolve_scope,
    retrieved_out,
    scope_out,
    validate_citations,
)
from policy_advisor.api.auth import Caller, check_policy_access, get_caller
from policy_advisor.api.extensions import Registry
from policy_advisor.api.problems import ProblemError, problem_responses
from policy_advisor.api.routes import EvaluateResponse, get_service
from policy_advisor.api.service import CoverageService
from policy_advisor.retrieval.corpus import Scope
from policy_advisor.retrieval.pipeline import Hit, RetrievalResult
from policy_advisor.store import WordingRepository
from policy_advisor.store.db import Database

INSUFFICIENT = DraftAnswer("insufficient_information").text

router = APIRouter(prefix="/advisor", tags=["advisor"])

ServiceDep = Annotated[CoverageService, Depends(get_service)]


PROVIDER_PACKAGES = frozenset({"openai", "anthropic"})


def provider_problem(model: Named, error: Exception) -> ProblemError | None:
    """The model provider's own error (rejected key, unknown model, timeout) as a 502 problem
    that names the model, so it reads differently from a fault in this service. Anything else
    is left to the request middleware."""
    if type(error).__module__.split(".")[0] not in PROVIDER_PACKAGES:
        return None
    status = getattr(error, "status_code", None)
    said = f"returned {status}" if isinstance(status, int) else f"failed ({type(error).__name__})"
    name = f"{model.provider}:{model.model}"
    return ProblemError(
        502,
        "model-provider-error",
        "Model provider error",
        f"The model provider {said} for {name}. Check the API key and PA_LLM_MODEL.",
        {"provider": model.provider, "model": model.model, "provider_status": status},
    )


def runtime(request: Request) -> AdvisorRuntime:
    return request.app.state.advisor


def advisor_read_session(request: Request) -> Iterator[Session]:
    """The advisor's read path (ADR 0008): through ``controls.advisor_database`` when the
    security controls are loaded, so on Postgres it is the read-only role and on SQLite a
    ``query_only`` connection. Without the controls it is the main database."""
    controls = getattr(request.app.state, "advisor_controls", None)
    open_read_only = getattr(controls, "advisor_database", None)
    database: Database = request.app.state.db
    if open_read_only is not None:
        database = runtime(request).read_database(open_read_only, database)
    with database.session() as session:
        yield session


ReadSessionDep = Annotated[Session, Depends(advisor_read_session)]


def _scope_and_search(
    request: Request,
    caller: Caller,
    session: Session,
    body: AskRequest | SearchRequest,
    query: str,
) -> tuple[Scope, RetrievalResult]:
    repository = WordingRepository(session)
    if body.policy_id is not None:
        check_policy_access(request, caller, body.policy_id)
        policy = CoverageService(session, request.app.state.registry).policy(body.policy_id)
        scope = resolve_scope(repository, as_of=body.as_of, policy=policy)
    else:
        if not repository.versions(body.plan_code or ""):
            raise ProblemError(404, "plan-not-found", "Plan not found", f"no plan {body.plan_code}")
        scope = resolve_scope(repository, as_of=body.as_of, plan_code=body.plan_code)
    state = runtime(request)
    retriever = state.retriever(repository.all_versions())
    found = retriever.search(query, scope, state.config.with_(k=body.k))
    return scope, found


def _output_controls(
    controls: object | None,
    *,
    question: str,
    statements: list[Statement],
    hits: Sequence[Hit],
    scope: Scope,
    decision: EvaluateResponse | None,
    caller: Caller,
) -> tuple[list[Statement], list[str], str | None]:
    """``controls.after_model`` on the checked statements (ADR 0008 output validation).

    Returns the statements to show, the problems that withheld the model's answer, and the
    fail-closed text when there is nothing to cite. Without the security controls (before
    Section 5) the statements pass unchanged.
    """
    after_model = getattr(controls, "after_model", None)
    if after_model is None or not statements:
        return statements, [], None
    from policy_advisor.security.advisor_hooks import (
        citations_of,
        model_answer_of,
        output_check_input,
    )

    checked = output_check_input(question, scope, hits, decision)
    validation = after_model(
        model_answer_of(statements),
        retrieved=checked.retrieved,
        in_force=checked.in_force,
        request=checked.request,
        policy_id=scope.policy_id,
        entitled_policy_ids=caller.entitled_policy_ids,
    )
    if validation.passed:
        # A passing answer is shown as the model wrote it. Personal data in it was already
        # redacted statement by statement by the security output check (``redact_draft``).
        return statements, [], None
    shown = validation.answer
    citations = citations_of(shown, scope, decision)
    if decision is not None and citations:
        return [Statement(text=shown.text, citations=citations)], list(validation.problems), None
    return [], list(validation.problems), shown.text


@router.post(
    "/ask",
    response_model=AskResponse,
    summary="Answer an advisor's question from the clauses in force, citing each one",
    responses=problem_responses(401, 403, 404, 422),
)
def ask(
    body: AskRequest,
    request: Request,
    service: ServiceDep,
    read_session: ReadSessionDep,
    caller: Caller = Depends(get_caller),
) -> AskResponse:
    """Every statement cites a clause id and version that was retrieved for this question and
    was in force on ``as_of``. When the retrieved clauses do not answer the question the status
    is ``insufficient_information``. Amounts come only from the rules engine: include ``claim``
    to get the coverage decision with the answer. With the security controls loaded, an answer
    that fails output validation is replaced by one built from the engine's decision alone, or
    withheld, and ``withheld`` says why."""
    decision = None
    if body.claim is not None:
        check_policy_access(request, caller, body.claim.policy_id)
        # The audit record is a write: it goes through the main database on purpose. The
        # advisor's own reads (scope, retrieval) use ``read_session``.
        decision_id, outcome = service.evaluate_and_record(body.claim, caller.caller_id)
        decision = EvaluateResponse(
            decision_id=decision_id, **outcome.model_dump(exclude={"trace"})
        )
    scope, found = _scope_and_search(request, caller, read_session, body, body.question)
    state = runtime(request)
    hits = found.top(body.k)
    controls = getattr(request.app.state, "advisor_controls", None)
    # Input controls first: the model and any trace see only what before_model returns.
    prepared = prepare_model_input(controls, body.question, passages_from_hits(hits))
    model = state.model()
    try:
        draft = model.answer(prepared.question, prepared.context)
    except Exception as error:
        problem = provider_problem(model, error)
        if problem is None:
            raise
        raise problem from error
    calls = [draft.usage] if draft.usage is not None else []
    for check in state.output_checks:
        draft = check(prepared.question, draft, prepared.context)
    statements, dropped = validate_citations(draft, hits, scope)
    statements, withheld, withheld_text = _output_controls(
        controls,
        question=prepared.question,
        statements=statements,
        hits=hits,
        scope=scope,
        decision=decision,
        caller=caller,
    )
    status = "answered" if statements else "insufficient_information"
    note = None
    if decision is None and MONEY.search(body.question):
        note = MONEY_NOTE
    return AskResponse(
        status=status,
        answer=answer_text(statements) if statements else (withheld_text or INSUFFICIENT),
        statements=statements,
        citations=list({c: None for s in statements for c in s.citations}),
        scope=scope_out(scope),
        retrieved=retrieved_out(hits),
        dropped_citations=dropped,
        decision=decision,
        note=note,
        provider=model.provider,
        model=model.model,
        model_calls=[ModelCallOut(**c.as_dict()) for c in calls],  # type: ignore[arg-type]
        withheld=withheld,
        read_only=state.read_only_applied,
    )


@router.post(
    "/search",
    response_model=SearchResponse,
    summary="Retrieve the clauses in force that best match a query",
    responses=problem_responses(401, 403, 404, 422),
)
def search(
    body: SearchRequest,
    request: Request,
    read_session: ReadSessionDep,
    caller: Caller = Depends(get_caller),
) -> SearchResponse:
    """Hybrid search (BM25 and dense, fused with RRF, reranked) inside the version filter.
    Used by the MCP ``search_clauses`` tool. No answer, no amount."""
    scope, found = _scope_and_search(request, caller, read_session, body, body.query)
    return SearchResponse(
        scope=scope_out(scope), results=retrieved_out(found.top(body.k), with_text=True)
    )


def register(app: FastAPI, registry: Registry) -> None:
    state = AdvisorRuntime(app.state.settings)
    app.state.advisor = state
    registry.readiness_checks["vector_store"] = state.ready
    app.include_router(router)
