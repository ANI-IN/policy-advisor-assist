"""Application factory.

``create_app`` builds the service from typed settings, registers the core routes, loads the
extension modules of later sections, and installs logging, problem handlers and middleware.
Run it with ``uvicorn --factory policy_advisor.api.app:create_app``.
"""

from __future__ import annotations

import copy
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from policy_advisor.api.auth import CallerDirectory
from policy_advisor.api.extensions import EXTENSIONS, Registry, load_extensions
from policy_advisor.api.middleware import IdempotencyMiddleware, RequestContextMiddleware
from policy_advisor.api.problems import Problem, install_problem_handlers
from policy_advisor.api.routes import router
from policy_advisor.logging import configure_logging
from policy_advisor.settings import Settings, get_settings
from policy_advisor.store.db import Database

API_VERSION = "1.0.0"

DESCRIPTION = (
    "Clause store and coverage decision service over synthetic health insurance wordings. "
    "All insurers, plans, policies and people are synthetic (acceler training material). "
    "Not approved for real customer data."
)


def create_app(
    settings: Settings | None = None, *, extensions: Sequence[str] | None = None
) -> FastAPI:
    """Build the API. ``extensions`` defaults to ``EXTENSIONS``; pass ``()`` for core only."""
    settings = settings or get_settings()
    database = Database(settings.database_url)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        database.dispose()

    app = FastAPI(
        title="policy-advisor-assist",
        version=API_VERSION,
        description=DESCRIPTION,
        lifespan=lifespan,
    )
    registry = Registry()
    app.state.settings = settings
    app.state.db = database
    app.state.registry = registry

    install_problem_handlers(app)
    app.include_router(router)
    app.state.extensions = load_extensions(
        app, registry, EXTENSIONS if extensions is None else extensions
    )
    configure_logging(settings.log_level, registry.log_filters)
    app.state.callers = CallerDirectory.load(settings.callers_path)
    app.add_middleware(IdempotencyMiddleware)
    app.add_middleware(RequestContextMiddleware)
    _complete_openapi(app)
    return app


IDEMPOTENCY_KEY_PARAMETER: dict[str, Any] = {
    "name": "Idempotency-Key",
    "in": "header",
    "required": False,
    "description": (
        "Repeat a POST safely: the same key with the same body from the same caller returns "
        "the first response with Idempotent-Replayed: true; the same key with a different "
        "body is rejected with 422 idempotency-key-reuse; the same key while the first "
        "request is still running gets 409 idempotency-request-in-progress. Keys expire after "
        "PA_IDEMPOTENCY_TTL_SECONDS."
    ),
    "schema": {"type": "string", "minLength": 1, "maxLength": 255},
}


IDEMPOTENCY_CONFLICT_RESPONSE: dict[str, Any] = {
    "description": "Conflict with a stored version, or a request with the same Idempotency-Key "
    "is still running",
    "content": {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}},
}


def _complete_openapi(app: FastAPI) -> None:
    """Publish what middleware adds: the ``Problem`` schema and the Idempotency-Key header."""
    build = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            schema = build()
            components = schema.setdefault("components", {}).setdefault("schemas", {})
            components["Problem"] = Problem.model_json_schema(
                ref_template="#/components/schemas/{model}"
            )
            for path_item in schema.get("paths", {}).values():
                if "post" in path_item:
                    parameters = path_item["post"].setdefault("parameters", [])
                    parameters.append(copy.deepcopy(IDEMPOTENCY_KEY_PARAMETER))
                    responses = path_item["post"].setdefault("responses", {})
                    responses.setdefault("409", copy.deepcopy(IDEMPOTENCY_CONFLICT_RESPONSE))
                for operation in path_item.values():
                    _validation_errors_are_problems(operation.get("responses", {}))
            for unused in ("HTTPValidationError", "ValidationError"):
                components.pop(unused, None)
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi


def _validation_errors_are_problems(responses: dict[str, Any]) -> None:
    """FastAPI documents its own 422 body; the service answers with a problem instead."""
    response = responses.get("422")
    if response is None:
        return
    response["description"] = "Validation failed or the request cannot be processed"
    response["content"] = {
        "application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}
    }
