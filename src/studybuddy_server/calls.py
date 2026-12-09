"""What the student's agent did, as StudyBuddy saw it (tasks/agent-call-log-plan.md).

One row per tools/call: the tool, whether StudyBuddy took it, StudyBuddy's own refusal
text, the item when the call named one, and the client. Never an argument,
never the work.
The 07:00 alert carries counts (alert.agent_lines); the owner reads the refusals here:

    python -m studybuddy_server.calls [days]
"""
from __future__ import annotations

import logging
import sys
import traceback
import uuid
from typing import Any
from datetime import datetime, timedelta

from sqlalchemy import Engine, text

from studybuddy_server import scopes
from studybuddy_server.app import Limiter
from studybuddy_server.db import student_scope

log = logging.getLogger(__name__)

ERROR_MAX, CLIENT_MAX = 300, 40
KEPT = Limiter(500, 86400)       # rows per student per day, per process; past it the call still runs, unrecorded
KEEP_DAYS = 30
ONCE = timedelta(hours=24)       # the 07:00 check's window: a bad night is told once


# What the StudyBuddy page in the student's own Claude asks for itself (plan 2026-10-02): logged, but
# browsing the page is not the student's agent connecting. Claude's own calls are, asking for
# the dashboard included, and so are the work calls a Do my work press makes.
PAGE_ONLY = frozenset({"page", "site_assets", "backdrop", "form", "run_kit", "dashboard", "page_error", "run"})


# The ChatGPT page's 30-second look at the queue and its turn to send (2026-10-04): not the agent, and at
# 120 an hour it would spend the day's KEPT rows, after which the agent's own calls go unrecorded (Codex).
UNLOGGED = frozenset({"run", "nudge", "first_run"})   # first_run: the page, once (2026-10-10)


ON_CONNECTED: Any = None     # set by the app: the free week opens at the agent's first call (Ari, 2026-10-02)


def _insert(engine: Engine, student_id: uuid.UUID, row: dict) -> bool:
    """Whether this call was the agent's first."""
    with student_scope(engine, student_id) as c:
        if row["tool"] in PAGE_ONLY:
            c.execute(text("INSERT INTO agent_calls (student_id, tool, ok, error, item_id, client, scope) "
                           "VALUES (:s, :tool, :ok, :error, :item, :client, :scope)"), {"s": student_id, **row})
            return False
        # The first tool call of any kind is the agent's first call (milestone
        # agent_connected), in the same statement: the handshake stamps the
        # token too, and is not a call (2026-09-28).
        return bool(c.execute(text(
            "WITH m AS (SELECT record_milestone(:s, 'agent_connected') AS first), "
            "i AS (INSERT INTO agent_calls (student_id, tool, ok, error, item_id, client, scope) "
            "SELECT :s, :tool, :ok, :error, :item, :client, :scope FROM m) SELECT first FROM m"),
            {"s": student_id, **row}).scalar())


def _label(client: dict | None) -> str:
    """The client's name, except that ChatGPT is named by where its codes go (oauth.client_for), so a
    report read back as ChatGPT's is ChatGPT's whatever it called itself (Codex, 2026-10-05)."""
    name = str((client or {}).get("name") or "")
    if (client or {}).get("chatgpt"):
        return "ChatGPT"
    if (client or {}).get("muse"):     # Muse by its redirect too (oauth.is_muse; Codex, 2026-11-11)
        return "Muse"
    return ("unverified " + name if name.lower().startswith(("chatgpt", "muse")) else name)[:CLIENT_MAX]


