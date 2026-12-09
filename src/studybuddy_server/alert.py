"""The on-call alert (PRD §9, roadmap Week 3): at 07:00 campus time,
every linked student's night is checked. A run that failed, stopped part
way, is still open, or never started is one line in one message, and so
is an agent that left staged work unwritten (agent_lines), to
STUDYBUDDY_ALERT_URL (an ntfy.sh topic reaches a phone with no account; any
webhook that takes a POST body works). The worker also pings
STUDYBUDDY_HEARTBEAT_URL after each night, so a service such as healthchecks.io
notices a worker that is not running at all, which this check cannot.
Runs as the owner role: it is maintenance over every student.

    python -m studybuddy_server.alert
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import Engine, text

from studybuddy_server.extraction import READING_ID

log = logging.getLogger(__name__)
# httpx logs each request's URL at INFO, and the alert and heartbeat URLs are
# secrets by being unguessable: keep them out of the worker's log (2026-09-17).
logging.getLogger("httpx").setLevel(logging.WARNING)
CAMPUS = ZoneInfo("America/New_York")
CHECK_HOUR = 7
# The agent's half of the night (2026-09-17). Work staged at StudyBuddy's hour is
# due its turn an hour later, so a day and a half of silence over waiting
# work is two missed turns, not a late one, whatever the hour.
AGENT_QUIET = timedelta(hours=36)
CLAIM_ABANDONED = timedelta(hours=6)
STALLED = timedelta(hours=72)            # an active agent's queue this old is work it keeps leaving
ONCE = timedelta(hours=24)             # a fact that does not change is reported by one check, not every check
UNREAD_AFTER = timedelta(hours=48)
POLICY_WORDS = ("prohibit", "ai policy", "generative", "academic integrity", "not permitted", "forbid")


@dataclass
class Report:
    lines: list[str] = field(default_factory=list)
    students: int = 0

    @property
    def ok(self) -> bool:
        return not self.lines

    def text(self) -> str:
        if self.ok:
            return f"StudyBuddy night ok: {self.students} student(s) ran clean."
        return f"StudyBuddy night: {len(self.lines)} problem(s) of {self.students} student(s)\n" + "\n".join(
            f"- {ln}" for ln in self.lines)


def check(engine: Engine, now: datetime | None = None) -> Report:
    """Every student the night should have run, against tonight's run row."""
    now = now or datetime.now(CAMPUS)
    report = Report()
    with engine.connect() as c:
        # Each student's night is on their own clock, at their hour, on their days, as enqueue_nights
        # queues it (0042). The night asked about is their latest one due: today's once their hour has
        # passed, else yesterday's, so a 22:00 night is checked the next morning and a Hawaii night not
        # yet due is not missing. Its run counts from that day's midnight, theirs (T4).
        rows = c.execute(text(
            "SELECT s.id, s.email, r.status, r.failed_step, r.error, r.finished_at "
            "FROM students s JOIN student_secrets sec ON sec.student_id = s.id "
            "LEFT JOIN universities u ON u.id = s.university_id "
            "LEFT JOIN preferences p ON p.student_id = s.id "
            "CROSS JOIN LATERAL (SELECT safe_zone(COALESCE(p.run_tz, u.timezone, 'America/New_York')) AS zone) z "
            "CROSS JOIN LATERAL (SELECT CAST(:now AS timestamptz) AT TIME ZONE z.zone AS local_now) l "
            "CROSS JOIN LATERAL (SELECT date_trunc('day', l.local_now) - CASE WHEN extract(hour FROM l.local_now) "
            "  >= COALESCE(p.run_hour, 2) THEN interval '0' ELSE interval '1 day' END AS night_day) n "
            "LEFT JOIN LATERAL (SELECT status, failed_step, error, finished_at FROM runs "
            "  WHERE runs.student_id = s.id AND runs.kind = 'nightly' "
            "  AND runs.started_at >= n.night_day AT TIME ZONE z.zone "
            "  ORDER BY started_at DESC LIMIT 1) r ON true "
            "WHERE s.state IN ('waitlist', 'active') AND sec.canvas_token IS NOT NULL "
            "AND substr(COALESCE(p.run_days, '1111111'), extract(isodow FROM n.night_day)::int, 1) = '1' "
            "ORDER BY s.email"),
            {"now": now}).all()
    report.students = len(rows)
    try:
        from studybuddy_server import jobs
        age = jobs.oldest_open_age(engine)
        if age is not None and age >= timedelta(hours=3):
            report.lines.append(f"queue: the oldest due night job has waited {int(age.total_seconds() // 3600)}h")
    except Exception:                                 # noqa: BLE001 - the report stands without it
        log.exception("could not read the job queue")
    for r in rows:
        # An opaque id, the step, and the exception's class: no email and no
        # message text goes to a third-party webhook (Codex pass B). The
        # admin looks the student up by the id.
        who = f"student {str(r.id)[:8]}"
        if r.status is None:
            report.lines.append(f"{who}: no nightly run since 00:00")      # their own midnight
        elif r.finished_at is None:
            report.lines.append(f"{who}: run still open (started before {now:%H:%M})")
        elif r.status != "ok":
            detail = f" at {r.failed_step}" if r.failed_step else ""
            kind = (r.error or "").split(":", 1)[0].strip()[:40]
            err = f" ({kind})" if kind else ""
            report.lines.append(f"{who}: {r.status}{detail}{err}")
    try:
        with engine.connect() as c:
            report.lines.extend(backup_lines(c, now))
    except Exception:                                 # noqa: BLE001
        log.exception("could not check the backups")
    try:
        with engine.connect() as c:
            report.lines.extend(agent_lines(c, now))
    except Exception:                                 # noqa: BLE001 - the night's lines stand without these
        log.exception("could not check the agents")
    try:
        from studybuddy_server import pulse
        with engine.connect() as c:
            report.lines.extend(pulse.alert_lines(c, now))
    except Exception:                                 # noqa: BLE001
        log.exception("could not count the script errors and the feedback")
    try:
        from studybuddy_server import calls
        with engine.begin() as c:
            calls.prune(c)                            # the call log keeps 30 days
            report.lines.extend(calls.alert_lines(c, now))
    except Exception:                                 # noqa: BLE001
        log.exception("could not read the agents' calls")
    try:
        from studybuddy_server import careers
        careers.prune(engine)                         # an alert's job lead goes 30 days past its last report
    except Exception:                                 # noqa: BLE001
        log.exception("could not prune the job leads")
    try:
        from studybuddy_server import tools
        with engine.begin() as c:
            tools.prune_asks(c)                       # the Ask window's chats keep 30 days
    except Exception:                                 # noqa: BLE001
        log.exception("could not prune the Ask chats")
    return report


