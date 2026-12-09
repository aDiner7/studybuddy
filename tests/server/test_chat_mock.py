"""A mock exam the student asks for in the conversation (Ari, 2026-11-17): Muse made one as its own PDF, outside
StudyBuddy and without its mark. studybuddy_write what "mock_exam" files it under the student's class, checked and compiled as
a staged paper is, and hands back the PDF link."""
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import documents, mcp, tools
from studybuddy_server.db import student_scope
from tests.server.latex_papers import KEY, PAPER, compiles  # noqa: F401
from tests.server.test_connector import _connect, _sid, _sign_in, _tool, client  # noqa: F401


def _student(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'ECO-1010-261', 'Principles of Economics') RETURNING id"),
                           {"u": uni, "c": 950000 + uuid.uuid4().int % 900_000_000}).scalar_one()
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
    return sid, tok["access_token"]


def _write(client, tok, **args):
    return _tool(client, tok, "studybuddy_write", {"what": "mock_exam", "args": args})


def test_a_mock_asked_for_in_the_chat_is_filed_under_the_class_with_its_pdf(client, app_engine, owner_engine, compiles):
    sid, tok = _student(client, app_engine, owner_engine)
    got, err = _write(client, tok, course="ECO 1010", title="Exam 2 mock paper 2", paper=PAPER, answer_key=KEY)
    assert not err, got
    assert got["title"] == "ECO-1010: Exam 2 mock paper 2" and got["version"] == 1
    assert got["pdf"].endswith(f"/work/{got['id']}.pdf") and compiles == [(PAPER, KEY)]
    name, data, _ = documents.build(app_engine, sid, uuid.UUID(got["id"]), "pdf")
    assert data and len(compiles) == 1, "the PDF was kept when it was handed in"
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT w.status, co.code FROM work_items w JOIN courses co ON co.id = w.course_id "
                              "JOIN submissions s ON s.item_id = w.id WHERE s.id = :i"), {"i": got["id"]}).one()
    assert item.status == "done" and item.code == "ECO-1010-261"
    # Never queued work: the agent's next run does not find it waiting.
    work, _ = _tool(client, tok, "list_work")
    assert all(w["kind"] != "mock_exam" for w in work)
    # It is the student's finished work, to read and revise like any paper.
    finished = tools.call(app_engine, sid, "studybuddy_read", {"what": "finished", "args": {"kind": "mock_exam"}})
    assert [f["id"] for f in finished["finished"]] == [got["id"]]


def test_the_same_title_again_is_its_next_version_and_a_retry_is_the_same_one(client, app_engine, owner_engine, compiles):
    sid, tok = _student(client, app_engine, owner_engine)
    first, _ = _write(client, tok, course="ECO-1010", title="Exam 2 mock", paper=PAPER, answer_key=KEY)
    retry, _ = _write(client, tok, course="eco-1010", title="Exam 2 mock", paper=PAPER, answer_key=KEY)
    assert retry["id"] == first["id"] and retry["version"] == 1
    newer = PAPER.replace("producer", "consumer")
    second, _ = _write(client, tok, course="ECO-1010", title="Exam 2 mock", paper=newer, answer_key=KEY)
    assert second["version"] == 2 and second["id"] != first["id"]
    other, _ = _write(client, tok, course="ECO-1010", title="Final mock", paper=PAPER, answer_key=KEY)
    assert other["version"] == 1


def test_a_paper_that_is_not_latex_or_does_not_compile_files_nothing(client, app_engine, owner_engine, monkeypatch):
    sid, tok = _student(client, app_engine, owner_engine)
    why, err = _write(client, tok, course="ECO-1010", title="Mock", paper="**1.** Q", answer_key="1. A")
    assert err and "\\documentclass" in why
    monkeypatch.setattr(documents, "compile_paper", lambda p, k, timeout=120: (None, "paper: x\n! Missing $ inserted."))
    why, err = _write(client, tok, course="ECO-1010", title="Mock", paper=PAPER, answer_key=KEY)
    assert err and "Missing $" in why
    why, err = _write(client, tok, course="BIO-9999", title="Mock", paper=PAPER, answer_key=KEY)
    assert err and "BIO-9999" in why
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE kind = 'mock_exam'")).scalar() == 0


