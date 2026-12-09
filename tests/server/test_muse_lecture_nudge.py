"""Muse suggests the Send to StudyBuddy shortcut (Ari, 2026-11-12): while a set-up student has handed StudyBuddy no lecture
in 14 days, whoami for Muse carries `lectures`, the suggestion and the walkthrough. Muse reports each offer and an
explicit no; whoami holds it back 14 days after an offer and 120 after a no (Ari, 2026-11-16).
A lecture sent by the shortcut (a recording) or filed from a transcript (a note from_lecture) ends it."""
import json
import uuid

from sqlalchemy import text

from studybuddy_server import mcp, tools
from studybuddy_server.db import student_scope
from tests.server.test_connector import _connect, _tool
from tests.server.test_dashboard import client  # noqa: F401
from tests.server.test_onboarding_in_claude import _fresh
from tests.server.test_onboarding_in_muse import MUSE_REDIRECT, _canvas


def _set_up(client, app_engine, name="Muse", redirect=MUSE_REDIRECT):
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, name, redirect) if redirect else _connect(client, name)
    _tool(client, tok["access_token"], "studybuddy_write", {"what": "setup", "args": {"window": "evening", "night": "yes", "gmail": "connected", "drive": "connected"}})
    return sid, tok["access_token"]


def _course(owner_engine):
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        return c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                              "VALUES (:u, :c, 'COM-1320', 'x') RETURNING id"),
                         {"u": uni, "c": 700000 + uuid.uuid4().int % 100000}).scalar_one()


def test_muse_is_handed_the_walkthrough_while_no_lecture_has_come(client, app_engine):
    _, tok = _set_up(client, app_engine)
    who, err = _tool(client, tok, "whoami")
    assert not err and "setup" not in who
    assert who["lectures"] == tools.LECTURES_MUSE
    for step in ("Voice Memos", "Copy Transcript", "Send to StudyBuddy", "\"helper_token\""):
        assert step in tools.LECTURES_MUSE


def test_a_shortcut_lecture_ends_the_suggestion(client, app_engine, owner_engine):
    sid, tok = _set_up(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO recordings (student_id, course_id, filename, posted_on, content_hash, text) "
                       "VALUES (:s, :c, 'pasted', current_date, 'h', 'words')"), {"s": sid, "c": _course(owner_engine)})
    who, _ = _tool(client, tok, "whoami")
    assert "lectures" not in who


def _note(app_engine, owner_engine, sid, meta):
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'notes', :c, 'h', 'X: y', '{}', 'done') RETURNING id"),
                         {"s": sid, "c": _course(owner_engine)}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', 1, 'h', 'n', :m)"), {"s": sid, "i": item, "m": json.dumps(meta)})


def test_a_note_from_a_lecture_ends_the_suggestion(client, app_engine, owner_engine):
    sid, tok = _set_up(client, app_engine)
    _note(app_engine, owner_engine, sid, {"from_lecture": True})
    who, _ = _tool(client, tok, "whoami")
    assert "lectures" not in who


def test_an_odd_from_lecture_never_breaks_whoami(client, app_engine, owner_engine):
    sid, tok = _set_up(client, app_engine)
    _note(app_engine, owner_engine, sid, {"from_lecture": "unknown"})       # Codex P2: no cast that throws
    who, err = _tool(client, tok, "whoami")
    assert not err and who["lectures"] == tools.LECTURES_MUSE


def test_an_old_lecture_does_not_end_it(client, app_engine, owner_engine):
    sid, tok = _set_up(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO recordings (student_id, course_id, filename, posted_on, content_hash, text, created_at) "
                       "VALUES (:s, :c, 'pasted', current_date - 20, 'h', 'words', now() - interval '20 days')"),
                  {"s": sid, "c": _course(owner_engine)})
    who, _ = _tool(client, tok, "whoami")
    assert who["lectures"] == tools.LECTURES_MUSE


