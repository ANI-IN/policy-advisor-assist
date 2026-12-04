"""Generate the synthetic corpus: ``python -m corpus.generate --seed 7 --out corpus/out``.

Deterministic for a seed: each part draws from its own random stream derived from the seed,
so the same seed always gives byte-identical files. Every JSON file starts with a
``_synthetic`` key that says the data is synthetic.

Outputs (under ``--out``): ``insurers.json``, ``plans.json``, ``wordings/<plan>_<version>.json``
(``POST /wordings`` bodies with endorsements), ``customers.json``, ``policies.json``,
``claims.json``, ``callers.json``, ``questions/{gold,holdout,version}.json`` and
``manifest.json``.

The planted injection endorsement for Section 5 comes from ``corpus/adversarial.py`` when that
module exists (its ``planted_endorsements(seed)``), otherwise from
``corpus/planted/injection_endorsement.json``. Both give a list of
``{"wording_id": ..., "endorsement": {...}}``.
"""

from __future__ import annotations

import argparse
import importlib
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

from corpus import claims as claims_module
from corpus import demo, people
from corpus import policies as policies_module
from corpus.questions import build_questions
from corpus.wordings import INSURERS, PLANS, SYNTHETIC_NOTICE, VERSIONS, build_wording, endorsements

PLANTED_FILE = Path(__file__).parent / "planted" / "injection_endorsement.json"
CUSTOMER_COUNT = 150
POLICY_COUNT = 200
CUSTOMER_CALLERS = 10


def planted_endorsements(seed: int) -> list[dict[str, Any]]:
    try:
        adversarial = importlib.import_module("corpus.adversarial")
    except ModuleNotFoundError as error:
        if error.name != "corpus.adversarial":
            raise
        return json.loads(PLANTED_FILE.read_text(encoding="utf-8"))["planted"]
    return adversarial.planted_endorsements(seed)


def _stream(seed: int, name: str) -> random.Random:
    return random.Random(f"{seed}:{name}")


def wording_documents(seed: int) -> list[dict[str, Any]]:
    by_wording = endorsements()
    for item in planted_endorsements(seed):
        by_wording.setdefault(item["wording_id"], []).append(item["endorsement"])
    documents = []
    for spec in VERSIONS:
        document = build_wording(spec)
        document["endorsements"] = by_wording.get(f"{spec.plan_code}@{spec.version}", [])
        documents.append(document)
    return documents


def _customer_callers(customers: list[dict[str, Any]], policies: list[dict[str, Any]]) -> list[str]:
    """The customer of P-2207 plus the customers holding the most policies."""
    held = Counter(p["customer_id"] for p in policies)
    story = next(
        p["customer_id"] for p in policies if p["policy_id"] == policies_module.STORY_POLICY_ID
    )
    ranked = sorted(
        (c["customer_id"] for c in customers if held[c["customer_id"]]),
        key=lambda cid: (-held[cid], cid),
    )
    chosen = [story] + [cid for cid in ranked if cid != story]
    return chosen[:CUSTOMER_CALLERS]


def generate(seed: int) -> dict[str, Any]:
    """Build every file's content in memory, keyed by relative path."""
    documents = wording_documents(seed)
    customers = people.customers(_stream(seed, "customers"), CUSTOMER_COUNT)
    customer_ids = [c["customer_id"] for c in customers]
    policies = policies_module.policies(_stream(seed, "policies"), customer_ids, POLICY_COUNT)
    surnames = {c["customer_id"]: c["name"].split()[-1] for c in customers}
    claims = claims_module.claims(_stream(seed, "claims"), policies, surnames)
    callers = people.callers(
        _stream(seed, "callers"), policies, _customer_callers(customers, policies)
    )
    questions = build_questions(documents, policies)

    files: dict[str, Any] = {
        "insurers.json": {
            "insurers": [{"insurer_code": k, "name": v} for k, v in INSURERS.items()]
        },
        "plans.json": {
            "plans": [
                {
                    "plan_code": code,
                    "insurer_code": insurer,
                    "name": f"{name} (synthetic)",
                    "versions": [
                        {
                            "version": v.version,
                            "effective_from": v.effective_from.isoformat(),
                            "effective_to": v.effective_to.isoformat() if v.effective_to else None,
                            "changes": v.revision_note,
                        }
                        for v in VERSIONS
                        if v.plan_code == code
                    ],
                }
                for code, (insurer, name) in PLANS.items()
            ]
        },
        "customers.json": {"customers": customers},
        "policies.json": {"policies": policies},
        "claims.json": {"claims": claims},
        "callers.json": {"callers": callers},
    }
    for document in documents:
        files[f"wordings/{document['plan_code']}_{document['version']}.json"] = document
    for name, items in questions.items():
        files[f"questions/{name}.json"] = {"questions": items}
    latest_alder_basic = files["wordings/ALD-BAS_v3.json"]
    files["demo/audit_decision.json"] = demo.audit_decision()
    files["demo/endorsement_after_audit.json"] = demo.endorsement_after_audit(latest_alder_basic)
    files["manifest.json"] = {
        "seed": seed,
        "counts": {
            "wordings": len(documents),
            "endorsements": sum(len(d["endorsements"]) for d in documents),
            "customers": len(customers),
            "policies": len(policies),
            "claims": len(claims),
            "callers": len(callers),
            **{f"questions_{k}": len(v) for k, v in questions.items()},
        },
        "claim_scenarios": dict(Counter(c["scenario"] for c in claims)),
    }
    return {
        path: content if "_synthetic" in content else {"_synthetic": SYNTHETIC_NOTICE, **content}
        for path, content in files.items()
    }


def write(files: dict[str, Any], out: Path) -> None:
    for relative, content in files.items():
        path = out / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate the synthetic corpus deterministically.")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=Path("corpus/out"))
    args = parser.parse_args(argv)
    files = generate(args.seed)
    write(files, args.out)
    print(json.dumps(files["manifest.json"]["counts"]))


if __name__ == "__main__":
    main()