def test_the_layout_is_one_read_away_and_the_agent_is_told_to_use_it():
    said = mcp.CHAT_TOOLS
    assert "studybuddy_write what \"mock_exam\"" in said and "mock_layout" in said
    whats = {c["what"]: c for c in tools.can()}
    assert "mock_layout" in whats["mock_exam"]["does"] and set(whats["mock_exam"]["args"]) == {
        "course", "title", "paper", "answer_key"}
    assert len(whats["mock_exam"]["does"]) < 900, "whoami carries every description: the layout is read, not listed"


def test_the_layout_read_hands_back_the_brief_layout(client, app_engine, owner_engine):
    sid, _ = _student(client, app_engine, owner_engine)
    got = tools.call(app_engine, sid, "studybuddy_read", {"what": "mock_layout", "args": {}})
    assert got == {"layout": tools.MOCK_PAPER}


def test_a_read_only_connection_cannot_file_one(client, app_engine, owner_engine, compiles):
    sid, tok = _student(client, app_engine, owner_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE client_scopes SET scopes = ARRAY['read', 'events', 'admin']"))
    why, err = _write(client, tok, course="ECO-1010", title="Mock", paper=PAPER, answer_key=KEY)
    assert err and "scope_denied: draft" in why
    assert compiles == []


def test_a_student_whose_free_week_has_not_started_gets_no_paper(client, app_engine, owner_engine, compiles):
    sid, _ = _student(client, app_engine, owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'waitlist' WHERE id = :s"), {"s": sid})
    args = {"course": "ECO-1010", "title": "Mock", "paper": PAPER, "answer_key": KEY}
    for name, arguments in (("studybuddy_write", {"what": "mock_exam", "args": args}), ("mock_exam", args)):
        with pytest.raises(tools.ToolError, match="has not started"):
            tools.call(app_engine, sid, name, arguments, None, "https://app.studybuddy.example")
    assert compiles == []


def test_the_same_title_next_term_is_a_paper_of_its_own(client, app_engine, owner_engine, compiles):
    sid, tok = _student(client, app_engine, owner_engine)
    first, _ = _write(client, tok, course="ECO-1010", title="Midterm practice", paper=PAPER, answer_key=KEY)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE enrolments SET active = false WHERE student_id = :s"), {"s": sid})
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        new = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                             "VALUES (:u, :c, 'ECO-1010-271', 'Principles of Economics') RETURNING id"),
                        {"u": uni, "c": 950000 + uuid.uuid4().int % 900_000_000}).scalar_one()
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": new})
    second, _ = _write(client, tok, course="ECO-1010", title="Midterm practice", paper=PAPER, answer_key=KEY)
    assert second["version"] == 1 and second["id"] != first["id"]
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT w.course_id FROM work_items w JOIN submissions s ON s.item_id = w.id "
                                "WHERE s.id = :i"), {"i": second["id"]}).scalar_one()
    assert course == new


def test_whoami_tells_the_agent_every_time_how_a_mock_exam_is_made(client, app_engine, owner_engine):
    """Ari, 2026-11-17, live in Muse: asked for a mock in the chat after train 87, Muse built its own Markdown PDFs,
    because the route was only in the connector's instructions, read when it connected. whoami is read every run."""
    sid, _ = _student(client, app_engine, owner_engine)
    said = tools.whoami(app_engine, sid)["mock_exams"]
    for words in ("studybuddy_read what \"mock_layout\"", "studybuddy_write what \"mock_exam\"", "LaTeX", "pdf link", "Markdown"):
        assert words in said, words
    assert len(said) < 500


