"""RFC 9457 problem details (``application/problem+json``) with a stable type URI per error.

Raise ``ProblemError`` (or one of its subclasses) anywhere in a request; the handlers
installed by ``install_problem_handlers`` turn it, domain errors, validation errors and
unexpected exceptions into problem responses that carry the request id.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from policy_advisor.domain import errors
from policy_advisor.logging import request_id_var

PROBLEM_BASE = "https://acceler.example/problems/"
PROBLEM_MEDIA_TYPE = "application/problem+json"


class Problem(BaseModel):
    """The problem details object. Extra members (``errors``, ``checks``) are allowed."""

    model_config = ConfigDict(extra="allow")

    type: str = Field(examples=[PROBLEM_BASE + "policy-not-found"])
    title: str
    status: int
    detail: str
    instance: str
    request_id: str | None = None


class ProblemError(Exception):
    """An error that becomes a problem response. ``type_slug`` picks the type URI."""

    def __init__(
        self,
        status: int,
        type_slug: str,
        title: str,
        detail: str,
        extensions: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.type_slug = type_slug
        self.title = title
        self.detail = detail
        self.extensions = extensions or {}


class Unauthorized(ProblemError):
    def __init__(self, detail: str = "A valid bearer token is required.") -> None:
        super().__init__(401, "unauthorized", "Unauthorized", detail)


class Forbidden(ProblemError):
    """Raised by policy guards (and core role checks) to deny a request."""

    def __init__(self, detail: str = "The caller may not access this resource.") -> None:
        super().__init__(403, "forbidden", "Forbidden", detail)


_DOMAIN_PROBLEMS: dict[type[errors.DomainError], tuple[int, str, str]] = {
    errors.PolicyNotFound: (404, "policy-not-found", "Policy not found"),
    errors.DecisionNotFound: (404, "decision-not-found", "Decision not found"),
    errors.AuditNotReplayable: (422, "audit-not-replayable", "Audit record not replayable"),
    errors.NotInForce: (422, "policy-not-in-force", "Policy not in force"),
    errors.NoWordingInForce: (422, "no-wording-in-force", "No wording in force"),
    errors.WordingConflict: (409, "wording-version-conflict", "Wording version conflict"),
    errors.VersionOutOfOrder: (409, "version-out-of-order", "Wording version out of order"),
    errors.EndorsementConflict: (409, "endorsement-conflict", "Endorsement conflict"),
    errors.InvalidEndorsement: (422, "invalid-endorsement", "Invalid endorsement"),
}


def problem_response(
    request: Request,
    status: int,
    slug: str,
    title: str,
    detail: str,
    *,
    headers: Mapping[str, str] | None = None,
    **extensions: Any,
) -> JSONResponse:
    """A problem response. ``headers`` are sent as given (``Allow`` on 405, for example)."""
    body = Problem(
        type=PROBLEM_BASE + slug,
        title=title,
        status=status,
        detail=detail,
        instance=request.url.path,
        request_id=request_id_var.get(),
        **extensions,
    )
    response_headers = dict(headers or {})
    if status == 401:
        response_headers.setdefault("WWW-Authenticate", "Bearer")
    return JSONResponse(
        body.model_dump(mode="json"),
        status_code=status,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=response_headers,
    )


def problem_from_domain(error: errors.DomainError) -> ProblemError:
    for error_type, (status, slug, title) in _DOMAIN_PROBLEMS.items():
        if isinstance(error, error_type):
            return ProblemError(status, slug, title, str(error))
    return ProblemError(400, "bad-request", "Bad request", str(error))


def problem_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI ``responses`` entries documenting problem responses for a route."""
    return {
        status: {
            "description": _STATUS_TEXT.get(status, "Problem"),
            "content": {PROBLEM_MEDIA_TYPE: {"schema": {"$ref": "#/components/schemas/Problem"}}},
        }
        for status in statuses
    }


_STATUS_TEXT = {
    400: "Bad request",
    401: "Missing or unknown bearer token",
    403: "Forbidden",
    404: "Not found",
    409: "Conflict with a stored version",
    422: "Validation failed or the request cannot be processed",
    503: "Not ready",
}


def install_problem_handlers(app: FastAPI) -> None:
    """Map problem errors, domain errors, validation and HTTP errors to problem responses.

    Unexpected exceptions are handled by the request middleware, which knows the request id.
    """

    @app.exception_handler(ProblemError)
    async def _problem(request: Request, exc: ProblemError) -> JSONResponse:
        return problem_response(
            request, exc.status, exc.type_slug, exc.title, exc.detail, **exc.extensions
        )

    @app.exception_handler(errors.DomainError)
    async def _domain(request: Request, exc: errors.DomainError) -> JSONResponse:
        problem = problem_from_domain(exc)
        return problem_response(
            request, problem.status, problem.type_slug, problem.title, problem.detail
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")}
            for e in exc.errors()
        ]
        return problem_response(
            request,
            422,
            "validation-error",
            "Request validation failed",
            f"{len(details)} field(s) failed validation.",
            errors=details,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        slug = {404: "not-found", 405: "method-not-allowed"}.get(exc.status_code, "http-error")
        return problem_response(
            request,
            exc.status_code,
            slug,
            str(exc.detail),
            f"{request.method} {request.url.path}",
            headers=exc.headers,
        )
