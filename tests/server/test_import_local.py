"""A local data folder becomes a hosted account: extracts current,
timetable with credits, prior GPA, preferences, notes with quiz and
diagram, drafts, mock exams; a re-run adds nothing; the dashboard shows it."""
import json
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

from studybuddy_server import dashboard, import_local
from studybuddy_server.db import student_scope

NOTE = """---
course: ECO-1010
week: 2026-08-31
title: Economics Basic Concepts
kind: notes
summary: Chapter 1 is the vocabulary.
notes_url: https://docs.google.com/document/d/1abcDEF/edit
quiz_url: https://docs.google.com/document/d/1quizID/edit
---

Source deck: Chapter 1 Economics Basic Concepts

## NOTES

Economics is choice under scarcity.

## QUIZ

Q: What is scarcity?
A: Unlimited wants against limited resources.

Q: Positive or normative: "rent control reduces supply"?
A: Positive.

## DIAGRAM

graph TD; Scarcity-->Choice; Choice-->OpportunityCost
"""
DRAFT = """# ECO-1010-261: Homework 1 Fall 2026

- **Due:** 2026-09-09 18:45 campus local (Wednesday)
- **Canvas:** https://yu.instructure.com/courses/80138/assignments/537342

## AI policy for this course

**Mode: UNKNOWN**

## Draft

1. B, because opportunity cost is the best alternative forgone.
"""
EXTRACT = {"course_name": "Principles of Economics (ECO 1010)", "components": [{"name": "Exams", "weight_pct": 60}],
           "key_dates": [{"title": "Exam 1", "kind": "exam", "date": "2026-10-21", "confidence": 0.9}],
           "meeting_times": [{"days": ["TU", "TH"], "start": "13:00", "end": "14:15"}],
           "term_start": "2026-08-31", "term_end": "2026-12-18"}


def _folder(tmp_path: Path) -> Path:
    d = tmp_path / "data"
    (d / "extracts").mkdir(parents=True)
    (d / "notes" / "ECO-1010").mkdir(parents=True)
    (d / "drafts").mkdir()
    (d / "exams").mkdir()
    (d / "extracts" / "ECO-1010.json").write_text(json.dumps(EXTRACT))
    (d / "extracts" / "JTH-1022.json").write_text(json.dumps({**EXTRACT, "course_name": "Prayer Seminar (JTH 1022)"}))
    (d / "extracts" / "MAT-1412.json").write_text(json.dumps({**EXTRACT, "course_name": "Calculus I (MAT 1412)",
                                                             "term_start": "2026-01-20", "term_end": "2026-05-20"}))
    (d / "notes" / "ECO-1010" / "2026-08-31-economics-basic-concepts.md").write_text(NOTE)
    # macOS AppleDouble siblings, as a folder tarred on a Mac carries them
    # (live, 2026-09-11): not UTF-8, and never a note, draft, exam or extract.
    for junk in ("extracts/._ECO-1010.json", "notes/ECO-1010/._2026-08-31-economics-basic-concepts.md",
                 "drafts/._ECO-1010-261-537342.md", "exams/._ECO-1010-exam-1-easy.txt"):
        (d / junk).write_bytes(b"\x00\x05\x16\x07\x00\x02\x00\x00Mac OS X        \x00\x02\x00\x00\x00\t\x00\x00\x002\x00\x00\x00q\x00\x00\x00\x02\x00\x00\x00\xa3")
    (d / "drafts" / "ECO-1010-261-537342.md").write_text(DRAFT)
    (d / "homework-docs.json").write_text(json.dumps({"drafts": {"ECO-1010-261-537342": {
        "course": "ECO-1010", "title": "Homework 1", "doc": "https://docs.google.com/document/d/1hwDoc/edit"}}}))
    for level in ("moderate", "hard", "extra-hard", "easy"):
        (d / "exams" / f"ECO-1010-exam-1-{level}.txt").write_text(f"Exam 1 {level}\n\nQUESTIONS\n1. Why?")
    (d / "exam-docs.json").write_text(json.dumps({"exams": {"ECO-1010-exam-1": {
        "course": "ECO-1010", "title": "Exam 1", "date": "2026-10-21", "moderate": "https://docs.google.com/document/d/1m/edit"}}}))
    (d / "registrar-schedule.json").write_text(json.dumps({"registrations": [
        {"code": "ECO-1010", "credit_hours": 3.0, "meetings": [{"days": ["TU", "TH"], "start": "13:00", "end": "14:15",
                                                                "building": "Furst", "room": "401"}]},
        {"code": "JTH-1022", "credit_hours": 5.0, "meetings": [{"days": ["MO", "TU", "WE", "TH"], "start": "09:00", "end": "10:15"}]}]}))
    (d / "gpa.json").write_text(json.dumps({"prior_gpa": 3.081, "prior_credits": 60.0}))
    (d / "study-preferences.json").write_text(json.dumps({"study_on_shabbat": False, "study_window": "morning",
                                                          "hours_per_weight_point": 0.2}))
    return d


def _student(owner_engine, app_engine):
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        sid = c.execute(text("INSERT INTO students (google_sub, email, university_id) VALUES (:g, 'ari@y.edu', :u) "
                             "RETURNING id"), {"g": uuid.uuid4().hex, "u": uni}).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'ECO-1010-261', 'Principles of Economics') RETURNING id"),
                           {"u": uni, "c": 80138 + uuid.uuid4().int % 100000}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
    return sid, course


