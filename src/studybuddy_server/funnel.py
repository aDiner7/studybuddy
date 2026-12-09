"""The setup funnel's steps (tracker G1, migration 0135).

`record(engine, sid, step, action)` keeps the first and latest time a
student reached a step and how many times: `view` when the wizard drew it,
`done` when its form was sent, `click` for a press StudyBuddy can see (Add to
Chrome, Open Claude). With `milestones` (signed_in .. agent_connected) this
gives every step's time from sign-up and its count of presses. Never a
failure: a funnel row that cannot be written is logged and dropped.
"""
from __future__ import annotations

import logging
import re
import uuid
from urllib.parse import urlsplit

from sqlalchemy import Engine, text

from studybuddy_server.db import student_scope

log = logging.getLogger(__name__)

STEPS = ("canvas", "questions", "agent", "claude", "calendar", "first_run")
ACTIONS = ("view", "done", "click", "skip")


def record(engine: Engine, student_id: uuid.UUID, step: str, action: str) -> None:
    if step not in STEPS or action not in ACTIONS:
        raise ValueError(f"unknown funnel event {step!r}/{action!r}")
    try:
        with student_scope(engine, student_id) as c:
            c.execute(text(
                "INSERT INTO onboarding_events (student_id, step, action) VALUES (:s, :st, :a) "
                "ON CONFLICT (student_id, step, action) DO UPDATE SET n = onboarding_events.n + 1, last_at = now()"),
                {"s": student_id, "st": step, "a": action})
    except Exception:                                   # noqa: BLE001 - measuring never breaks setup
        log.warning("funnel event %s/%s for %s not written", step, action, student_id, exc_info=True)


# Where a visitor came from (agent discovery plan, 2026-11-11): the sending host or its utm_source, kept 30 days
# in this cookie and written once on a new account (migration 0172), so the admin dashboard can count the sign-ups
# that AI answers and agents sent. A host only, never a path or a query.
SOURCE_COOKIE = "studybuddy_src"
_HOST = re.compile(r"[a-z0-9][a-z0-9.\-_]{0,63}")


def source(referer: str | None, utm: str | None, home_host: str) -> str | None:
    """The utm_source if it is a plain name, else the referring host when it is not StudyBuddy's own; None for neither."""
    try:
        host = urlsplit(referer or "").hostname or ""
    except ValueError:                                  # a broken Referer is no sender (Codex, 2026-11-11)
        host = ""
    for value in ((utm or "").strip().lower(), host):
        value = value.removeprefix("www.")
        if value and value != home_host.removeprefix("www.") and _HOST.fullmatch(value):
            return value
    return None


def record_source(engine: Engine, student_id: uuid.UUID, src: str) -> None:
    """Once, on an account made in the last hour; never a failure, like record()."""
    if not _HOST.fullmatch(src):
        return
    try:
        with student_scope(engine, student_id) as c:
            c.execute(text("UPDATE students SET signup_source = :v WHERE id = :s AND signup_source IS NULL "
                           "AND created_at > now() - interval '1 hour'"), {"v": src, "s": student_id})
    except Exception:                                   # noqa: BLE001 - measuring never breaks sign-in
        log.warning("signup source for %s not written", student_id, exc_info=True)


def events(engine: Engine, student_id: uuid.UUID) -> dict[tuple[str, str], tuple[object, object, int]]:
    """(step, action) -> (first_at, last_at, n), for this student."""
    with student_scope(engine, student_id) as c:
        return {(r.step, r.action): (r.first_at, r.last_at, r.n) for r in c.execute(text(
            "SELECT step, action, first_at, last_at, n FROM onboarding_events"))}


class Funnel:
    """The funnel's `done` events that a wizard POST does not send: the agent
    step, which the connector's first call earns rather than a form, and the
    first run, which the worker reaches. Each emitted once at the moment the
    corresponding milestone is first recorded, so the step is counted once."""

    @staticmethod
    def agent_connected(engine: Engine, student_id: uuid.UUID, agent_path: bool) -> None:
        """The agent's first call finishes the wizard's agent step — `claude` on
        the agent path (Add StudyBuddy to your chat app), `agent` otherwise
        (`onboarding.current_step`). Called from the one first-call hook, which
        fires once, so the step's `done` is reached once."""
        record(engine, student_id, "claude" if agent_path else "agent", "done")

    @staticmethod
    def first_run(engine: Engine, student_id: uuid.UUID) -> None:
        """The student's first run finished (milestone `first_run_finished`).
        Guard the call on that milestone's first-time return so it is counted
        once."""
        record(engine, student_id, "first_run", "done")
