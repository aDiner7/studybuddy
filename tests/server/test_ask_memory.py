"""Finn remembers the student's chats (decision 2026-10-03): each question asked in the Ask window
on the StudyBuddy page in Claude is kept with its answer for 30 days, read back by the next ask, private
to the student who asked it, and forgotten at once from Settings."""
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import agentpath, legal, tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401
from tests.server.test_inclaude import _on, _read, _write


def _count(app_engine, sid) -> int:
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT count(*) FROM ask_turns")).scalar_one()


def test_the_privacy_page_says_the_chats_are_kept_thirty_days():
    page = legal.privacy_html("help@example.com", "https://studybuddy.test")
    assert "Ask" in page and "kept 30 days" in page and "forget them all" in page


def test_the_morning_check_prunes_a_quiet_students_old_chats(client, app_engine, owner_engine):
    # A student who chats once and never again keeps nothing past 30 days (review, 2026-10-03).
    sid = _on(owner_engine, app_engine, client)
    with owner_engine.begin() as c:      # chats kept before the page was switched off (2026-11-22)
        c.execute(text("INSERT INTO ask_turns (student_id, question, answer) VALUES (:s, 'old', 'old answer')"), {"s": sid})
        c.execute(text("UPDATE ask_turns SET asked_at = now() - interval '31 days' WHERE student_id = :s"), {"s": sid})
        assert tools.prune_asks(c) >= 1
    assert _count(app_engine, sid) == 0
