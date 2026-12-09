"""The weekly check-in (G5): StudyBuddy's one measure of its own worth.

Once a week StudyBuddy mails each active student two questions — about how many
hours StudyBuddy saved them this week, and whether their grades are steady, up, or
down — through the account-email path (outbox.py), under the student's stop
link. The answer is one click from the mail to a page that already has the
pressed answer filled in; the student confirms with the button, so a mail
scanner that follows the link records nothing (the reasoning that keeps the
stop link a POST, 2026-10-08).

The row is written when the mail goes (the denominator of the response rate)
and filled in when the answer comes back. A link is signed with the CSRF
secret over the student and the week, so it needs no session: the one click
authorises the one write.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import logging
import os
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Callable
from urllib.parse import urlencode

import httpx
from sqlalchemy import Engine, text

from studybuddy_server import campus, outbox

log = logging.getLogger(__name__)

GRADES = ("up", "steady", "down")
GRADE_WORDS = {"up": "Up", "steady": "Steady", "down": "Down"}
HOUR_BUCKETS = (0, 1, 2, 3, 5, 8, 12)        # the one-click choices; the form takes any number too
HOURS_MAX = 168                              # a week has 168 hours; more is a typo, not an answer
KIND = "checkin"
LOCK = 7_302_118_442                         # pg advisory lock key: the check-in sweep (outbox's + 1)
DAILY_CAP = 90                               # Resend's free plan sends 100 a day, shared with the account
                                             # emails and missing-work emails: all three count all three tables (outbox.spent_today)
BUDGET = 60                                  # seconds a sweep may take
SEND_FROM_WEEKDAY = 4                        # Friday: ask near the end of the week it asks about


def week_of(when: datetime) -> date:
    """The Monday of `when`'s week, in the campus zone."""
    local = when.astimezone(campus.zone(campus.DEFAULT)).date()
    return local - timedelta(days=local.weekday())


def token(secret: str, sid: uuid.UUID, week: date) -> str:
    return hmac.new(secret.encode(), f"checkin:{sid}:{week.isoformat()}".encode(), hashlib.sha256).hexdigest()[:32]


def parse(s_: str, w: str) -> tuple[uuid.UUID, date]:
    """The student and the week from a link's query, or ValueError for a broken one."""
    return uuid.UUID(s_), date.fromisoformat(w)


def parse_hours(raw: str) -> float | None:
    """A number of hours in range, rounded to the tenth; None for blank or out of range."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        hours = round(float(raw), 1)
    except ValueError:
        return None
    return hours if 0 <= hours <= HOURS_MAX else None


def link(base_url: str, secret: str, sid: uuid.UUID, week: date, **answer: str) -> str:
    """The one-click link, with the pressed answer (h= hours, g= grades) carried for the form to fill in."""
    query = {"s": str(sid), "w": week.isoformat(), "t": token(secret, sid, week), **answer}
    return f"{base_url}/checkin?{urlencode(query)}"


def email(name: str, base_url: str, secret: str, sid: uuid.UUID, week: date, stop: str) -> tuple[str, str]:
    first = (name or "").split(" ")[0] or "there"
    hours = "\n".join(f"  {b} hour{'s' if b != 1 else ''}: {link(base_url, secret, sid, week, h=str(b))}"
                      for b in HOUR_BUCKETS[:-1]) \
        + f"\n  {HOUR_BUCKETS[-1]}+ hours: {link(base_url, secret, sid, week, h=str(HOUR_BUCKETS[-1]))}"
    grades = "\n".join(f"  {GRADE_WORDS[g]}: {link(base_url, secret, sid, week, g=g)}" for g in GRADES)
    both = link(base_url, secret, sid, week)
    body = (f"Hi {first},\n\nTwo quick questions about your week with StudyBuddy. One click each.\n\n"
            f"1. About how many hours did StudyBuddy save you this week?\n{hours}\n\n"
            f"2. Are your grades steady, up, or down?\n{grades}\n\n"
            f"Or answer both at once: {both}\n\n"
            f"--\nStudyBuddy. You get this because it's about your account. Stop these emails: {stop}\n")
    return "How much time did StudyBuddy save you this week?", body


def record(engine: Engine, sid: uuid.UUID, week: date, hours: float | None, grades: str) -> None:
    """Keep the answer, merging with an earlier click this week: hours and grades can arrive apart, and
    the later of either stands. The link stands in for a session, so this writes in the student's own scope."""
    from studybuddy_server.db import student_scope
    grades = grades if grades in GRADES else ""
    with student_scope(engine, sid) as c:
        c.execute(text(
            "INSERT INTO check_ins (student_id, week, hours_saved, grades, answered_at) "
            "VALUES (:s, :w, :h, :g, now()) "
            "ON CONFLICT (student_id, week) DO UPDATE SET "
            "hours_saved = COALESCE(EXCLUDED.hours_saved, check_ins.hours_saved), "
            "grades = CASE WHEN EXCLUDED.grades <> '' THEN EXCLUDED.grades ELSE check_ins.grades END, "
            "answered_at = now()"),
            {"s": sid, "w": week, "h": hours, "g": grades})


_DUE = (
    "SELECT s.id, s.email, s.name FROM students s "
    "WHERE s.state IN ('waitlist', 'active') AND NOT s.emails_off AND s.email IS NOT NULL "
    "AND EXISTS (SELECT 1 FROM milestones m WHERE m.student_id = s.id AND m.name = 'agent_connected' "
    "            AND m.at < now() - interval '1 day') "
    "AND NOT EXISTS (SELECT 1 FROM check_ins ci WHERE ci.student_id = s.id AND ci.week = :w) "
    "ORDER BY s.created_at LIMIT :cap")


