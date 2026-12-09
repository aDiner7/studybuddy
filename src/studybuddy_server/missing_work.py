"""The missing-work email (decision 2026-11-28): StudyBuddy mails a student, at most once a day, the work Canvas newly
marks missing. Canvas's own `submission.missing` flag decides what is missing; StudyBuddy only filters it (not excused,
not handed in, due in the last week, class not hidden, Canvas read in the last 36 hours).

What is missing when StudyBuddy first scans a student is recorded and never mailed (`missing_watch`), so turning this on
mails no backlog. An item is named in an email once, ever (`missing_alerts`). The email is claimed before it goes
and resent word for word under the same idempotency key until Resend answers, as the account emails are (outbox).
It shares their stop link and Resend's daily cap. Facts only: no grade, nothing predicted."""
from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Callable

import httpx
from sqlalchemy import Engine, text

from studybuddy_server import campus, outbox

log = logging.getLogger(__name__)
DAILY_CAP = outbox.DAILY_CAP
BUDGET = outbox.BUDGET
LOOKBACK_DAYS = 7
FRESH_HOURS = 36
LOCK = 7_302_118_443              # pg advisory lock key: the missing-work sweep

# Fresh means both: the row was refreshed by an ingest in the window (a class the latest listing could not read, or
# an assignment Canvas no longer returns, keeps its old row), and, for an extension student, the listing that ingest
# read came in the window (ingest bumps every row's fetched_at, so the row alone says when ingest ran, not when Canvas
# was read). A class Canvas no longer lists (`active` false) or the student hid (`dropped`) is out.
_MISSING_NOW = """
SELECT x.course_canvas_id, x.canvas_id AS assignment_id, x.payload->>'name' AS name, co.code,
       (x.payload->>'due_at')::timestamptz AS due_at, x.payload->>'html_url' AS url
FROM canvas_snapshots x
JOIN students s ON s.id = x.student_id
JOIN courses co ON co.canvas_course_id = x.course_canvas_id AND co.university_id = s.university_id
JOIN enrolments e ON e.course_id = co.id AND e.student_id = x.student_id
CROSS JOIN LATERAL (SELECT (SELECT g.fetched_at FROM canvas_snapshots g WHERE g.student_id = x.student_id
                            AND g.endpoint = 'extension_sync'
                            AND NOT EXISTS (SELECT 1 FROM student_secrets t WHERE t.student_id = x.student_id
                                            AND t.canvas_token IS NOT NULL)) AS ext_at) r
WHERE x.student_id = :s AND x.endpoint = 'assignments' AND e.dropped IS NOT TRUE AND e.active
  AND (x.payload->'submission'->>'missing')::boolean IS TRUE
  AND (x.payload->'submission'->>'excused')::boolean IS NOT TRUE
  AND coalesce(x.payload->'submission'->>'workflow_state', '') NOT IN ('submitted', 'graded')
  AND x.payload->>'due_at' IS NOT NULL
  AND (x.payload->>'due_at')::timestamptz <= :now
  AND (x.payload->>'due_at')::timestamptz > :now - make_interval(days => :lookback)
  AND x.fetched_at > :now - make_interval(hours => :fresh)
  AND (r.ext_at IS NULL OR r.ext_at > :now - make_interval(hours => :fresh))
ORDER BY due_at, x.canvas_id
"""


def missing_now(c, sid: uuid.UUID, now: datetime) -> list:
    """The student's assignments Canvas marks missing that the email may name (the decision's filters)."""
    return c.execute(text(_MISSING_NOW), {"s": sid, "now": now, "lookback": LOOKBACK_DAYS,
                                          "fresh": FRESH_HOURS}).all()


def _when(due: datetime, zone: str | None) -> str:
    try:
        local = due.astimezone(campus.zone(zone))
    except campus.UnknownZone:
        local = due.astimezone(campus.zone(campus.DEFAULT))
    return local.strftime("%a %-d %b, %-I:%M %p")


