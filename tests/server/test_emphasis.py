"""The emphasis model: topics from note headings, counted where the course
returns to them, stored per course, in the briefs with the counts."""
import json
import uuid
from datetime import date

from sqlalchemy import text

from studybuddy_server import emphasis, staging
from studybuddy_server.db import shared_scope, student_scope

NOTES = ["# Chapter 2\n\n## Opportunity cost\n\ntext\n\n## Comparative advantage\n\ntext\n\n## QUIZ\n\nq",
         "# Chapter 3\n\n## Elasticity of demand\n\ntext\n\n## Comparative advantage\n\nmore"]


def test_topics_are_headings_cleaned_and_deduplicated():
    assert emphasis.topics_from_notes(NOTES) == ["opportunity cost", "comparative advantage", "elasticity of demand"]
    assert emphasis.topics_from_notes(["## Chapter 4\n## Week 3\n## 12\n## Notes"]) == []


def test_counts_are_where_the_course_returns_to_a_topic():
    topics = ["opportunity cost", "comparative advantage", "elasticity of demand"]
    lectures = ["today we return to comparative advantage, the heart of trade",
                "comparative advantage again, and elasticity of demand"]
    decks = ["Slide: Opportunity Cost defined", "Comparative Advantage (Ricardo)"]
    homework = ["Explain comparative advantage with an example."]
    dates = ["Exam 1 covers Chapters 1-3: opportunity cost, trade"]
    out = emphasis.count(topics, lectures, decks, homework, dates)
    # a tie on score goes to the topic the lectures returned to: lectures over slides
    assert [t.topic for t in out] == ["comparative advantage", "elasticity of demand", "opportunity cost"]
    ca = out[0]
    assert (ca.lectures, ca.decks, ca.homework, ca.syllabus, ca.score) == (2, 1, 1, 0, 2 * 3 + 1 + 2)
    assert (out[1].lectures, out[1].score) == (1, 3) and (out[2].lectures, out[2].score) == (0, 3)
    assert emphasis.count(["nothing"], lectures, decks, homework, dates) == []
    assert emphasis.brief_section([]) is None


def test_the_night_stores_per_course_and_the_briefs_carry_it(owner_engine, app_engine):
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        sid = c.execute(text("INSERT INTO students (google_sub, email, university_id) VALUES (:g, 'e@y.edu', :u) "
                             "RETURNING id"), {"g": uuid.uuid4().hex, "u": uni}).scalar_one()
        cid = 970000 + uuid.uuid4().int % 9000
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'ECO-1010', 'Econ') RETURNING id"), {"u": uni, "c": cid}).scalar_one()
        xid = c.execute(text("INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by) "
                             "VALUES (:c, :h, :p, 't') RETURNING id"),
                        {"c": course, "h": uuid.uuid4().hex, "p": json.dumps({
                            "course_name": "Econ", "components": [], "key_dates": [{"title": "Exam 1", "kind": "exam", "date": "2026-10-21", "confidence": 0.9,
                                           "covers": "opportunity cost and comparative advantage"}]})}).scalar_one()
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"), {"x": xid, "c": course})
        c.execute(text("INSERT INTO course_materials (course_id, canvas_file_id, filename, kind, content_hash, text, posted_on) "
                       "VALUES (:c, :f, 'f', 'slides', :h, 'Opportunity cost. Comparative advantage.', '2026-09-20')"),
                  {"c": course, "f": uuid.uuid4().int % 10**9, "h": uuid.uuid4().hex})
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
        for txt in ("today comparative advantage, again comparative advantage",
                    "elasticity of demand and comparative advantage"):
            c.execute(text("INSERT INTO recordings (student_id, course_id, filename, posted_on, content_hash, text) "
                           "VALUES (:s, :c, 'l.m4a', '2026-09-20', :h, :t)"),
                      {"s": sid, "c": course, "h": uuid.uuid4().hex, "t": txt})
        for i, body in enumerate(NOTES):
            item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                                  "VALUES (:s, 'notes', :c, :h, :t, '{}', 'done') RETURNING id"),
                             {"s": sid, "c": course, "h": uuid.uuid4().hex, "t": f"ECO-1010: Chapter {i + 2}"}).scalar_one()
            c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                           "VALUES (:s, :i, 'notes', 1, :h, :b, '{}')"), {"s": sid, "i": item, "h": uuid.uuid4().hex, "b": body})
        c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
                       "VALUES (:s, 'homework', :c, :h, 'ECO-1010: HW 2', :b)"),
                  {"s": sid, "c": course, "h": uuid.uuid4().hex,
                   "b": json.dumps({"prompt_html": "<p>Explain <b>comparative advantage</b>.</p>"})})
    assert emphasis.compute_for_student(app_engine, sid, date(2026, 10, 1)) == {"ECO-1010": 3}
    stored = emphasis.for_course(app_engine, sid, course)
    assert stored[0]["topic"] == "comparative advantage"
    assert (stored[0]["lectures"], stored[0]["decks"], stored[0]["homework"], stored[0]["syllabus"]) == (2, 1, 1, 1)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT computed_on FROM student_emphasis WHERE course_id = :c"),
                         {"c": course}).scalar_one() == date(2026, 10, 1)
    # Codex pass B: a classmate in the same section sees none of it, and
    # their own briefs carry no emphasis until they have notes of their own.
    with owner_engine.begin() as c:
        mate = c.execute(text("INSERT INTO students (google_sub, email, university_id) VALUES (:g, 'm@y.edu', :u) "
                              "RETURNING id"), {"g": uuid.uuid4().hex, "u": uni}).scalar_one()
    with student_scope(app_engine, mate) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": mate, "c": course})
    assert emphasis.for_course(app_engine, mate, course) == []
    assert emphasis.compute_for_student(app_engine, mate, date(2026, 10, 1)) == {}
    assert staging.stage_mock_exams(app_engine, mate, today=date(2026, 10, 15)) == 4   # six days out: round one and advanced moderate
    with student_scope(app_engine, mate) as c:
        theirs = c.execute(text("SELECT brief FROM work_items WHERE kind='mock_exam' LIMIT 1")).scalar_one()
    assert theirs["emphasis"] is None and "elasticity of demand" not in json.dumps(theirs)   # a heading only the notes had
    # a mock-exam brief carries it
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 10, 15)) == 4   # six days out: round one and advanced moderate
    with student_scope(app_engine, sid) as c:
        brief = c.execute(text("SELECT brief FROM work_items WHERE kind='mock_exam' LIMIT 1")).scalar_one()
    assert brief["emphasis"]["topics"][0]["topic"] == "comparative advantage" and "Do not invent" in brief["emphasis"]["rule"]