def due(c, week: date) -> list:
    """Students owed this week's check-in: active, mailable, connected over a day ago, not yet asked this week."""
    return c.execute(text(_DUE), {"w": week, "cap": DAILY_CAP}).all()


def form(base_url: str, secret: str, sid: uuid.UUID, week: date, pressed_hours: str, pressed_grades: str) -> str:
    """The page the link lands on, with the pressed answer already filled in. A POST records it, so a mail
    scanner that follows the link changes nothing."""
    t = token(secret, sid, week)
    hours = html.escape(pressed_hours, quote=True) if parse_hours(pressed_hours) is not None else ""
    radios = "".join(
        f"<label class=pick><input type=radio name=grades value='{g}'"
        + (" checked" if g == pressed_grades else "") + f"> {GRADE_WORDS[g]}</label>" for g in GRADES)
    return (f"<main class=narrow><h1>Your week with StudyBuddy</h1>"
            f"<p>The week of {week:%-d %b}. Answer either question, or both.</p>"
            f"<form method=post action='/checkin'>"
            f"<input type=hidden name=s value='{sid}'><input type=hidden name=w value='{week.isoformat()}'>"
            f"<input type=hidden name=t value='{t}'>"
            f"<p><label for=hours>About how many hours did StudyBuddy save you this week?</label><br>"
            f"<input id=hours name=hours type=number min=0 max={HOURS_MAX} step=0.5 value='{hours}'></p>"
            f"<fieldset><legend>Are your grades steady, up, or down?</legend>{radios}</fieldset>"
            f"<button class='btn primary'>Send</button></form></main>")


def sweep(engine: Engine, base_url: str, secret: str, now: datetime | None = None,
          post: Callable = httpx.post, clock: Callable[[], float] = time.monotonic) -> int:
    """This week's check-ins, as the owner; how many went. Sent near the week's end (Friday on), once a
    student a week: the row is written only when Resend takes the mail, so it is the response rate's
    denominator. One sweep at a time across workers, under a session advisory lock."""
    if not os.environ.get("STUDYBUDDY_RESEND_KEY", "").strip():
        return 0
    now = now or datetime.now(tz=campus.zone(campus.DEFAULT))
    if now.astimezone(campus.zone(campus.DEFAULT)).weekday() < SEND_FROM_WEEKDAY:
        return 0
    week = week_of(now)
    with engine.connect() as lock:
        if not lock.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK}).scalar():
            return 0
        try:
            return _sweep(engine, base_url, secret, week, post, clock)
        finally:
            try:
                if not lock.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK}).scalar():
                    lock.invalidate()
            except Exception:                         # noqa: BLE001
                log.exception("checkin: could not release the sweep lock")
                lock.invalidate()


def _sweep(engine: Engine, base_url: str, secret: str, week: date, post: Callable,
           clock: Callable[[], float]) -> int:
    with engine.connect() as c:
        rows = due(c, week)
        # The day's Resend budget is shared with the account emails (outbox): count both tables so the two
        # senders together stay under the free plan's 100 a day. Only sends made in the last day count.
        spent = outbox.spent_today(c)
    room = max(0, DAILY_CAP - int(spent))
    sent, made, start = 0, 0, clock()
    for r in rows:
        if made >= room or clock() - start > BUDGET:
            break
        try:
            # The row is claimed before the mail goes, the way the outbox does it: an unknown outcome (Resend
            # took the mail but the answer was lost) then never asks twice and sends a second mail past the
            # idempotency key's day. The student is read again here, so a stop or a new address since the list
            # was made is the one obeyed, and a row is claimed only for one still mailable.
            with engine.begin() as w:
                cur = w.execute(text(
                    "SELECT email, name FROM students WHERE id = :s AND state IN ('waitlist', 'active') "
                    "AND NOT emails_off AND email IS NOT NULL"), {"s": r.id}).first()
                if cur is None:
                    continue
                claimed = w.execute(text("INSERT INTO check_ins (student_id, week) VALUES (:s, :w) "
                                         "ON CONFLICT DO NOTHING RETURNING student_id"),
                                    {"s": r.id, "w": week}).scalar()
                if claimed is None:
                    continue                           # another sweep claimed it a moment ago
            made += 1
            stop = outbox.stop_link(base_url, secret, r.id)
            subject, body = email(cur.name, base_url, secret, r.id, week, stop)
            # A retry sends the same payload under the same key, so Resend sends it once a week however
            # often the sweep asks (outbox's idempotency rule).
            outcome = outbox.send(cur.email, subject, body, stop,
                                  key=f"studybuddy-{KIND}-{r.id}-{week.isoformat()}", post=post)
            if outcome == outbox.SENT:
                sent += 1
            elif outcome == outbox.REFUSED:
                # Only a 4xx proves nothing went: drop the claim so the response rate's denominator stays
                # honest and next week asks again, and give back the budget it took. An unknown keeps it.
                with engine.begin() as w:
                    w.execute(text("DELETE FROM check_ins WHERE student_id = :s AND week = :w "
                                   "AND answered_at IS NULL"), {"s": r.id, "w": week})
                made -= 1
        except Exception:                             # noqa: BLE001 - one student's mail never stops the rest
            log.exception("checkin: the weekly check-in failed for one student")
    return sent