def backup_lines(c, now: datetime) -> list[str]:
    """The newest backup that worked, where backups are set up at all. The
    worker marks each success in clock_marks; a backup that dies leaves only
    an ERROR in its log (2026-09-17: a placeholder R2 endpoint, every run)."""
    if not (os.environ.get("STUDYBUDDY_BACKUP_KEY") and os.environ.get("STUDYBUDDY_R2_BUCKET")):
        return []
    from studybuddy_server.scheduler import BACKUP_AT_HOUR
    local = now.astimezone(CAMPUS)
    expected = local.date() if local.hour > BACKUP_AT_HOUR else local.date() - timedelta(days=1)
    last = c.execute(text("SELECT max(day) FROM clock_marks WHERE name = 'backup_ok'")).scalar()
    if last is not None and last >= expected:
        return []
    return [f"backup: the last one to succeed was {last or 'never'} "
            "(the worker log says 'backup failed' and why: an R2 secret, the bucket, or pg_dump)"]


def agent_lines(c, now: datetime) -> list[str]:
    """What the night's check cannot see: a night that ran clean and an agent
    that wrote nothing (student H and student U, 2026-09-17). Each line says what
    is most likely wrong. Counts and opaque ids only, like the rest."""
    from studybuddy_server import careers, oauth       # as check() imports it: on use
    lines: list[str] = []
    for r in c.execute(text(
            "SELECT s.id, s.state, "
            " count(*) FILTER (WHERE w.created_at < :stale) AS waiting, "
            # An item under a live claim is being written, not left (Codex, 2026-10-05).
            " count(*) FILTER (WHERE w.created_at < :stalled AND NOT (w.status = 'claimed' AND w.claimed_until >= :now)) AS stalled, "
            " count(*) FILTER (WHERE w.status = 'claimed' AND w.claimed_until < :dropped) AS abandoned, "
            " string_agg(DISTINCT w.kind, ', ') FILTER (WHERE (w.created_at < :stalled "
            "  AND NOT (w.status = 'claimed' AND w.claimed_until >= :now)) "
            "  OR (w.status = 'claimed' AND w.claimed_until < :dropped)) AS kinds, "
            f" (SELECT count(*) FROM connector_tokens t WHERE t.student_id = s.id AND t.{oauth.AGENT_GRANT}) AS tokens, "
            " (SELECT max(t.last_used) FROM connector_tokens t WHERE t.student_id = s.id) AS used, "
            # The agent at work, as admin_health reads it (0121): a run's calls, never the dashboard the
            # student opened, which stamps the token too (137044f7, 2026-10-15: two days with no run read active).
            " (SELECT max(a.at) FROM agent_calls a WHERE a.student_id = s.id AND (a.tool IN "
            "  ('list_work', 'get_item') OR (a.tool = 'report_run' AND a.ok) OR (a.tool LIKE 'submit\\_%' "
            "  AND a.tool NOT IN ('submit_handed_notes', 'submit_prior_gpa', 'submit_timetable')))) AS worked "
            "FROM students s JOIN work_items w ON w.student_id = s.id AND w.status IN ('queued', 'claimed') "
            # Only what list_work offers: Careers items wait unoffered while Careers is off (Codex, 2026-10-05).
            f"AND (w.kind NOT IN ({careers.KINDS_SQL}) OR coalesce((SELECT p.careers_on FROM preferences p "
            "WHERE p.student_id = s.id), false)) "
            # A free week is waitlist in the row (2026-10-05: three such queues sat unseen); a sign-up who
            # never connected an agent is not yet anyone's to chase.
            "WHERE s.state IN ('active', 'waitlist') GROUP BY s.id, s.state ORDER BY s.id"),
            {"stale": now - AGENT_QUIET, "stalled": now - STALLED, "dropped": now - CLAIM_ABANDONED, "now": now}).all():
        if r.state == "waitlist" and not r.tokens:
            continue
        if r.worked is not None and r.worked > now - AGENT_QUIET:
            # The agent calls StudyBuddy and still leaves work (Ari's six find_posting items, 2026-10-05).
            if r.stalled or r.abandoned:
                parts = ([f"{r.stalled} waiting over 3 days"] if r.stalled else []) + \
                        ([f"{r.abandoned} claimed and abandoned"] if r.abandoned else [])
                lines.append(f"student {str(r.id)[:8]}: agent active but leaves work ({r.kinds}): "
                             f"{', '.join(parts)} (it neither submits nor skips them)")
            continue
        if not r.waiting:
            continue
        if not r.tokens:
            why = "no agent connected (the agent step of setup was never done)"
        elif r.used is None:
            why = "connector authorised but never used (the scheduled task was likely never created)"
        elif r.worked is None:
            why = "the agent opens StudyBuddy but has never run (the scheduled task was likely never created)"
        else:
            why = f"no run for {int((now - r.worked).total_seconds() // 3600)}h (the scheduled task is not firing)"
        dropped = f"; {r.abandoned} claimed and abandoned (a run died part way)" if r.abandoned else ""
        lines.append(f"student {str(r.id)[:8]}: {r.waiting} item(s) waiting, {why}{dropped}")
    for r in c.execute(text(
            "SELECT student_id, changes FROM runs WHERE kind = 'connector' AND started_at >= :since "
            "ORDER BY student_id"), {"since": now - ONCE}).all():
        skipped = r.changes.get("skipped") if isinstance(r.changes, dict) else None
        n = sum(1 for why in (skipped or {}).values()
                if any(word in str(why).lower() for word in POLICY_WORDS)) if isinstance(skipped, dict) else 0
        if n:
            lines.append(f"student {str(r.student_id)[:8]}: agent skipped {n} item(s) citing the AI policy "
                         "(StudyBuddy quotes none since 2026-10-13: it read a ban in the assignment or syllabus text itself)")
    for r in c.execute(text(
            "SELECT s.id, count(*) AS n FROM students s JOIN enrolments e ON e.student_id = s.id "
            "JOIN courses co ON co.id = e.course_id "
            "WHERE s.state = 'active' AND e.active AND NOT e.dropped AND NOT e.no_syllabus "
            f"AND {READING_ID} IS NULL AND s.created_at < :after AND s.created_at >= :before "
            "GROUP BY s.id ORDER BY s.id"),
            {"after": now - UNREAD_AFTER, "before": now - UNREAD_AFTER - ONCE}).all():
        lines.append(f"student {str(r.id)[:8]}: {r.n} course(s) with no syllabus read after two nights "
                     "(none on Canvas, so an upload; or a name the extractor misses)")
    return lines


