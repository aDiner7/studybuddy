"""Uploads go into a regular Claude or ChatGPT chat (decision 2026-10-04, the
Upload tab is retired): in the student's own Claude there is no Upload tab;
the Inbox names each class that met this week with no notes since, and each
class with no syllabus, with the words to paste beside the file; and a
syllabus handed over in a chat becomes that student's reading of the class,
checked against its text, which StudyBuddy does not keep."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from studybuddy_server import agentpath, dashboard, extraction, mcp, tools
from studybuddy_server.db import student_scope
from tests.server.test_agent_reads_syllabus import READ, SYL, _grading
from tests.server.test_dashboard import _only, _seed, client  # noqa: F401

THURSDAY = datetime(2026, 9, 17, 12, 0)   # Physics I met Wednesday 16 Sep, 10:00-11:15; its seeded note was written at 03:00 that day


def _page(app_engine, sid, path="/?tab=inbox") -> str:
    return tools.call(app_engine, sid, "studybuddy_read", {"what": "page", "args": {"path": path}})["html"]


def _note(app_engine, sid, at: datetime) -> None:
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'notes', :c, :h, 'PHY-1021: Waves', '{}', 'done') RETURNING id"),
                         {"s": sid, "c": course, "h": uuid.uuid4().hex}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'w', '# Waves', '{}', :at)"), {"s": sid, "i": item, "at": at})


def test_a_class_that_met_with_no_notes_since_is_named_with_the_words_to_paste(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    view = dashboard.load(app_engine, sid, THURSDAY)
    view.in_claude = "https://studybuddy.test"
    inbox = _only(dashboard.render(view, THURSDAY, "inbox", "c"), "inbox")
    assert "No notes yet for <b>Physics I</b> from Wed 16 Sep." in inbox
    assert "Open a regular Claude chat, upload the lecture&#x27;s transcript or recording notes" in inbox
    words = "Here&#x27;s my Physics I lecture from Wed 16 Sep. Write the notes and file them in StudyBuddy."
    assert f"data-copies='{words}'" in inbox and "Copy the words" in inbox
    today = _only(dashboard.render(view, THURSDAY, "now", "c"), "now")
    assert "No notes yet" not in today, "a notice lives in the Inbox"


def test_a_note_written_after_the_class_clears_it_and_an_old_class_is_never_named(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _note(app_engine, sid, datetime(2026, 9, 16, 20, 0, tzinfo=timezone.utc))
    view = dashboard.load(app_engine, sid, THURSDAY)
    assert "No notes yet" not in _only(dashboard.render(view, THURSDAY, "inbox", "c"), "inbox")
    later = THURSDAY + timedelta(days=8)        # the 16th's class is over a week back; the 23rd's has no note since
    view = dashboard.load(app_engine, sid, later)
    inbox = _only(dashboard.render(view, later, "inbox", "c"), "inbox")
    assert "from Wed 16 Sep" not in inbox and "No notes yet for <b>Physics I</b> from Wed 23 Sep." in inbox


def test_in_claude_a_missing_syllabus_says_to_upload_it_into_a_chat(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    view = dashboard.load(app_engine, sid, THURSDAY)
    view.courses = [dict(view.courses[0], extract=None, no_syllabus=False)]
    site = _only(dashboard.render(view, THURSDAY, "inbox", "c"), "inbox")
    assert "Upload the syllabus</a>" in site, "the site's own Settings link is unchanged"
    view.in_claude = "https://studybuddy.test"
    inbox = _only(dashboard.render(view, THURSDAY, "inbox", "c"), "inbox")
    assert "has no syllabus" in inbox and "Upload the syllabus</a>" not in inbox and "say a class has none</a>" in inbox
    assert "Open a regular Claude chat, upload the syllabus" in inbox
    assert "data-copies='Here&#x27;s my syllabus for Physics I. Read it into StudyBuddy.'" in inbox


def test_a_syllabus_handed_over_in_a_chat_becomes_the_students_reading(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    brief = tools.call(app_engine, sid, "studybuddy_read", {"what": "syllabus_brief", "args": {"course": "phy-1021"}})
    assert brief["course"] == "PHY-1021" and brief["rules"] == extraction.PROMPT and "ai_policy" not in str(brief["shape"])
    assert "syllabus_extract" in brief["then"] and "text" in brief["then"]
    got = tools.call(app_engine, sid, "studybuddy_write",
                     {"what": "syllabus_extract", "args": {"course": "PHY-1021", "text": SYL, "extract": READ}})
    assert got["read"] is True and got["course"] == "PHY-1021"
    assert _grading(app_engine, sid) == ["Final", "Homework"]
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM course_materials m JOIN enrolments e ON e.course_id = m.course_id "
                              "WHERE e.student_id = :s AND m.content_hash = :h"),
                         {"s": sid, "h": extraction.text_hash(SYL)}).scalar_one() == 0, "the text is checked, never kept"
    for args in ({"extract": READ}, {"course": "PHY-1021", "extract": READ}, {"text": SYL, "extract": READ}):
        with pytest.raises(tools.ToolError):
            tools.call(app_engine, sid, "studybuddy_write", {"what": "syllabus_extract", "args": args})
    with pytest.raises(tools.ToolError, match="not one of this student's classes"):
        tools.call(app_engine, sid, "studybuddy_write",
                   {"what": "syllabus_extract", "args": {"course": "ECO-1010", "text": SYL, "extract": READ}})


def test_the_instructions_say_a_syllabus_in_a_chat_is_read_in():
    assert "syllabus_brief" in mcp.INSTRUCTIONS and "hands you a class's syllabus" in mcp.INSTRUCTIONS
