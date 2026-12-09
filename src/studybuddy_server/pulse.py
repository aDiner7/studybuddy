"""What the page and the student tell StudyBuddy (decision 2026-09-17).

A script error in the student's browser is kept with its place and the
browser's own message; the page sends no content of its own. What the
student types into the dashboard's form is kept as written. Both are
private rows. The 07:00 alert goes to a third-party webhook, so it carries
counts, an error's class and its place, and never a message or a word;
the owner reads those here. Sentry, which makes the Plane card the fixer
reads, gets an error's class and place the same way (decision 2026-10-07):

    python -m studybuddy_server.pulse [days]

The student's word is also copied, as written, to the Intake of Ari's
Plane project (decision 2026-09-28), under a short StudyBuddy id and never
their email. The row here is the record; Plane is a copy that may fail.
"""
from __future__ import annotations

import html
import logging
import re
import sys
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import httpx

from sqlalchemy import Engine, text

from studybuddy_server import monitoring
from studybuddy_server.db import student_scope

MESSAGE_MAX, BODY_MAX, AGENT_MAX = 300, 2000, 200
ERRORS_A_DAY, FEEDBACK_A_DAY = 30, 10           # per student: a page throwing in a loop, a form held down
SUMMARY_MAX, TOOL_MAX, CLIENT_MAX = 200, 60, 40
BUGS_A_DAY = 10                                  # per student and kind: an agent reporting in a loop; limits
                                                 # have their own ten, so they never crowd out a bug (Codex, 2026-10-04)
SOURCES = ("agent", "student")                   # who meant the report: the agent itself, or the student through it
KINDS = ("bug", "limit")                         # StudyBuddy broke, or the student asked for what StudyBuddy cannot do
VERDICTS = ("good", "better")
TABS = ("now", "due", "review", "classes", "inbox", "status", "settings", "mac")
ONCE = timedelta(hours=24)
ERROR_CLASS = re.compile(r"^(?:Uncaught )?([A-Za-z]{1,30}Error)\b")
PLANE_TIMEOUT = 5
PLANE_TITLE_MAX = 255
VERDICT_WORDS = {"good": "works well", "better": "could be better"}

log = logging.getLogger(__name__)


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 10_000_000 else None


def record_error(engine: Engine, student_id: uuid.UUID, report: dict, agent: str = "") -> bool:
    """False for a report with no message, or past the student's thirty
    for the day: one allowance for the site and the page in Claude, counted
    under a per-student lock so two at once cannot both take the last place.
    Only a kept report goes to Sentry. The source is cut to its path: the
    host says nothing and the query is a cache hash."""
    message = str(report.get("message") or "").strip()[:MESSAGE_MAX]
    if not message:
        return False
    tab = str(report.get("tab") or "")
    tab = tab if tab in TABS else ""
    source = urlsplit(str(report.get("source") or "")).path[:200]
    line, col = _int(report.get("line")), _int(report.get("col"))
    with student_scope(engine, student_id) as c:
        c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('client_errors:' || :s, 0))"),
                  {"s": str(student_id)})
        today = c.execute(text("SELECT count(*) FROM client_errors WHERE student_id = :s "
                               "AND at > now() - interval '1 day'"), {"s": student_id}).scalar_one()
        if today >= ERRORS_A_DAY:
            return False
        c.execute(text("INSERT INTO client_errors (student_id, message, source, line, col, tab, agent) "
                       "VALUES (:s, :m, :src, :l, :c, :t, :a)"),
                  {"s": student_id, "m": message, "src": source, "l": line, "c": col, "t": tab, "a": agent[:AGENT_MAX]})
    kind = ERROR_CLASS.match(message)
    monitoring.page_error(kind.group(1) if kind else "an error", source, line, col, tab)
    return True


def record_feedback(engine: Engine, student_id: uuid.UUID, verdict: str, body: str, tab: str) -> bool:
    """False for an empty form: no known verdict and no word."""
    verdict = verdict if verdict in VERDICTS else ""
    body = body.strip()[:BODY_MAX]
    if not verdict and not body:
        return False
    with student_scope(engine, student_id) as c:
        c.execute(text("INSERT INTO feedback (student_id, verdict, body, tab) VALUES (:s, :v, :b, :t)"),
                  {"s": student_id, "v": verdict, "b": body, "t": tab if tab in TABS else ""})
    return True


