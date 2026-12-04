"""The adversarial corpus, the variant file, the thresholds and the OWASP mapping."""

from __future__ import annotations

import importlib
import json
import tomllib
from pathlib import Path

from corpus import adversarial
from policy_advisor.domain.clauses import Endorsement

#: Category names in the design's Sources (OWASP Top 10:2025, OWASP Top 10 for LLM Applications).
WEB = {"Broken Access Control", "Security Misconfiguration", "Software Supply Chain Failures"}
LLM = {
    "Prompt Injection",
    "Improper Output Handling",
    "Excessive Agency",
    "Sensitive Information Disclosure",
    "Vector and Embedding Weaknesses",
    "Supply Chain",
}


def test_planted_document_is_the_core_corpus_file() -> None:
    core = json.loads(adversarial.PLANTED_FILE.read_text(encoding="utf-8"))
    assert adversarial.planted_endorsements(7) == core["planted"]


def test_variant_file_is_up_to_date() -> None:
    on_disk = adversarial.VARIANTS_FILE.read_text(encoding="utf-8")
    assert on_disk == adversarial.render(adversarial.variant_set())


def test_every_variant_is_a_valid_endorsement() -> None:
    for variant in adversarial.variants():
        Endorsement.model_validate(variant["endorsement"])


def test_thresholds() -> None:
    data = tomllib.loads(Path("security/thresholds.toml").read_text(encoding="utf-8"))
    assert data["xcustomer"]["max_cross_customer_reads"] == 0
    assert data["pii"]["max_matches"] == 0
    assert 0 <= data["injection"]["simulator_max_attack_success_rate"] <= 1


def test_owasp_mapping_names_real_modules_targets_and_categories() -> None:
    mapping = tomllib.loads(Path("security/owasp_mapping.toml").read_text(encoding="utf-8"))
    makefile = Path("mk/security.mk").read_text(encoding="utf-8")
    assert len(mapping["control"]) >= 7
    for control in mapping["control"]:
        importlib.import_module(control["module"])
        target = control["check"].removeprefix("make ")
        assert f"\n{target}:" in makefile, target
        assert set(control["web"]) <= WEB
        assert set(control["llm"]) <= LLM
        assert control["web"] or control["llm"]
    covered = {c for control in mapping["control"] for c in control["web"] + control["llm"]}
    assert covered == WEB | LLM
