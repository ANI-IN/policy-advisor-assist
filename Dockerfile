# syntax=docker/dockerfile:1
# API image: Python 3.12 slim, dependencies from uv.lock, runs as a non-root user.
FROM python:3.12-slim AS base

COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY corpus ./corpus
COPY migrations ./migrations
# alembic.ini, and the committed embedding and reranker-score caches (the read-only seed the
# advisor reads). evals/cache arrives with section 3; the pattern lets the
# same file build in the section 1 and 2 lab workspaces, where it matches nothing.
COPY --parents alembic.ini eval[s]/cache ./
RUN uv sync --frozen --no-dev \
    && useradd --create-home --uid 10001 app \
    && mkdir -p /app/var/cache /app/var/models \
    && chown -R app:app /app/var

USER app
# Models come from the host's var/models (make models), mounted read-only by docker-compose.yml.
# Embeddings and scores the service computes are saved to var/cache, which the app user owns.
ENV PATH="/app/.venv/bin:$PATH" \
    PA_MODELS_DIR=/app/var/models \
    PA_CACHE_WRITE_DIR=/app/var/cache
EXPOSE 8000

# Stay offline when the models are mounted, migrate, load the synthetic corpus (a no-op after
# the first start), then serve.
CMD ["sh", "-c", "if ls -A $PA_MODELS_DIR 2>/dev/null | grep -q .; then export HF_HUB_OFFLINE=1; fi; alembic upgrade head && python -m policy_advisor.store.seed && exec uvicorn --factory policy_advisor.api.app:create_app --host 0.0.0.0 --port 8000 --no-access-log"]
