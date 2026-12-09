"""The agent path, an opt-in test (decision 2026-10-02): for a student on
it, their own agent sorts their job leads and reads their syllabi, and the
server's own models skip them. Off for everyone unless an admin turns it on;
everyone off it is served exactly as before the test."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Engine, text

from studybuddy_server.db import student_scope


# The three chats a student picks from at setup, in the order the menu shows them (decision 2026-11-22).
APPS = {"muse": "Muse", "chatgpt": "ChatGPT", "claude": "Claude"}


def app(agent: str | None) -> str:
    """The chat app a student on the agent path sets up and works in (2026-10-03, Ari): their
    saved choice, Muse or ChatGPT if they picked it and Claude otherwise, as before ChatGPT had a page."""
    return agent if agent in ("muse", "chatgpt") else "claude"


def on(c: Any, sid: uuid.UUID) -> bool:
    return bool(c.execute(text("SELECT agent_path FROM preferences WHERE student_id = :s"), {"s": sid}).scalar())


def is_on(engine: Engine, sid: uuid.UUID) -> bool:
    with student_scope(engine, sid) as c:
        return on(c, sid)


def switch(engine: Engine, sid: uuid.UUID, yes: bool) -> bool:
    """Put the student on the agent path or take them off it; whether that changed anything."""
    with student_scope(engine, sid) as c:
        before = on(c, sid)
        c.execute(text("INSERT INTO preferences (student_id, agent_path) VALUES (:s, :y) "
                       "ON CONFLICT (student_id) DO UPDATE SET agent_path = EXCLUDED.agent_path, updated_at = now()"),
                  {"s": sid, "y": yes})
    return before != yes