def record(engine: Engine, student_id: uuid.UUID, tool: str, arguments: dict, error: str | None,
           client: dict | None) -> None:
    """Never raises: a log that cannot be written must not fail the agent's call."""
    try:
        from studybuddy_server import tools                # tools knows nothing of this module
        if tools.logged_name(tool, arguments) in UNLOGGED:
            return
        if not KEPT.allow(str(student_id)):
            return
        try:
            item = uuid.UUID(str(arguments.get("id") if isinstance(arguments, dict) else None))
        except ValueError:
            item = None
        # A name StudyBuddy does not know is the agent's own words, and tool names go to the alert.
        tool = tools.logged_name(tool, arguments)     # a call through a door is logged as what it did
        first = _insert(engine, student_id, {"tool": tool if tools.loggable(tool) else "unknown",
                                             "ok": error is None,
                                             "error": error[:ERROR_MAX] if error else None, "item": item,
                                             # The scope the call needed (scopes.py): the audit
                                             # trail of harness rule 5 — client, scope, tool,
                                             # item, time, on the one row.
                                             "scope": scopes.scope_for_logged(tool, tools.DOOR_WRITES, tools.DOOR_READS),
                                             "client": _label(client)})
        if first and ON_CONNECTED is not None:
            ON_CONNECTED(student_id)
    except Exception as exc:                          # noqa: BLE001
        # The type and the stack, never the exception's text: a failed INSERT renders its
        # parameters, and this log goes to Sentry.
        log.error("could not record an agent call: %s\n%s", type(exc).__name__,
                  "".join(traceback.format_tb(exc.__traceback__)))


def prune(c) -> int:
    """As the owner role, from the 07:00 check: every student's, whether or
    not a night runs for them."""
    return c.execute(text("DELETE FROM agent_calls WHERE at < now() - make_interval(days => :d)"),
                     {"d": KEEP_DAYS}).rowcount


def today(c, student_id: uuid.UUID) -> dict:
    """For the student's page, inside their scope. `idle_at`: the agent's last
    call for work (not a whoami from setup), half an hour old so a run in
    progress is not a failed one, when it came since work was waiting and
    wrote nothing in the alert's 36 hours; else None. `wrote_3d`: work it wrote in three days, which
    is a run whether or not report_run closed it. `mail_read_at`: its last mail report StudyBuddy took in
    the Inbox's fourteen days, empty or not (decision 2026-10-01): the only sign Gmail is connected.
    `reports_36h`: when its runs closed in the alert's 36 hours, for whether the night is scheduled.
    `blocked`: the saves ChatGPT's safety checks held back in the last day, by the agent's own report
    (tools.BLOCKED_RETRY), until the same tool next goes through (plan 2026-10-12)."""
    r = c.execute(text(
        "SELECT max(at) FILTER (WHERE tool IN ('list_work', 'get_item', 'submit_notes', 'submit_draft', 'submit_mock_exam') "
        " AND at > now() - interval '36 hours' AND at < now() - interval '30 minutes' AND at > (SELECT min(coalesce(w.queued_at, w.created_at)) FROM work_items w "
        " WHERE w.student_id = :s AND w.status IN ('queued', 'claimed'))) AS called, "
        "count(*) FILTER (WHERE ok AND tool IN ('submit_notes', 'submit_draft', 'submit_mock_exam', 'submit_handed_notes', 'syllabus_extract') "
        " AND at > now() - interval '36 hours') AS wrote, "
        "count(*) FILTER (WHERE ok AND tool IN ('submit_notes', 'submit_draft', 'submit_mock_exam', 'submit_handed_notes', 'syllabus_extract') "
        " AND at > now() - interval '3 days') AS wrote_3d, "
        "max(at) FILTER (WHERE ok AND tool = 'submit_mail_report') AS mail_read, "
        "array_agg(at) FILTER (WHERE ok AND tool = 'report_run' AND at > now() - interval '36 hours') AS reports, "
        "(SELECT array_agg(DISTINCT f.tool ORDER BY f.tool) FROM feedback f WHERE f.student_id = :s AND f.client = 'chatgpt' "
        " AND f.verdict = 'limit' AND f.tool <> '' AND f.body ILIKE '%safety check%' AND f.at > now() - interval '1 day' "
        " AND NOT EXISTS (SELECT 1 FROM agent_calls a WHERE a.student_id = :s AND a.tool = f.tool AND a.ok AND a.at > f.at)) AS blocked "
        "FROM agent_calls WHERE student_id = :s AND at > now() - interval '14 days'"), {"s": student_id}).one()
    return {"idle_at": r.called if r.called is not None and not r.wrote else None, "wrote_3d": r.wrote_3d,
            "mail_read_at": r.mail_read, "reports_36h": list(r.reports or []),
            "blocked": list(r.blocked or [])}


