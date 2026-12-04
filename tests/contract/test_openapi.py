"""The v1 contract: committed, current, and only ever extended (spec section 4, AC-CON)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from policy_advisor.api.openapi import CONTRACT_PATH, build_spec, render

SPEC = Path("specs/spec.md")
METHODS = ("get", "post", "put", "patch", "delete")


def _committed() -> dict[str, Any]:
    return yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))


@pytest.mark.spec("AC-CON-01")
def test_committed_contract_matches_the_code() -> None:
    assert CONTRACT_PATH.read_text(encoding="utf-8") == render(build_spec()), (
        "openapi/v1.yaml is out of date: run make contract-update and review the diff"
    )


@pytest.mark.spec("AC-CON-02")
def test_extensions_only_add_to_the_contract() -> None:
    v1 = _committed()
    full = build_spec(extensions=None)
    for path, item in v1["paths"].items():
        assert path in full["paths"], f"{path} was removed"
        for method in METHODS:
            if method in item:
                assert full["paths"][path].get(method) == item[method], f"{method} {path} changed"
    for name, schema in v1["components"]["schemas"].items():
        assert full["components"]["schemas"].get(name) == schema, f"schema {name} changed"


@pytest.mark.spec("AC-CON-03")
def test_every_endpoint_in_the_spec_is_in_the_contract() -> None:
    listed = re.findall(r"^\| `(GET|POST) (/[^`]*)` \|", SPEC.read_text(encoding="utf-8"), re.M)
    assert listed, "the spec's interface table lists no endpoints"
    paths = _committed()["paths"]
    for method, path in listed:
        assert method.lower() in paths.get(path, {}), f"{method} {path} is not in openapi/v1.yaml"


@pytest.mark.spec("AC-CON-04")
def test_every_post_documents_idempotency_and_every_error_is_a_problem() -> None:
    for path, item in _committed()["paths"].items():
        for method in METHODS:
            operation = item.get(method)
            if operation is None:
                continue
            if method == "post":
                names = [p["name"] for p in operation.get("parameters", [])]
                assert "Idempotency-Key" in names, f"POST {path}"
            for status, response in operation["responses"].items():
                if int(status) >= 400:
                    content = response.get("content", {})
                    assert list(content) == ["application/problem+json"], (
                        f"{method} {path} {status}"
                    )
