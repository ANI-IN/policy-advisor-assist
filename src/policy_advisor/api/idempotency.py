"""The ``Idempotency-Key`` store used by ``IdempotencyMiddleware``.

A request claims its key before it runs by inserting a ``pending`` row. The row's primary key
(the scope hash of caller, method, path and key) makes that insert atomic on SQLite and on
Postgres: of several concurrent requests with one key, exactly one insert succeeds and only
that request runs. The others read the row back and get its stored response, or a 409 while
it is still pending.

A 2xx response completes the row; any other outcome deletes it so the key can be used again.
A row older than the key TTL (``PA_IDEMPOTENCY_TTL_SECONDS``) counts as absent and is
replaced by the next request that claims the key.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError

from policy_advisor.store.db import Database
from policy_advisor.store.tables import IdempotencyRow

PENDING = "pending"
COMPLETE = "complete"


@dataclass(frozen=True)
class KeyRecord:
    """A stored key: still running (``pending``) or with its response (``complete``)."""

    state: Literal["pending", "complete"]
    request_hash: str
    status_code: int
    media_type: str
    body: str


@dataclass(frozen=True)
class Claimed:
    """This request owns the key and runs."""


ClaimResult = Claimed | KeyRecord


def _aware(moment: datetime) -> datetime:
    """SQLite returns naive datetimes for timezone-aware columns; they were stored in UTC."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _record(row: IdempotencyRow) -> KeyRecord:
    state: Literal["pending", "complete"] = PENDING if row.state == PENDING else COMPLETE
    return KeyRecord(state, row.request_hash, row.status_code, row.media_type, row.body)


class IdempotencyStore:
    def __init__(self, database: Database, ttl: timedelta) -> None:
        self.database = database
        self.ttl = ttl

    def claim(
        self, scope_hash: str, *, caller_id: str, method: str, path: str, request_hash: str
    ) -> ClaimResult:
        """Insert a pending row for the key, or return the live row that already holds it."""
        now = datetime.now(UTC)
        with self.database.session() as session:
            with session.begin():
                existing = session.get(IdempotencyRow, scope_hash)
                if existing is not None:
                    if now - _aware(existing.created_at) < self.ttl:
                        return _record(existing)
                    session.delete(existing)
                    session.flush()
            try:
                with session.begin():
                    session.add(
                        IdempotencyRow(
                            scope_hash=scope_hash,
                            state=PENDING,
                            caller_id=caller_id,
                            method=method,
                            path=path,
                            request_hash=request_hash,
                            status_code=0,
                            media_type="",
                            body="",
                            created_at=now,
                        )
                    )
            except IntegrityError:
                pass
            else:
                return Claimed()
        with self.database.session() as session:
            row = session.get(IdempotencyRow, scope_hash)
            if row is None:
                # The other request failed and released the key between our insert and read.
                return KeyRecord(PENDING, request_hash, 0, "", "")
            return _record(row)

    def complete(self, scope_hash: str, *, status_code: int, media_type: str, body: str) -> None:
        with self.database.session() as session, session.begin():
            session.execute(
                update(IdempotencyRow)
                .where(IdempotencyRow.scope_hash == scope_hash)
                .values(state=COMPLETE, status_code=status_code, media_type=media_type, body=body)
            )

    def release(self, scope_hash: str) -> None:
        """Delete a pending key whose request did not succeed, so it can be retried."""
        with self.database.session() as session, session.begin():
            session.execute(
                delete(IdempotencyRow).where(
                    IdempotencyRow.scope_hash == scope_hash, IdempotencyRow.state == PENDING
                )
            )
