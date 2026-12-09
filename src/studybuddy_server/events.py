"""The student's event log (harness spec EVENTS.md, 2026-11-04).

One append-only row per thing an outside agent would want to wake for: an
item queued or filed, a class hidden or shown, new Careers leads. Events
are metadata only — a type, the class's code where there is one, a one-line
summary and a reference — never a body, never document contents, so the
feed can be polled cheaply and often by a host's lightweight hook.

Delivery is pull: `read` is what the get_events tool answers. A published
event is never mutated; agents dedupe on `id` and keep only a cursor.
Rows older than RETENTION_DAYS are pruned by `prune_events()` (0161), a
SECURITY DEFINER function like careers_named_companies (0134), because
row-level security rightly stops the app role pruning across students;
a cursor older than what is retained answers `resync_required` instead of
a gap the agent would mistake for quiet.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Engine, text

from studybuddy_server.db import student_scope

TYPES = ("work.queued", "work.completed", "deadline.changed", "grade.changed",
         "courses.changed", "careers.lead", "account.notice")
RETENTION_DAYS = 30
SUMMARY_CAP = 200


def _one_line(summary: str) -> str:
    """An event's summary is one line, capped: whitespace folded, never a body."""
    return " ".join(str(summary).split())[:SUMMARY_CAP]


def emit(c: Any, sid: uuid.UUID, type: str, summary: str, course: str | None = None,
         ref: str | None = None) -> None:
    """Append one event on the caller's open connection, inside the caller's
    own transaction, so the event exists exactly when the change it reports
    does. `c` is a connection already in the student's scope (or, for the
    server-side writers, a scope of their own around the same student). An
    unknown type is a programming error and raises, like a bad enum anywhere
    else in the server; it is never the student's data that decides it."""
    if type not in TYPES:
        raise ValueError(f"unknown event type {type!r}")
    c.execute(text(
        "INSERT INTO events (student_id, type, course, summary, ref) "
        "VALUES (:s, :t, :c, :sum, :r)"),
        {"s": sid, "t": type, "c": course, "sum": _one_line(summary),
         "r": None if ref is None else str(ref)[:200]})


def read(engine: Engine, sid: uuid.UUID, since: int | None, limit: int) -> dict:
    """The feed: events after the `since` cursor, oldest first, at most
    `limit`, plus the cursor to keep. No cursor reads from the oldest
    retained event. A cursor whose event has been pruned (it is older than
    the oldest retained id, and the student has retained events) answers
    `resync_required` with the head cursor: the agent re-reads state
    (courses, calendar, grades, the queue) instead of trusting a gap.
    A pure read: it writes nothing, so it belongs in READ_ONLY."""
    with student_scope(engine, sid) as c:
        bounds = c.execute(text(
            "SELECT min(id) AS lo, max(id) AS hi FROM events WHERE student_id = :s"),
            {"s": sid}).first()
        lo = bounds.lo if bounds else None
        hi = bounds.hi if bounds else None
        if since is not None and lo is not None and since < lo:
            return {"events": [], "cursor": hi, "resync_required": True}
        rows = c.execute(text(
            "SELECT id, ts, type, course, summary, ref FROM events "
            "WHERE student_id = :s AND (CAST(:since AS bigint) IS NULL OR id > CAST(:since AS bigint)) "
            "ORDER BY id LIMIT :lim"),
            {"s": sid, "since": since, "lim": limit + 1}).mappings()
        page = [dict(r) for r in rows]
    more = len(page) > limit
    page = page[:limit]
    events = [{"id": r["id"], "ts": r["ts"].isoformat(), "type": r["type"],
               "course": r["course"], "summary": r["summary"], "ref": r["ref"]}
              for r in page]
    cursor = events[-1]["id"] if events else (since if since is not None else hi)
    return {"events": events, "cursor": cursor, "resync_required": False,
            **({"more": True} if more else {})}


def prune(engine: Engine) -> int:
    """Drop events past retention, for every student at once: how many went.
    The work is the SECURITY DEFINER function 0160 made, so this is one
    statement on whatever engine the night runs with."""
    with engine.begin() as c:
        return int(c.execute(text("SELECT prune_events()")).scalar_one())
