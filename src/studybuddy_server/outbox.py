"""Account emails (Ari, 2026-10-08): StudyBuddy mails a student about their own account, never
news, through Resend. The one exception is the missing-work email (missing_work.py, decision
2026-11-28), which shares this module's stop link, send and daily cap. Without STUDYBUDDY_RESEND_KEY nothing is sent, so tests and local runs
mail no one. Each kind goes to a student once (emails_sent), never after their stop link.

A send is claimed before it goes and carries an idempotency key, the student and the kind,
so Resend sends it once however often it is asked within a day (Codex, 2026-10-08: an
answer lost after Resend took the mail was a second email). A first attempt's refusal releases
the claim, a retry's does not;
an unknown outcome keeps it and the next hourly sweep asks again under the same key; a
claim a day old is given up, never resent. A failure never stops the worker."""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import threading
import time
import uuid
from typing import Callable

import httpx
from sqlalchemy import Engine, text

from studybuddy_server import agentpath, campus, naming

log = logging.getLogger(__name__)
RESEND = "https://api.resend.com/emails"
DAILY_CAP = 90                       # Resend's free plan sends 100 a day
DEADLINE = 20                        # seconds for one send, the body included; past it the outcome is unknown
BUDGET = 60                          # seconds a sweep may take; the worker's nights wait behind it
NIGHT = "night_unscheduled"
LOCK = 7_302_118_441              # pg advisory lock key: the outbox sweep
SENT, REFUSED, UNKNOWN = "sent", "refused", "unknown"


def stop_token(secret: str, sid: uuid.UUID) -> str:
    return hmac.new(secret.encode(), f"email-stop:{sid}".encode(), hashlib.sha256).hexdigest()[:32]


def stop_link(base_url: str, secret: str, sid: uuid.UUID) -> str:
    return f"{base_url}/email/stop?s={sid}&t={stop_token(secret, sid)}"


# The night-not-scheduled email's one-click schedule link (G2 activation, 2026-10-22):
# a signed, expiring token in place of paste-this instructions. The expiry is
# baked into the token so an older link cannot be replayed for ever; it is long
# enough that a retry, which resends the first email word for word, still works.
SCHEDULE_TTL = 30 * 86400