def test_everything_lands_and_a_rerun_adds_nothing(owner_engine, app_engine, tmp_path):
    sid, eco = _student(owner_engine, app_engine)
    d = _folder(tmp_path)
    r = import_local.import_folder(app_engine, sid, d)
    assert (r.extracts, r.notes, r.drafts, r.exams, r.timetable, r.skipped) == (3, 1, 1, 4, 2, 0)
    with student_scope(app_engine, sid) as c:
        finished = c.execute(text("SELECT co.code FROM enrolments e JOIN courses co ON co.id = e.course_id "
                                  "WHERE e.student_id = :s AND NOT e.active"), {"s": sid}).scalars().all()
        assert finished == ["MAT-1412"], "a past term's course is imported but not current"
        courses = {code: (cid, x) for cid, code, x in c.execute(text(
            "SELECT co.canvas_course_id, co.code, co.current_extract_id FROM enrolments e "
            "JOIN courses co ON co.id = e.course_id WHERE e.student_id = :s AND e.active"), {"s": sid}).all()}
        assert set(courses) == {"ECO-1010-261", "JTH-1022"}
        assert all(x is not None for _, x in courses.values())
        assert courses["JTH-1022"][0] < 0, "a registrar-only course gets a synthetic Canvas id"
        facts = c.execute(text("SELECT timetable, prior_gpa, prior_credits FROM student_facts")).one()
        assert facts.prior_gpa == 3.081 and facts.prior_credits == 60
        assert {m["course_code"]: m["credits"] for m in facts.timetable} == {"ECO-1010": 3.0, "JTH-1022": 5.0}
        assert facts.timetable[0]["room"] == "Furst 401"
        prefs = c.execute(text("SELECT study_window, hours_per_weight_point FROM preferences")).one()
        assert prefs.study_window == "morning" and abs(prefs.hours_per_weight_point - 0.2) < 1e-6
        note = c.execute(text("SELECT s.content, s.meta, s.created_at, w.brief FROM submissions s "
                              "JOIN work_items w ON w.id = s.item_id WHERE s.kind = 'notes'")).one()
        assert note.content.startswith("# Economics Basic Concepts\n\nEconomics is choice")
        assert [q["question"] for q in note.meta["quiz"]] == ["What is scarcity?",
                                                              'Positive or normative: "rent control reduces supply"?']
        assert note.meta["mermaid"] == ["graph TD; Scarcity-->Choice; Choice-->OpportunityCost"]
        assert note.meta["legacy_doc_url"].endswith("1abcDEF/edit") and "doc_id" not in note.meta
        assert note.created_at.date().isoformat() == "2026-08-31" and note.brief["from_lecture"] is False
        assert note.meta["week"] == "2026-08-31" and note.meta["summary"] == "Chapter 1 is the vocabulary."
        draft = c.execute(text("SELECT s.meta, w.brief, w.title FROM submissions s JOIN work_items w ON w.id = s.item_id "
                               "WHERE s.kind = 'doc'")).one()
        assert draft.brief["canvas_url"].endswith("/assignments/537342") and "policy" not in draft.brief
        assert draft.meta["legacy_doc_url"].endswith("1hwDoc/edit") and draft.title.startswith("ECO-1010-261: Homework 1")
        exams = c.execute(text("SELECT title, brief FROM work_items WHERE kind='mock_exam' ORDER BY title")).all()
        assert len(exams) == 4 and sum(1 for e in exams if e.brief["retired_level"]) == 1
    # Codex pass B: the synthetic row is this student's; a second student
    # importing the same bare code gets their own, and a canonical course's
    # extract is never replaced by an import.
    sid2, eco2 = _student(owner_engine, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE courses SET code = 'ECO-1010-262' WHERE id = :c"), {"c": eco2})
        canon = c.execute(text("INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by) "
                               "VALUES (:c, 'canon', :p, 'server') RETURNING id"),
                          {"c": eco2, "p": json.dumps({**EXTRACT, "course_name": "Canonical"})}).scalar_one()
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"), {"x": canon, "c": eco2})
    import_local.import_folder(app_engine, sid2, d)
    with student_scope(app_engine, sid2) as c:
        jth2 = c.execute(text("SELECT co.canvas_course_id FROM enrolments e JOIN courses co ON co.id = e.course_id "
                              "WHERE e.student_id = :s AND co.code = 'JTH-1022'"), {"s": sid2}).scalar_one()
        current = c.execute(text("SELECT current_extract_id FROM courses WHERE id = :c"), {"c": eco2}).scalar_one()
    assert jth2 != courses["JTH-1022"][0] and current == canon
    again = import_local.import_folder(app_engine, sid, d)
    assert (again.extracts, again.notes, again.drafts, again.exams) == (0, 0, 0, 0) and again.skipped == 9
    now = datetime(2026, 9, 8, 9, 0)
    page = dashboard._tab_status(dashboard.load(app_engine, sid, now))     # Status is shelved (2026-09-29), still tested
    assert "Prayer Seminar" in page and "3.08" in page or "term GPA" in page
    settings = dashboard.render(dashboard.load(app_engine, sid, now), now, "settings", "c")
    assert "TU/TH 13:00–14:15" in settings     # the syllabus facts moved under Settings; Classes is the notes


def test_a_bad_extract_is_a_note_not_a_crash(owner_engine, app_engine, tmp_path):
    sid, _ = _student(owner_engine, app_engine)
    d = tmp_path / "data"
    (d / "extracts").mkdir(parents=True)
    (d / "extracts" / "BAD-1000.json").write_text("{\"course_name\": 1}")
    r = import_local.import_folder(app_engine, sid, d)
    assert r.extracts == 0 and any("BAD-1000.json" in n for n in r.notes_list)
