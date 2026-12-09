"""Ari's messages to students (decision 2026-09-29, the Inbox).

    python -m studybuddy_server.messages send --to <email|all> [--until YYYY-MM-DDTHH:MM] "text"

One-way and in-app only: the message shows under From StudyBuddy in the
student's Inbox until they mark it Done or it reaches --until (a bare time
is campus time). Plain text, 1 to 2,000 characters, shown escaped. Runs as
the owner role, on a machine, like the other maintenance commands.
"""
from __future__ import annotations

import argparse
import sys
import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text

from studybuddy_server.db import migrate_engine

CAMPUS = ZoneInfo("America/New_York")
MAX_CHARS = 2000


def _student(engine: Engine, email: str) -> uuid.UUID:
    with engine.begin() as c:
        sid = c.execute(text("SELECT student_by_email(:e)"), {"e": email.strip()}).scalar()
    if sid is None:
        raise LookupError(f"no account has signed in as {email}")
    return sid


def send(engine: Engine, body: str, to: str, expires: datetime | None = None) -> int:
    """Write the message for one student (by email) or for every living
    account ("all"). Returns how many students it went to."""
    body = body.strip()
    if not body or len(body) > MAX_CHARS:
        raise ValueError(f"a message is 1 to {MAX_CHARS} characters")
    if expires is not None and expires <= datetime.now(timezone.utc):
        raise ValueError(f"expiry {expires} is not in the future")
    args = {"b": uuid.uuid4(), "t": body, "x": expires}
    with engine.begin() as c:
        if to == "all":
            return c.execute(text(
                "INSERT INTO messages (student_id, batch, body, expires_at) "
                "SELECT id, :b, :t, :x FROM students WHERE state <> 'deleted'"), args).rowcount
    sid = _student(engine, to)
    with engine.begin() as c:
        c.execute(text("INSERT INTO messages (student_id, batch, body, expires_at) VALUES (:s, :b, :t, :x)"),
                  {**args, "s": sid})
    return 1


def _until(s: str) -> datetime:
    t = datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=CAMPUS)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Send a one-way message to a student's Inbox.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send")
    s.add_argument("--to", required=True, help="a student's email, or all")
    s.add_argument("--until", type=_until, help="when it goes, e.g. 2026-10-01T23:00 (campus time); a bare date is that day's midnight, its start")
    s.add_argument("body")
    args = ap.parse_args(argv)
    try:
        n = send(migrate_engine(), args.body, args.to, args.until)
    except LookupError as exc:
        print(exc, file=sys.stderr)
        return 1
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"sent to {n} student(s)" + (f", until {args.until:%Y-%m-%d %H:%M %Z}" if args.until else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