def test_only_muse_is_handed_it(client, app_engine):
    _, tok = _set_up(client, app_engine, "Claude", None)
    who, _ = _tool(client, tok, "whoami")
    assert "lectures" not in who


def test_the_instructions_say_it_once_and_never_in_a_run_alone():
    told = mcp.instructions(False, True, "muse")
    assert "whoami gives `lectures`" in told
    assert "from_lecture" in told, "a pasted transcript is marked a lecture, so the suggestion ends"


# The offer's cadence (Ari, 2026-11-16): Muse reports each offer and an explicit no with studybuddy_write "lectures";
# after an offer whoami holds it back 14 days, and after a no it holds it back a semester (120 days).

def _said(client, tok, said):
    return _tool(client, tok, "studybuddy_write", {"what": "lectures", "args": {"said": said}})


def _ago(owner_engine, sid, column, days):
    with owner_engine.begin() as c:
        c.execute(text(f"UPDATE preferences SET {column} = now() - make_interval(days => :d) WHERE student_id = :s"),
                  {"s": sid, "d": days})


def test_an_offer_holds_it_back(client, app_engine):
    _, tok = _set_up(client, app_engine)
    out, err = _said(client, tok, "offered")
    assert not err, out
    who, _ = _tool(client, tok, "whoami")
    assert "lectures" not in who


def test_it_comes_back_fourteen_days_after_an_offer(client, app_engine, owner_engine):
    sid, tok = _set_up(client, app_engine)
    _said(client, tok, "offered")
    _ago(owner_engine, sid, "lectures_offered_at", 13)
    assert "lectures" not in _tool(client, tok, "whoami")[0]
    _ago(owner_engine, sid, "lectures_offered_at", 14)
    assert _tool(client, tok, "whoami")[0]["lectures"] == tools.LECTURES_MUSE


def test_a_no_holds_it_back_a_semester(client, app_engine, owner_engine):
    sid, tok = _set_up(client, app_engine)
    _said(client, tok, "declined")
    assert "lectures" not in _tool(client, tok, "whoami")[0]
    _ago(owner_engine, sid, "lectures_declined_at", 119)
    assert "lectures" not in _tool(client, tok, "whoami")[0]
    _ago(owner_engine, sid, "lectures_declined_at", 120)
    assert _tool(client, tok, "whoami")[0]["lectures"] == tools.LECTURES_MUSE


def test_only_offered_or_declined_is_taken(client, app_engine):
    _, tok = _set_up(client, app_engine)
    _, err = _said(client, tok, "ignored")
    assert err


def test_muse_is_told_to_report_the_offer_and_only_an_explicit_no():
    assert "\"lectures\"" in tools.LECTURES_MUSE and "\"offered\"" in tools.LECTURES_MUSE
    assert "\"declined\"" in tools.LECTURES_MUSE and "only when they say" in tools.LECTURES_MUSE
    assert "Once in a conversation" in tools.LECTURES_MUSE and "Never in a run with no one here" in tools.LECTURES_MUSE
    assert "once in a conversation" in mcp.instructions(False, True, "muse").split("`lectures`")[1][:120]


def test_an_answer_is_kept_for_a_student_with_no_preferences_row(client, app_engine, owner_engine):
    sid, _ = _set_up(client, app_engine)       # train 76 review P2: an UPDATE alone saved nothing for a missing row
    with owner_engine.begin() as c:            # (on the MCP path careers.muse_on usually makes it first, not always)
        c.execute(text("DELETE FROM preferences WHERE student_id = :s"), {"s": sid})
    assert tools._lectures_said(app_engine, sid, tools.LecturesSaid(said="declined"))["saved"]
    with owner_engine.begin() as c:
        assert c.execute(text("SELECT lectures_declined_at IS NOT NULL FROM preferences WHERE student_id = :s"),
                         {"s": sid}).scalar() is True
