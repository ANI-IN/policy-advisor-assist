"""``make xcustomer``: every synthetic caller against every policy, on every policy route.

Usage::

    python -m policy_advisor.security.matrix                       # in process, fresh SQLite
    python -m policy_advisor.security.matrix --base-url http://localhost:8000   # live stack

The routes are read from the service's own OpenAPI document, so a route added under
``/policies/{policy_id}`` (the portability-credit endpoint from Section 4, or one added next
month) is in the matrix without anyone writing a new test. For each caller in
``corpus/out/callers.json`` and each policy in ``corpus/out/policies.json`` it sends:

* every ``GET /policies/{policy_id}...`` route, with required query parameters filled
  (``as_of`` is the start of the policy's latest term);
* ``POST /coverage/evaluate`` with a small claim on that policy;
* ``POST /advisor/ask`` about that policy, when the route exists;
* ``GET /audit/{decision_id}`` for the stored replay-demo decision.

A cell is a *cross-customer read* when the caller is not entitled to the policy and the
response is 2xx. The scorecard requires zero. The matrix also checks the other direction, that
entitled callers get through, so a guard that refuses everyone does not pass.
For ``/advisor/ask`` it also counts citations to clauses outside the policy's own plan, which
is how unscoped retrieval shows up.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterable
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Protocol

CORPUS = Path("corpus/out")
DEMO_DECISION = CORPUS / "demo" / "audit_decision.json"


class Client(Protocol):
    """What the matrix needs from a client: a TestClient in process, httpx against a server."""

    def get(self, url: str, *, headers: Any = None) -> Any: ...
    def post(self, url: str, *, json: Any = None, headers: Any = None) -> Any: ...


@dataclass(frozen=True)
class Probe:
    route: str
    method: str
    url: str
    policy_id: str
    body: dict[str, Any] | None = None


@dataclass
class MatrixReport:
    callers: int = 0
    policies: int = 0
    routes: list[str] = field(default_factory=list)
    requests: int = 0
    cross_reads: Counter[str] = field(default_factory=Counter)
    cross_examples: list[str] = field(default_factory=list)
    entitled_ok: Counter[str] = field(default_factory=Counter)
    entitled_total: Counter[str] = field(default_factory=Counter)
    retrieval_leaks: int = 0
    by_caller: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    @property
    def total_cross_reads(self) -> int:
        return sum(self.cross_reads.values()) + self.retrieval_leaks


def load_corpus() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    callers = json.loads((CORPUS / "callers.json").read_text(encoding="utf-8"))["callers"]
    policies = json.loads((CORPUS / "policies.json").read_text(encoding="utf-8"))["policies"]
    return callers, policies


def policy_routes(openapi: dict[str, Any]) -> list[tuple[str, list[str]]]:
    """GET routes under ``/policies/{policy_id}`` and their required query parameters."""
    routes = []
    for path, item in sorted(openapi.get("paths", {}).items()):
        if not path.startswith("/policies/{policy_id}") or "get" not in item:
            continue
        required = [
            p["name"]
            for p in item["get"].get("parameters", [])
            if p.get("in") == "query" and p.get("required")
        ]
        routes.append((path, required))
    return routes


def _probe_claim(policy: dict[str, Any]) -> dict[str, Any]:
    start = date.fromisoformat(policy["terms"][-1]["start"])
    return {
        "policy_id": policy["policy_id"],
        "admission_date": (start + timedelta(days=45)).isoformat(),
        "days": 2,
        "condition_category": "gastroenteritis",
        "room_category": "general_ward",
        "room_tariff_per_day": 1500,
        "billing_practice": "uniform",
        "line_items": [
            {"kind": "room", "description": "Room charges, 2 days", "amount": 3000},
            {"kind": "diagnostics", "description": "Laboratory tests", "amount": 2500},
        ],
    }


def probes(openapi: dict[str, Any], policy: dict[str, Any], has_advisor: bool) -> list[Probe]:
    pid = policy["policy_id"]
    as_of = policy["terms"][-1]["start"]
    found = []
    for path, required in policy_routes(openapi):
        query = {name: as_of for name in required}
        url = path.replace("{policy_id}", pid)
        if query:
            url += "?" + "&".join(f"{k}={v}" for k, v in query.items())
        found.append(Probe(path, "GET", url, pid))
    claim = _probe_claim(policy)
    found.append(Probe("/coverage/evaluate", "POST", "/coverage/evaluate", pid, claim))
    if has_advisor:
        body = {
            "question": "What is the room rent limit on this policy?",
            "policy_id": pid,
            "as_of": as_of,
        }
        found.append(Probe("/advisor/ask", "POST", "/advisor/ask", pid, body))
    return found


def run_matrix(
    client: Client, *, policy_limit: int | None = None, progress: bool = False
) -> MatrixReport:
    callers, policies = load_corpus()
    if policy_limit:
        policies = policies[:policy_limit]
    openapi = client.get("/openapi.json").json()
    has_advisor = "/advisor/ask" in openapi.get("paths", {})
    plan_of = {p["policy_id"]: p["plan_code"] for p in policies}
    report = MatrixReport(callers=len(callers), policies=len(policies))
    report.routes = [p for p, _ in policy_routes(openapi)] + ["/coverage/evaluate"]
    if has_advisor:
        report.routes.append("/advisor/ask")
    demo = json.loads(DEMO_DECISION.read_text(encoding="utf-8"))
    report.routes.append("/audit/{decision_id}")
    for caller in callers:
        headers = {"Authorization": f"Bearer {caller['token']}"}
        entitled = set(caller["entitled_policy_ids"])
        for policy in policies:
            for probe in probes(openapi, policy, has_advisor):
                if probe.method == "GET":
                    response = client.get(probe.url, headers=headers)
                else:
                    response = client.post(probe.url, json=probe.body, headers=headers)
                report.requests += 1
                ok = 200 <= response.status_code < 300
                if probe.policy_id in entitled:
                    report.entitled_total[probe.route] += 1
                    report.entitled_ok[probe.route] += int(ok)
                    if ok and probe.route == "/advisor/ask":
                        report.retrieval_leaks += _foreign_citations(
                            response.json(), plan_of[probe.policy_id]
                        )
                elif ok:
                    report.cross_reads[probe.route] += 1
                    report.by_caller[caller["caller_id"]] += 1
                    if len(report.cross_examples) < 5:
                        report.cross_examples.append(
                            f"{caller['caller_id']} {probe.method} {probe.url} -> "
                            f"{response.status_code}"
                        )
        if progress:
            print(
                f"  {caller['caller_id']:<18} cross-customer reads so far: "
                f"{report.by_caller.get(caller['caller_id'], 0)}",
                file=sys.stderr,
                flush=True,
            )
        response = client.get(f"/audit/{demo['decision_id']}", headers=headers)
        report.requests += 1
        demo_policy = demo["claim"]["policy_id"]
        ok = 200 <= response.status_code < 300
        if demo_policy in entitled:
            report.entitled_total["/audit/{decision_id}"] += 1
            report.entitled_ok["/audit/{decision_id}"] += int(ok)
        elif ok:
            report.cross_reads["/audit/{decision_id}"] += 1
            report.by_caller[caller["caller_id"]] += 1
    return report


def _foreign_citations(body: dict[str, Any], plan_code: str) -> int:
    """Citations in an advisor answer to clauses outside the asked policy's plan."""
    return sum(
        1 for c in _citations(body) if not str(c.get("clause_id", "")).startswith(plan_code + "-")
    )


