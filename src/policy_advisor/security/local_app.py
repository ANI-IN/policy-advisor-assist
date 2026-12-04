"""Settings for the in-process apps that make xcustomer, make pii-scan and the tests start.

Each of those apps is private to one run: its own SQLite file, Qdrant in memory (a local
Qdrant folder admits one client at a time, so a shared ``./var/qdrant`` would clash with a
running server or another test), and the offline answer model, so a run never calls a
provider and never needs a key.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from policy_advisor.api.testing import make_settings
from policy_advisor.settings import Settings

CORPUS_DIR = Path("corpus/out")


def isolated_settings(database_url: str, *, log_level: str = "INFO") -> Settings:
    return make_settings(database_url, CORPUS_DIR).model_copy(
        update={
            "log_level": log_level,
            "qdrant_path": ":memory:",
            "qdrant_url": None,
            "llm_provider": "offline",
        }
    )


def close_app(app: Any) -> None:
    """Release what an in-process app holds: the advisor's Qdrant client and the databases."""
    advisor = getattr(app.state, "advisor", None)
    if advisor is not None and hasattr(advisor, "close"):
        advisor.close()
    if advisor is not None and hasattr(advisor, "close_read_database"):
        advisor.close_read_database()
    app.state.db.dispose()
