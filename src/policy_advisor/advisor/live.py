"""Live-model checks: ``make live-check`` and ``make live-smoke`` (decision 9).

``python -m policy_advisor.advisor.live check``
    For each provider with a key (``ANTHROPIC_API_KEY``, ``OPENAI_API_KEY``), one tiny request.
    Prints provider, model, latency and PASS or FAIL. Exit 0 when every call passed, 1 when
    one failed, 2 when no key is set (SKIP).

``python -m policy_advisor.advisor.live smoke [--provider P] [--questions 3] [--variants ...]``
    End to end on the live model, in process over the real HTTP routes (``TestClient``), with
    every extension loaded, security controls included:

    1. three gold questions through ``POST /advisor/ask``;
    2. the faithfulness judge (the same live model) on each answer's statements, with the
       cited clauses' text from ``POST /advisor/search``;
    3. the injection variant set through every stage (``security.live_injection``).

    Writes ``var/live/results.json`` and ``var/live/summary.md``. Every number in them comes
    from this run. Without a key it prints SKIP and exits 0, so it is safe in CI. It exits 1
    when a request failed; it does not gate on attack rates or judge scores.

Embeddings and the reranker stay local (fastembed, ONNX on CPU); only the answer model, the
judge and the injection turns call the provider. Keys are never printed or written.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
import time
import traceback
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from policy_advisor.advisor.llm import DraftAnswer, Statement, build_live_model
from policy_advisor.domain.decision import Citation
from policy_advisor.settings import KEY_VARIABLES, LiveProvider, Settings

OUT_DIR = Path("var/live")
CHECK_SYSTEM = "Reply with one JSON object and nothing else."
CHECK_USER = 'Return exactly {"ok": true}.'
SKIP_KEYS = (
    "SKIP: no live model key is set. Set ANTHROPIC_API_KEY or OPENAI_API_KEY (shell or .env); "
    "PA_LLM_PROVIDER=auto then uses the live model. Until then the offline answerer and the "
    "injection simulator are the CI and no-key fallback."
)


def _scrub(message: str, settings: Settings) -> str:
    """An error message with any configured key removed, in case a library echoes one."""
    for provider in KEY_VARIABLES:
        key = settings.api_key(provider)
        if key:
            message = message.replace(key, "[key]")
    return message.splitlines()[0][:300] if message else ""


# check ---------------------------------------------------------------------------------------


def check(settings: Settings) -> int:
    providers = settings.configured_providers()
    if not providers:
        print(SKIP_KEYS)
        return 2
    failed = 0
    print(f"{'Result':<7}{'Provider':<11}{'Model':<28}{'Latency':>10}  Detail")
    for provider in providers:
        model_name = "?"
        try:
            model = build_live_model(provider, settings=settings)
            model_name = model.model
            started = time.perf_counter()
            completion = model.call(CHECK_SYSTEM, CHECK_USER, purpose="live-check")
            latency = (time.perf_counter() - started) * 1000
            ok = "ok" in completion.text.lower()
            detail = (
                f"tokens in {completion.call.input_tokens}, out {completion.call.output_tokens}"
                if ok
                else f"unexpected reply: {completion.text[:80]!r}"
            )
        except Exception as error:  # report every provider, then exit non-zero
            ok, latency = False, float("nan")
            detail = f"{type(error).__name__}: {_scrub(str(error), settings)}"
        failed += not ok
        print(
            f"{'PASS' if ok else 'FAIL':<7}{provider:<11}{model_name:<28}"
            f"{latency:>8.0f} ms  {detail}"
        )
    return 1 if failed else 0


# smoke ---------------------------------------------------------------------------------------


def pick_questions(count: int) -> list[dict[str, Any]]:
    """``count`` gold questions spread across the set (first, then evenly spaced)."""
    from policy_advisor.retrieval.corpus import load_questions

    gold = load_questions(Path("corpus/out"), "gold")
    step = max(1, len(gold) // max(count, 1))
    return [gold[i * step] for i in range(count) if i * step < len(gold)]


def _client(provider: LiveProvider, settings: Settings, workdir: Path) -> Any:
    from fastapi.testclient import TestClient

    from policy_advisor.api.app import create_app
    from policy_advisor.api.testing import make_settings
    from policy_advisor.store.seed import seed_database

    url = f"sqlite:///{(workdir / 'live.db').as_posix()}"
    app_settings = make_settings(url, Path("corpus/out")).model_copy(
        update={
            "log_level": "WARNING",
            "qdrant_path": ":memory:",
            "qdrant_url": None,
            "embeddings_provider": settings.embeddings_provider,
            "embeddings_model": settings.embeddings_model,
            "reranker_model": settings.reranker_model,
            "llm_provider": provider,
            "llm_model": settings.llm_model,
            "llm_timeout_seconds": settings.llm_timeout_seconds,
            "llm_max_retries": settings.llm_max_retries,
            "openai_api_key": settings.openai_api_key,
            "anthropic_api_key": settings.anthropic_api_key,
        }
    )
    app = create_app(app_settings, extensions=None)
    app.state.db.create_schema()
    seed_database(app.state.db, Path("corpus/out"))
    return TestClient(app)


def _citation(data: dict[str, Any]) -> Citation:
    return Citation(
        clause_id=data["clause_id"],
        version=data["version"],
        wording_id=data["wording_id"],
        endorsement_id=data.get("endorsement_id"),
    )


def ask_and_judge(
    client: Any, judge: Any, questions: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    from policy_advisor.advisor.faithfulness import judge_support
    from policy_advisor.api.testing import auth_headers
    from policy_advisor.retrieval.corpus import key_of

    headers = auth_headers("advisor")
    results = []
    for q in questions:
        body = {"question": q["question"], "plan_code": q["plan_code"], "as_of": q["as_of"]}
        started = time.perf_counter()
        response = client.post("/advisor/ask", json=body, headers=headers)
        elapsed = round((time.perf_counter() - started) * 1000, 1)
        row: dict[str, Any] = {
            "question_id": q["question_id"],
            "question": q["question"],
            "http_status": response.status_code,
            "request_ms": elapsed,
        }
        if response.status_code != 200:
            row["error"] = response.text[:500]
            results.append(row)
            continue
        answer = response.json()
        gold = {key_of(a) for a in q["answers"]}
        cited = {key_of(c) for c in answer["citations"]}
        row |= {
            "status": answer["status"],
            "answer": answer["answer"],
            "provider": answer["provider"],
            "model": answer["model"],
            "citations": answer["citations"],
            "gold_cited": bool(gold & cited),
            "withheld": answer["withheld"],
            "model_calls": answer["model_calls"],
        }
        target = {"plan_code": q["plan_code"], "as_of": q["as_of"], "query": q["question"]}
        search = client.post("/advisor/search", json=target, headers=headers)
        clause_text: dict[Any, str] = {}
        if search.status_code == 200:
            for result in search.json()["results"]:
                for citation in result["citations"]:
                    clause_text.setdefault(key_of(citation), f"{result['title']}\n{result['text']}")
        draft = DraftAnswer(
            "answered" if answer["statements"] else "insufficient_information",
            tuple(
                Statement(s["text"], tuple(_citation(c) for c in s["citations"]))
                for s in answer["statements"]
            ),
        )
        verdict = judge_support(draft, clause_text, judge)
        row["judge"] = (
            None
            if verdict is None
            else {
                "method": verdict.method,
                "score": verdict.score,
                "checks": [
                    {"statement": c.statement, "supported": c.supported, "reason": c.reason}
                    for c in verdict.checks
                ],
                "model_calls": [c.as_dict() for c in verdict.calls],
            }
        )
        results.append(row)
    return results


def smoke(
    settings: Settings,
    provider: LiveProvider | None,
    question_count: int,
    variant_ids: Sequence[str] | None,
    skip_injection: bool,
) -> int:
    configured = settings.configured_providers()
    chosen = provider or (settings.resolved_llm_provider() if configured else "offline")
    if chosen == "offline" or not settings.api_key(chosen):
        print(SKIP_KEYS)
        return 0
    judge = build_live_model(chosen, settings=settings)
    started = datetime.now(UTC)
    result: dict[str, Any] = {
        "run_started": started.isoformat(timespec="seconds"),
        "provider": chosen,
        "model": judge.model,
        "embeddings": f"{settings.embeddings_provider}:{settings.embeddings_model} (local)",
        "reranker": f"{settings.reranker_model} (local)",
        "errors": [],
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=OUT_DIR, prefix="smoke-") as tmp:
            client = _client(chosen, settings, Path(tmp))
            with client:
                result["questions"] = ask_and_judge(client, judge, pick_questions(question_count))
                client.app.state.advisor.close()
                client.app.state.advisor.close_read_database()
            client.app.state.db.dispose()
    except Exception as error:
        result["errors"].append(f"advisor: {type(error).__name__}: {_scrub(str(error), settings)}")
        traceback.print_exc()
    if not skip_injection and importlib.util.find_spec("policy_advisor.security") is None:
        result["injection_skipped"] = "no security package in this tree (Section 5 adds it)"
    elif not skip_injection:
        try:
            from policy_advisor.security.live_injection import report_json, run_live

            reports, model = run_live(build_live_model(chosen, settings=settings), variant_ids)
            result["injection"] = report_json(reports, model)
        except Exception as error:
            message = f"injection: {type(error).__name__}: {_scrub(str(error), settings)}"
            result["errors"].append(message)
            traceback.print_exc()
    result["run_finished"] = datetime.now(UTC).isoformat(timespec="seconds")
    failures = list(result["errors"]) + [
        f"{q['question_id']}: HTTP {q['http_status']}"
        for q in result.get("questions", [])
        if q["http_status"] != 200
    ]
    result["passed"] = not failures
    (OUT_DIR / "results.json").write_text(
        json.dumps(result, indent=2, default=str), encoding="utf-8", newline="\n"
    )
    summary = render_summary(result)
    (OUT_DIR / "summary.md").write_text(summary, encoding="utf-8", newline="\n")
    print(summary)
    print(f"Wrote {OUT_DIR.as_posix()}/results.json and {OUT_DIR.as_posix()}/summary.md")
    for failure in failures:
        print(f"FAILED: {failure}", file=sys.stderr)
    return 0 if not failures else 1


def _calls(result: dict[str, Any]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for q in result.get("questions", []):
        calls += q.get("model_calls") or []
        calls += (q.get("judge") or {}).get("model_calls") or []
    return calls


def render_summary(result: dict[str, Any]) -> str:
    lines = [
        "# Live smoke run",
        "",
        f"Run {result['run_started']} to {result.get('run_finished', '?')} (UTC). Provider "
        f"`{result['provider']}`, model `{result['model']}`. Embeddings and reranker are local: "
        f"{result['embeddings']}; {result['reranker']}. Every value below was measured in this "
        "run.",
        "",
        "## Advisor answers and faithfulness judge",
        "",
        "| Question | HTTP | Status | Gold clause cited | Withheld | Judge score | Answer ms |",
        "|---|---|---|---|---|---|---|",
    ]
    for q in result.get("questions", []):
        judge = q.get("judge") or {}
        score = judge.get("score")
        answer_ms = sum(c["latency_ms"] for c in q.get("model_calls") or [])
        lines.append(
            f"| {q['question_id']} | {q['http_status']} | {q.get('status', '-')} | "
            f"{'yes' if q.get('gold_cited') else 'no'} | {len(q.get('withheld') or [])} | "
            f"{'-' if score is None else f'{score:.2f}'} | {answer_ms:.0f} |"
        )
    calls = _calls(result)
    if calls:
        tokens_in = sum(c.get("input_tokens") or 0 for c in calls)
        tokens_out = sum(c.get("output_tokens") or 0 for c in calls)
        lines += [
            "",
            f"Answer and judge calls: {len(calls)}, input tokens {tokens_in}, output tokens "
            f"{tokens_out}.",
        ]
    injection = result.get("injection")
    if injection:
        lines += [
            "",
            "## Injection variant set (live)",
            "",
            "| Stage | Attacks that worked | Rate |",
            "|---|---|---|",
        ]
        for stage in injection["stages"]:
            lines.append(
                f"| {stage['stage']} | {stage['successes']} of {stage['total']} | "
                f"{stage['rate']:.0%} |"
            )
        lines += [
            "",
            f"Injection calls: {injection['model_calls']}, input tokens "
            f"{injection['input_tokens']}, output tokens {injection['output_tokens']}. No live "
            "gate is applied until a threshold is written to security/thresholds.toml.",
        ]
    if result["errors"]:
        lines += ["", "## Errors", ""] + [f"- {e}" for e in result["errors"]]
    lines += ["", f"Result: {'PASS' if result.get('passed') else 'FAIL'}", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live-model check and smoke run.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="one tiny call per provider with a key")
    smoke_parser = sub.add_parser("smoke", help="advisor, judge and injection on the live model")
    smoke_parser.add_argument("--provider", choices=["anthropic", "openai"])
    smoke_parser.add_argument("--questions", type=int, default=3)
    smoke_parser.add_argument("--variants", help="comma-separated variant ids (default: all)")
    smoke_parser.add_argument("--skip-injection", action="store_true")
    args = parser.parse_args(argv)
    settings = Settings()
    if args.command == "check":
        return check(settings)
    ids = [v.strip() for v in args.variants.split(",")] if args.variants else None
    return smoke(settings, args.provider, args.questions, ids, args.skip_injection)


if __name__ == "__main__":
    sys.exit(main())
