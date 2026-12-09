"""Mock-exam staging (decision 2026-09-29, two rounds): easy, moderate and
hard two weeks out; advanced moderate a week out, advanced hard five days
out and a second advanced hard two days out, each written from what has
been taught by then. Sources by stated chapters or the date window, lecture
weighting only when there is lecture material, and a changed source set
retiring unwritten papers while a written paper stays written."""
import json
import uuid
from datetime import date

from sqlalchemy import Engine, text

from studybuddy_server import staging
from studybuddy_server.db import shared_scope, student_scope

EXTRACT = {
    "course_name": "Econ", "components": [{"name": "Exams", "weight_pct": 60}],
    "key_dates": [
        {"title": "Exam 1", "kind": "exam", "date": "2026-10-05", "confidence": 0.9,
         "covers": "Chapters 1-3", "coverage_quote": "Exam 1 covers Chapters 1-3."},
        {"title": "Final", "kind": "final", "date": "2026-12-15", "confidence": 0.9},
        {"title": "Project", "kind": "project", "date": "2026-10-06", "confidence": 0.9},
    ],
}


def _student(owner_engine, app_engine):
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        sid = c.execute(text("INSERT INTO students (google_sub, email, university_id) VALUES (:g, 'm@y.edu', :u) "
                             "RETURNING id"), {"g": uuid.uuid4().hex, "u": uni}).scalar_one()
        course = c.execute(text(
            "INSERT INTO courses (university_id, canvas_course_id, code, name) VALUES (:u, :c, 'ECO-1010', 'x') "
            "RETURNING id"), {"u": uni, "c": 900000 + uuid.uuid4().int % 100000}).scalar_one()
        xid = c.execute(text(
            "INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by) VALUES (:c, :h, :p, 't') "
            "RETURNING id"), {"c": course, "h": uuid.uuid4().hex, "p": json.dumps(EXTRACT)}).scalar_one()
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"), {"x": xid, "c": course})
        for name, posted, kind in (("Ch 2 slides.pdf", "2026-09-10", "slides"),
                                   ("Ch 5 slides.pdf", "2026-09-28", "slides"),
                                   ("Lecture notes week 3.pdf", "2026-09-20", "slides")):
            c.execute(text("INSERT INTO course_materials (course_id, canvas_file_id, filename, kind, content_hash, "
                           "posted_on, text) VALUES (:c, :f, :n, :k, :h, :p, :t)"),
                      {"c": course, "f": uuid.uuid4().int % 10**9, "n": name, "k": kind,
                       "h": uuid.uuid4().hex, "p": posted, "t": f"text of {name}"})
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
    return sid, course


def _note(app_engine, sid, course, chapter, content="notes", from_lecture=False, posted=()):
    """A written note; posted, the dates of the material its item was staged from."""
    brief = {"materials": [{"name": f"{chapter} {d}", "posted_on": d, "text": ""} for d in posted]} if posted else {}
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'notes', :c, :h, :t, :b, 'done') RETURNING id"),
                         {"s": sid, "c": course, "h": uuid.uuid4().hex, "t": chapter,
                          "b": json.dumps(brief)}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', 1, :h, :ct, :m)"),
                  {"s": sid, "i": item, "h": uuid.uuid4().hex, "ct": content,
                   "m": json.dumps({"chapter": chapter, "from_lecture": from_lecture})})


def _items(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT title, brief, status FROM work_items WHERE kind='mock_exam' ORDER BY title")).all()


def test_round_one_two_weeks_out_then_round_two_staggered(owner_engine, app_engine):
    sid, course = _student(owner_engine, app_engine)
    # A note written before 2026-10-13 opens with the course's AI policy; the paper's copy leaves it out.
    _note(app_engine, sid, course, "Chapter 2", "COURSE AI POLICY - READ THIS FIRST\nNo AI on graded work.\n\nch2 notes")
    _note(app_engine, sid, course, "Chapter 5", "ch5 notes")
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 20)) == 0, "fifteen days out: not yet"
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 21)) == 3
    items = _items(app_engine, sid)
    assert [i.title for i in items] == ["ECO-1010: Exam 1 — easy paper", "ECO-1010: Exam 1 — hard paper",
                                        "ECO-1010: Exam 1 — moderate paper"]
    brief = items[2].brief
    assert brief["level"] == "moderate" and "real paper" in brief["level_guidance"]
    assert [n["chapter"] for n in brief["notes"]] == ["Chapter 2"], "chapter 5 is outside the stated coverage"
    assert brief["notes"][0]["markdown"] == "ch2 notes"
    assert {m["name"] for m in brief["materials"]} == {"Ch 2 slides.pdf", "Lecture notes week 3.pdf"}
    assert brief["coverage"].startswith("Coverage: Chapters 1-3") and brief["weighting"] is None
    # What the paper can know is what had been taught by the day it was staged, and it says so.
    assert brief["through"] == "2026-09-21" and "Mon 21 Sep" in brief["cutoff"] and "first line" in brief["cutoff"]
    # A practice paper is the student's own revision, never handed in (2026-09-17).
    assert "policy" not in brief and "never submitted" in brief["private"]
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 22)) == 0, "same sources: nothing new"
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 28)) == 1, "a week out: advanced moderate"
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 30)) == 1, "five days out: advanced hard"
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 10, 3)) == 1, "two days out: the second"
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 10, 4)) == 0
    titles = [i.title for i in _items(app_engine, sid)]
    assert "ECO-1010: Exam 1 — advanced moderate paper" in titles and "ECO-1010: Exam 1 — advanced hard paper" in titles
    assert "ECO-1010: Exam 1 — second advanced hard paper" in titles and len(titles) == 6
    late = next(i.brief for i in _items(app_engine, sid) if i.brief["level"] == "advanced-hard-2")
    assert late["through"] == "2026-10-03" and "past the real paper" in late["level_guidance"]