def alert_lines(c, now: datetime) -> list[str]:
    """The last day's, for the 07:00 check, as the owner role: an agent that
    ran and failed, which the silence check reads as a good night. Counts and
    tool names; never a refusal's text, which goes to a third-party webhook."""
    lines: list[str] = []
    since = {"since": now - ONCE, "now": now}
    refused: dict[uuid.UUID, dict[str, int]] = {}
    for r in c.execute(text(
            "SELECT a.student_id, a.tool, count(*) AS n FROM agent_calls a "
            "WHERE NOT a.ok AND a.at > :since AND a.at <= :now AND (a.item_id IS NULL OR NOT EXISTS "
            " (SELECT 1 FROM submissions x WHERE x.item_id = a.item_id AND x.student_id = a.student_id AND x.created_at > a.at)) "       # a refusal the agent then fixed is no news
            "GROUP BY a.student_id, a.tool ORDER BY a.student_id, n DESC, a.tool"), since).all():
        refused.setdefault(r.student_id, {})[r.tool] = r.n
    for sid, tools in refused.items():
        lines.append(f"student {str(sid)[:8]}: agent refused {sum(tools.values())} call(s) "
                     f"({', '.join(f'{t} {n}' for t, n in tools.items())}); read why: python -m studybuddy_server.calls")
    for r in c.execute(text(
            # `last` is its last call for work, as in today(): a read made after the night staged is not a run.
            "WITH a AS (SELECT student_id, count(*) AS calls, max(at) FILTER (WHERE tool IN "
            " ('list_work', 'get_item', 'submit_notes', 'submit_draft', 'submit_mock_exam')) AS last, "
            " count(*) FILTER (WHERE ok AND tool IN ('submit_notes', 'submit_draft', 'submit_mock_exam', 'submit_handed_notes', 'syllabus_extract')) AS wrote "
            " FROM agent_calls WHERE at > :since AND at <= :now GROUP BY student_id) "
            "SELECT a.student_id, a.calls, a.wrote, "
            # Waiting when it last called: work staged or restaged after an evening agent's run is tonight's, not a failure.
            " (SELECT count(*) FROM work_items w WHERE w.student_id = a.student_id "
            "  AND w.status IN ('queued', 'claimed') AND coalesce(w.queued_at, w.created_at) < a.last) AS waiting, "
            " (SELECT count(*) FROM runs r WHERE r.student_id = a.student_id AND r.kind = 'connector' "
            "  AND r.started_at > :since) AS closed "
            "FROM a ORDER BY a.student_id"),
            since).all():
        if not r.wrote and r.waiting:
            lines.append(f"student {str(r.student_id)[:8]}: agent called {r.calls} time(s) and wrote nothing, "
                         f"{r.waiting} item(s) waiting (a plan limit, a crash, or every submit refused)")
        elif r.wrote and not r.closed:
            lines.append(f"student {str(r.student_id)[:8]}: agent wrote work and never called report_run "
                         "(its task text stops early, or the run died at the end)")
    return lines


def show(engine: Engine, days: int = 7) -> None:
    """The refusals of the last `days`, commonest first, for the owner's eyes:
    run on the server, where the output goes to a terminal and nowhere else."""
    with engine.connect() as c:
        rows = c.execute(text(
            "SELECT tool, error, count(*) AS n, count(DISTINCT student_id) AS students, max(at) AS last, "
            "min(client) AS client FROM agent_calls WHERE NOT ok AND at > now() - make_interval(days => :d) "
            "GROUP BY tool, error ORDER BY n DESC, last DESC"), {"d": days}).all()
        total = c.execute(text("SELECT count(*) FROM agent_calls WHERE at > now() - make_interval(days => :d)"),
                          {"d": days}).scalar_one()
    print(f"agent calls, last {days} day(s): {total}, refused {sum(r.n for r in rows)} in {len(rows)} kind(s)")
    for r in rows:
        print(f"  {r.n}x, {r.students} student(s), last {r.last:%d %b %H:%M}  {r.tool}  {r.client or '-'!r}  {r.error!r}")


def main() -> int:
    from studybuddy_server.db import migrate_engine
    show(migrate_engine(), int(sys.argv[1]) if len(sys.argv) > 1 else 7)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