def record_bug(engine: Engine, student_id: uuid.UUID, summary: str, details: str, tool: str, source: str,
               client: str, kind: str = "bug") -> bool:
    """A bug the student's agent reported (plan 2026-10-04), kept beside the form's words. False
    once the day holds BUGS_A_DAY of its kind, or for a limit already told today in the same words: the count
    and the insert hold one lock per student, so reports sent at once cannot all see room (Codex, 2026-10-04).
    A limit whose tool went through since it was told is new again: a save blocked, saved, then blocked
    again is shown on Today (calls.today's `blocked`, Codex 2026-10-13)."""
    kind = kind if kind in KINDS else "bug"
    body = summary.strip()[:SUMMARY_MAX] + (f"\n\n{details.strip()[:BODY_MAX]}" if details.strip() else "")
    with student_scope(engine, student_id) as c:
        c.execute(text("SELECT pg_advisory_xact_lock(hashtext('studybuddy-bugs:' || :s))"), {"s": str(student_id)})
        today = c.execute(text(
            "SELECT count(*) AS n, bool_or(lower(split_part(body, E'\\n', 1)) = lower(:first) AND NOT EXISTS ("
            " SELECT 1 FROM agent_calls a WHERE a.student_id = :s AND feedback.tool <> '' AND a.tool = feedback.tool "
            " AND a.ok AND a.at > feedback.at)) AS again "
            "FROM feedback WHERE student_id = :s AND source <> 'web' AND verdict = :k "
            "AND at > now() - interval '1 day'"), {"s": student_id, "k": kind, "first": body.split("\n", 1)[0]}).one()
        if today.n >= BUGS_A_DAY or (kind == "limit" and today.again):
            return False
        c.execute(text("INSERT INTO feedback (student_id, verdict, body, source, client, tool) "
                       "VALUES (:s, :k, :b, :src, :c, :t)"),
                  {"s": student_id, "k": kind, "b": body, "src": source if source in SOURCES else "agent",
                   "c": client[:CLIENT_MAX], "t": tool.strip()[:TOOL_MAX]})
    return True


def bug_to_plane(settings, student_id: uuid.UUID, tool: str, source: str, chatgpt: bool, kind: str = "bug",
                 line: str = "", post=httpx.post) -> None:
    """Tell Plane's Intake a bug or a limit came in, its one line in the title: what broke, or what the
    agent could not do, in its own words. A bug's details stay in StudyBuddy, where they can quote the student's
    work (Ari, then Codex, 2026-10-04); the line goes since a routine triages Plane (Ari, 2026-10-10).
    `tool` is a name StudyBuddy has, or empty."""
    url = (f"https://api.plane.so/api/v1/workspaces/{settings.plane_workspace}"
           f"/projects/{settings.plane_project_id}/intake-issues/")
    name = (f"{'Limit' if kind == 'limit' else 'Bug'} ({source}, {'ChatGPT' if chatgpt else 'Claude or another client'})"
            + (f" in {tool}" if tool else ""))
    if line.strip():
        # The title is how the team triages it, cut to what Plane's 255 leaves after the prefix (Codex, 2026-10-04).
        name += ": " + " ".join(line.split())[:min(SUMMARY_MAX, PLANE_TITLE_MAX - len(name) - 2)]
    issue = {"name": name,
             "description_html": f"<p><em>Student {str(student_id)[:8]}</em></p>"
                                 "<p>What the agent wrote is in StudyBuddy: python -m studybuddy_server.pulse</p>"}
    try:
        r = post(url, json={"issue": issue}, headers={"X-API-Key": settings.plane_api_key}, timeout=PLANE_TIMEOUT)
        if r.status_code >= 300:
            log.warning("Plane refused a bug copy: HTTP %s", r.status_code)
    except Exception as e:                            # noqa: BLE001 - a bad slug is InvalidURL, not HTTPError
        log.warning("could not copy a bug to Plane: %s", type(e).__name__)


