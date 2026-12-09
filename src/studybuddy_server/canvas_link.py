"""Onboarding step 2: the Canvas token (hosted-behavior §3).

The paste is checked for shape and for the doubled paste the blind
terminal prompt used to cause (kept because a phone paste does the same),
then proved with one GET of /users/self on the university's own Canvas
origin before anything is stored. Only the encrypted blob and the Canvas
user id are written.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

import requests
from sqlalchemy import Engine, text

from studybuddy.canvas_client import CanvasClient, select_current_courses, self_user_id
from studybuddy.config import Settings
from studybuddy.dashboard import display_name
from studybuddy.deadlines import bare_code
from studybuddy_server.crypto import MasterKeys, encrypt, token_context
from studybuddy_server.db import student_scope

# Mirrors SHAPE in scripts/set_canvas_token.py, which is a script and
# cannot be imported.
SHAPE = re.compile(r"^[0-9]+~[A-Za-z0-9]+$")
INSIDE = re.compile(r"[0-9]+~[A-Za-z0-9]+")

Prover = Callable[[str, str], str]
"""(canvas_origin, token) -> Canvas user id, or raise."""

Courses = Callable[[str, str, str], list[str]]
"""(canvas_origin, token, canvas_user_id) -> the current term's course names."""


def course_names(canvas_origin: str, token: str, canvas_user_id: str) -> list[str]:
    """The names on the page the paste lands on (decision 2026-09-16): the
    student sees their own classes the second the token is proved, before
    the first run has started. The same client and term selection as the
    ingest; the ingest's dropped-course exclusion needs the database and
    lands minutes later. A failure here raises, and the caller shows no list."""
    settings = Settings(canvas_base_url=canvas_origin, canvas_token=token, db_path=Path("/nonexistent"),
                        default_target_grade="A-", canvas_term_id=None, licence_canvas_id=canvas_user_id)
    courses = select_current_courses(CanvasClient(settings).all_enrolled_courses())
    return [display_name(c.get("name"), bare_code(c.get("course_code") or "")) for c in courses]


class LinkError(ValueError):
    """The reason the paste was refused; safe to show the student."""


@dataclass(frozen=True)
class Linked:
    canvas_user_id: int
    university_id: uuid.UUID


def _doubled(token: str) -> bool:
    half = len(token) // 2
    return len(token) % 2 == 0 and token[:half] == token[half:] and bool(SHAPE.match(token[:half]))


def token_problem(token: str) -> str:
    if SHAPE.match(token):
        return ""
    if _doubled(token):
        return "That looks like the token pasted twice (two identical copies back to back)."
    return "That does not look like a Canvas token (digits, a tilde, then letters and digits)."


def clean_token(paste: str) -> str:
    """The token inside the paste. Canvas shows it as a line in a dialog and
    a phone selects the label with it ("Token: 1234~ab…"), a quote, a
    trailing newline: one token anywhere in the paste is that token. A
    paste with none, or with two different ones, is returned as is for
    token_problem to name."""
    paste = paste.strip()
    if SHAPE.match(paste) or _doubled(paste):
        return paste
    found = set(INSIDE.findall(paste))
    return found.pop() if len(found) == 1 else paste


OTHER_ACCOUNT = ("That token is for a different Canvas account than the one linked to StudyBuddy. Sign in to Canvas as "
                 "yourself and make the token there.")


def link_canvas(engine: Engine, keys: MasterKeys, student_id: uuid.UUID,
                university_slug: str, token: str, prove: Prover = self_user_id,
                expires_on: date | None = None, nonce: str | None = None) -> Linked:
    """`nonce`, from the one-click code (canvas_click), is used up in the same
    transaction that stores the token, so two presses of one code racing past
    canvas_click's read cannot both land."""
    token = clean_token(token)
    problem = token_problem(token)
    if problem:
        raise LinkError(problem)
    with engine.connect() as c:
        row = c.execute(
            text("SELECT id, canvas_origin FROM universities WHERE slug = :s"),
            {"s": university_slug},
        ).first()
    if row is None:
        raise LinkError("StudyBuddy does not know that university yet.")
    try:
        canvas_id = int(prove(row.canvas_origin, token))
    except (requests.RequestException, ValueError, KeyError) as exc:
        raise LinkError(
            f"{row.canvas_origin} did not accept that token. Create a new one and paste it again."
        ) from exc
    blob = encrypt(token.encode(), keys, token_context(student_id))
    with student_scope(engine, student_id) as c:
        c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"),
                  {"u": row.id, "s": student_id})
        # A login in the referral ledger is pinned to its account (decision 2026-11-14): one counted as a friend, or
        # a referrer's own while they have counted friends, is not moved to another account or swapped.
        if not c.execute(text("SELECT canvas_login_free(:u, :c)"), {"u": row.id, "c": canvas_id}).scalar():
            raise LinkError("That Canvas account is already counted on another StudyBuddy account, or this account's "
                            "friends were counted on a different Canvas account. Link the Canvas account you used.")
        # A new token for an account already linked must be the same Canvas user (train 98 review: the paste form for
        # a lapsing token must not re-bind StudyBuddy to someone else's Canvas), as the extension refuses too.
        linked = c.execute(text("SELECT canvas_user_id FROM student_secrets WHERE student_id = :s"),
                           {"s": student_id}).scalar()
        if linked is not None and int(linked) != canvas_id:
            raise LinkError(OTHER_ACCOUNT)
        if nonce is not None and not c.execute(text(
                "INSERT INTO canvas_click_used (student_id, nonce) VALUES (:s, :n) ON CONFLICT DO NOTHING"),
                {"s": student_id, "n": nonce}).rowcount:
            raise LinkError("That button has been used. Get a fresh one from StudyBuddy's setup page.")
        c.execute(text(
            "INSERT INTO student_secrets (student_id, canvas_token, canvas_user_id, canvas_expires_on, updated_at, "
            "canvas_token_at) VALUES (:s, :t, :cid, :e, now(), now()) "
            "ON CONFLICT (student_id) DO UPDATE SET canvas_token = EXCLUDED.canvas_token, "
            "canvas_user_id = EXCLUDED.canvas_user_id, canvas_expires_on = EXCLUDED.canvas_expires_on, updated_at = now(), "
            "canvas_token_at = now()"
        ), {"s": student_id, "t": blob, "cid": canvas_id, "e": expires_on})
    return Linked(canvas_user_id=canvas_id, university_id=row.id)
