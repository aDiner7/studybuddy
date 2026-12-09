"""The onboarding funnel (decision 2026-09-16): the first time each moment
happens for a student, once. Read by nothing in the product; the trial's
stopwatch and a script read it.
"""
from __future__ import annotations

import uuid

from sqlalchemy import Engine, text

from studybuddy_server.db import student_scope

# agent_connected is the agent's first call; agent_scheduled its first finished run (report_run) on
# a later campus day, which is the schedule working (2026-09-25; a run, not a call, since 2026-11-23). first_work is the agent's first
# accepted piece of school work, half of a referred friend's activation (decision 2026-11-14).
NAMES = ("signed_in", "canvas_linked", "first_run_finished", "feed_added", "paid", "agent_connected",
         "agent_scheduled", "mac_opened", "first_work")


def record(engine: Engine, student_id: uuid.UUID, name: str) -> bool:
    """True the first time; False on a repeat, for a deleted account, or
    for a student the app connection is not scoped to. The billing engine
    records `paid` without a scope; the door admits that role by name."""
    if name not in NAMES:
        raise ValueError(f"unknown milestone {name!r}")
    with student_scope(engine, student_id) as c:
        return bool(c.execute(text("SELECT record_milestone(:s, :n)"),
                              {"s": student_id, "n": name}).scalar())


def reached(engine: Engine, student_id: uuid.UUID) -> dict[str, object]:
    """name -> when, for the milestones this student has reached."""
    with student_scope(engine, student_id) as c:
        return dict(c.execute(text("SELECT name, at FROM milestones ORDER BY at")).all())