def send(message: str, url: str | None = None, post: Callable = httpx.post, title: str = "StudyBuddy") -> bool:
    """POST the message; True when it went. No URL means log only."""
    url = url if url is not None else os.environ.get("STUDYBUDDY_ALERT_URL", "")
    if not url:
        log.warning("no STUDYBUDDY_ALERT_URL; alert text follows\n%s", message)
        return False
    resp = post(url, content=message.encode(), headers={"Title": title, "Priority": "high"}, timeout=20)
    ok = 200 <= getattr(resp, "status_code", 0) < 300
    if not ok:
        log.error("alert POST returned %s", getattr(resp, "status_code", "?"))
    return ok


def heartbeat(url: str | None = None, post: Callable = httpx.post) -> bool:
    """Tell the dead-man's switch the night ran."""
    url = url if url is not None else os.environ.get("STUDYBUDDY_HEARTBEAT_URL", "")
    if not url:
        return False
    try:
        return 200 <= post(url, timeout=10).status_code < 300
    except Exception:                                 # noqa: BLE001 - the switch will notice
        log.exception("heartbeat failed")
        return False


def run_check(engine: Engine, now: datetime | None = None, post: Callable = httpx.post,
              quiet_when_ok: bool = True) -> Report:
    report = check(engine, now)
    now = now or datetime.now(CAMPUS)
    if now.day == 1:
        # The first of the month: what the referral ledger owes, for the
        # hand payout. A reminder, not a problem, so it never fails the check.
        try:
            from studybuddy_server.billing import owed_summary
            cents, months, people = owed_summary(engine)
            if cents or months:
                send(f"Referral rewards due: ${cents / 100:.0f} and {months} free month(s) to {people} student(s). "
                     "See /admin/referrals.", post=post, title="StudyBuddy payouts")
        except Exception:                             # noqa: BLE001
            log.exception("payout reminder failed")
    try:
        # A referral reward not yet announced (decision 2026-09-30): counts and a link, never a name,
        # and stamped only once the push went, so each is told once.
        with engine.begin() as c:
            new = c.execute(text("SELECT id, kind, amount_cents FROM referrals "
                                 "WHERE status = 'owed' AND stage >= 0 AND notified_at IS NULL")).all()
            if new:
                months = sum(1 for r in new if r.kind == "month")
                cash = sum(r.amount_cents for r in new if r.kind != "month")
                if send(f"{len(new)} referral reward(s) to approve: {months} free month(s), ${cash / 100:.0f} cash. "
                        "See /admin/referrals.", post=post, title="StudyBuddy rewards"):
                    c.execute(text("UPDATE referrals SET notified_at = now() WHERE id = ANY(:ids)"),
                              {"ids": [r.id for r in new]})
    except Exception:                                 # noqa: BLE001 - a reminder, never the check's failure
        log.exception("reward announcement failed")
    if report.ok and quiet_when_ok:
        log.info(report.text())
    else:
        send(report.text(), post=post, title="StudyBuddy night" if report.ok else "StudyBuddy night: attention")
    return report


def main() -> int:
    from studybuddy_server.db import migrate_engine

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    report = run_check(migrate_engine())
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
