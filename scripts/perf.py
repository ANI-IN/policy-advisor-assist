"""p50 and p95 latency of the two budgeted endpoints: ``make perf`` (design section 4.4).

Budgets, stated in ``specs/spec.md`` as design targets on the lab VM with the seeded corpus:
p95 under 200 ms for ``POST /coverage/evaluate`` and under 50 ms for
``GET /policies/{id}/clauses``. The numbers are checked at the dry-run and adjusted there.

The script starts the same stacks as ``scripts/e2e.py`` (``--stack local`` is uvicorn on
SQLite, ``--stack compose`` is the Compose stack on Postgres 16), seeds it, sends ``--requests``
sequential requests per endpoint from one client after a short warm-up, and writes the result
to ``var/perf/<label>.json``. Evaluate requests cycle through every claim in the synthetic
corpus; clauses requests cycle through every policy term. Latency is measured on the client
around each request, so it includes HTTP and JSON encoding as well as the service.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))

# The sibling script is importable once its folder is on the path.
from e2e import (
    REPO,
    VAR,
    Callers,
    ComposeStack,
    Corpus,
    LocalStack,
    Stack,
    measure,
    started,
)


def stack_for(args: argparse.Namespace) -> Stack:
    if args.stack == "compose":
        return ComposeStack(project=args.project_name, keep=args.keep)
    if args.stack == "running":
        return Stack(args.base_url or os.environ.get("PA_API_BASE_URL", "http://127.0.0.1:8000"))
    return LocalStack(port=args.port, workdir=VAR / "perf" / "stack")


def database_kind(stack: Stack) -> str:
    if isinstance(stack, LocalStack):
        return "sqlite"
    if isinstance(stack, ComposeStack):
        return "postgres"
    return "unknown"


def seed_over_http(client: httpx.Client, stack: Stack, corpus: Corpus, callers: Callers) -> None:
    """Ingest the wordings through the API, then load policies (no-ops when already seeded)."""
    headers = callers.publisher.headers
    for document in corpus.wordings:
        response = client.post("/wordings", json=document, headers=headers)
        if response.status_code not in (200, 201):
            raise RuntimeError(f"POST /wordings returned {response.status_code}: {response.text}")
    stack.after_ingest()


def verdict(result: dict[str, Any]) -> str:
    if result["errors"]:
        statuses = ", ".join(str(code) for code in result["error_statuses"])
        return f"FAILED REQUESTS (HTTP {statuses})"
    return "within budget" if result["p95_ms"] <= result["budget_p95_ms"] else "OVER BUDGET"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--stack", choices=["local", "compose", "running"], default="local")
    parser.add_argument(
        "--compose",
        dest="stack",
        action="store_const",
        const="compose",
        help="same as --stack compose (Postgres)",
    )
    parser.add_argument("--base-url", help="for --stack running (default PA_API_BASE_URL)")
    parser.add_argument("--port", type=int, help="port for --stack local (default: a free port)")
    parser.add_argument("--project-name", help="Compose project name (docker compose -p)")
    parser.add_argument("--keep", action="store_true", help="leave a Compose stack running")
    parser.add_argument("--requests", type=int, default=500, help="per endpoint (default 500)")
    parser.add_argument("--warmup", type=int, default=20, help="per endpoint, not measured")
    parser.add_argument("--label", help="result name (default: the database kind and stack)")
    args = parser.parse_args(argv)

    os.chdir(REPO)
    stack = stack_for(args)
    label = args.label or f"{database_kind(stack)}-{stack.mode}"
    print(f"perf: {label}, {stack.description}, {args.requests} requests per endpoint")
    began = time.perf_counter()
    corpus, callers = Corpus(), Callers()
    try:
        with started(stack), httpx.Client(base_url=stack.base_url, timeout=30) as client:
            seed_over_http(client, stack, corpus, callers)
            results = measure(client, corpus, callers, args.requests, warmup=args.warmup)
    except (RuntimeError, httpx.HTTPError) as error:
        print(f"perf: FAIL, {error}")
        return 1

    over = False
    print(f"{'endpoint':<28}{'n':>6}{'err':>5}{'p50':>9}{'p95':>9}{'p99':>9}{'budget':>9}")
    paths = {"evaluate": "POST /coverage/evaluate", "clauses": "GET /policies/{id}/clauses"}
    for name, r in results.items():
        within = r["p95_ms"] <= r["budget_p95_ms"] and r["errors"] == 0
        over = over or not within
        print(
            f"{paths[name]:<28}{r['requests']:>6.0f}{r['errors']:>5.0f}{r['p50_ms']:>7.1f}ms"
            f"{r['p95_ms']:>7.1f}ms{r['p99_ms']:>7.1f}ms{r['budget_p95_ms']:>7.0f}ms"
            f"  {verdict(r)}"
        )
    output = VAR / "perf" / f"{label}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "label": label,
        "database": database_kind(stack),
        "stack": stack.mode,
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "host": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "method": "sequential requests from one client; nearest-rank percentiles; "
        f"{args.warmup} warm-up requests per endpoint not counted",
        "endpoints": {paths[name]: r for name, r in results.items()},
        "seconds": round(time.perf_counter() - began, 1),
    }
    output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"perf: results in {output.relative_to(REPO).as_posix()}")
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
