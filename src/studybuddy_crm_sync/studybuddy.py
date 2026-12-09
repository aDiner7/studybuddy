"""Reading signups from the hosted StudyBuddy Postgres, read-only.

The connection is the CRM reader's (migration 0135): it can do nothing but
`EXECUTE crm_signups`, and the transaction is further pinned READ ONLY so a
bug here cannot write even if the grant ever widened. The query is exactly
the door, with its own ordering; this module adds no SQL of its own against a
table.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class Signup:
    student_id: str
    email: str
    name: str | None
    school: str | None
    instagram: str | None
    created_at: datetime


class _Connection(Protocol):
    def cursor(self) -> Any: ...
    def rollback(self) -> None: ...
    def close(self) -> None: ...


_QUERY = (
    "SELECT student_id, email, name, school, instagram, created_at "
    "FROM crm_signups(%s, %s)"
)


def read_signups(conn: _Connection, since: datetime | None, limit: int) -> list[Signup]:
    """Call the door inside a read-only transaction and map its rows.

    `conn` is any DB-API connection (psycopg in production, a fake in tests).
    The connection is left open for the caller to close; the transaction is
    rolled back here because a read needs no commit.
    """
    cur = conn.cursor()
    try:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute(_QUERY, (since, limit))
        rows = cur.fetchall()
    finally:
        cur.close()
    conn.rollback()
    return [
        Signup(
            student_id=str(r[0]),
            email=r[1],
            name=r[2],
            school=r[3],
            instagram=r[4],
            created_at=r[5],
        )
        for r in rows
    ]


def connect(database_url: str) -> _Connection:
    """A psycopg connection to the StudyBuddy Postgres.

    `psycopg.connect` wants a bare libpq URL; SQLAlchemy's `+psycopg` driver
    suffix (if it leaked in from a copied URL) is stripped.
    """
    import psycopg  # imported lazily so the unit tests need no live driver

    url = re.sub(r"^(postgres(?:ql)?)\+\w+://", r"\1://", database_url.strip())
    return psycopg.connect(url)
