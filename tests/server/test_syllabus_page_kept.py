"""A syllabus that is the course's own Canvas page is kept, with its text (2026-10-04): a
teacher's address is matched against that text, and ECO-1010's page-only syllabus left
its professor with none."""
from sqlalchemy import text

from studybuddy_server import extraction, tools
from studybuddy_server.db import shared_scope
from tests.server.test_agent_reads_syllabus import READ, _course, _item, _write
from tests.server.test_dashboard import _seed, client  # noqa: F401

PAGE = ("Physics I (PHY 1021). Grading: Final 70 percent, Homework 30 percent of the grade. "
        "No AI on graded work. Class meets Monday and Wednesday, 10:00 to 11:15, in Furst 401.")
SOURCE = {"id": None, "display_name": "Canvas syllabus page", "updated_at": None}


def _rows(app_engine, course):
    with shared_scope(app_engine) as c:
        return c.execute(text("SELECT canvas_file_id, filename, kind, text FROM course_materials "
                              "WHERE course_id = :c"), {"c": course}).all()


def test_a_syllabus_page_is_kept_once_with_its_text(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    course = _course(app_engine, sid)
    extraction.keep_material(app_engine, course, PAGE, SOURCE)
    extraction.keep_material(app_engine, course, PAGE, SOURCE)
    assert _rows(app_engine, course) == [(None, "Canvas syllabus page", "syllabus_page", PAGE)]


def test_two_nights_at_once_cannot_keep_a_page_twice(client, app_engine, owner_engine):
    # Codex, 2026-10-04: INSERT ... WHERE NOT EXISTS does not serialise; the index does (migration 0091).
    import pytest
    from sqlalchemy.exc import IntegrityError
    sid = _seed(owner_engine, app_engine, client)
    course = _course(app_engine, sid)
    extraction.keep_material(app_engine, course, PAGE, SOURCE)
    with pytest.raises(IntegrityError):
        with shared_scope(app_engine) as c:
            c.execute(text("INSERT INTO course_materials (course_id, filename, kind, content_hash, text) "
                           "VALUES (:c, 'x', 'syllabus_page', :h, 'x')"), {"c": course, "h": extraction.text_hash(PAGE)})


def test_a_kept_page_is_not_an_upload_and_does_not_outrank_canvas(client, app_engine, owner_engine):
    # Codex, 2026-10-04: as a `syllabus` with no file it read as a hand-given one, and the page was never read again.
    sid = _seed(owner_engine, app_engine, client)
    course = _course(app_engine, sid)
    extraction.keep_material(app_engine, course, PAGE, SOURCE)
    assert extraction.uploaded_syllabus(app_engine, course) is None


def test_a_reading_of_the_page_reaches_its_text(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    course = _course(app_engine, sid)
    extraction.keep_material(app_engine, course, PAGE, SOURCE)
    _write(app_engine, sid, "syllabus_extract", id=_item(app_engine, sid, PAGE), extract=READ)
    with shared_scope(app_engine) as c:
        material = c.execute(text("SELECT id FROM course_materials WHERE course_id = :c"), {"c": course}).scalar_one()
    (got,) = tools.call(app_engine, sid, "get_courses", {})
    assert got["has_syllabus"]
    from studybuddy_server.db import student_scope
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT material_id FROM student_readings")).scalar_one() == material


def test_an_upload_of_the_pages_very_text_is_an_upload(client, app_engine, owner_engine):
    # Codex, 2026-10-04: the upload matched the page row and stayed a syllabus_page, so it never outranked Canvas.
    sid = _seed(owner_engine, app_engine, client)
    course = _course(app_engine, sid)
    extraction.keep_material(app_engine, course, PAGE, SOURCE)
    extraction.store_uploaded_syllabus(app_engine, course, "eco.pdf", PAGE)
    assert extraction.uploaded_syllabus(app_engine, course)[0] == PAGE
    assert _rows(app_engine, course) == [(None, "eco.pdf", "syllabus", PAGE)]
    extraction.keep_material(app_engine, course, PAGE, SOURCE)
    assert _rows(app_engine, course) == [(None, "eco.pdf", "syllabus", PAGE)], "the page gives way to the upload"