def schedule_token(secret: str, sid: uuid.UUID, exp: int) -> str:
    return hmac.new(secret.encode(), f"email-schedule:{sid}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def schedule_link(base_url: str, secret: str, sid: uuid.UUID, exp: int) -> str:
    return f"{base_url}/email/schedule?s={sid}&exp={exp}&t={schedule_token(secret, sid, exp)}"


# Calls to Resend in flight, each on its own thread, so a call starts now or not at all: nothing waits
# in a queue to go out hours later, after a stop or past the idempotency key's day (Codex pass 5).
_INFLIGHT = threading.BoundedSemaphore(4)


def send(to: str, subject: str, body: str, stop: str, key: str, post: Callable = httpx.post) -> str:
    """One plain-text email through Resend: SENT, REFUSED (a 4xx that will not change), or
    UNKNOWN (no answer, a 5xx, a 429, or a 409 for a key still in flight)."""
    api = os.environ.get("STUDYBUDDY_RESEND_KEY", "").strip()
    sender = os.environ.get("STUDYBUDDY_MAIL_FROM", "").strip() or "StudyBuddy <hello@app.studybuddy.example>"
    # A hard deadline on the whole call (Codex pass 4: httpx's timeout is per read, so a trickling body held
    # the sweep). A call past it runs on in its thread; its answer is ignored and the outcome is unknown.
    if not _INFLIGHT.acquire(blocking=False):
        log.warning("outbox: earlier calls to Resend still hang; this one is not made")
        return UNKNOWN
    got: dict = {}

    def call() -> None:
        try:
            got["r"] = post(RESEND, timeout=10, headers={"Authorization": f"Bearer {api}", "Idempotency-Key": key},
                            json={"from": sender, "to": [to], "subject": subject, "text": body,
                                  "headers": {"List-Unsubscribe": f"<{stop}>",
                                              "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}})
        except Exception as exc:                      # noqa: BLE001 - read below as no answer
            got["error"] = exc
        finally:
            _INFLIGHT.release()
    worker = threading.Thread(target=call, name="outbox-send", daemon=True)
    worker.start()
    worker.join(DEADLINE)
    r = got.get("r")
    if r is None:
        log.warning("outbox: no answer from Resend")
        return UNKNOWN
    if r.status_code < 300:
        return SENT
    log.error("outbox: Resend answered %s", r.status_code)
    if r.status_code == 409:
        # A different email under this key means one already went under it; a concurrent one is in flight.
        try:
            name = (r.json() or {}).get("name")
        except Exception:                             # noqa: BLE001
            name = None
        return SENT if name == "invalid_idempotent_request" else UNKNOWN
    return UNKNOWN if r.status_code >= 500 or r.status_code == 429 else REFUSED


_DUE = (
    "SELECT s.id, s.email, s.name, p.agent, p.agent_name, n.run_hour, n.run_tz, "
    "(SELECT count(*) FROM work_items w WHERE w.student_id = s.id AND w.status IN ('queued', 'claimed') "
    # Not an unticked class's stray, which is never started (Codex pass 4, 2026-10-09), nor anything of a
    # hidden class's, even one claimed before the hide (COAST-60).
    " AND NOT EXISTS (SELECT 1 FROM enrolments e WHERE e.student_id = s.id AND e.course_id = w.course_id "
    " AND (e.dropped OR (w.status <> 'claimed' AND w.kind <> 'syllabus' AND NOT e.finn_on)))) AS waiting "
    "FROM students s LEFT JOIN preferences p ON p.student_id = s.id "
    "CROSS JOIN LATERAL (SELECT coalesce(p.run_hour, 2) AS run_hour, coalesce(p.run_tz, "
    "(SELECT u.timezone FROM universities u WHERE u.id = s.university_id), :tz) AS run_tz) n "
    "WHERE {who} AND s.state IN ('waitlist', 'active') AND NOT s.emails_off AND s.email IS NOT NULL "
    "AND EXISTS (SELECT 1 FROM milestones m WHERE m.student_id = s.id AND m.name = 'agent_connected' "
    "            AND m.at < now() - interval '1 day') "
    "AND NOT EXISTS (SELECT 1 FROM emails_sent e WHERE e.student_id = s.id AND e.kind = :k "
    "            AND (e.sent_at IS NOT NULL OR e.claimed_at < now() - interval '23 hours' OR e.claimed_at > now() - interval '50 minutes' AND :fresh)) "
    # No run closed in the student's night in 36 hours, from the app they set up in: whoami's own test.
    "AND NOT EXISTS (SELECT 1 FROM agent_calls a WHERE a.student_id = s.id AND a.tool = 'report_run' AND a.ok "
    "            AND a.at > now() - interval '36 hours' AND (a.client = 'ChatGPT') = (p.agent IS NOT DISTINCT FROM 'chatgpt') "
    f"            AND {campus.night_sql('a.at', 'n.run_tz', 'n.run_hour')}) ")


def spent_today(c) -> int:
    """Emails claimed in the last day by every sender on Resend's free plan: the account emails, the weekly
    check-in (checkin.py) and the missing-work email (missing_work.py), so together they stay under its cap."""
    return int(c.execute(text(
        "SELECT (SELECT count(*) FROM emails_sent WHERE claimed_at > now() - interval '1 day') "
        "+ (SELECT count(*) FROM check_ins WHERE asked_at > now() - interval '1 day') "
        "+ (SELECT count(*) FROM missing_digests WHERE claimed_at > now() - interval '1 day')")).scalar())


def due(c, sid: uuid.UUID | None = None) -> list:
    """Students owed the night email: their agent connected over a day ago and closed no run in
    their night, not told and not stopped; with `sid`, that one student as they are now."""
    sql = _DUE.format(who="s.id = :s" if sid else "true") + ("" if sid else
           # A claim to retry first: the list's limit must never leave one behind (Codex pass 2).
           "ORDER BY EXISTS (SELECT 1 FROM emails_sent e WHERE e.student_id = s.id AND e.kind = :k) DESC, "
           "s.created_at LIMIT :cap")
    return c.execute(text(sql), {"tz": campus.DEFAULT, "k": NIGHT, "cap": DAILY_CAP, "s": sid,
                                 "fresh": sid is None}).all()


def night_email(r, base_url: str, stop: str, schedule: str) -> tuple[str, str]:
    """`schedule` is the one-click link (schedule_link): it schedules StudyBuddy's
    nightly run at the default hour and starts a run now, so the student sets
    it up in a click instead of pasting an ask into their agent (G2, 2026-10-22)."""
    from studybuddy_server import jobs, mcp        # mcp imports app, which imports this module
    agent = r.agent_name or naming.DEFAULT
    when = mcp.night_times(jobs.DEFAULT_NIGHT_HOUR, r.run_tz, 1)[0]
    first = (r.name or "").split(" ")[0] or "there"
    waiting = f" {r.waiting} things are ready for {agent} and waiting." if r.waiting else ""
    body = (f"Hi {first},\n\n{agent} hasn't run overnight yet, so StudyBuddy only works when you press Run.{waiting}\n\n"
            f"Set up StudyBuddy to run overnight in one click. This sets your nightly run to {when} and starts a run "
            f"now, so your work is ready today:\n\n{schedule}\n\n"
            f"To finish, open StudyBuddy and let {agent} schedule itself for that hour: {base_url}/open\n\n"
            f"--\nStudyBuddy. You get this because it's about your account. Stop these emails: {stop}\n")
    return f"{agent} isn't running overnight yet", body


def sweep(engine: Engine, base_url: str, secret: str, post: Callable = httpx.post,
          clock: Callable[[], float] = time.monotonic) -> int:
    """This hour's account emails, as the owner; how many went. Each student is read again just
    before their send, so a stop or a new address since the list was made is the one obeyed."""
    if not os.environ.get("STUDYBUDDY_RESEND_KEY", "").strip():
        return 0
    # One sweep at a time, across workers and hours (Codex pass 3), so the cap has one writer. A session
    # lock, so a worker that dies frees it. It is not what keeps a send single: the claim's token is (pass 4).
    # It needs a real Postgres session: no PgBouncer transaction pooling in front of the database.
    with engine.connect() as lock:
        if not lock.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK}).scalar():
            return 0
        try:
            return _sweep(engine, base_url, secret, post, clock)
        finally:
            # A lock not surely released is a connection thrown away, never one back in the pool still
            # holding it (Codex pass 4); a failure here never hides the sweep's own.
            try:
                if not lock.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK}).scalar():
                    lock.invalidate()
            except Exception:                         # noqa: BLE001
                log.exception("outbox: could not release the sweep lock")
                lock.invalidate()