def test_an_exam_first_seen_late_gets_every_paper_due_by_then(owner_engine, app_engine):
    sid, _ = _student(owner_engine, app_engine)
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 10, 1)) == 5, "four days out: all but the last"
    assert {i.brief["level"] for i in _items(app_engine, sid)} == {
        "easy", "moderate", "hard", "advanced-moderate", "advanced-hard"}


def test_the_final_uses_the_window_after_the_previous_exam_and_leans_on_lectures(owner_engine, app_engine):
    sid, course = _student(owner_engine, app_engine)
    _note(app_engine, sid, course, "Chapter 2")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET created_at = '2026-09-12 00:00-04'"))
    _note(app_engine, sid, course, "Lecture of 3 December", "what was said", from_lecture=True)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET created_at = '2026-12-03 00:00-05' WHERE content = 'what was said'"))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO recordings (student_id, course_id, filename, posted_on, content_hash, text) "
                       "VALUES (:s, :c, '2026-11-20-lecture.m4a', '2026-11-20', :h, 'said')"),
                  {"s": sid, "c": course, "h": uuid.uuid4().hex})
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 12, 10)) == 5
    brief = next(i.brief for i in _items(app_engine, sid) if i.brief["level"] == "moderate")
    assert brief["exam"]["title"] == "Final" and "NOT STATED" in brief["coverage"] and "since 2026-10-05" in brief["coverage"]
    assert [n["chapter"] for n in brief["notes"]] == ["Lecture of 3 December"], "the September note is before Exam 1"
    assert {m["name"] for m in brief["materials"]} == {"2026-11-20-lecture.m4a"}
    assert brief["weighting"] and "recorded lecture" in brief["weighting"]


def test_a_changed_source_set_retires_unwritten_papers_and_keeps_written_ones(owner_engine, app_engine):
    sid, course = _student(owner_engine, app_engine)
    staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 21))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'done' WHERE title LIKE '%moderate%'"))
    _note(app_engine, sid, course, "Chapter 3")
    # The easy and hard papers are staged afresh; the written moderate one stays, and is not written twice.
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 22)) == 2
    items = _items(app_engine, sid)
    assert len(items) == 3
    assert sorted(i.status for i in items) == ["done", "queued", "queued"]
    fresh = [i for i in items if i.status == "queued"]
    assert all([n["chapter"] for n in i.brief["notes"]] == ["Chapter 3"] for i in fresh)


def test_a_project_deadline_has_no_paper(owner_engine, app_engine):
    sid, _ = _student(owner_engine, app_engine)
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 10, 3)) == 6   # Exam 1 only, 10-05
    assert all("Exam 1" in i.title for i in _items(app_engine, sid))


def test_a_later_paper_carries_the_new_material_and_says_what_is_new(owner_engine, app_engine):
    """Ari, 2026-09-29: as the papers are staged they account for the new
    material. A paper staged after others were written carries what was
    taught since, and marks it new so the paper weights it."""
    sid, course = _student(owner_engine, app_engine)
    _note(app_engine, sid, course, "Chapter 2", "ch2 notes")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET created_at = '2026-09-15 00:00-04'"))
    staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 21))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'done' WHERE kind = 'mock_exam'"))
    _note(app_engine, sid, course, "Chapter 3", "ch3 notes")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET created_at = '2026-09-25 00:00-04' WHERE content = 'ch3 notes'"))
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 28)) == 1, "advanced moderate only"
    brief = next(i.brief for i in _items(app_engine, sid) if i.brief["level"] == "advanced-moderate")
    assert {n["chapter"]: n["new"] for n in brief["notes"]} == {"Chapter 2": False, "Chapter 3": True}
    assert brief["new_since"] == "2026-09-21" and "Mon 21 Sep" in brief["new_rule"]
    first = next(i.brief for i in _items(app_engine, sid) if i.brief["level"] == "easy")
    assert first["new_since"] is None and first["new_rule"] is None, "nothing written before round one"


