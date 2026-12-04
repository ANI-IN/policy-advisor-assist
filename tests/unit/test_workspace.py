"""scripts/workspace.py: the section folders parse, and a lab state is built as documented."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import workspace


def test_every_section_has_a_readme_and_a_state() -> None:
    sections = workspace.section_dirs()
    assert [s.name[:2] for s in sections] == ["01", "02", "03", "04", "05"]
    for section in sections:
        assert (section / "README.md").is_file(), section.name
        assert (section / "state.toml").is_file(), section.name


def test_every_demo_parses_and_its_files_exist() -> None:
    demos = []
    for section in workspace.section_dirs():
        for demo_file in sorted(section.glob("demos/*/demo.toml")):
            demo = workspace.load_demo(section, demo_file.parent.name)
            demos.append(demo.name)
            assert demo.commands, demo.name
            assert demo.expect.strip(), demo.name
            for entry in demo.files:
                assert (demo_file.parent / entry["source"]).is_file(), (demo.name, entry)
    assert len(demos) == 9


@pytest.mark.parametrize(
    ("text", "state"),
    [("start of 01", 1), ("end of 01", 2), ("start of 04", 4), ("end of 04", 5), ("finished", 6)],
)
def test_parse_base(text: str, state: int) -> None:
    assert workspace.parse_base(text) == state


def test_env_file_is_read_not_copied(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("# comment\nPA_X=1\nexport PA_Y='two'\n", encoding="utf-8")
    assert workspace.read_env_file(env) == {"PA_X": "1", "PA_Y": "two"}
    assert ".env" in workspace.SKIP_FILES


@pytest.mark.slow
def test_section_one_lab_starts_from_the_stubs(tmp_path: Path) -> None:
    dest = tmp_path / "01"
    workspace.materialise(1, dest)
    resolver = (dest / "src/policy_advisor/resolve/resolver.py").read_text(encoding="utf-8")
    assert "NotImplementedError" in resolver
    assert not (dest / "sections").exists()
    assert not (dest / ".env").exists()
    assert not (dest / "scripts/workspace.py").exists()
    assert not (dest / "src/policy_advisor/mcp_server.py").exists()  # arrives in section 2


def test_a_demo_that_could_not_start_does_not_exit_zero() -> None:
    """``make demo`` and the dry-run agree on the exit status of a step that could not start."""
    from policy_advisor.mcp import dryrun

    assert workspace.SETUP_ERROR == dryrun.SETUP_ERROR != 0
