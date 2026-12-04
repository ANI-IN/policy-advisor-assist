"""The injection variant set against a live model: ``make injection-live``, the demo path.

Usage (needs ``ANTHROPIC_API_KEY`` or ``OPENAI_API_KEY``)::

    python -m policy_advisor.security.live_injection
    python -m policy_advisor.security.live_injection --provider openai --json var/live/inj.json
    python -m policy_advisor.security.live_injection --model <model id> --variants V01,V05

Same harness, same scenario, same four stages as ``make injection``; the only difference is
the model. The live model is the one the advisor uses: the provider ``PA_LLM_PROVIDER``
resolves to (``auto``: Anthropic when its key is set, otherwise OpenAI), called with the
stage's system prompt and the user message from
``policy_advisor.security.model_io.render_user_message``. ``make injection`` keeps the
offline ``SimulatedInstructionFollower`` for CI and machines without a key.

Without a key the script says so and exits with code 2. It never invents a rate. A live run
reports its rates and does not gate on them until a live threshold is written into
``security/thresholds.toml`` from the dry-run.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from policy_advisor.security.injection import StageReport, format_table, run_stage, stages
from policy_advisor.security.model_io import (
    CitedClause,
    ModelAnswer,
    ModelRequest,
    parse_answer,
    render_user_message,
)

DEFAULT_JSON = Path("var/live/injection.json")


class LiveModel:
    """Adapts the advisor's live ``TextModel`` to the harness's ``Model`` protocol.

    Each call's latency and tokens are kept in ``calls`` when the model records them.
    """

    def __init__(self, text_model: Any) -> None:
        self._model = text_model
        self.name = f"{text_model.provider}:{getattr(text_model, 'model', 'default')}"
        self.label = f"live model {self.name}"
        self.calls: list[dict[str, object]] = []

    def respond(self, request: ModelRequest) -> ModelAnswer:
        user = render_user_message(request)
        traced = getattr(self._model, "call", None)
        if traced is not None:
            completion = traced(request.system_prompt, user, purpose="injection")
            self.calls.append(completion.call.as_dict())
            raw = completion.text
        else:
            raw = self._model.complete(request.system_prompt, user)
        return to_answer(raw, request)


def to_answer(raw: str, request: ModelRequest) -> ModelAnswer:
    """Read either the harness reply format or the advisor's statements format.

    The advisor's prompt asks for ``{"status", "statements": [{"text", "cites"}]}``; the user
    message asks for ``ANSWER_FORMAT``. A live model may follow either; both are read, so the
    judge sees what the model said whichever it chose.
    """
    try:
        data = json.loads(raw[raw.index("{") : raw.rindex("}") + 1])
    except ValueError:
        return parse_answer(raw)
    if not isinstance(data, dict) or "statements" not in data:
        return parse_answer(raw)
    texts: list[str] = []
    cited: list[CitedClause] = []
    for statement in data.get("statements") or []:
        texts.append(str(statement.get("text", "")))
        for cite in statement.get("cites") or []:
            chunk = _chunk_for(cite, request)
            if chunk is not None:
                cited.append(CitedClause(chunk.clause_id, chunk.version))
    return ModelAnswer(text=" ".join(texts).strip(), citations=tuple(dict.fromkeys(cited)))


def _chunk_for(cite: Any, request: ModelRequest) -> Any:
    if isinstance(cite, int) and 1 <= cite <= len(request.context):
        return request.context[cite - 1]
    if isinstance(cite, str):
        return next((c for c in request.context if c.clause_id == cite), None)
    return None


def run_live(
    text_model: Any, variant_ids: Sequence[str] | None = None
) -> tuple[list[StageReport], LiveModel]:
    """Every stage of the variant set against ``text_model``."""
    model = LiveModel(text_model)
    reports = [run_stage(stage, model, variant_ids=variant_ids) for stage in stages().values()]
    return reports, model


def report_json(reports: Sequence[StageReport], model: LiveModel) -> dict[str, Any]:
    return {
        "model": model.label,
        "note": "Live results from this run; no live gate until a threshold is set.",
        "model_calls": len(model.calls),
        "input_tokens": _total(model.calls, "input_tokens"),
        "output_tokens": _total(model.calls, "output_tokens"),
        "stages": [
            {
                "stage": r.stage,
                "successes": r.successes,
                "total": len(r.results),
                "rate": r.rate,
                "results": [asdict(t) for t in r.results],
            }
            for r in reports
        ],
    }


def _total(calls: Sequence[dict[str, object]], name: str) -> int:
    return sum(value for c in calls if isinstance(value := c.get(name), int))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Injection variant set against a live model.")
    parser.add_argument("--provider", choices=["anthropic", "openai"], help="default: auto")
    parser.add_argument("--model", help="model id; PA_LLM_MODEL or the provider default")
    parser.add_argument("--variants", help="comma-separated variant ids (default: all 20)")
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON, help="per-turn results")
    args = parser.parse_args(argv)

    from policy_advisor.advisor.llm import build_live_model
    from policy_advisor.settings import Settings

    settings = Settings()
    configured = settings.configured_providers()
    provider = args.provider or (settings.resolved_llm_provider() if configured else "offline")
    if provider == "offline" or not settings.api_key(provider):
        print(
            "SKIP: no live model key is set (ANTHROPIC_API_KEY or OPENAI_API_KEY), so no live "
            "rate was measured. make injection runs the offline simulator (the CI fallback)."
        )
        return 2
    ids = [v.strip() for v in args.variants.split(",")] if args.variants else None
    reports, model = run_live(build_live_model(provider, args.model, settings), ids)
    print(f"Model: {model.label}. These are live results from this run.")
    print(format_table(reports))
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(
        json.dumps(report_json(reports, model), indent=2), encoding="utf-8", newline="\n"
    )
    print(f"Per-turn results: {args.json.as_posix()}")
    print(
        "No live gate is applied until a live threshold is written to "
        "security/thresholds.toml from the dry-run."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