def test_whoami_tells_the_agent_how_a_drill_is_made_and_how_working_is_marked(client, app_engine, owner_engine):
    """Ari via Muse, 2026-11-21: an accounting student learns by doing problems. A drill on one topic is a short
    paper through the same door, and the student's own working is marked against StudyBuddy's answer key, in the chat."""
    sid, _ = _student(client, app_engine, owner_engine)
    said = tools.whoami(app_engine, sid)["practice"]
    for words in ("Drill:", "studybuddy_write what \"mock_exam\"", "studybuddy_read what \"finished\"", "answer_key_markdown",
                  "first wrong step", "Only when the student asks", "quiz", "never guess", "newer version",
                  "save nothing from it to their memory"):
        assert words in said, words
    assert len(said) < 650
    # Codex pass 1: whoami's memory rule asks for "a topic they keep missing"; marked working is the exception, said
    # in the memory rule itself as well as here.
    from studybuddy_server import memory
    assert "never save from working the student hands you to mark" in memory.RULE
    # Codex pass 3: one marking rule, said at connect and on every whoami, so neither copy can drift.
    assert tools.PRACTICE_IN_CHAT in mcp.CHAT_TOOLS
    assert "Drill:" in tools.MOCK_PAPER and "Drill:" in {c["what"]: c for c in tools.can()}["mock_exam"]["does"]


def test_a_drill_files_under_the_class_like_any_paper(client, app_engine, owner_engine, compiles):
    sid, tok = _student(client, app_engine, owner_engine)
    got, err = _write(client, tok, course="ECO-1010", title="Drill: price elasticity 1", paper=PAPER, answer_key=KEY)
    assert not err, got
    assert got["title"] == "ECO-1010: Drill: price elasticity 1" and got["pdf"].endswith(".pdf")
    again, _ = _write(client, tok, course="ECO-1010", title="Drill: price elasticity 2", paper=PAPER, answer_key=KEY)
    assert again["id"] != got["id"] and again["version"] == 1, "a numbered drill is a new set, not a version"


def test_a_chat_paper_and_its_revision_come_back_with_their_drive_link(client, app_engine, owner_engine, compiles,
                                                                       monkeypatch):
    """Ari, 2026-11-23: a student reaches everything in the chat or their Drive, and StudyBuddy's pdf link wants a
    sign-in. The copy is made once the PDF is kept, and its link is handed to the agent beside the pdf's."""
    sid, tok = _student(client, app_engine, owner_engine)
    kept = []

    def to_drive(eng, s, vid):
        try:
            kept.append(bool(documents.build(eng, s, vid, "pdf")[1]))
        except documents.DocumentError:
            kept.append(False)
        return f"https://drive.google.com/file/d/{vid}/view" if kept[-1] else None
    monkeypatch.setattr(tools, "AFTER_SUBMIT", to_drive)
    got, err = _write(client, tok, course="ECO 1010", title="Drill: Elasticity 1", paper=PAPER, answer_key=KEY)
    assert not err and kept[-1] and got["drive"].endswith(f"/{got['id']}/view") and "drive link" in got["said"]
    # Asked once, when the PDF is kept: the copy _submit makes for a Doc found no PDF and reached Google for nothing
    # (Codex gate pass 1 P3).
    assert kept == [True] and "doc_url" not in got
    newer = PAPER.replace("producer", "consumer")
    rev, err = _tool(client, tok, "studybuddy_write", {"what": "revise", "args": {
        "id": got["id"], "base_version": 1, "markdown": newer, "answer_key_markdown": KEY}})
    assert not err, rev
    assert rev["id"] != got["id"] and rev["drive"].endswith(f"/{rev['id']}/view")
    assert "drive link" in rev["said"]
    # No Google, or Google down: the paper is kept and the answer has no drive link to give.
    monkeypatch.setattr(tools, "AFTER_SUBMIT", lambda eng, s, vid: None)
    plain, err = _write(client, tok, course="ECO 1010", title="Drill: Elasticity 2", paper=PAPER, answer_key=KEY)
    assert not err and "drive" not in plain and plain["pdf"].endswith(".pdf")
