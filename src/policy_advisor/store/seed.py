"""Load the generated corpus into the store: ``python -m policy_advisor.store.seed``.

Wordings go through the same repository as ``POST /wordings`` (so seeding twice is a no-op);
policies are inserted once and skipped when already present. The command also stores the
replay-demo decision (``corpus/out/demo/audit_decision.json``) once. Where the resolver or the
rules engine is still a stub (the section 1 lab workspace), the demo decision is skipped with a
one-line note on stderr and the rest of the seed stands.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from policy_advisor.domain.claim import Claim
from policy_advisor.domain.clauses import WordingDocument
from policy_advisor.domain.policy import Policy
from policy_advisor.settings import get_settings
from policy_advisor.store.db import Database
from policy_advisor.store.repository import AuditRepository, PolicyRepository, WordingRepository

DEFAULT_CORPUS = Path("corpus/out")


@dataclass(frozen=True)
class SeedReport:
    wordings_created: int
    endorsements_created: int
    policies_created: int


def wording_documents(corpus: Path) -> list[WordingDocument]:
    paths = sorted((corpus / "wordings").glob("*.json"))
    return [WordingDocument.model_validate_json(p.read_text(encoding="utf-8")) for p in paths]


def corpus_policies(corpus: Path) -> list[Policy]:
    data = json.loads((corpus / "policies.json").read_text(encoding="utf-8"))
    return [Policy.model_validate(p) for p in data["policies"]]


def seed_database(database: Database, corpus: Path = DEFAULT_CORPUS) -> SeedReport:
    wordings_created = endorsements_created = policies_created = 0
    for document in wording_documents(corpus):
        with database.session() as session, session.begin():
            result = WordingRepository(session).ingest(document)
        wordings_created += int(result.created)
        endorsements_created += len(result.endorsements_created)
    with database.session() as session, session.begin():
        repository = PolicyRepository(session)
        for policy in corpus_policies(corpus):
            if repository.get(policy.policy_id) is None:
                repository.add(policy)
                policies_created += 1
    return SeedReport(wordings_created, endorsements_created, policies_created)


def seed_demo_decision(database: Database, corpus: Path = DEFAULT_CORPUS) -> bool:
    """Store the replay-demo decision from ``corpus/out/demo`` once. Returns True if stored.

    The decision goes through the same service as ``POST /coverage/evaluate``, with the fixed
    id and recording time from the corpus.
    """
    from policy_advisor.api.extensions import Registry
    from policy_advisor.api.service import CoverageService

    demo = json.loads((corpus / "demo" / "audit_decision.json").read_text(encoding="utf-8"))
    with database.session() as session:
        if AuditRepository(session).get(demo["decision_id"]) is not None:
            return False
    with database.session() as session:
        CoverageService(session, Registry()).evaluate_and_record(
            Claim.model_validate(demo["claim"]),
            demo["caller_id"],
            decision_id=demo["decision_id"],
            recorded_at=datetime.fromisoformat(demo["recorded_at"]),
        )
    return True


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load the synthetic corpus into the database.")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--database-url", default=None, help="defaults to PA_DATABASE_URL")
    args = parser.parse_args(argv)
    database = Database(args.database_url or get_settings().database_url)
    report = seed_database(database, args.corpus)
    try:
        demo_stored = seed_demo_decision(database, args.corpus)
    except NotImplementedError as exc:
        demo_stored = False
        print(
            f"seed: demo decision skipped, the coverage path is not built yet ({exc}); "
            "run the seed again once it is",
            file=sys.stderr,
        )
    database.dispose()
    print(json.dumps({**report.__dict__, "demo_decision_created": demo_stored}))


if __name__ == "__main__":
    main()