def email(name: str | None, items: list, zone: str | None, stop: str) -> tuple[str, str]:
    """The subject and plain-text body naming each item: its title, class, due time in the student's zone, link."""
    first = (name or "").split(" ")[0] or "there"
    if len(items) == 1:
        i = items[0]
        subject = f"Missing in Canvas: {i.name or 'an assignment'}" + (f" ({i.code})" if i.code else "")
        lede = "Canvas now marks this as missing:"
    else:
        subject = f"Missing in Canvas: {len(items)} assignments"
        lede = "Canvas now marks these as missing:"
    lines = []
    for i in items:
        line = f"- {i.name or 'An assignment'}" + (f" — {i.code}" if i.code else "") + f" — was due {_when(i.due_at, zone)}"
        lines.append(line + (f"\n  {i.url}" if i.url else ""))
    body = (f"Hi {first},\n\n{lede}\n\n" + "\n".join(lines) +
            "\n\nMany courses still take late work. Check the syllabus or ask your professor.\n\n"
            f"--\nStudyBuddy. You get this because it's about your account. Stop these emails: {stop}\n")
    return subject, body


def sweep(engine: Engine, base_url: str, secret: str, now: datetime | None = None,
          post: Callable = httpx.post, clock: Callable[[], float] = time.monotonic) -> int:
    """This hour's missing-work emails, as the owner; how many went. One sweep at a time across workers, under a
    session advisory lock, released as outbox.sweep releases its own."""
    if not os.environ.get("STUDYBUDDY_RESEND_KEY", "").strip():
        return 0
    now = now or datetime.now(timezone.utc)
    with engine.connect() as lock:
        if not lock.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK}).scalar():
            return 0
        try:
            return _sweep(engine, base_url, secret, now, post, clock)
        finally:
            try:
                if not lock.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK}).scalar():
                    lock.invalidate()
            except Exception:                         # noqa: BLE001
                log.exception("missing work: could not release the sweep lock")
                lock.invalidate()


_MAILABLE = ("SELECT s.email, s.name, coalesce(p.run_tz, u.timezone) AS zone FROM students s "
             "LEFT JOIN preferences p ON p.student_id = s.id LEFT JOIN universities u ON u.id = s.university_id "
             "WHERE {who} AND s.state IN ('waitlist', 'active') AND NOT s.emails_off AND s.email IS NOT NULL")