def test_a_declined_paper_stays_parked_and_one_being_written_stays_when_the_sources_change(owner_engine, app_engine):
    """Review 2026-09-30: a changed source set retired every unwritten paper,
    so a paper the agent declined (needs_you) came back the next night, and
    one it was writing (a live claim) vanished under it. Only a queued paper,
    or a claim that has lapsed, is retired and staged afresh."""
    sid, course = _student(owner_engine, app_engine)
    staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 21))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'needs_you', needs_you = 'policy' WHERE title LIKE '%easy%'"))
        c.execute(text("UPDATE work_items SET status = 'claimed', claimed_until = now() + interval '1 hour' "
                       "WHERE title LIKE '%— hard%'"))
        c.execute(text("UPDATE work_items SET status = 'claimed', claimed_until = now() - interval '1 hour' "
                       "WHERE title LIKE '%moderate%'"))
    _note(app_engine, sid, course, "Chapter 3")
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 22)) == 1, "the lapsed moderate only"
    items = {i.brief["level"]: i for i in _items(app_engine, sid)}
    assert len(_items(app_engine, sid)) == 3
    assert (items["easy"].status, items["hard"].status, items["moderate"].status) == ("needs_you", "claimed", "queued")
    assert [n["chapter"] for n in items["moderate"].brief["notes"]] == ["Chapter 3"]


def test_a_round_one_paper_staged_again_after_a_sibling_is_written_marks_nothing_new(owner_engine, app_engine):
    """Review 2026-09-30: new_since came from any written paper, so a round-one
    hard paper restaged after the easy one was written was told to weight the
    new material and skip the rest. Round one carries no new flags."""
    sid, course = _student(owner_engine, app_engine)
    _note(app_engine, sid, course, "Chapter 2", posted=("2026-09-10",))
    staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 21))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'done' WHERE title LIKE '%easy%'"))
    _note(app_engine, sid, course, "Chapter 3", posted=("2026-09-23",))
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 24)) == 2
    fresh = [i.brief for i in _items(app_engine, sid) if i.status == "queued"]
    assert {b["level"] for b in fresh} == {"moderate", "hard"}
    for b in fresh:
        assert b["new_since"] is None and b["new_rule"] is None
        assert not any(n["new"] for n in b["notes"]) and not any(m["new"] for m in b["materials"])


def test_new_means_taught_since_not_written_since(owner_engine, app_engine):
    """Review 2026-09-30: a note was new by when its latest version was
    written, so a rewrite (restage_notes) or a backlog caught up late flagged
    an old lecture new. A note is new by the date of the material it was
    written from; with none recorded, by its first version."""
    sid, course = _student(owner_engine, app_engine)
    _note(app_engine, sid, course, "Chapter 2", "ch2 notes", posted=("2026-09-10",))
    staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 21))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'done' WHERE kind = 'mock_exam'"))
        c.execute(text("UPDATE submissions SET created_at = '2026-09-12 00:00-04'"))
    # Chapter 2 rewritten on the 25th: a second version, the material still the 10th's.
    with student_scope(app_engine, sid) as c:
        item, meta = c.execute(text("SELECT item_id, meta FROM submissions WHERE content = 'ch2 notes'")).one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, "
                       "created_at) VALUES (:s, :i, 'notes', 2, :h, 'ch2 rewritten', :m, '2026-09-25')"),
                  {"s": sid, "i": item, "h": uuid.uuid4().hex, "m": json.dumps(meta)})
    # Chapter 3's backlog note, written on the 26th from material posted on the 15th: taught before round one.
    _note(app_engine, sid, course, "Chapter 3", "ch3 notes", posted=("2026-09-15",))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET created_at = '2026-09-26 00:00-04' WHERE content = 'ch3 notes'"))
    # Chapter 1's note has no dated material; its first version, on the 27th, stands in.
    _note(app_engine, sid, course, "Chapter 1", "ch1 notes")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET created_at = '2026-09-27 00:00-04' WHERE content = 'ch1 notes'"))
    staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 28))
    brief = next(i.brief for i in _items(app_engine, sid) if i.brief["level"] == "advanced-moderate")
    assert {n["chapter"]: n["new"] for n in brief["notes"]} == {"Chapter 1": True, "Chapter 2": False, "Chapter 3": False}
    assert brief["new_since"] == "2026-09-21"


def test_a_mock_paper_is_handed_out_with_the_exam_layout():
    # Said as the item is handed out, never stored (Ari, 2026-11-12): a paper staged before still gets it. In LaTeX
    # since 2026-11-17.
    from studybuddy_server import tools
    handed = tools._as_handed("mock_exam", {"shape": "QUESTIONS then ANSWERS"})
    assert handed["layout"] == tools.MOCK_PAPER and handed["shape"] == "QUESTIONS then ANSWERS"
    for said in ("\\documentclass[11pt]{exam}", "pgfplots", "\\choice", "booktabs", "answer key"):
        assert said in tools.MOCK_PAPER, said
    assert "layout" not in tools._as_handed("notes", {"x": 1})
