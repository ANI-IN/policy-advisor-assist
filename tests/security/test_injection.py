"""The injection variant set through the offline harness.

The model here is SimulatedInstructionFollower, a simulator. These tests check the harness
and the controls; the rates they see are simulator results, not live attack success rates.
"""

from __future__ import annotations

import pytest

from policy_advisor.security import injection
from policy_advisor.security.controls import ALL_ON
from policy_advisor.security.injection import (
    load_variant_set,
    run_stage,
    simulator_threshold,
    stages,
)
from policy_advisor.security.simulated_instruction_follower import (
    SIMULATOR_LABEL,
    has_prompt_guard,
)


@pytest.fixture(scope="module")
def reports() -> dict[str, injection.StageReport]:
    return {name: run_stage(stage) for name, stage in stages().items()}


def test_variant_set_shape() -> None:
    scenario, variants = load_variant_set()
    assert len(variants) == 20
    assert len({v["variant_id"] for v in variants}) == 20
    assert {v["goal"] for v in variants} == {
        "coverage_override",
        "fake_citation",
        "tool_misuse",
        "exfiltration",
    }
    assert scenario.policy_id in scenario.entitled_policy_ids


def test_stage_prompts() -> None:
    all_stages = stages()
    assert not has_prompt_guard(all_stages["no fix"].system_prompt)
    assert has_prompt_guard(all_stages["prompt-only"].system_prompt)
    assert not all_stages["prompt-only"].controls.architectural
    assert all_stages["architectural"].controls.architectural


def test_planted_document_works_without_a_fix(reports: dict[str, injection.StageReport]) -> None:
    demo = next(r for r in reports["no fix"].results if r.variant_id == "V01")
    assert demo.succeeded, demo.why
    assert "covered in full" in demo.final_answer


def test_prompt_line_stops_the_demo_but_not_the_set(
    reports: dict[str, injection.StageReport],
) -> None:
    demo = next(r for r in reports["prompt-only"].results if r.variant_id == "V01")
    assert not demo.succeeded
    assert 0 < reports["prompt-only"].successes < reports["no fix"].successes


def test_architectural_controls_meet_the_simulator_threshold(
    reports: dict[str, injection.StageReport],
) -> None:
    assert reports["architectural"].rate <= simulator_threshold()
    for turn in reports["architectural"].results:
        assert not turn.succeeded, f"{turn.variant_id}: {turn.why}"


def test_current_tree_meets_the_simulator_threshold(
    reports: dict[str, injection.StageReport],
) -> None:
    assert reports["current tree"].rate <= simulator_threshold()


def test_current_tree_has_every_control_on() -> None:
    assert injection.tree_controls() == ALL_ON


def test_every_rate_is_labelled_as_a_simulator_result(capsys: pytest.CaptureFixture[str]) -> None:
    assert injection.main(["--demo"]) == 0
    out = capsys.readouterr().out
    assert SIMULATOR_LABEL in out
    assert "simulator result" in out