def _sweep(engine: Engine, base_url: str, secret: str, now: datetime, post: Callable,
           clock: Callable[[], float]) -> int:
    day = now.astimezone(campus.zone(campus.DEFAULT)).date()
    with engine.connect() as c:
        room = DAILY_CAP - outbox.spent_today(c)
        ids = [r.id for r in c.execute(text(
            "SELECT id FROM students WHERE state IN ('waitlist', 'active') AND NOT emails_off "
            "AND email IS NOT NULL ORDER BY created_at"))]
    sent, start = 0, clock()
    for sid in ids:
        if clock() - start > BUDGET:
            break
        try:
            with engine.begin() as c:
                # Read again here, so a stop since the list was made is obeyed and a new email goes to a new address.
                # A retry still goes to the address it was first sent to, word for word (outbox's rule).
                who = c.execute(text(_MAILABLE.format(who="s.id = :s")), {"s": sid}).first()
                if who is None:
                    continue
                first_scan = c.execute(text("INSERT INTO missing_watch (student_id) VALUES (:s) "
                                            "ON CONFLICT DO NOTHING RETURNING student_id"), {"s": sid}).first()
                rows = missing_now(c, sid, now)
                for r in rows:
                    c.execute(text("INSERT INTO missing_alerts (student_id, course_canvas_id, assignment_id, baseline) "
                                   "VALUES (:s, :c, :a, :b) ON CONFLICT DO NOTHING"),
                              {"s": sid, "c": r.course_canvas_id, "a": r.assignment_id, "b": first_scan is not None})
                if first_scan is not None:
                    continue                          # the backlog: recorded, never mailed
                # A claim with no answer is retried for 23 hours whatever the date, as outbox's are (Codex pass 1): a
                # 21:00 claim must not lose its items at midnight. Older ones are given up, never resent.
                for gone in c.execute(text("UPDATE missing_digests SET given_up_at = now() WHERE student_id = :s "
                                           "AND sent_at IS NULL AND given_up_at IS NULL "
                                           "AND claimed_at <= now() - interval '23 hours' RETURNING day"), {"s": sid}):
                    # Kept, not deleted (Codex pass 3), so it still holds the student's day and its key; its items
                    # keep their digest_day: given up, never resent (outbox's rule), but never silently.
                    log.warning("missing work: an email claimed on %s was not confirmed sent in 23 hours and was given up",
                                gone.day)
                held = c.execute(text("UPDATE missing_digests SET token = gen_random_uuid(), tried_at = now() WHERE student_id = :s "
                                      "AND sent_at IS NULL AND given_up_at IS NULL AND claimed_at > now() - interval '23 hours' "
                                      "RETURNING token, claim_id, to_addr, subject, body"), {"s": sid}).first()
                retry = held is not None
                if retry:
                    # A retry sends the first attempt's email word for word under the same key (outbox's rule).
                    token, claim, to, subject, body = held.token, held.claim_id, held.to_addr, held.subject, held.body
                else:
                    # One email a rolling day, from when the last one went, or was last tried if no answer came
                    # (Codex passes 2-4): Resend may have taken an attempt whose answer was lost.
                    if c.execute(text("SELECT 1 FROM missing_digests WHERE student_id = :s "
                                      "AND coalesce(sent_at, tried_at) > now() - interval '1 day'"),
                                 {"s": sid}).first():
                        continue
                    # Still missing now, never named in an email, and due after StudyBuddy began watching: anything due
                    # before is backlog however late Canvas was first read (Codex pass 1). Handed in since: dropped.
                    since = c.execute(text("SELECT since FROM missing_watch WHERE student_id = :s"), {"s": sid}).scalar()
                    unnamed = {(a.course_canvas_id, a.assignment_id) for a in c.execute(text(
                        "SELECT course_canvas_id, assignment_id FROM missing_alerts WHERE student_id = :s "
                        "AND NOT baseline AND digest_day IS NULL"), {"s": sid})}
                    fresh = [r for r in rows if (r.course_canvas_id, r.assignment_id) in unnamed and r.due_at > since]
                    if not fresh or room <= 0:
                        continue
                    to = who.email
                    stop = outbox.stop_link(base_url, secret, sid)
                    subject, body = email(who.name, fresh, who.zone, stop)
                    got = c.execute(text("INSERT INTO missing_digests (student_id, day, to_addr, subject, body) "
                                         "VALUES (:s, :d, :to, :sub, :b) ON CONFLICT DO NOTHING RETURNING token, claim_id"),
                                    {"s": sid, "d": day, "to": to, "sub": subject, "b": body}).first()
                    if got is None:
                        continue                      # claimed a moment ago by another sweep
                    token, claim = got.token, got.claim_id
                    c.execute(text("UPDATE missing_alerts SET digest_day = :d WHERE student_id = :s "
                                   "AND (course_canvas_id, assignment_id) IN (SELECT * FROM unnest(:c, :a))"),
                              {"s": sid, "d": day, "c": [r.course_canvas_id for r in fresh],
                               "a": [r.assignment_id for r in fresh]})
                    room -= 1
            stop = outbox.stop_link(base_url, secret, sid)
            outcome = outbox.send(to, subject, body, stop, key=f"studybuddy-missing-{sid}-{claim}", post=post)
            with engine.begin() as c:
                if outcome == outbox.SENT:
                    sent += 1
                    c.execute(text("UPDATE missing_digests SET sent_at = now() WHERE student_id = :s AND token = :t"),
                              {"s": sid, "t": token})
                elif outcome == outbox.REFUSED and not retry:
                    # Only a first attempt's refusal proves nothing went: free its items for the next hour.
                    gone = c.execute(text("DELETE FROM missing_digests WHERE student_id = :s AND token = :t "
                                          "RETURNING day"), {"s": sid, "t": token}).first()
                    if gone:
                        c.execute(text("UPDATE missing_alerts SET digest_day = NULL WHERE student_id = :s "
                                       "AND digest_day = :d"), {"s": sid, "d": gone.day})
        except Exception:                             # noqa: BLE001 - one student's mail never stops the rest
            log.exception("missing work: the email failed for one student")
    return sent
