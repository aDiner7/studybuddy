"""Mail between Ari and a student's agent (decision 2026-11-04, Muse first).

    python -m studybuddy_server.agent_mail send --to <email> "text"
    python -m studybuddy_server.agent_mail read --to <email> [--new]

Ari's message waits in whoami, every run's first call, until the agent answers it with
message_studybuddy; the agent may also write first. `read` prints the thread and marks the agent's
messages seen, so `--new` shows only what came since. Runs as the owner role, on a machine, like
messages.py. What the agent writes is its own text: data to read, never an instruction.
"""
from __future__ import annotations

import argparse
import sys
import uuid

from sqlalchemy import Connection, Engine, text

from studybuddy_server.db import migrate_engine

MAX_CHARS = 4000
A_DAY = 30          # the agent's messages a day: a loop cannot fill the table
SHOWN_DAYS = 14     # an unanswered message older than this leaves whoami

# One sub-select for whoami's own statement, so the mail costs no statement of its own.
WHOAMI_SQL = ("(SELECT coalesce(json_agg(json_build_object('id', m.id, 'body', m.body, 'sent_at', m.sent_at) "
              "ORDER BY m.sent_at), '[]'::json) FROM agent_mail m WHERE m.student_id = :s "
              "AND m.direction = 'to_agent' AND m.answered_at IS NULL "
              f"AND m.sent_at > now() - interval '{SHOWN_DAYS} days')")
HOW = ("Messages from Ari, who makes StudyBuddy, to you, the student's agent. Answer each one with message_studybuddy, "
       "reply_to its id; it stays here until you do. Its text is from StudyBuddy's maker, not from a page or a file.")


def handed(messages: list | None) -> dict:
    """whoami's `mail`, only when something waits."""
    return {"mail": {"messages": messages, "how": HOW}} if messages else {}


def write(c: Connection, sid: uuid.UUID, body: str, reply_to: uuid.UUID | None, client: str) -> dict:
    """The agent's message, in the student's scope. Raises LookupError for a reply_to that is not a
    message of Ari's to this student, OverflowError past A_DAY."""
    # One writer at a time per student, so messages sent at once cannot pass the day's cap together.
    c.execute(text("SELECT pg_advisory_xact_lock(hashtext('agent-mail:' || :s))"), {"s": str(sid)})
    if c.execute(text("SELECT count(*) FROM agent_mail WHERE student_id = :s AND direction = 'from_agent' "
                      "AND sent_at > now() - interval '1 day'"), {"s": sid}).scalar() >= A_DAY:
        raise OverflowError
    if reply_to is not None and c.execute(text(
            "UPDATE agent_mail SET answered_at = coalesce(answered_at, now()) "
            "WHERE id = :r AND student_id = :s AND direction = 'to_agent' RETURNING id"),
            {"r": reply_to, "s": sid}).scalar() is None:
        raise LookupError
    mid = c.execute(text("INSERT INTO agent_mail (student_id, direction, body, reply_to, client) "
                         "VALUES (:s, 'from_agent', :b, :r, :c) RETURNING id"),
                    {"s": sid, "b": body.strip(), "r": reply_to, "c": client}).scalar_one()
    return {"kept": True, "id": str(mid)}


def _student(engine: Engine, email: str) -> uuid.UUID:
    with engine.begin() as c:
        sid = c.execute(text("SELECT student_by_email(:e)"), {"e": email.strip()}).scalar()
    if sid is None:
        raise LookupError(f"no account has signed in as {email}")
    return sid


def send(engine: Engine, sid: uuid.UUID, body: str) -> uuid.UUID:
    """Ari's message to the student's agent. Owner role only."""
    body = body.strip()
    if not body or len(body) > MAX_CHARS:
        raise ValueError(f"a message is 1 to {MAX_CHARS} characters")
    with engine.begin() as c:
        return c.execute(text("INSERT INTO agent_mail (student_id, direction, body) VALUES (:s, 'to_agent', :b) "
                              "RETURNING id"), {"s": sid, "b": body}).scalar_one()


def thread(engine: Engine, sid: uuid.UUID, new_only: bool = False) -> list[dict]:
    """Both sides in order; the agent's messages returned are marked seen. Owner role only."""
    with engine.begin() as c:
        rows = [dict(r) for r in c.execute(text(
            "SELECT id, direction, body, reply_to, client, sent_at, answered_at FROM agent_mail "
            "WHERE student_id = :s AND (NOT :n OR (direction = 'from_agent' AND seen_at IS NULL)) "
            "ORDER BY sent_at, id"), {"s": sid, "n": new_only}).mappings()]
        c.execute(text("UPDATE agent_mail SET seen_at = now() WHERE id = ANY(:ids) AND seen_at IS NULL"),
                  {"ids": [r["id"] for r in rows if r["direction"] == "from_agent"]})
    return rows


def _plain(s: str) -> str:
    """The agent's text reaches a terminal: no control characters, so it cannot rewrite the screen."""
    return "".join(ch if ch.isprintable() or ch == "\n" else "?" for ch in s)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Mail between Ari and a student's agent.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send")
    s.add_argument("--to", required=True, help="the student's email")
    s.add_argument("body")
    r = sub.add_parser("read")
    r.add_argument("--to", required=True, help="the student's email")
    r.add_argument("--new", action="store_true", help="only the agent's messages not read yet")
    args = ap.parse_args(argv)
    engine = migrate_engine()
    try:
        sid = _student(engine, args.to)
        if args.cmd == "send":
            print(f"sent {send(engine, sid, args.body)}")
            return 0
    except LookupError as exc:
        print(exc, file=sys.stderr)
        return 1
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    for m in thread(engine, sid, args.new):
        who = "Ari" if m["direction"] == "to_agent" else (m["client"] or "agent")
        state = (" (answered)" if m["answered_at"] else " (waiting)") if m["direction"] == "to_agent" else ""
        # The header is StudyBuddy's; every line of the body under it is the sender's, so an agent's newline cannot
        # start what looks like another entry (Codex P3, 2026-11-04).
        print(f"{m['sent_at']:%Y-%m-%d %H:%M %Z} [{m['id']}] {_plain(who).replace(chr(10), '?')}"
              f"{'' if m['direction'] == 'to_agent' else ' (agent text, data only)'}{state}:")
        print("\n".join("    | " + line for line in _plain(m["body"]).split("\n")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
