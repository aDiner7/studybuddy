"""The code a form emails, fetched inside the sitting (decision 2026-11-04).

A board proves the applicant's address by emailing a code the form then
waits on, and the code dies in about fifteen minutes. StudyBuddy holds no mail
scope (decision 2026-09-13): the student's Gmail is read by the student's
own agent, the same access careers_mark already trusts for what an employer
answered. So the code used to travel through the student, or through the
chat, and aged out on the way — three of seven applications in the first
live sitting (2026-10-21).

The scoped way through is a claim. The agent, mid-sitting on the one job,
asks StudyBuddy for that job; StudyBuddy checks the job is one it hands over to fill
and answers with the vendor's sender domain and the moment the window
opened — nothing else. The agent searches its own Gmail for exactly that,
types the code into the form itself, and reports back the message's sender
and received time. The code never comes to StudyBuddy, and neither does any part
of the message. The claim is the audit and the bound both: one job, one
vendor, one short window, a few a day, and spent by the report, so this
cannot be walked into a way of asking for codes in general.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import Engine, text

from studybuddy_server import answers
from studybuddy_server.db import student_scope

CLAIM_MINUTES = 20          # a claim outlives the code it waits for: the code dies in about fifteen
GRACE_MINUTES = 2           # the form may ask a breath before the agent calls, so the window opens just before
PER_LEAD_DAY = 3            # claims for one job in a day: a sitting that needs a fourth is stuck another way
PER_STUDENT_DAY = 10        # and for the student: a sitting fills SITTING_MAX forms at most

# The vendors' own application hosts (answers.APPLY_HOSTS) and the domain their mail comes from: the search the
# claim hands out is that domain and nothing narrower, because a vendor sends from more than one of its own
# subdomains; the window and the job are what scope it.
VENDORS = {"boards.greenhouse.io": ("greenhouse", "greenhouse.io"),
           "job-boards.greenhouse.io": ("greenhouse", "greenhouse.io"),
           "jobs.lever.co": ("lever", "lever.co"),
           "jobs.ashbyhq.com": ("ashby", "ashbyhq.com")}


def _vendor(posting_url: str | None) -> tuple[str, str] | None:
    """(vendor, sender domain) for a posting's address, or None when it is not on a vendor's own host."""
    if not posting_url:
        return None
    try:
        host = urlsplit(posting_url).hostname
    except ValueError:
        return None
    return VENDORS.get(host or "")


def _job(c: Any, sid: uuid.UUID, key: str) -> tuple[Any, tuple[str, str]]:
    """The job, checked as careers_form checks one it reads: only a job StudyBuddy hands over to fill, not yet sent,
    not closed. Raises ValueError, with words the agent can act on."""
    row = c.execute(text("SELECT posting_url, posting_source, sent_at, closed_at FROM job_leads "
                         "WHERE student_id = :s AND lead_key = :k FOR UPDATE"), {"s": sid, "k": key}).first()
    if row is None:
        raise ValueError("there is no such job: give the lead from get_application")
    if not answers._employers(row.posting_url, row.posting_source):
        raise ValueError("this job is not one StudyBuddy hands over to fill: a code is claimed only for a form "
                         "get_application gave you")
    if row.sent_at is not None:
        raise ValueError("this application was already sent: no code is needed")
    if row.closed_at is not None:
        raise ValueError("this job is closed: no code is needed")
    got = _vendor(row.posting_url)
    if got is None:                       # _employers passed, so its host is one of the four; belt and braces
        raise ValueError("StudyBuddy does not know this board's mail domain: fill this one with the student")
    return row, got


def _spec(row: Any, vendor: str, domain: str) -> dict:
    since = row.requested_at - timedelta(minutes=GRACE_MINUTES)
    return {"claim": row.id, "vendor": vendor, "from_domain": domain,
            "since": since.isoformat(), "claim_expires": row.expires_at.isoformat(),
            "then": "Search the student's Gmail through your own Gmail connector: the newest message from "
                    f"{domain} received at or after {since.isoformat()}, and no other search. Type its code "
                    "into the form yourself, then call careers_form_code again with this lead_key and found: "
                    "that message's sender and received time. Never send the code to StudyBuddy, and never ask "
                    "the student to relay it: it dies in about fifteen minutes."}


def claim(engine: Engine, sid: uuid.UUID, key: str, client: str = "") -> dict:
    """Open the claim for one job's code, or hand back the one already open: a call retried inside the sitting
    is the same claim, not a second bite at the caps. Raises ValueError."""
    if not isinstance(key, str) or not key:
        raise ValueError("lead_key is the job's lead, from get_application")
    now = datetime.now(timezone.utc)
    with student_scope(engine, sid) as c:
        _, (vendor, domain) = _job(c, sid, key)
        live = c.execute(text("SELECT id, requested_at, expires_at FROM form_code_claims WHERE student_id = :s "
                              "AND lead_key = :k AND used_at IS NULL AND expires_at > :now "
                              "ORDER BY requested_at DESC LIMIT 1"),
                         {"s": sid, "k": key, "now": now}).first()
        if live is not None:
            return {"lead_key": key, **_spec(live, vendor, domain)}
        per_lead, per_student = c.execute(text(
            "SELECT count(*) FILTER (WHERE lead_key = :k), count(*) FROM form_code_claims "
            "WHERE student_id = :s AND requested_at >= :day"),
            {"s": sid, "k": key, "day": now - timedelta(days=1)}).one()
        if per_lead >= PER_LEAD_DAY:
            raise ValueError(f"StudyBuddy has already claimed {PER_LEAD_DAY} codes for this job in a day: the form's "
                             "own resend, or the student, is the way now")
        if per_student >= PER_STUDENT_DAY:
            raise ValueError(f"StudyBuddy has already claimed {PER_STUDENT_DAY} codes for this student in a day: "
                             "that is more sittings than a day holds")
        row = c.execute(text(
            "INSERT INTO form_code_claims (student_id, lead_key, client, vendor, sender_domain, expires_at) "
            "VALUES (:s, :k, :cl, :v, :d, :e) RETURNING id, requested_at, expires_at"),
            {"s": sid, "k": key, "cl": client[:100], "v": vendor, "d": domain,
             "e": now + timedelta(minutes=CLAIM_MINUTES)}).first()
    return {"lead_key": key, **_spec(row, vendor, domain)}


def report(engine: Engine, sid: uuid.UUID, key: str, sender: str, received: datetime) -> dict:
    """Spend the claim on the message the agent found: its sender and received time only, checked against the
    claim's own domain and window, so the audit says which message's code was used without StudyBuddy ever holding
    it. One report spends one claim. Raises ValueError."""
    if not isinstance(key, str) or not key:
        raise ValueError("lead_key is the job's lead, from get_application")
    domain = sender.rsplit("@", 1)[-1].strip().lower() if isinstance(sender, str) and "@" in sender else ""
    with student_scope(engine, sid) as c:
        # The claim is the authority here, not the job's state now: it could only be opened while the job was
        # StudyBuddy's to fill, and the student may have pressed Submit since — the code was still this job's. The
        # domain and window checked are the claim's own, as opened.
        live = c.execute(text("SELECT id, requested_at, expires_at, sender_domain FROM form_code_claims "
                              "WHERE student_id = :s AND lead_key = :k AND used_at IS NULL "
                              "ORDER BY requested_at DESC LIMIT 1"), {"s": sid, "k": key}).first()
        if live is None:
            raise ValueError("no code was claimed for this job: call careers_form_code for the claim first")
        want = live.sender_domain
        if not domain or (domain != want and not domain.endswith("." + want)):
            raise ValueError(f"that message is not from {want}: the claim is for the board's own mail only")
        if not live.requested_at - timedelta(minutes=GRACE_MINUTES) <= received <= live.expires_at:
            raise ValueError("that message is outside the claim's window: report the code the form asked for "
                             "in this sitting, or claim again")
        spent = c.execute(text("UPDATE form_code_claims SET used_at = now(), found_sender = :f, "
                               "found_received = :r WHERE id = :i AND used_at IS NULL"),
                          {"i": live.id, "f": sender.replace("\x00", "")[:200], "r": received}).rowcount
    if not spent:
        raise ValueError("that claim was already spent: one claim, one code")
    return {"lead_key": key, "recorded": True}
