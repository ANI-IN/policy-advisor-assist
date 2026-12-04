"""``python -m policy_advisor.store.seed`` in every lab workspace, including the stubbed start."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from policy_advisor.store import seed
from policy_advisor.store.db import Database

CORPUS = Path("corpus/out")


def test_seed_skips_the_demo_decision_while_the_resolver_is_a_stub(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 1 lab: the corpus loads and the demo decision is skipped with one line."""
    url = f"sqlite:///{(tmp_path / 'pa.db').as_posix()}"
    database = Database(url)
    database.create_schema()
    database.dispose()

    def stub(*_args: object, **_kwargs: object) -> bool:
        raise NotImplementedError("ticket T2: resolve the clauses in force on a date")

    monkeypatch.setattr(seed, "seed_demo_decision", stub)
    seed.main(["--corpus", str(CORPUS), "--database-url", url])

    out, err = capsys.readouterr()
    report = json.loads(out)
    assert report["policies_created"] > 0
    assert report["demo_decision_created"] is False
    assert len(err.strip().splitlines()) == 1
    assert "demo decision skipped" in err
    assert "ticket T2" in err