def _sweep(engine: Engine, base_url: str, secret: str, post: Callable, clock: Callable[[], float]) -> int:
    with engine.connect() as c:
        # The cap is on new emails (Codex pass 2): a claim already made is retried whatever the count. The
        # weekly check-in (checkin.py) shares Resend's day, so its sends count here too (G5).
        room = DAILY_CAP - spent_today(c)
        ids = [r.id for r in due(c)]
    sent, start = 0, clock()
    for sid in ids:
        if clock() - start > BUDGET:
            break
        try:
            with engine.begin() as c:
                now = due(c, sid)
                if not now:
                    continue
                r = now[0]
                stop = stop_link(base_url, secret, sid)
                schedule = schedule_link(base_url, secret, sid, int(time.time()) + SCHEDULE_TTL)
                subject, body = night_email(r, base_url, stop, schedule)
                # This attempt's token: a retry takes the claim over with a new one, so an older attempt that
                # wakes up later writes its outcome under a token no row holds (Codex pass 4).
                # A retry sends the first attempt's email word for word: the key is Resend's promise for that
                # payload, and a changed one under it is refused (Codex pass 5). Whether to send is read now.
                held = c.execute(text("UPDATE emails_sent SET token = gen_random_uuid() WHERE student_id = :s "
                                      "AND kind = :k AND sent_at IS NULL RETURNING token, to_addr, subject, body"),
                                 {"s": sid, "k": NIGHT}).first()
                retry = held is not None
                if retry:
                    token, to = held.token, held.to_addr
                    subject, body = held.subject, held.body
                else:
                    if room <= 0:
                        continue
                    to = r.email
                    token = c.execute(text("INSERT INTO emails_sent (student_id, kind, to_addr, subject, body) "
                                           "VALUES (:s, :k, :to, :sub, :b) ON CONFLICT DO NOTHING RETURNING token"),
                                      {"s": sid, "k": NIGHT, "to": to, "sub": subject, "b": body}).scalar()
                    if token is None:
                        continue                     # sent, or claimed a moment ago by another sweep
                    room -= 1
            outcome = send(to, subject, body, stop, key=f"studybuddy-{NIGHT}-{sid}", post=post)
            with engine.begin() as c:
                if outcome == SENT:
                    sent += 1
                    c.execute(text("UPDATE emails_sent SET sent_at = now() WHERE student_id = :s AND kind = :k "
                                   "AND token = :t"), {"s": sid, "k": NIGHT, "t": token})
                elif outcome == REFUSED and not retry:
                    # Only a first attempt's refusal proves nothing went (Codex pass 2): a retry follows an
                    # attempt that may have been delivered, so its claim stays and is given up at 23 hours.
                    c.execute(text("DELETE FROM emails_sent WHERE student_id = :s AND kind = :k AND token = :t"),
                              {"s": sid, "k": NIGHT, "t": token})
        except Exception:                             # noqa: BLE001 - one student's mail never stops the rest
            log.exception("outbox: the night email failed for one student")
    return sent