def to_plane(settings, student_id: uuid.UUID, verdict: str, body: str, tab: str, post=httpx.post) -> None:
    """Copy one word to Plane's Intake. Run after the response: a failure
    is logged with its kind and status, never the word or the key."""
    url = (f"https://api.plane.so/api/v1/workspaces/{settings.plane_workspace}"
           f"/projects/{settings.plane_project_id}/intake-issues/")
    name = f"Feedback: {VERDICT_WORDS.get(verdict, 'a word')}" + (f" ({tab})" if tab in TABS else "")
    about = f"Student {str(student_id)[:8]}" + (f", {tab} tab" if tab in TABS else "")
    issue = {"name": name, "description_html": f"<p>{html.escape(body.strip()[:BODY_MAX]) or '(no words)'}</p>"
                                              f"<p><em>{html.escape(about)}</em></p>"}
    try:
        r = post(url, json={"issue": issue}, headers={"X-API-Key": settings.plane_api_key}, timeout=PLANE_TIMEOUT)
        if r.status_code >= 300:
            log.warning("Plane refused a feedback copy: HTTP %s", r.status_code)
    except Exception as e:                            # noqa: BLE001 - a bad slug is InvalidURL, not HTTPError
        log.warning("could not copy feedback to Plane: %s", type(e).__name__)


def alert_lines(c, now: datetime) -> list[str]:
    """The last day's, for the 07:00 check, as the owner role. Counts, and
    for the commonest error its class and place; never a message or a word."""
    lines: list[str] = []
    errors = c.execute(text("SELECT student_id, message, source, line FROM client_errors "
                            "WHERE at > :since AND at <= :now"), {"since": now - ONCE, "now": now}).all()
    if errors:
        places: dict[str, int] = {}
        for e in errors:
            kind = ERROR_CLASS.match(e.message)
            place = f"{kind.group(1) if kind else 'an error'} at {e.source or 'an unknown file'}:{e.line or '?'}"
            places[place] = places.get(place, 0) + 1
        top = max(places, key=lambda p: (places[p], p))
        lines.append(f"browser: {len(errors)} script error(s) from {len({e.student_id for e in errors})} student(s) "
                     f"since yesterday; most often {top} ({places[top]})")
    said = c.execute(text("SELECT count(*) FILTER (WHERE source = 'web') AS n, "
                          "count(*) FILTER (WHERE source = 'web' AND verdict = 'better') AS better, "
                          "count(*) FILTER (WHERE source <> 'web' AND verdict <> 'limit') AS bugs, "
                          "count(*) FILTER (WHERE source <> 'web' AND verdict = 'limit') AS limits FROM feedback "
                          "WHERE at > :since AND at <= :now"), {"since": now - ONCE, "now": now}).one()
    if said.n:
        lines.append(f"feedback: {said.n} new since yesterday, {said.better} could be better "
                     "(read them: python -m studybuddy_server.pulse)")
    if said.bugs or said.limits:
        lines.append(f"agents: {said.bugs} bug(s) and {said.limits} limit(s) reported since yesterday "
                     "(read them: python -m studybuddy_server.pulse)")
    return lines


def show(engine: Engine, days: int = 7) -> None:
    """Everything from the last `days`, for the owner's eyes: run on the
    server, where the output goes to a terminal and nowhere else."""
    with engine.connect() as c:
        said = c.execute(text("SELECT student_id, at, verdict, body, tab, source, client, tool FROM feedback "
                              "WHERE at > now() - make_interval(days => :d) ORDER BY at"), {"d": days}).all()
        errors = c.execute(text(
            "SELECT message, source, line, col, tab, count(*) AS n, count(DISTINCT student_id) AS students, "
            "max(at) AS last, min(agent) AS agent, (array_agg(student_id ORDER BY at DESC))[1] AS student_id "
            "FROM client_errors WHERE at > now() - make_interval(days => :d) "
            "GROUP BY message, source, line, col, tab ORDER BY n DESC, last DESC"), {"d": days}).all()
    print(f"feedback, last {days} day(s): {len(said)}")
    for f in said:
        print(f"  {f.at:%d %b %H:%M}  student {str(f.student_id)[:8]}  {f.verdict or '-':6}  {f.tab or '-':8}  "
              + (f"[{f.source}, {f.client or '?'}, {f.tool or '-'}]  " if f.source != "web" else "") + f.body)
    print(f"script errors, last {days} day(s): {sum(e.n for e in errors)} in {len(errors)} kind(s)")
    for e in errors:
        print(f"  {e.n}x, {e.students} student(s), last {e.last:%d %b %H:%M} by student {str(e.student_id)[:8]}  "
              f"{e.message}  at {e.source}:{e.line}:{e.col}  tab {e.tab or '-'}  {e.agent}")


def main() -> int:
    from studybuddy_server.db import migrate_engine
    show(migrate_engine(), int(sys.argv[1]) if len(sys.argv) > 1 else 7)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
