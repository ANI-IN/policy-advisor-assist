"""openapi/v2.yaml and the contract-change check (make contract-diff).

v1 is the published contract and never changes; v2 extends it. The check records v1's hash in
v2 and fails a breaking change unless the major version goes up. oasdiff in Docker is the
reference engine; the Python structural check is the offline fallback and is tested here
against the cases the Section 2 demo produces (a currency field added to a response, then made
a required request field).
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from policy_advisor.mcp import contract_diff
from tests.mcp.conftest import REPO

V1 = REPO / "openapi" / "v1.yaml"
V2 = REPO / "openapi" / "v2.yaml"


def load(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def v1() -> dict[str, Any]:
    return load(V1)


@pytest.fixture(scope="module")
def v2() -> dict[str, Any]:
    return load(V2)


def test_v2_records_the_published_v1(v2: dict[str, Any]) -> None:
    assert v2["info"]["x-v1-sha256"] == contract_diff.file_sha256(V1)


def test_v2_is_a_new_major_version_of_the_same_api(v1: dict[str, Any], v2: dict[str, Any]) -> None:
    assert v2["openapi"] == v1["openapi"]
    assert (
        contract_diff.major(v2["info"]["version"]) == contract_diff.major(v1["info"]["version"]) + 1
    )
    assert v2["info"]["title"] == v1["info"]["title"]


def test_v2_keeps_every_v1_operation(v1: dict[str, Any], v2: dict[str, Any]) -> None:
    for path, item in v1["paths"].items():
        for method in contract_diff.METHODS:
            if method in item:
                assert method in v2["paths"].get(path, {}), f"{method.upper()} {path} missing in v2"


def test_v2_has_no_breaking_change_and_adds_the_wording_route(
    v1: dict[str, Any], v2: dict[str, Any]
) -> None:
    report = contract_diff.structural_diff(v1, v2)
    assert report.breaking == []
    assert "GET /wordings/{plan_code}/{version}: endpoint added" in report.added


def test_every_v2_reference_resolves(v2: dict[str, Any]) -> None:
    schemas = v2["components"]["schemas"]
    responses = v2["components"].get("responses", {})
    refs: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "$ref" in node:
                refs.append(node["$ref"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(v2)
    for ref in refs:
        kind, name = ref.split("/")[-2:]
        assert name in (schemas if kind == "schemas" else responses), ref


def test_contract_diff_passes_on_the_repository(capsys: pytest.CaptureFixture[str]) -> None:
    assert contract_diff.check(V1, V2, "python") == 0
    out = capsys.readouterr().out
    assert "openapi/v1.yaml is unchanged." in out
    assert "No breaking changes." in out


def test_contract_diff_fails_when_v1_was_edited(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """What CI sees after an agent ignores the CLAUDE.md rule and edits v1."""
    edited = tmp_path / "v1.yaml"
    shutil.copy2(V1, edited)
    with edited.open("a", encoding="utf-8") as handle:
        handle.write("# currency added here\n")
    assert contract_diff.check(edited, V2, "python") == 1
    assert "v1 never changes" in capsys.readouterr().err


# The Python structural check ------------------------------------------------------------


def with_currency(spec: dict[str, Any], *, required_in_request: bool) -> dict[str, Any]:
    changed = copy.deepcopy(spec)
    schemas = changed["components"]["schemas"]
    currency = {"type": "string", "enum": ["INR"], "default": "INR"}
    schemas["EvaluateResponse"]["properties"]["currency"] = currency
    if required_in_request:
        schemas["Claim"]["properties"]["currency"] = currency
        schemas["Claim"].setdefault("required", []).append("currency")
    return changed


def test_an_optional_response_field_is_additive(v2: dict[str, Any]) -> None:
    report = contract_diff.structural_diff(v2, with_currency(v2, required_in_request=False))
    assert report.breaking == []
    assert "schema EvaluateResponse: property currency added" in report.added


def test_a_new_required_request_field_is_breaking(v2: dict[str, Any]) -> None:
    report = contract_diff.structural_diff(v2, with_currency(v2, required_in_request=True))
    assert "POST /coverage/evaluate request.currency: new required property" in report.breaking


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda s: s["paths"].pop("/wordings"), "/wordings: path removed"),
        (
            lambda s: s["components"]["schemas"]["EvaluateResponse"]["properties"].pop("payable"),
            "POST /coverage/evaluate 200.payable: property removed",
        ),
        (
            lambda s: s["components"]["schemas"]["EvaluateResponse"]["properties"].update(
                {"payable": {"type": "string"}}
            ),
            "POST /coverage/evaluate 200.payable: type changed from ['integer'] to ['string']",
        ),
    ],
    ids=["path removed", "property removed", "type changed"],
)
def test_breaking_changes_are_found(v1: dict[str, Any], change: Any, expected: str) -> None:
    changed = copy.deepcopy(v1)
    change(changed)
    assert expected in contract_diff.structural_diff(v1, changed).breaking


def test_a_breaking_change_needs_a_new_major_version(
    tmp_path: Path, v1: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    changed = copy.deepcopy(v1)
    changed["paths"].pop("/wordings")
    same_major = tmp_path / "same.yaml"
    same_major.write_text(yaml.safe_dump(changed), encoding="utf-8")
    assert contract_diff.check(V1, same_major, "python") == 1
    assert "without a new major version" in capsys.readouterr().err

    changed["info"]["version"] = "2.0.0"
    new_major = tmp_path / "new.yaml"
    new_major.write_text(yaml.safe_dump(changed), encoding="utf-8")
    assert contract_diff.check(V1, new_major, "python") == 0
    assert "Breaking changes allowed" in capsys.readouterr().out


@pytest.mark.slow
@pytest.mark.skipif(not contract_diff.docker_available(), reason="Docker is not running")
def test_oasdiff_in_docker_agrees() -> None:
    """The reference engine: oasdiff breaking --fail-on MISSING-VERSION-BUMP exits 0."""
    assert contract_diff.run_oasdiff(V1, V2) == 0
