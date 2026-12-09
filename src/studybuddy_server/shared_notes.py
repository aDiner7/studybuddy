"""A chapter shared with the class (decision 2026-10-06).

The sharer makes one link to one chapter's notes from their own StudyBuddy page;
a classmate opens it signed out and sees the notes, the quiz's questions, and
one way in, the sharer's referral link. Only notes are shared: the database
door (`share_notes`, migration 0095) refuses a draft or a mock exam.
"""
from __future__ import annotations

import html
import re
import secrets
import uuid
from dataclasses import dataclass

from sqlalchemy import Engine, text

from studybuddy_server import billing, documents
from studybuddy_server.db import student_scope

TOKEN = re.compile(r"[A-Za-z0-9_-]{20,64}\Z")
COOKIE = "studybuddy_share"          # the link a visitor came from, counted if they sign up


@dataclass(frozen=True)
class Shared:
    title: str
    chapter: str
    content: str
    quiz: list
    first_name: str | None
    referral_code: str | None


def live(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> dict | None:
    """The chapter's live link and its counts, or None."""
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT token, anonymous, views, signups FROM shared_notes "
                             "WHERE submission_id = :i AND revoked_at IS NULL"), {"i": submission_id}).mappings().first()
    return dict(row) if row else None


def share(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID, anonymous: bool) -> str | None:
    """The chapter's link, made once; None when it is not this student's notes."""
    billing.referral_code(engine, sid)          # the page's way in needs the sharer's code
    with student_scope(engine, sid) as c:
        return c.execute(text("SELECT share_notes(:i, :a, :t)"),
                         {"i": submission_id, "a": anonymous, "t": secrets.token_urlsafe(16)}).scalar()


def turn_off(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> None:
    with student_scope(engine, sid) as c:
        c.execute(text("SELECT turn_off_shared_notes(:i)"), {"i": submission_id})


def open_link(engine: Engine, token: str) -> Shared | None:
    """What a classmate sees, counted as a view; None for a link that is off or never was."""
    if not TOKEN.match(token):
        return None
    with engine.begin() as c:
        row = c.execute(text("SELECT * FROM open_shared_notes(:t)"), {"t": token}).mappings().first()
    return Shared(row["title"], row["chapter"] or "", row["content"], list(row["quiz"] or []),
                  row["first_name"], row["referral_code"]) if row else None


def count_signup(engine: Engine, sid: uuid.UUID, token: str) -> None:
    if TOKEN.match(token):
        with student_scope(engine, sid) as c:
            c.execute(text("SELECT count_share_signup(:t)"), {"t": token})


def totals(billing_db: Engine) -> tuple[int, int, int]:
    """Links ever made, opens, and sign-ups they brought: the admin's line."""
    with billing_db.connect() as c:
        return tuple(c.execute(text("SELECT * FROM share_totals()")).one())


def body(shared: Shared, join: str) -> str:
    """The shared page's body. A diagram is drawn for the sharer alone, so it is left out;
    the quiz shows its questions, and the answers wait for sign-up."""
    esc = html.escape
    notes = re.sub(r"\A\s*# [^\n]*\n", "", shared.content)
    notes = documents.mermaid_sub("", notes)
    inner = documents.to_html(documents.Doc(shared.title, notes), heading=False)
    who = f"{esc(shared.first_name)}'s notes" if shared.first_name else "A classmate's notes"
    out = (f"<p class=tkl>{who}, shared from StudyBuddy</p><h1>{esc(shared.title)}</h1>{inner}")
    if shared.quiz:
        qs = "".join(f"<li>{esc(str(q.get('question', '')))}</li>" for q in shared.quiz if isinstance(q, dict))
        out += (f"<section class=selftest><h2>Self-test</h2><ol>{qs}</ol>"
                f"<p><a href='{esc(join, quote=True)}'>Sign up to check your answers</a></p></section>")
    out += (f"<p><a class=btn href='{esc(join, quote=True)}'>Get notes like these for every chapter</a></p>"
            "<p class=dim>StudyBuddy connects your Canvas to your own AI, so it can write notes like these for each of your classes when you ask. StudyBuddy is free.</p>")
    return out
