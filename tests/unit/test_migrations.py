"""The Alembic migrations build exactly the schema the models describe, and undo it."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect

from policy_advisor.store.db import Database
from policy_advisor.store.tables import Base
from tests.conftest import POSTGRES_URL


def _config(url: str) -> Config:
    config = Config("alembic.ini")
    config.attributes["database_url"] = url
    return config


def test_upgrade_matches_the_models_and_downgrade_removes_everything(tmp_path: Path) -> None:
    url = POSTGRES_URL or f"sqlite:///{(tmp_path / 'migrated.db').as_posix()}"
    database = Database(url)
    try:
        if POSTGRES_URL:
            Base.metadata.drop_all(database.engine)
        command.upgrade(_config(url), "head")
        with database.engine.connect() as connection:
            context = MigrationContext.configure(connection, opts={"compare_type": True})
            assert compare_metadata(context, Base.metadata) == []
        command.downgrade(_config(url), "base")
        assert set(inspect(database.engine).get_table_names()) <= {"alembic_version"}
    finally:
        if POSTGRES_URL:
            Base.metadata.create_all(database.engine)
        database.dispose()
