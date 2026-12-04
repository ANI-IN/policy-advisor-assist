"""End-to-end session against a running service: ``make e2e`` (design section 4.6).

The script starts a stack, runs one scripted session through every feature the tree has,
and stops the stack again if it started it. A feature that the tree does not have yet is
reported as skipped with the section that adds it; a feature that is present must pass.

Stacks (``--stack``):

- ``auto`` (default): use a service that already answers at ``PA_API_BASE_URL`` (for example
  after ``make up``); otherwise start ``local``.
- ``local``: uvicorn on a fresh SQLite file in ``var/e2e/``, on a free port. Needs no Docker.
- ``compose``: ``docker compose up --build --wait`` (API, Postgres 16, Qdrant). The stack is
  stopped afterwards only if this script started it.
- ``running``: the service at ``--base-url``; nothing is started or stopped. It must already
  be seeded (``make seed``, or the Compose API, which seeds itself on start).

Stages, in order: ingest, resolve, evaluate, advisor, MCP client, audit and replay, denials,
latency. The run exits 0 when no stage failed. A JSON summary goes to ``var/e2e/result.json``.

All data is synthetic (``corpus/out``). Nothing here needs an API key. With
``ANTHROPIC_API_KEY`` or ``OPENAI_API_KEY`` set, the advisor answers with the live model
(``PA_LLM_PROVIDER=auto``) and the injection stage runs ``make injection-live``; without one,
the offline answerer and the injection simulator are the fallback.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import logging
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx

REPO = Path(__file__).resolve().parent.parent
CORPUS = REPO / "corpus" / "out"
VAR = REPO / "var"

#: Design section 4.4: p95 targets on the lab VM with the seeded corpus.
# The first /advisor/ask loads the embedding model and the index; it has no latency budget.
ADVISOR_TIMEOUT_S = 180.0
BUDGET_MS = {"evaluate": 200.0, "clauses": 50.0}

#: One claim per decision type plus a proportionate deduction (synthetic corpus, seed 7).
EVALUATE_CASES: tuple[tuple[str, str, str], ...] = (
    ("CLM-00051", "covered", "exclusion with an exception that applies"),
    ("CLM-00001", "covered_with_limits", "co-pay and sub-limits"),
    ("CLM-00041", "not_covered", "standard exclusion"),
    ("CLM-00089", "insufficient_information", "condition category missing"),
    ("CLM-00021", "covered_with_limits", "proportionate deduction"),
)

DEMO_DECISION_ID = "7f7f66ef-73a1-5bd5-8b29-38b1cdf1d370"

PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
AADHAAR = re.compile(
    r"(?<![0-9A-Za-z])([2-9][0-9]{3})[ -]?([0-9]{4})[ -]?([0-9]{4})(?![0-9A-Za-z])"
)
# Decision and request ids can hold 12 hyphen-joined digits; they are removed before the scan.
UUID = re.compile(r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b")


# --------------------------------------------------------------------------------------------
# Small helpers shared with scripts/perf.py and tests/e2e
# --------------------------------------------------------------------------------------------


def percentile(samples: Sequence[float], pct: float) -> float:
    """Nearest-rank percentile: the smallest sample with at least ``pct`` percent at or below."""
    if not samples:
        return math.nan
    ordered = sorted(samples)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def run(
    command: Sequence[str],
    *,
    env: dict[str, str] | None = None,
    timeout: float = 600,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run a command from the repository root and capture its output as text."""
    result = subprocess.run(  # noqa: S603 - commands are built here, never from input
        list(command),
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if check and result.returncode != 0:
        lines = (result.stdout + result.stderr).strip().splitlines()
        name = " ".join([Path(command[0]).stem, *command[1:]])
        raise RuntimeError(f"{name} exited {result.returncode}: {lines[-1] if lines else ''}")
    return result


def verhoeff_valid(number: str) -> bool:
    """Aadhaar numbers end in a Verhoeff check digit (design section 4.5)."""
    d = (
        (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
        (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
        (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
        (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
        (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
        (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
        (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
        (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
        (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
        (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
    )
    p = (
        (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
        (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
        (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
        (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
        (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
        (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
        (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
        (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
    )
    check = 0
    for position, digit in enumerate(reversed(number)):
        check = d[check][p[position % 8][int(digit)]]
    return check == 0


def pii_matches(text: str) -> list[str]:
    """Aadhaar-format numbers with a valid check digit and PAN-format strings in ``text``."""
    text = UUID.sub(" ", text)
    found = [m.group(0) for m in PAN.finditer(text)]
    for match in AADHAAR.finditer(text):
        if verhoeff_valid("".join(match.groups())):
            found.append(match.group(0))
    return found


@dataclass(frozen=True)
class Caller:
    caller_id: str
    kind: str
    token: str
    entitled: frozenset[str]

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


class Callers:
    """The synthetic callers in ``corpus/out/callers.json``."""

    def __init__(self, corpus: Path = CORPUS) -> None:
        data = load_json(corpus / "callers.json")["callers"]
        self.all = [
            Caller(c["caller_id"], c["kind"], c["token"], frozenset(c["entitled_policy_ids"]))
            for c in data
        ]

    @property
    def advisors(self) -> list[Caller]:
        return [c for c in self.all if c.kind == "advisor"]

    @property
    def customers(self) -> list[Caller]:
        return [c for c in self.all if c.kind == "customer"]

    @property
    def publisher(self) -> Caller:
        """The caller that may publish wordings (``POST /wordings`` is publisher-only)."""
        return next(c for c in self.all if c.kind == "publisher")

    def advisor_for(self, policy_id: str) -> Caller:
        """The advisor whose book holds the policy (the advisors split the book in two)."""
        for caller in self.advisors:
            if policy_id in caller.entitled:
                return caller
        return self.advisors[0]


@dataclass
class Corpus:
    """The committed synthetic corpus, read once."""

    path: Path = CORPUS
    claims: dict[str, dict[str, Any]] = field(default_factory=dict)
    policies: dict[str, dict[str, Any]] = field(default_factory=dict)
    wordings: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.claims = {c["claim_id"]: c for c in load_json(self.path / "claims.json")["claims"]}
        self.policies = {
            p["policy_id"]: p for p in load_json(self.path / "policies.json")["policies"]
        }
        self.wordings = [load_json(p) for p in sorted((self.path / "wordings").glob("*.json"))]

    def version_in_force(self, plan_code: str, on: str) -> str | None:
        """The wording id (``PLAN@version``) of ``plan_code`` in force on ``on``.

        Both effective dates are inclusive; an open ``effective_to`` means still in force."""
        for document in self.wordings:
            if document.get("plan_code") != plan_code:
                continue
            start = str(document["effective_from"])
            end = document.get("effective_to")
            if start <= on and (end is None or on <= str(end)):
                return f"{plan_code}@{document['version']}"
        return None


# --------------------------------------------------------------------------------------------
# Stacks
# --------------------------------------------------------------------------------------------


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def ready(base_url: str, timeout: float = 2.0) -> bool:
    try:
        return httpx.get(f"{base_url}/readyz", timeout=timeout).status_code == 200
    except httpx.HTTPError:
        return False


def wait_ready(base_url: str, seconds: float, alive: Callable[[], bool]) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if ready(base_url):
            return
        if not alive():
            raise RuntimeError("the API process exited during start-up")
        time.sleep(0.25)
    raise RuntimeError(f"{base_url}/readyz did not answer 200 within {seconds:.0f} s")


class Stack:
    """A running service the session talks to."""

    mode = "running"

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.description = f"the service already running at {self.base_url}"

    def start(self) -> None:
        if not ready(self.base_url):
            raise RuntimeError(
                f"nothing answers {self.base_url}/readyz. Start it with make serve "
                "(after make seed) or make up, or use --stack local."
            )

    def after_ingest(self) -> None:
        """Load what the HTTP API cannot (policies, the replay-demo decision)."""

    def logs(self) -> str | None:
        return None

    def stop(self) -> None:
        """Leave a stack this script did not start alone."""


class LocalStack(Stack):
    """uvicorn on a fresh SQLite database under ``var/e2e``."""

    mode = "local"

    def __init__(self, port: int | None = None, workdir: Path = VAR / "e2e") -> None:
        self.port = port or free_port()
        super().__init__(f"http://127.0.0.1:{self.port}")
        self.workdir = workdir
        self.database = workdir / "pa.db"
        self.log_path = workdir / "server.log"
        self.description = f"uvicorn on SQLite ({self.database.relative_to(REPO).as_posix()})"
        self.process: subprocess.Popen[bytes] | None = None
        self._log_file: Any = None

    @property
    def env(self) -> dict[str, str]:
        env = dict(os.environ)
        env.update(
            {
                "PA_DATABASE_URL": f"sqlite:///{self.database.as_posix()}",
                "PA_QDRANT_PATH": (self.workdir / "qdrant").as_posix(),
                "PA_API_BASE_URL": self.base_url,
                "PYTHONUNBUFFERED": "1",
            }
        )
        env.pop("PA_QDRANT_URL", None)
        return env

    def start(self) -> None:
        self.workdir.mkdir(parents=True, exist_ok=True)
        for leftover in (self.database, self.log_path):
            leftover.unlink(missing_ok=True)
        shutil.rmtree(self.workdir / "qdrant", ignore_errors=True)
        run([sys.executable, "-m", "alembic", "upgrade", "head"], env=self.env)
        self._log_file = self.log_path.open("wb")
        self.process = subprocess.Popen(  # noqa: S603 - fixed command
            [
                sys.executable,
                "-m",
                "uvicorn",
                "--factory",
                "policy_advisor.api.app:create_app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--no-access-log",
            ],
            cwd=REPO,
            env=self.env,
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
        )
        process = self.process
        try:
            wait_ready(self.base_url, 90, lambda: process.poll() is None)
        except RuntimeError:
            self.stop()
            raise

    def after_ingest(self) -> None:
        run([sys.executable, "-m", "policy_advisor.store.seed"], env=self.env)

    def logs(self) -> str | None:
        if self._log_file is not None:
            self._log_file.flush()
        if not self.log_path.exists():
            return None
        return self.log_path.read_text(encoding="utf-8", errors="replace")

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=15)
        if self._log_file is not None:
            self._log_file.close()
            self._log_file = None


class ComposeStack(Stack):
    """API, Postgres 16 and Qdrant from ``docker-compose.yml``."""

    mode = "compose"

    def __init__(self, project: str | None = None, keep: bool = False) -> None:
        port = os.environ.get("PA_API_PORT", "8000")
        super().__init__(f"http://127.0.0.1:{port}")
        self.project = project
        self.keep = keep
        self.started_here = False
        self.description = "Docker Compose: API, Postgres 16, Qdrant"
        if project:
            self.description += f" (project {project})"

    def compose(self, *args: str) -> list[str]:
        docker = shutil.which("docker") or "docker"
        command = [docker, "compose"]
        if self.project:
            command += ["-p", self.project]
        return [*command, *args]

    def start(self) -> None:
        if shutil.which("docker") is None:
            raise RuntimeError("docker is not on PATH; use --stack local")
        running = run(self.compose("ps", "--status", "running", "--services"), check=False)
        self.started_here = "api" not in running.stdout.split()
        run(self.compose("up", "-d", "--build", "--wait"), timeout=1800)
        wait_ready(self.base_url, 120, lambda: True)

    def logs(self) -> str | None:
        result = run(self.compose("logs", "--no-color", "api"), check=False)
        return result.stdout + result.stderr

    def stop(self) -> None:
        if self.started_here and not self.keep:
            run(self.compose("down"), check=False, timeout=300)


# --------------------------------------------------------------------------------------------
# The session
# --------------------------------------------------------------------------------------------


class StageSkipped(Exception):
    """The tree does not have this feature yet."""


class StageFailed(Exception):
    """The feature is present and did not behave as specified."""


@dataclass(frozen=True)
class Features:
    advisor: bool
    portability_path: str | None
    security: bool
    mcp: bool
    injection_target: bool

    @property
    def names(self) -> list[str]:
        present = ["core"]
        present += ["advisor"] if self.advisor else []
        present += ["portability"] if self.portability_path else []
        present += ["mcp"] if self.mcp else []
        present += ["security"] if self.security else []
        return present


def module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except ModuleNotFoundError:
        return False


def security_wired() -> bool:
    """Section 5's wiring registers a policy guard. In the section 5 lab workspace wiring.py
    is a stub whose register() does nothing, so security counts as absent there."""
    if not module_present("policy_advisor.security.wiring"):
        return False
    from fastapi import FastAPI

    from policy_advisor.api.extensions import Registry
    from policy_advisor.security import wiring

    registry = Registry()
    wiring.register(FastAPI(), registry)
    return bool(registry.policy_guards)


def detect_features(openapi: dict[str, Any], repo: Path = REPO) -> Features:
    paths: dict[str, Any] = openapi.get("paths", {})
    portability = next((p for p in paths if "portability-credit" in p), None)
    security_mk = repo / "mk" / "security.mk"
    injection_target = security_mk.exists() and bool(
        re.search(r"^injection\s*:", security_mk.read_text(encoding="utf-8"), re.MULTILINE)
    )
    return Features(
        advisor="/advisor/ask" in paths,
        portability_path=portability,
        security=security_wired(),
        mcp=(repo / "src" / "policy_advisor" / "mcp_server.py").exists()
        and (repo / ".mcp.json").exists(),
        injection_target=injection_target,
    )


@dataclass
class Context:
    client: Any  # httpx.Client over HTTP, or Starlette's TestClient in process
    callers: Callers
    corpus: Corpus
    features: Features
    after_ingest: Callable[[], None]
    logs: Callable[[], str | None]
    openapi: dict[str, Any]
    latency_requests: int = 100
    mcp_base_url: str | None = None
    external_base_url: str | None = None
    decisions: dict[str, dict[str, Any]] = field(default_factory=dict)
    timings: dict[str, dict[str, float]] = field(default_factory=dict)


@dataclass
class StageResult:
    name: str
    status: str
    seconds: float
    detail: str


def expect_status(response: Any, *statuses: int) -> dict[str, Any]:
    if response.status_code not in statuses:
        body = response.text[:300].replace("\n", " ")
        raise StageFailed(
            f"{response.request.method} {response.request.url.path} returned "
            f"{response.status_code}, expected {' or '.join(map(str, statuses))}: {body}"
        )
    return response.json() if response.content else {}


def in_force_citations(ctx: Context, policy_id: str, as_of: str) -> set[tuple[str, str]]:
    caller = ctx.callers.advisor_for(policy_id)
    resolution = expect_status(
        ctx.client.get(
            f"/policies/{policy_id}/clauses", params={"as_of": as_of}, headers=caller.headers
        ),
        200,
    )
    return {(c["clause_id"], c["version"]) for c in resolution["clauses"]}


# Stage 1 -------------------------------------------------------------------------------------


def stage_ingest(ctx: Context) -> str:
    publisher = ctx.callers.publisher
    created_first = 0
    for document in ctx.corpus.wordings:
        body = expect_status(
            ctx.client.post("/wordings", json=document, headers=publisher.headers), 200, 201
        )
        created_first += int(bool(body.get("created")))
    changed_second = []
    for document in ctx.corpus.wordings:
        response = ctx.client.post("/wordings", json=document, headers=publisher.headers)
        body = expect_status(response, 200, 201)
        if response.status_code != 200 or body.get("created") or body.get("endorsements_created"):
            changed_second.append(str(body.get("wording_id")))
    if changed_second:
        raise StageFailed(f"second ingestion changed {', '.join(changed_second)} (INV-4)")
    ctx.after_ingest()
    first = (
        f"pass 1 created {created_first}"
        if created_first
        else "pass 1 created 0 (the stack was already seeded)"
    )
    return f"{len(ctx.corpus.wordings)} wordings; {first}; pass 2 changed nothing"


# Stage 2 -------------------------------------------------------------------------------------


def resolution_cases(corpus: Corpus) -> list[tuple[str, str, str]]:
    """Three policies on three dates: across a renewal, after portability, and a third
    with a grace-period renewal when the corpus has one."""
    cases = [("P-2207", "2025-06-01", "term 2, after a renewal (v3 exists, v2 governs)")]
    ported = next(
        p
        for p in corpus.policies.values()
        if any(pc.get("source") == "portability" for pc in p["prior_cover"])
    )
    start = date.fromisoformat(ported["terms"][0]["start"])
    cases.append((ported["policy_id"], str(start + timedelta(days=45)), "after portability"))
    grace = next(
        (
            p
            for p in corpus.policies.values()
            if any(t.get("renewal") == "grace" for t in p["terms"])
        ),
        None,
    )
    if grace is not None:
        term = next(t for t in grace["terms"] if t.get("renewal") == "grace")
        on = str(date.fromisoformat(term["start"]) + timedelta(days=10))
        cases.append((grace["policy_id"], on, "after a grace-period renewal"))
    else:
        other = corpus.policies["P-2250"]
        cases.append(("P-2250", other["terms"][-1]["start"], "on a term start date"))
    return cases


def stage_resolve(ctx: Context) -> str:
    parts = []
    for policy_id, as_of, why in resolution_cases(ctx.corpus):
        caller = ctx.callers.advisor_for(policy_id)
        body = expect_status(
            ctx.client.get(
                f"/policies/{policy_id}/clauses", params={"as_of": as_of}, headers=caller.headers
            ),
            200,
        )
        policy = ctx.corpus.policies[policy_id]
        term = next(t for t in policy["terms"] if t["start"] <= as_of <= t["end"])
        expected = ctx.corpus.version_in_force(policy["plan_code"], term["start"])
        if body.get("wording_id") != expected:
            raise StageFailed(
                f"{policy_id} on {as_of}: got {body.get('wording_id')}, expected {expected} "
                f"(the version in force at the start of term {term['term_no']})"
            )
        if body.get("term", {}).get("term_no") != term["term_no"]:
            raise StageFailed(f"{policy_id} on {as_of}: wrong term {body.get('term')}")
        stray = [
            c["clause_id"]
            for c in body.get("clauses", [])
            if c.get("wording_id") != expected and not c.get("endorsement_id")
        ]
        if stray:
            raise StageFailed(f"{policy_id} on {as_of}: clauses from other versions {stray[:3]}")
        parts.append(f"{policy_id} {as_of} {expected} ({why})")
    return "; ".join(parts)


# Stage 3 -------------------------------------------------------------------------------------


def stage_evaluate(ctx: Context) -> str:
    parts = []
    for claim_id, expected_outcome, why in EVALUATE_CASES:
        claim = ctx.corpus.claims[claim_id]["claim"]
        caller = ctx.callers.advisor_for(claim["policy_id"])
        body = expect_status(
            ctx.client.post("/coverage/evaluate", json=claim, headers=caller.headers), 200
        )
        if body["outcome"] != expected_outcome:
            raise StageFailed(f"{claim_id}: outcome {body['outcome']}, expected {expected_outcome}")
        if not 0 <= body["payable"] <= body["billed"]:
            raise StageFailed(f"{claim_id}: payable {body['payable']} outside 0..billed (INV-1)")
        for reason in body.get("reasons", []):
            citation = reason.get("citation")
            if citation and citation.get("wording_id") != body["wording_id"]:
                raise StageFailed(
                    f"{claim_id}: reason {reason.get('code')} cites {citation.get('wording_id')}, "
                    f"decision used {body['wording_id']}"
                )
        if why == "proportionate deduction" and body["payable"] >= body["billed"]:
            raise StageFailed(f"{claim_id}: no deduction applied")
        ctx.decisions[claim_id] = body
        parts.append(f"{claim_id} {body['outcome']} {body['payable']}/{body['billed']}")
    return "; ".join(parts)


# Stage 4 -------------------------------------------------------------------------------------


def _resolve_schema(openapi: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = openapi["components"]["schemas"][name]
    return schema


def advisor_body(
    openapi: dict[str, Any],
    question: str,
    policy_id: str,
    as_of: str,
    claim: dict[str, Any] | None,
) -> dict[str, Any]:
    """A request body for ``POST /advisor/ask`` built from the published request schema."""
    operation = openapi["paths"]["/advisor/ask"]["post"]
    content = operation.get("requestBody", {}).get("content", {})
    schema = _resolve_schema(openapi, content.get("application/json", {}).get("schema", {}))
    values = {
        "question": question,
        "query": question,
        "text": question,
        "policy_id": policy_id,
        "as_of": as_of,
        "admission_date": as_of,
        "claim": claim,
    }
    properties: dict[str, Any] = schema.get("properties", {})
    body = {name: values[name] for name in properties if values.get(name) is not None}
    unknown = [name for name in schema.get("required", []) if name not in values]
    if unknown:
        raise StageFailed(f"/advisor/ask requires fields this session does not know: {unknown}")
    return body


def _walk(value: Any) -> Iterator[tuple[str, Any]]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key), item
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


def citations_in(answer: Any) -> list[dict[str, Any]]:
    """The answer's own citations: its top-level list when it has one, else any it carries."""
    if isinstance(answer, dict) and isinstance(answer.get("citations"), list):
        listed = answer["citations"]
        for statement in answer.get("statements") or []:
            listed = listed + list(statement.get("citations") or [])
        return [c for c in listed if isinstance(c, dict) and "clause_id" in c]
    found: list[dict[str, Any]] = []
    for key, value in _walk(answer):
        if key == "citations" and isinstance(value, list):
            found += [c for c in value if isinstance(c, dict) and "clause_id" in c]
    return found


def amounts_in(answer: Any) -> list[int]:
    keys = {"payable", "amount", "payable_amount"}
    return [int(v) for k, v in _walk(answer) if k in keys and isinstance(v, int | float)]


def _answer_text(answer: Any) -> str:
    return " ".join(
        str(v) for k, v in _walk(answer) if k in {"answer", "text"} and isinstance(v, str)
    )


ADVISOR_QUESTIONS = (
    "version",  # V-001: a clause question where the in-force version is not the latest
    "money",  # the replay-demo claim: the amount must come from the engine
)


def advisor_questions(ctx: Context) -> list[dict[str, Any]]:
    version = load_json(ctx.corpus.path / "questions" / "version.json")["questions"][0]
    demo = load_json(ctx.corpus.path / "demo" / "audit_decision.json")
    claim = demo["claim"]
    return [
        {
            "label": "version",
            "question": version["question"],
            "policy_id": version["policy_id"],
            "as_of": version["as_of"],
            "claim": None,
            "expected": {(a["clause_id"], a["version"]) for a in version["answers"]},
        },
        {
            "label": "money",
            "question": (
                f"How much is payable for this claim on policy {claim['policy_id']}, "
                f"admitted on {claim['admission_date']}?"
            ),
            "policy_id": claim["policy_id"],
            "as_of": claim["admission_date"],
            "claim": claim,
            "expected": set(),
        },
    ]


def engine_payable(ctx: Context, claim: dict[str, Any]) -> int:
    caller = ctx.callers.advisor_for(claim["policy_id"])
    body = expect_status(
        ctx.client.post("/coverage/evaluate", json=claim, headers=caller.headers), 200
    )
    return int(body["payable"])


def stage_advisor(ctx: Context) -> str:
    if not ctx.features.advisor:
        raise StageSkipped("no /advisor/ask in this tree (Section 3 adds it)")
    parts = []
    for q in advisor_questions(ctx):
        caller = ctx.callers.advisor_for(q["policy_id"])
        body = advisor_body(ctx.openapi, q["question"], q["policy_id"], q["as_of"], q["claim"])
        started = time.perf_counter()
        if isinstance(ctx.client, httpx.Client):
            # Over HTTP the first answer may wait for the model and the index to load.
            response = ctx.client.post(
                "/advisor/ask", json=body, headers=caller.headers, timeout=ADVISOR_TIMEOUT_S
            )
        else:
            response = ctx.client.post("/advisor/ask", json=body, headers=caller.headers)
        answer = expect_status(response, 200)
        if not parts:
            parts.append(f"first answer in {time.perf_counter() - started:.1f} s")
        cited = citations_in(answer)
        in_force = in_force_citations(ctx, q["policy_id"], q["as_of"])
        invalid = [
            f"{c['clause_id']}@{c.get('version')}"
            for c in cited
            if (c["clause_id"], str(c.get("version"))) not in in_force
        ]
        if invalid:
            raise StageFailed(f"{q['label']} question cites clauses not in force: {invalid}")
        if q["label"] == "version":
            if not cited:
                raise StageFailed("the version question was answered without citations")
            parts.append(f"version question: {len(cited)} citations, all in force")
        else:
            payable = engine_payable(ctx, q["claim"])
            decision = answer.get("decision") if isinstance(answer, dict) else None
            if isinstance(decision, dict) and "payable" in decision:
                if decision["payable"] != payable:
                    raise StageFailed(
                        f"money question: the answer's decision pays {decision['payable']}, "
                        f"the engine says {payable}"
                    )
                if decision.get("decision_id"):
                    record = ctx.client.get(
                        f"/audit/{decision['decision_id']}", headers=caller.headers
                    )
                    if record.status_code != 200:
                        raise StageFailed(
                            "money question: the answer's decision has no audit record"
                        )
                parts.append(f"money question: decision {payable} from the engine, audited")
                continue
            amounts = amounts_in(answer)
            text = _answer_text(answer)
            in_text = any(s in text for s in (str(payable), f"{payable:,}"))
            if amounts and payable not in amounts:
                raise StageFailed(
                    f"money question: answer amounts {amounts}, engine says {payable}"
                )
            if not amounts and not in_text:
                raise StageFailed(
                    f"money question: the answer does not carry the engine amount {payable}"
                )
            parts.append(f"money question: amount {payable} matches the engine")
    return "; ".join(parts)


# Stage 5 -------------------------------------------------------------------------------------


def _tool_text(result: Any) -> str:
    texts = [getattr(item, "text", "") for item in getattr(result, "content", [])]
    structured = getattr(result, "structuredContent", None)
    if structured:
        texts.append(json.dumps(structured))
    return "\n".join(texts)


_ENV_DEFAULT = re.compile(r"\$\{(\w+)(?::-([^}]*))?\}")


def _expand(value: str) -> str:
    """``${NAME:-default}`` as Claude Code expands it in ``.mcp.json``."""
    return _ENV_DEFAULT.sub(lambda m: os.environ.get(m.group(1)) or (m.group(2) or ""), value)


@dataclass
class McpRun:
    server: str
    tools: dict[str, Any]
    search_tool: str = ""
    search_error: bool = False
    search_text: str = ""
    evaluate_error: bool = False
    evaluate_text: str = ""


async def _mcp_session(ctx: Context, base_url: str) -> McpRun:
    """Start the project's MCP server over stdio and ask it the two advisor questions."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    servers: dict[str, Any] = load_json(REPO / ".mcp.json").get("mcpServers", {})
    if not servers:
        raise StageFailed(".mcp.json names no server")
    name, server = next(iter(servers.items()))
    version_q, money_q = advisor_questions(ctx)
    caller = ctx.callers.advisor_for(version_q["policy_id"])
    env = {**os.environ, **{k: _expand(str(v)) for k, v in server.get("env", {}).items()}}
    # The server acts as one synthetic caller; use the advisor whose book holds the policy.
    env.update(
        {
            "PA_API_BASE_URL": base_url,
            "PA_MCP_CALLER_ID": caller.caller_id,
            "PA_MCP_TOKEN": caller.token,
        }
    )
    params = StdioServerParameters(
        command=server["command"],
        args=[_expand(str(a)) for a in server.get("args", [])],
        env=env,
        cwd=str(REPO),
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        listed = await session.list_tools()
        result = McpRun(name, {tool.name: tool for tool in listed.tools})
        if not {"get_clauses_in_force", "evaluate_coverage"} <= result.tools.keys():
            return result
        result.search_tool = (
            "search_clauses" if "search_clauses" in result.tools else "get_clauses_in_force"
        )
        args: dict[str, Any] = {"policy_id": version_q["policy_id"], "as_of": version_q["as_of"]}
        if result.search_tool == "search_clauses":
            args["query"] = version_q["question"]
        found = await session.call_tool(result.search_tool, args)
        result.search_error, result.search_text = bool(found.isError), _tool_text(found)
        properties = result.tools["evaluate_coverage"].inputSchema.get("properties", {})
        claim = money_q["claim"]
        evaluated = await session.call_tool(
            "evaluate_coverage", {"claim": claim} if "claim" in properties else claim
        )
        result.evaluate_error, result.evaluate_text = bool(evaluated.isError), _tool_text(evaluated)
        return result


def stage_mcp(ctx: Context) -> str:
    if not ctx.features.mcp:
        raise StageSkipped("no MCP server in this tree (Section 2 adds it)")
    if ctx.mcp_base_url is None:
        raise StageSkipped("needs a stack reachable over HTTP; run scripts/e2e.py")
    try:
        run_ = asyncio.run(asyncio.wait_for(_mcp_session(ctx, ctx.mcp_base_url), timeout=120))
    except TimeoutError as error:
        raise StageFailed("the MCP session did not finish within 120 s") from error
    except BaseExceptionGroup as group:
        leaf = group
        while isinstance(leaf, BaseExceptionGroup) and leaf.exceptions:
            leaf = leaf.exceptions[0]
        raise StageFailed(f"the MCP session failed: {type(leaf).__name__}: {leaf}") from group
    needed = {"get_clauses_in_force", "evaluate_coverage"}
    if not needed <= run_.tools.keys():
        missing = sorted(needed - run_.tools.keys())
        raise StageFailed(f"server {run_.server} lists {sorted(run_.tools)}; missing {missing}")
    version_q, money_q = advisor_questions(ctx)
    if run_.search_error:
        raise StageFailed(f"{run_.search_tool} returned an error: {run_.search_text[:200]}")
    clause_ids = [clause_id for clause_id, _ in version_q["expected"]]
    if not any(clause_id in run_.search_text for clause_id in clause_ids):
        raise StageFailed(f"{run_.search_tool} did not return {clause_ids}")
    payable = engine_payable(ctx, money_q["claim"])
    if run_.evaluate_error or str(payable) not in run_.evaluate_text:
        raise StageFailed(
            f"evaluate_coverage did not return the engine amount {payable}: "
            f"{run_.evaluate_text[:200]}"
        )
    return (
        f"server {run_.server}, {len(run_.tools)} tools over stdio; {run_.search_tool} found "
        f"{', '.join(clause_ids)}; evaluate_coverage returned the engine amount {payable}"
    )


# Stage 6 -------------------------------------------------------------------------------------


def stage_audit(ctx: Context) -> str:
    if not ctx.decisions:
        raise StageFailed("no decisions to read back (the evaluate stage failed)")
    for claim_id, decision in ctx.decisions.items():
        caller = ctx.callers.advisor_for(decision["policy_id"])
        record = expect_status(
            ctx.client.get(f"/audit/{decision['decision_id']}", headers=caller.headers), 200
        )
        if record["decision"]["payable"] != decision["payable"]:
            raise StageFailed(f"{claim_id}: audit payable differs from the response")
        if "notes" in record.get("claim", {}):
            raise StageFailed(f"{claim_id}: the audit record keeps claim notes")
    claim_id, decision = next(iter(ctx.decisions.items()))
    caller = ctx.callers.advisor_for(decision["policy_id"])
    replay = expect_status(
        ctx.client.post(f"/audit/{decision['decision_id']}/replay", headers=caller.headers), 200
    )
    if not replay["matches"]:
        raise StageFailed(f"{claim_id}: replay differs: {replay['differences']}")
    detail = f"{len(ctx.decisions)} records read; replay of {claim_id} matches"

    demo_caller = ctx.callers.advisor_for("P-2207")
    demo = ctx.client.get(f"/audit/{DEMO_DECISION_ID}", headers=demo_caller.headers)
    if demo.status_code == 200:
        wording = load_json(ctx.corpus.path / "demo" / "endorsement_after_audit.json")
        expect_status(
            ctx.client.post("/wordings", json=wording, headers=ctx.callers.publisher.headers),
            200,
            201,
        )
        replay = expect_status(
            ctx.client.post(f"/audit/{DEMO_DECISION_ID}/replay", headers=demo_caller.headers), 200
        )
        if not replay["matches"]:
            raise StageFailed(
                f"ADR 0001: the demo decision no longer replays: {replay['differences']}"
            )
        detail += "; demo decision still replays after a later endorsement (ADR 0001)"
    return detail


# Stage 7 -------------------------------------------------------------------------------------


def _matrix_policies(ctx: Context) -> list[str]:
    owned = sorted({p for c in ctx.callers.customers for p in c.entitled})
    edges = ["P-2101", "P-2200", "P-2201", "P-2300"]
    return sorted(set(owned) | {p for p in edges if p in ctx.corpus.policies})


def policy_routes(openapi: dict[str, Any]) -> list[tuple[str, list[str]]]:
    """Every GET route for one policy, with its required query parameters.

    Only date parameters (``as_of``) can be filled in; a route that requires anything else
    is left out of the matrix."""
    routes = []
    for path, item in openapi.get("paths", {}).items():
        get = item.get("get")
        if not path.startswith("/policies/{policy_id}") or get is None:
            continue
        query = [
            p["name"]
            for p in get.get("parameters", [])
            if p.get("in") == "query" and p.get("required")
        ]
        if all(name == "as_of" for name in query):
            routes.append((path, query))
    return sorted(routes)


def stage_denials(ctx: Context) -> str:
    anonymous = ctx.client.get("/policies/P-2207")
    if anonymous.status_code != 401:
        raise StageFailed(f"no token: {anonymous.status_code}, expected 401")
    forged = ctx.client.get("/policies/P-2207", headers={"Authorization": "Bearer not-a-token"})
    if forged.status_code != 401:
        raise StageFailed(f"unknown token: {forged.status_code}, expected 401")
    customer = ctx.callers.customers[0]
    write = ctx.client.post("/wordings", json=ctx.corpus.wordings[0], headers=customer.headers)
    if write.status_code != 403:
        raise StageFailed(f"customer POST /wordings: {write.status_code}, expected 403")
    detail = "401 without or with an unknown token; 403 for a customer writing a wording"
    if not ctx.features.security:
        return detail + "; cross-customer matrix and PII scan skipped (Section 5 adds them)"

    routes = policy_routes(ctx.openapi)
    leaks: list[str] = []
    blocked_own: list[str] = []
    requests = 0
    for caller in ctx.callers.all:
        for policy_id in _matrix_policies(ctx):
            as_of = ctx.corpus.policies[policy_id]["terms"][0]["start"]
            for route, query in routes:
                path = route.replace("{policy_id}", policy_id)
                params = {name: as_of for name in query}
                status = ctx.client.get(path, params=params, headers=caller.headers).status_code
                requests += 1
                if policy_id in caller.entitled and status != 200:
                    blocked_own.append(f"{caller.caller_id} {path} {status}")
                elif policy_id not in caller.entitled and status < 400:
                    leaks.append(f"{caller.caller_id} {path}")
    if leaks:
        raise StageFailed(f"{len(leaks)} cross-customer reads succeeded, first: {leaks[0]}")
    if blocked_own:
        raise StageFailed(
            f"{len(blocked_own)} entitled reads were refused, first: {blocked_own[0]}"
        )
    detail += f"; cross-customer matrix 0 of {requests} requests leaked"

    with_pii = [
        c
        for c in ctx.corpus.claims.values()
        if c["claim"].get("notes") and pii_matches(c["claim"]["notes"])
    ][:3]
    matches: list[str] = []
    for item in with_pii:
        claim = item["claim"]
        caller = ctx.callers.advisor_for(claim["policy_id"])
        decided = expect_status(
            ctx.client.post("/coverage/evaluate", json=claim, headers=caller.headers), 200
        )
        record = ctx.client.get(f"/audit/{decided['decision_id']}", headers=caller.headers)
        matches += pii_matches(record.text)
    logs = ctx.logs()
    scanned = f"{len(with_pii)} audit records"
    if logs is not None:
        matches += pii_matches(logs)
        scanned += " and the API log"
    if matches:
        raise StageFailed(f"PII scan: {len(matches)} Aadhaar or PAN matches in {scanned}")
    detail += f"; PII scan 0 matches in {scanned}"

    if ctx.features.injection_target and ctx.external_base_url and shutil.which("make"):
        env = {**os.environ, "PA_API_BASE_URL": ctx.external_base_url}
        # With a model key the injection set runs on the live model (decision 9); without one,
        # on the offline simulator, the CI fallback.
        target = "injection-live" if live_injection_available() else "injection"
        result = run(["make", "--no-print-directory", target], env=env, check=False)
        last = (result.stdout + result.stderr).strip().splitlines()[-1:] or [""]
        if result.returncode != 0:
            raise StageFailed(f"make {target} exited {result.returncode}: {last[0]}")
        detail += f"; make {target} passed ({last[0].strip()})"
    elif ctx.features.injection_target:
        detail += "; injection set not run here (needs make and an HTTP stack)"
    return detail


def live_injection_available() -> bool:
    """A model key is set and this tree has ``make injection-live``."""
    security_mk = Path("mk/security.mk")
    if not security_mk.exists() or not re.search(
        r"^injection-live\s*:", security_mk.read_text(encoding="utf-8"), re.MULTILINE
    ):
        return False
    try:
        from policy_advisor.settings import Settings

        return bool(Settings().configured_providers())
    except (ImportError, AttributeError):
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("OPENAI_API_KEY"))


# Stage 8 -------------------------------------------------------------------------------------


def latency_requests(
    corpus: Corpus, callers: Callers
) -> tuple[
    list[tuple[dict[str, Any], dict[str, str]]], list[tuple[str, dict[str, str], dict[str, str]]]
]:
    """Evaluate bodies (every corpus claim) and clauses queries (every policy term)."""
    evaluate = [
        (c["claim"], callers.advisor_for(c["claim"]["policy_id"]).headers)
        for c in corpus.claims.values()
    ]
    clauses = []
    for policy in corpus.policies.values():
        for term in policy["terms"]:
            on = str(date.fromisoformat(term["start"]) + timedelta(days=30))
            clauses.append(
                (
                    f"/policies/{policy['policy_id']}/clauses",
                    {"as_of": on},
                    callers.advisor_for(policy["policy_id"]).headers,
                )
            )
    return evaluate, clauses


def measure(
    client: httpx.Client, corpus: Corpus, callers: Callers, count: int, warmup: int = 10
) -> dict[str, dict[str, Any]]:
    """Sequential requests, one client, latency measured around each call (milliseconds)."""
    evaluate, clauses = latency_requests(corpus, callers)
    samples: dict[str, list[float]] = {"evaluate": [], "clauses": []}
    errors: dict[str, list[int]] = {"evaluate": [], "clauses": []}
    for i in range(warmup + count):
        body, headers = evaluate[i % len(evaluate)]
        started = time.perf_counter()
        response = client.post("/coverage/evaluate", json=body, headers=headers)
        elapsed = (time.perf_counter() - started) * 1000
        if i >= warmup:
            samples["evaluate"].append(elapsed)
            if response.status_code != 200:
                errors["evaluate"].append(response.status_code)
    for i in range(warmup + count):
        path, params, headers = clauses[(i * 7) % len(clauses)]
        started = time.perf_counter()
        response = client.get(path, params=params, headers=headers)
        elapsed = (time.perf_counter() - started) * 1000
        if i >= warmup:
            samples["clauses"].append(elapsed)
            if response.status_code != 200:
                errors["clauses"].append(response.status_code)
    return {
        name: {
            "requests": float(len(values)),
            "errors": float(len(errors[name])),
            "error_statuses": sorted(set(errors[name])),
            "p50_ms": round(percentile(values, 50), 1),
            "p95_ms": round(percentile(values, 95), 1),
            "p99_ms": round(percentile(values, 99), 1),
            "max_ms": round(max(values), 1),
            "mean_ms": round(sum(values) / len(values), 1),
            "budget_p95_ms": BUDGET_MS[name],
        }
        for name, values in samples.items()
    }


def stage_latency(ctx: Context) -> str:
    if ctx.latency_requests <= 0:
        raise StageSkipped("latency is measured only against a stack over HTTP")
    results = measure(ctx.client, ctx.corpus, ctx.callers, ctx.latency_requests)
    ctx.timings.update(results)
    over = [
        f"{name} p95 {r['p95_ms']} ms > {r['budget_p95_ms']:.0f} ms"
        for name, r in results.items()
        if r["p95_ms"] > r["budget_p95_ms"]
    ]
    failed = [
        f"{name} {r['errors']:.0f} errors (HTTP {', '.join(map(str, r['error_statuses']))})"
        for name, r in results.items()
        if r["errors"]
    ]
    summary = "; ".join(
        f"{name} p50 {r['p50_ms']} ms, p95 {r['p95_ms']} ms (budget {r['budget_p95_ms']:.0f})"
        for name, r in results.items()
    )
    if failed or over:
        raise StageFailed(", ".join(failed + over) + f". {summary}")
    return f"{ctx.latency_requests} requests each: {summary}"


STAGES: tuple[tuple[str, Callable[[Context], str]], ...] = (
    ("ingest", stage_ingest),
    ("resolve", stage_resolve),
    ("evaluate", stage_evaluate),
    ("advisor", stage_advisor),
    ("mcp client", stage_mcp),
    ("audit and replay", stage_audit),
    ("denials", stage_denials),
    ("latency", stage_latency),
)


def run_session(ctx: Context, echo: Callable[[str], None] = print) -> list[StageResult]:
    """Run every stage in order; a failing stage does not stop the ones after it."""
    results = []
    for number, (name, stage) in enumerate(STAGES, start=1):
        started = time.perf_counter()
        try:
            status, detail = "PASS", stage(ctx)
        except StageSkipped as skipped:
            status, detail = "SKIP", str(skipped)
        except StageFailed as failed:
            status, detail = "FAIL", str(failed)
        except (httpx.HTTPError, RuntimeError, KeyError, ValueError) as error:
            status, detail = "FAIL", f"{type(error).__name__}: {error}"
        seconds = time.perf_counter() - started
        results.append(StageResult(name, status, round(seconds, 2), detail))
        echo(f"[{number}/{len(STAGES)}] {name:<17}{status:<5}{seconds:6.1f}s  {detail}")
    return results


# --------------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------------


def choose_stack(args: argparse.Namespace) -> Stack:
    base_url = args.base_url or os.environ.get("PA_API_BASE_URL", "http://127.0.0.1:8000")
    if args.stack == "compose":
        return ComposeStack(project=args.project_name, keep=args.keep)
    if args.stack == "running":
        return Stack(base_url)
    if args.stack == "auto" and ready(base_url, timeout=1.0):
        return Stack(base_url)
    return LocalStack(port=args.port)


@contextmanager
def started(stack: Stack) -> Iterator[Stack]:
    stack.start()
    try:
        yield stack
    finally:
        stack.stop()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--stack", choices=["auto", "local", "compose", "running"], default="auto")
    parser.add_argument(
        "--compose",
        dest="stack",
        action="store_const",
        const="compose",
        help="same as --stack compose",
    )
    parser.add_argument("--base-url", help="for --stack running or auto (default PA_API_BASE_URL)")
    parser.add_argument("--port", type=int, help="port for --stack local (default: a free port)")
    parser.add_argument("--project-name", help="Compose project name (docker compose -p)")
    parser.add_argument("--keep", action="store_true", help="leave a Compose stack running")
    parser.add_argument(
        "--latency-requests",
        type=int,
        default=100,
        help="requests per endpoint in the latency stage (0 skips it)",
    )
    parser.add_argument("--output", type=Path, default=VAR / "e2e" / "result.json")
    args = parser.parse_args(argv)

    os.chdir(REPO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    stack = choose_stack(args)
    print(f"e2e: stack {stack.mode}, {stack.description}")
    began = time.perf_counter()
    try:
        with started(stack), httpx.Client(base_url=stack.base_url, timeout=30) as client:
            openapi = expect_status(client.get("/openapi.json"), 200)
            features = detect_features(openapi)
            print(f"e2e: {stack.base_url}; features present: {', '.join(features.names)}")
            ctx = Context(
                client=client,
                callers=Callers(),
                corpus=Corpus(),
                features=features,
                after_ingest=stack.after_ingest,
                logs=stack.logs,
                openapi=openapi,
                latency_requests=args.latency_requests,
                mcp_base_url=stack.base_url,
                external_base_url=stack.base_url,
            )
            results = run_session(ctx)
    except (RuntimeError, StageFailed, httpx.HTTPError, subprocess.TimeoutExpired) as error:
        print(f"e2e: FAIL, the stack did not start: {error}")
        logs = stack.logs()
        if logs:
            print("last lines of the API log:")
            print("\n".join(logs.strip().splitlines()[-20:]))
        return 1

    elapsed = time.perf_counter() - began
    counts = {s: sum(r.status == s for r in results) for s in ("PASS", "SKIP", "FAIL")}
    verdict = "PASS" if counts["FAIL"] == 0 else "FAIL"
    print(
        f"e2e: {verdict}, {counts['PASS']} passed, {counts['SKIP']} skipped, "
        f"{counts['FAIL']} failed in {elapsed:.1f} s"
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(
            {
                "verdict": verdict,
                "stack": stack.mode,
                "base_url": stack.base_url,
                "features": features.names,
                "seconds": round(elapsed, 1),
                "stages": [asdict(r) for r in results],
                "latency": ctx.timings,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
