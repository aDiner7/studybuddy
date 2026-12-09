"""Which syllabus reading applies to a student is answered in one place
(decision 2026-10-02, a syllabus is read per student): the student's own
(`enrolments.extract_id`) when there is one, else the section's pooled one
(`courses.current_extract_id`). No module asks the pooled column itself."""
import json
import re
import uuid
from pathlib import Path

from sqlalchemy import Engine, text

from studybuddy_server import extraction, tools
from studybuddy_server.db import student_scope

SRC = Path(extraction.__file__).parent

POOLED = {"course_name": "Physics I",
          "components": [{"name": "Final", "weight_pct": 100}], "key_dates": []}
OWN = {"course_name": "Physics I",
       "components": [{"name": "Homework", "weight_pct": 40}, {"name": "Final", "weight_pct": 60}],
       "key_dates": []}


def test_only_the_resolver_names_the_pooled_column():
    """A read of `current_extract_id` anywhere else would hand a student the
    section's reading over their own. extraction.py holds the resolver and
    the two places a pooled reading is stored; import_local.py stores one.
    A count that grows is a new direct read: go through READING_ID."""
    found = {p.name: len(re.findall("current_extract_id", p.read_text()))
             for p in sorted(SRC.glob("*.py")) if "current_extract_id" in p.read_text()}
    assert found == {"extraction.py": 3, "import_local.py": 2}
    # READING_ID is an id from either of two tables (migration 0076): it answers "is there a reading at
    # all", and nothing joins on it. The reading itself is joined through extraction.READING.
    joins = [p.name for p in sorted(SRC.glob("*.py")) if re.search(r"ON x\.id = \{(extraction\.)?READING_ID\}", p.read_text())]
    assert joins == []


def _section(owner_engine: Engine, app_engine: Engine, two: tuple[uuid.UUID, uuid.UUID]
             ) -> tuple[uuid.UUID, uuid.UUID]:
    """Two students in one course with a pooled reading; returns the course
    and a second reading of it that nobody is on yet."""
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        c.execute(text("UPDATE students SET university_id = :u WHERE id = ANY(:ids)"), {"u": uni, "ids": list(two)})
        course = c.execute(text(
            "INSERT INTO courses (university_id, canvas_course_id, code, name) "
            "VALUES (:u, :cid, 'PHY-1021', 'Physics I') RETURNING id"
        ), {"u": uni, "cid": 300000 + uuid.uuid4().int % 100000}).scalar_one()
        pooled, own = (c.execute(text(
            "INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by) "
            "VALUES (:c, :h, :p, 'test') RETURNING id"),
            {"c": course, "h": uuid.uuid4().hex, "p": json.dumps(p)}).scalar_one() for p in (POOLED, OWN))
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"), {"x": pooled, "c": course})
    for sid in two:
        with student_scope(app_engine, sid) as c:
            c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
    return course, own


def _take(app_engine: Engine, sid: uuid.UUID, course: uuid.UUID, xid: uuid.UUID) -> None:
    """The student takes a reading of their own: a row in `student_readings`
    (migration 0076; a pooled table carries no student), here a copy of the
    spare pooled row's payload."""
    with student_scope(app_engine, sid) as c:
        own = c.execute(text(
            "INSERT INTO student_readings (student_id, course_id, content_hash, payload, extracted_by) "
            "SELECT :s, :c, content_hash, payload, 'agent' FROM course_extracts WHERE id = :x RETURNING id"),
            {"s": sid, "c": course, "x": xid}).scalar_one()
        c.execute(text("UPDATE enrolments SET extract_id = :x WHERE student_id = :s AND course_id = :c"),
                  {"x": own, "s": sid, "c": course})


def test_a_student_with_no_reading_of_their_own_gets_the_pooled_one(owner_engine, app_engine, two_students):
    course, _ = _section(owner_engine, app_engine, two_students)
    for sid in two_students:
        assert len(extraction.extract_for(app_engine, sid, course).components) == 1


def test_a_students_own_reading_is_theirs_alone(owner_engine, app_engine, two_students):
    a, b = two_students
    course, own = _section(owner_engine, app_engine, two_students)
    _take(app_engine, a, course, own)
    assert len(extraction.extract_for(app_engine, a, course).components) == 2
    assert len(extraction.extract_for(app_engine, b, course).components) == 1
    assert len(extraction.current_extract(app_engine, course).components) == 1     # the pooled one is untouched


def test_no_reading_at_all_is_none(owner_engine, app_engine, two_students):
    course, _ = _section(owner_engine, app_engine, two_students)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE courses SET current_extract_id = NULL WHERE id = :c"), {"c": course})
    assert extraction.extract_for(app_engine, two_students[0], course) is None


def test_the_connector_reads_through_the_resolver(owner_engine, app_engine, two_students):
    """`get_courses` joins on the student's enrolment, so each student gets the
    reading that applies to them."""
    a, b = two_students
    course, own = _section(owner_engine, app_engine, two_students)
    _take(app_engine, a, course, own)
    mine = {co["canvas_course_id"]: co for co in tools.get_courses(app_engine, a)}
    theirs = {co["canvas_course_id"]: co for co in tools.get_courses(app_engine, b)}
    (cid,) = mine.keys() & theirs.keys()
    assert len(mine[cid]["grading"]) == 2 and len(theirs[cid]["grading"]) == 1
