"""Request context (request id, access log, unexpected errors) and Idempotency-Key handling."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import uuid
from datetime import timedelta

from fastapi import Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from policy_advisor.api.auth import Caller, caller_from_header
from policy_advisor.api.idempotency import ClaimResult, IdempotencyStore, KeyRecord
from policy_advisor.api.problems import ProblemError, problem_response
from policy_advisor.logging import request_id_var
from policy_advisor.store.repository import AuditRepository, canonical_json

logger = logging.getLogger("policy_advisor.request")

_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_AUDIT_REPLAY = re.compile(r"^/audit/([^/]+)/replay$")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Sets the request id, logs one JSON line per request, and turns crashes into problems.

    An incoming ``X-Request-ID`` is kept when it is safe to log; otherwise a new id is made.
    Every response carries the id back in ``X-Request-ID``.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception:
                logger.exception("unhandled error")
                response = problem_response(
                    request,
                    500,
                    "internal-error",
                    "Internal error",
                    "The request failed unexpectedly.",
                )
            response.headers["X-Request-ID"] = request_id
            logger.info(
                "request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            return response
        finally:
            request_id_var.reset(token)


def _request_hash(body: bytes) -> str:
    """Hash of the body; JSON bodies are canonicalised so key order does not matter."""
    try:
        normalised = canonical_json(json.loads(body)).encode() if body else b""
    except (json.JSONDecodeError, UnicodeDecodeError):
        normalised = body
    return hashlib.sha256(normalised).hexdigest()


class IdempotencyMiddleware(BaseHTTPMiddleware):
    """``Idempotency-Key`` on POST, as pinned in spec AC-API-02, AC-API-03 and AC-API-10.

    The header is an IETF working-group draft (draft-ietf-httpapi-idempotency-key-header-09),
    not an RFC. The behaviour this service relies on:

    * Keys are scoped to the caller, the method and the path.
    * The first request with a key claims it atomically (``api.idempotency``) and runs; a 2xx
      response is stored, anything else releases the key.
    * The same key with the same body returns the stored response with
      ``Idempotent-Replayed: true`` and does not run the request again. The policy guards run
      again first, so a caller who has since lost access to the policy gets their 403.
    * The same key while the first request is still running returns 409
      ``idempotency-request-in-progress``.
    * The same key with a different body returns a 422 problem.
    * Keys expire after ``PA_IDEMPOTENCY_TTL_SECONDS``.
    * Requests without the header are not deduplicated.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        key = request.headers.get("idempotency-key")
        if request.method != "POST" or key is None:
            return await call_next(request)
        if not 1 <= len(key) <= 255 or not key.isprintable():
            return problem_response(
                request,
                400,
                "invalid-idempotency-key",
                "Invalid Idempotency-Key",
                "The Idempotency-Key header must be 1 to 255 printable characters.",
            )
        caller = caller_from_header(request)
        if caller is None:
            return await call_next(request)
        body = await request.body()
        request_hash = _request_hash(body)
        scope = hashlib.sha256(
            "\0".join([caller.caller_id, request.method, request.url.path, key]).encode()
        ).hexdigest()
        settings = request.app.state.settings
        store = IdempotencyStore(
            request.app.state.db, timedelta(seconds=settings.idempotency_ttl_seconds)
        )

        def claim() -> ClaimResult:
            return store.claim(
                scope,
                caller_id=caller.caller_id,
                method=request.method,
                path=request.url.path,
                request_hash=request_hash,
            )

        claimed = await run_in_threadpool(claim)
        if isinstance(claimed, KeyRecord):
            return _answer_from_store(request, caller, claimed, request_hash, body)

        try:
            response = await call_next(request)
            if not 200 <= response.status_code < 300:
                await run_in_threadpool(store.release, scope)
                return response
            chunks = [chunk async for chunk in response.body_iterator]  # type: ignore[attr-defined]
        except BaseException:
            await run_in_threadpool(store.release, scope)
            raise
        content = b"".join(c if isinstance(c, bytes) else c.encode() for c in chunks)
        media_type = response.media_type or response.headers.get("content-type", "application/json")

        def save() -> None:
            store.complete(
                scope,
                status_code=response.status_code,
                media_type=media_type,
                body=content.decode(),
            )

        await run_in_threadpool(save)
        headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
        return Response(content=content, status_code=response.status_code, headers=headers)


def _answer_from_store(
    request: Request, caller: Caller, stored: KeyRecord, request_hash: str, body: bytes
) -> Response:
    """The response for a key another request already holds."""
    if stored.request_hash != request_hash:
        return problem_response(
            request,
            422,
            "idempotency-key-reuse",
            "Idempotency key reused",
            "This Idempotency-Key was already used with a different request body.",
        )
    if stored.state == "pending":
        return problem_response(
            request,
            409,
            "idempotency-request-in-progress",
            "Request in progress",
            "A request with this Idempotency-Key is still being processed; retry later.",
            headers={"Retry-After": "1"},
        )
    policy_id = _policy_id(body)
    if policy_id is not None:
        try:
            request.app.state.registry.check_policy_access(caller, policy_id)
        except ProblemError as denied:
            return problem_response(
                request, denied.status, denied.type_slug, denied.title, denied.detail
            )
    replay = _AUDIT_REPLAY.match(request.url.path)
    if replay is not None and not _may_see_decision(request, caller, replay.group(1)):
        return problem_response(
            request,
            404,
            "decision-not-found",
            "Decision not found",
            f"decision {replay.group(1)} does not exist",
        )
    return Response(
        content=stored.body,
        status_code=stored.status_code,
        media_type=stored.media_type,
        headers={"Idempotent-Replayed": "true"},
    )


def _may_see_decision(request: Request, caller: Caller, decision_id: str) -> bool:
    """Whether the policy guards still let the caller see an audit record. The replay route
    names its policy only through the stored decision, so the guards look it up here; a
    denial answers 404, as the route itself does."""
    with request.app.state.db.session() as session:
        record = AuditRepository(session).get(decision_id)
    if record is None:
        return False
    try:
        request.app.state.registry.check_policy_access(caller, record.decision.policy_id)
    except ProblemError as denied:
        if denied.status != 403:
            raise
        return False
    return True


def _policy_id(body: bytes) -> str | None:
    """The ``policy_id`` a JSON request body names, if any (``/coverage/evaluate`` does)."""
    try:
        data = json.loads(body) if body else None
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    value = data.get("policy_id") if isinstance(data, dict) else None
    return value if isinstance(value, str) else None
