"""Queue a student's chapters to be written again (decision 2026-09-13,
notes are written for revision): every done notes item that carries its
source text goes back to queued with the current format in its brief, so
the agent's next run rewrites it and the new version replaces the old in
place.

    python -m studybuddy_server.restage_notes --email <sign-in email> [--course ECO-1010]

Nothing is deleted: a rewrite is a new version of the same item, and
the Docs are replaced under their ids by the mirror.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid

from sqlalchemy import Engine, text

from studybuddy_server.db import app_engine, migrate_engine, student_scope
from studybuddy_server.staging import NOTES_FORMAT


def restage(engine: Engine, sid: uuid.UUID, course: str | None = None) -> int:
    """Returns how many chapters went back to the queue."""
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            "SELECT w.id, w.brief FROM work_items w LEFT JOIN courses co ON co.id = w.course_id "
            "WHERE w.student_id = :s AND w.kind = 'notes' AND w.status = 'done' "
            "AND (CAST(:code AS text) IS NULL OR upper(co.code) LIKE CAST(:code AS text) || '%')"),
            {"s": sid, "code": course.upper() if course else None}).all()
        # A chapter with no source text in its brief (an imported note, a scan that
        # read as nothing) stays done: an agent asked to rewrite it has only the
        # format to write from, and what it invents replaces the student's note.
        rows = [r for r in rows if any((m.get("text") or "").strip() for m in (r.brief or {}).get("materials") or [])]
        for r in rows:
            brief = {**(r.brief or {}), "format": NOTES_FORMAT,
                     "rule": (r.brief or {}).get("rule", "") + " Rewrite: this chapter was written before the "
                             "format below existed; write it again in that format."}
            c.execute(text("UPDATE work_items SET status = 'queued', claimed_until = NULL, queued_at = now(), brief = :b WHERE id = :i"),
                      {"b": json.dumps(brief), "i": r.id})
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Queue a student's chapters to be written again in the current format.")
    ap.add_argument("--email", required=True)
    ap.add_argument("--course", help="a course code prefix, e.g. ECO-1010; default every course")
    args = ap.parse_args(argv)
    # The lookup as the owner (the app role reads no student but the session's), the write as the app.
    with migrate_engine().connect() as c:
        sid = c.execute(text("SELECT id FROM students WHERE lower(email) = lower(:e) AND state <> 'deleted'"),
                        {"e": args.email}).scalar()
    if sid is None:
        print(f"no account has signed in as {args.email}", file=sys.stderr)
        return 1
    n = restage(app_engine(), sid, args.course)
    print(f"queued {n} chapter(s) for {args.email}; the agent's next run rewrites them")
    return 0


if __name__ == "__main__":
    sys.exit(main())