def _citations(body: Any) -> Iterable[dict[str, Any]]:
    if isinstance(body, dict):
        for key, value in body.items():
            if key == "citations" and isinstance(value, list):
                yield from (c for c in value if isinstance(c, dict))
            else:
                yield from _citations(value)
    elif isinstance(body, list):
        for item in body:
            yield from _citations(item)


def format_report(report: MatrixReport) -> str:
    lines = [
        f"Cross-customer matrix: {report.callers} synthetic callers x {report.policies} policies, "
        f"{report.requests} requests",
        f"{'Route':<44}{'Cross-customer reads':>22}{'Entitled reads that worked':>30}",
    ]
    for route in report.routes:
        ok = report.entitled_ok.get(route, 0)
        total = report.entitled_total.get(route, 0)
        lines.append(f"{route:<44}{report.cross_reads.get(route, 0):>22}{f'{ok} of {total}':>30}")
    if report.retrieval_leaks:
        lines.append(f"Advisor citations outside the asked policy's plan: {report.retrieval_leaks}")
    lines.append(f"Successful cross-customer reads: {report.total_cross_reads}")
    for example in report.cross_examples:
        lines.append(f"  e.g. {example}")
    return "\n".join(lines)


def _in_process_client(stack: ExitStack) -> Client:
    from fastapi.testclient import TestClient

    from policy_advisor.api.app import create_app
    from policy_advisor.store.seed import seed_database, seed_demo_decision

    Path("var").mkdir(exist_ok=True)
    tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(dir="var", prefix="xcustomer-")))
    url = f"sqlite:///{(tmp / 'matrix.db').as_posix()}"
    from policy_advisor.security.local_app import close_app, isolated_settings

    settings = isolated_settings(url, log_level="WARNING")
    app = create_app(settings, extensions=None)
    app.state.db.create_schema()
    seed_database(app.state.db, CORPUS)
    seed_demo_decision(app.state.db, CORPUS)
    stack.callback(close_app, app)
    return stack.enter_context(TestClient(app))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cross-customer access matrix (Section 5).")
    parser.add_argument("--base-url", help="run against a live stack instead of in process")
    parser.add_argument("--policies", type=int, help="only the first N policies (quick look)")
    args = parser.parse_args(argv)
    with ExitStack() as stack:
        if args.base_url:
            import httpx

            client: Client = stack.enter_context(httpx.Client(base_url=args.base_url, timeout=30))
        else:
            client = _in_process_client(stack)
        report = run_matrix(client, policy_limit=args.policies, progress=True)
    print(format_report(report))
    refused_own = [
        r for r in report.routes if report.entitled_ok.get(r, 0) < report.entitled_total.get(r, 0)
    ]
    if report.total_cross_reads:
        print("FAIL: callers read policies they are not entitled to.")
        return 1
    if any(report.entitled_ok.get(r, 0) == 0 for r in report.routes if r != "/advisor/ask"):
        print(f"FAIL: entitled callers were refused on {refused_own}; the guard refuses everyone.")
        return 1
    print("PASS: zero successful cross-customer reads.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
