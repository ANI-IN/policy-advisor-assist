"""A database connection for the advisor path that cannot write.

Postgres: the boundary is the role. ``security/sql/advisor_readonly_role.sql`` creates
``pa_advisor_ro`` with ``USAGE`` on the schema and ``SELECT`` on the tables and nothing else.
Point ``PA_ADVISOR_DATABASE_URL`` at that role. On top of the grants, every connection opened
here sets ``default_transaction_read_only``; that is a seatbelt, because a session can turn it
off again, while the grants cannot be changed from the session.

SQLite (the local fallback) has no roles. Every connection opened here sets
``PRAGMA query_only``, which makes SQLite refuse any statement that would change the file.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import make_url

from policy_advisor.store.db import Database

ADVISOR_ROLE = "pa_advisor_ro"


def read_only_database(url: str) -> Database:
    """A ``Database`` on ``url`` whose every connection refuses writes."""
    backend = make_url(url).get_backend_name()
    database = Database(url)
    if backend == "sqlite":
        if make_url(url).database in (None, "", ":memory:"):
            raise ValueError(
                "an in-memory SQLite database is private to one connection; "
                "use a file database for the advisor's read-only connection"
            )
        event.listen(database.engine, "connect", _sqlite_query_only)
    elif backend == "postgresql":
        event.listen(database.engine, "connect", _postgres_read_only)
    else:
        raise ValueError(f"no read-only mode for database backend {backend!r}")
    return database


def _sqlite_query_only(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA query_only = ON")
    cursor.close()


def _postgres_read_only(dbapi_connection: Any, _record: Any) -> None:
    autocommit = dbapi_connection.autocommit
    dbapi_connection.autocommit = True
    cursor = dbapi_connection.cursor()
    cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    cursor.close()
    dbapi_connection.autocommit = autocommit


def is_read_only(database: Database) -> bool:
    """True when the database refuses a write: the check ``/readyz`` and the tests use."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    try:
        with database.engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.execute(text("CREATE TABLE pa_write_probe (x INTEGER)"))
            finally:
                transaction.rollback()
    except DBAPIError:
        return True
    return False
