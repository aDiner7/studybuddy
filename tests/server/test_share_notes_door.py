"""The share at the win (decision 2026-11-19): a Muse student has no StudyBuddy page to press Share on, so studybuddy_write
what "share" makes the same /n/ link for their own finished notes, for them to send. Only notes, only their own."""
import re

import pytest
from sqlalchemy import text

from studybuddy_server import shared_notes, tools
from tests.server.test_documents import _student, _submission


def _share(app_engine, sid, sub):
    return tools.call(app_engine, sid, "studybuddy_write", {"what": "share", "args": {"id": str(sub)}})


def test_a_students_finished_notes_get_a_link_that_opens_signed_out(owner_engine, app_engine):
    sid = _student(owner_engine)
    note = _submission(app_engine, sid, "notes", "# Chapter 2\n\nForce.", {"quiz": []})
    link = _share(app_engine, sid, note)["link"]
    token = re.fullmatch(r".*/n/([A-Za-z0-9_-]{20,})", link)[1]
    shown = shared_notes.open_link(app_engine, token)
    assert shown is not None and shown.referral_code, "the page carries the student's invite"
    assert _share(app_engine, sid, note)["link"] == link, "asked twice, one link"


def test_a_mock_exam_or_someone_elses_notes_is_refused(owner_engine, app_engine):
    sid, other = _student(owner_engine), _student(owner_engine)
    paper = _submission(app_engine, sid, "mock_exam", "# Midterm", {"answer_key": "1. ma"},
                        title="PHY-1021: Midterm mock", item_kind="mock_exam")
    theirs = _submission(app_engine, other, "notes", "# Theirs", {"quiz": []})
    for sub in (paper, theirs):
        with pytest.raises(tools.ToolError, match="own finished notes"):
            _share(app_engine, sid, sub)


def test_the_door_is_listed_with_its_ask_first_rule():
    _, _, says = tools.DOOR_WRITES["share"]
    assert "Only on the student's yes" in says and "Never send it for them" in says


def test_the_student_can_share_without_their_name(owner_engine, app_engine):
    """Codex pass 3 (P3-2): the page shows the sharer's first name unless they ask it not to, as the web Share does."""
    sid = _student(owner_engine)
    note = _submission(app_engine, sid, "notes", "# Chapter 3\n\nWork.", {"quiz": []})
    link = tools.call(app_engine, sid, "studybuddy_write", {"what": "share", "args": {"id": str(note), "anonymous": True}})
    token = link["link"].rsplit("/n/", 1)[1]
    assert shared_notes.open_link(app_engine, token).first_name is None
    _, _, says = tools.DOOR_WRITES["share"]
    assert "first name" in says


def test_asking_again_without_the_name_hides_it_on_the_link_already_shared(owner_engine, app_engine):
    """Train 93 review (P2): a chapter shared by name, then asked for without it, must not keep showing the name.
    A repeat share only ever moves the link toward anonymous; it never puts a hidden name back."""
    sid = _student(owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET name = 'Dana Reyes' WHERE id = :s"), {"s": sid})
    note = _submission(app_engine, sid, "notes", "# Chapter 4\n\nRates.", {"quiz": []})
    named = _share(app_engine, sid, note)["link"]
    token = named.rsplit("/n/", 1)[1]
    assert shared_notes.open_link(app_engine, token).first_name == "Dana"
    hidden = tools.call(app_engine, sid, "studybuddy_write", {"what": "share", "args": {"id": str(note), "anonymous": True}})
    assert hidden["link"] == named, "the same link, so a classmate who has it still gets in"
    assert shared_notes.open_link(app_engine, token).first_name is None
    _share(app_engine, sid, note)                     # asked again by name: stays hidden
    assert shared_notes.open_link(app_engine, token).first_name is None
