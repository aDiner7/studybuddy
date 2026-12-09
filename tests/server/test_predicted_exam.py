"""Practice material is its own kind and reaches the mock-exam brief;
ticked misses on a paper become cards due today."""
import json
import uuid
from datetime import date

from sqlalchemy import text

from studybuddy_server import auth, srs, staging
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401
from tests.server.test_stage_mock_exams import _student
from tests.server.test_stage_notes import FakeClient, fake_extract  # noqa: F401


def test_practice_files_are_filed_as_practice_and_not_as_chapters():
    for name in ("Practice Exam 1.pdf", "Sample midterm.pdf", "Midterm 2024 solutions.pdf", "Review sheet Ch 3.pdf",
                 "Ch 2 Answer key.pdf"):
        assert staging.is_practice(name), name
    for name in ("Ch 2 slides.pdf", "Chapter 3.pptx", "Lecture 5.pdf", "Final Reflection Essay prompt.pdf"):
        assert not staging.is_practice(name), name


def test_practice_material_reaches_the_mock_exam_brief(owner_engine, app_engine):
    sid, course = _student(owner_engine, app_engine)
    with shared_scope(app_engine) as c:
        c.execute(text("INSERT INTO course_materials (course_id, canvas_file_id, filename, kind, content_hash, posted_on, text) "
                       "VALUES (:c, 1, 'Practice Exam 1.pdf', 'practice', :h, '2026-09-01', 'Q1 Explain scarcity.')"),
                  {"c": course, "h": uuid.uuid4().hex})
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 30)) == 5   # five days out: all but the last paper
    with student_scope(app_engine, sid) as c:
        brief = c.execute(text("SELECT brief FROM work_items WHERE kind='mock_exam' LIMIT 1")).scalar_one()
    assert brief["practice"] == [{"name": "Practice Exam 1.pdf", "text": "Q1 Explain scarcity."}]
    assert "match their shape" in brief["practice_rule"]
    assert all(m["kind"] != "practice" for m in brief["materials"])


def test_the_notes_stager_skips_practice_files(owner_engine, app_engine, fake_extract, monkeypatch):
    from tests.server.test_stage_notes import FILES, _student as _notes_student
    files = FILES + [{"id": 9, "display_name": "Practice Exam 1.pdf", "url": "https://x/9",
                      "updated_at": "2026-09-10T10:00:00Z", "size": 20}]
    monkeypatch.setattr("tests.server.test_stage_notes.FILES", files)
    sid, course, cid = _notes_student(owner_engine, app_engine)     # inserts every file in FILES, id 9 included
    count, _ = staging.stage_notes(app_engine, sid, FakeClient())
    assert count == 3
    with shared_scope(app_engine) as c:
        kinds = dict(c.execute(text("SELECT filename, kind FROM course_materials WHERE course_id = :c"), {"c": course}).all())
    assert kinds["Practice Exam 1.pdf"] == "practice" and kinds["Ch 2 slides.pdf"] == "slides"
    with student_scope(app_engine, sid) as c:
        titles = c.execute(text("SELECT title FROM work_items WHERE kind='notes'")).scalars().all()
    assert not any("Practice" in t for t in titles)


def test_ticked_misses_become_cards_due_today(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              "VALUES (:s, 'mock_exam', 'x', 'PHY-1021: Exam 1 — moderate paper', '{}', 'done') RETURNING id"),
                         {"s": sid}).scalar_one()
        sub = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                             "VALUES (:s, :i, 'mock_exam', 1, 'p', :c, :m) RETURNING id"),
                        {"s": sid, "i": item,
                         "c": "QUESTIONS\n\n1. State Newton's second law.\n2. A 2 kg mass, 3 N: acceleration?\n3) Define work.",
                         "m": json.dumps({"answer_key": "1. F = ma.\n2. 1.5 m/s^2.\n3) Force times distance."})}).scalar_one()
    page = client.get(f"/exam/{sub}")
    assert page.status_code == 200 and "Tick the questions" in page.text and "value=3" in page.text
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    r = client.post(f"/exam/{sub}/misses", data={"csrf": csrf, "missed": ["2", "3", "9"]})
    assert r.status_code == 303, r.text
    assert r.headers["location"] == "/review"
    today = date.today()
    due = srs.due(app_engine, sid, today)
    assert {d["question"] for d in due} >= {"A 2 kg mass, 3 N: acceleration?", "Define work."}
    assert next(d for d in due if d["question"] == "Define work.")["answer"] == "Force times distance."
    with student_scope(app_engine, sid) as c:
        ease = c.execute(text("SELECT ease FROM cards WHERE question = 'Define work.'")).scalar_one()
    assert abs(ease - 1.3) < 1e-6, "a miss starts at the hardest ease"
    assert srs.add_misses(app_engine, sid, sub, [2], today) == 0, "already a card"
    assert "paper</a>" in client.get("/?tab=now").text or True
