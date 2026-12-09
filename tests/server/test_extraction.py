"""Extraction is one call per distinct syllabus per course, shared by the
section, with review flags stored beside the payload."""
import uuid
from types import SimpleNamespace

from sqlalchemy import Engine, text

from studybuddy.extract.syllabus import SyllabusExtract
from studybuddy_server import extraction

GOOD = SyllabusExtract(
    course_name="Physics I",
    components=[{"name": "Homework", "weight_pct": 30}, {"name": "Final", "weight_pct": 70}],
    key_dates=[{"title": "Final", "kind": "final", "date": "2026-12-15", "confidence": 0.9}],
)


class FakeAnthropic:
    def __init__(self, result: SyllabusExtract):
        self.calls = 0
        self.messages = self

    def parse(self, **kwargs):
        self.calls += 1
        assert kwargs["output_format"] is SyllabusExtract
        # Rules travel as the system prompt; the user turn is the syllabus alone.
        assert "Nothing invented" in kwargs["system"]
        assert kwargs["messages"] == [{"role": "user", "content": self.expected_text}]
        return SimpleNamespace(parsed_output=self._result.model_copy(deep=True))

    expected_text = "Rules: Use of AI tools on graded work is prohibited."

    @property
    def _result(self):
        return GOOD if not hasattr(self, "override") else self.override


def _course(owner_engine: Engine) -> uuid.UUID:
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        return c.execute(text(
            "INSERT INTO courses (university_id, canvas_course_id, code, name) "
            "VALUES (:u, :cid, 'PHY-1021', 'Physics I') RETURNING id"
        ), {"u": uni, "cid": 100000 + uuid.uuid4().int % 100000}).scalar_one()


def test_second_call_for_the_same_text_is_a_cache_hit(owner_engine, app_engine):
    course = _course(owner_engine)
    api = FakeAnthropic(GOOD)
    src = {"id": 9001, "display_name": "Syllabus.pdf", "updated_at": "2026-08-20T00:00:00Z"}
    first = extraction.ensure_extract(app_engine, course, api.expected_text, src, api)
    second = extraction.ensure_extract(app_engine, course, api.expected_text, src, api)
    assert api.calls == 1
    assert not first.reused and second.reused
    assert first.extract.source_file == "Syllabus.pdf"
    assert first.extract.extracted_by == extraction.MODEL
    assert extraction.current_extract(app_engine, course).course_name == "Physics I"


def test_changed_text_is_a_new_extract_and_flags_are_stored(owner_engine, app_engine):
    course = _course(owner_engine)
    api = FakeAnthropic(GOOD)
    api.override = GOOD.model_copy(update={"components": []})
    api.expected_text = "v2 text"
    got = extraction.ensure_extract(app_engine, course, "v2 text", None, api)
    assert any("no grade components" in f for f in got.flags)
    with owner_engine.connect() as c:
        rows = c.execute(text(
            "SELECT flags FROM course_extracts WHERE course_id = :c"), {"c": course}).scalars().all()
    assert len(rows) == 1 and rows[0] == got.flags


def test_a_reverted_syllabus_makes_the_old_extract_current_again(owner_engine, app_engine):
    course = _course(owner_engine)
    api = FakeAnthropic(GOOD)
    a_text = "Rules: Use of AI tools on graded work is prohibited."
    b_text = "Rules: Use of AI tools on graded work is prohibited. Room F401."
    api.expected_text = a_text
    extraction.ensure_extract(app_engine, course, a_text, None, api)
    api.expected_text = b_text
    api.override = GOOD.model_copy(update={"course_name": "Physics I (B)"})
    extraction.ensure_extract(app_engine, course, b_text, None, api)
    assert extraction.current_extract(app_engine, course).course_name == "Physics I (B)"
    api.expected_text = a_text
    got = extraction.ensure_extract(app_engine, course, a_text, None, api)
    assert got.reused and api.calls == 2
    assert extraction.current_extract(app_engine, course).course_name == "Physics I"


def test_an_oversized_syllabus_is_cut_and_flagged(owner_engine, app_engine):
    course = _course(owner_engine)
    api = FakeAnthropic(GOOD)
    api.expected_text = "x" * extraction.MAX_SYLLABUS_CHARS
    api.override = GOOD
    got = extraction.ensure_extract(app_engine, course, "x" * (extraction.MAX_SYLLABUS_CHARS + 5),
                                    None, api)
    assert any("was cut" in f for f in got.flags)


def test_extract_course_returns_none_without_a_syllabus(owner_engine, app_engine, monkeypatch):
    course = _course(owner_engine)
    monkeypatch.setattr(extraction, "fetch_syllabus_text", lambda canvas, cid: None)
    assert extraction.extract_course(app_engine, course, "101", object(), FakeAnthropic(GOOD)) is None


def test_extract_course_uses_the_fetched_text(owner_engine, app_engine, monkeypatch):
    course = _course(owner_engine)
    monkeypatch.setattr(extraction, "fetch_syllabus_text",
                        lambda canvas, cid: ("fetched", {"id": 5, "display_name": "s.docx"}))
    api = FakeAnthropic(GOOD)
    api.expected_text = "fetched"
    api.override = GOOD
    got = extraction.extract_course(app_engine, course, "101", object(), api)
    assert got is not None and got.extract.source_file == "s.docx"


def _material(owner_engine: Engine, course: uuid.UUID, file_id: int, name: str, body: str,
              updated: str = "2026-08-20T00:00:00Z") -> None:
    with owner_engine.begin() as c:
        c.execute(text(
            "INSERT INTO course_materials (course_id, canvas_file_id, filename, kind, content_hash, "
            "canvas_updated_at, text) VALUES (:c, :f, :n, 'slides', :h, :u, :t)"),
            {"c": course, "f": file_id, "n": name, "h": extraction.text_hash(body), "u": updated, "t": body})


SYLLABUS_LIKE = ("FIN 2505 Investments, Fall 2026. Instructor: Prof. Marsh. Office hours: MO 14:00. "
                 "Course description: securities and markets. Grading: midterm 30%, final 40%, "
                 "problem sets 30%. Attendance is required. Academic integrity: no AI on graded work. "
                 "Textbook: Bodie, Investments. Exam dates: October 21 and December 16. " * 8)


def test_a_syllabus_is_recognised_by_its_content_when_its_name_says_nothing(owner_engine, app_engine, monkeypatch):
    """student U's FIN-2505 posted "FIN 2505_INVESTMENTS_Marsh_Fall 26.docx" beside
    last year's copies and thirty slide decks; no name hint matches, so the
    course had no extract for a week (2026-09-16). The stored material text
    says what the name does not."""
    course = _course(owner_engine)
    monkeypatch.setattr(extraction, "fetch_syllabus_text", lambda canvas, cid: None)
    _material(owner_engine, course, 1, "Module 3 - FIN 2505 Part 1.pptx", "Bond pricing. Duration. Convexity. " * 60)
    _material(owner_engine, course, 2, "FIN 2505_INVESTMENTS_Marsh_Fall 25.docx",
              SYLLABUS_LIKE.replace("Fall 2026", "Fall 2025"), updated="2025-08-20T00:00:00Z")
    _material(owner_engine, course, 3, "FIN 2505_INVESTMENTS_Marsh_Fall 26.docx", SYLLABUS_LIKE)
    _material(owner_engine, course, 4, "FIN 2505_INVESTMENTS_Marsh_Spring 26.pdf",
              SYLLABUS_LIKE.replace("Fall 2026", "Spring 2026"), updated="2026-01-10T00:00:00Z")
    found = extraction.syllabus_from_materials(app_engine, course)
    assert found is not None and found[1]["display_name"] == "FIN 2505_INVESTMENTS_Marsh_Fall 26.docx"
    assert found[1]["id"] == 3 and found[0] == SYLLABUS_LIKE
    api = FakeAnthropic(GOOD)
    api.expected_text = SYLLABUS_LIKE
    api.override = GOOD
    got = extraction.extract_course(app_engine, course, "101", object(), api)
    assert got is not None and got.extract.source_file == "FIN 2505_INVESTMENTS_Marsh_Fall 26.docx"
    assert extraction.current_extract(app_engine, course) is not None


def test_slides_alone_are_not_mistaken_for_a_syllabus(owner_engine, app_engine, monkeypatch):
    course = _course(owner_engine)
    monkeypatch.setattr(extraction, "fetch_syllabus_text", lambda canvas, cid: None)
    _material(owner_engine, course, 1, "Lecture1_Slides.pdf", "NPV. Perpetuities. Annuities. Bond pricing. " * 80)
    _material(owner_engine, course, 2, "Introduction.pdf", "Welcome to the course. Grading is explained in class. " * 40)
    assert extraction.syllabus_from_materials(app_engine, course) is None
    assert extraction.extract_course(app_engine, course, "101", object(), FakeAnthropic(GOOD)) is None


def test_the_syllabus_text_is_kept_on_its_material_row_and_backfilled_on_a_hit(owner_engine, app_engine):
    """Decision 2026-09-12: the instructor's address is matched against the
    syllabus text at read time, so the text has to be there, including for
    a syllabus extracted before this rule."""
    course = _course(owner_engine)
    api = FakeAnthropic(GOOD)
    src = {"id": 9002, "display_name": "Syllabus.pdf", "updated_at": "2026-08-20T00:00:00Z"}
    extraction.ensure_extract(app_engine, course, api.expected_text, src, api)
    with owner_engine.begin() as c:
        assert c.execute(text("SELECT text FROM course_materials WHERE course_id = :c"),
                         {"c": course}).scalar_one() == api.expected_text
        c.execute(text("UPDATE course_materials SET text = NULL WHERE course_id = :c"), {"c": course})
    got = extraction.ensure_extract(app_engine, course, api.expected_text, src, api)
    assert got.reused and api.calls == 1
    with owner_engine.begin() as c:
        assert c.execute(text("SELECT text FROM course_materials WHERE course_id = :c"),
                         {"c": course}).scalar_one() == api.expected_text


def test_an_uploaded_syllabus_is_used_before_canvas_is_asked(app_engine, owner_engine, monkeypatch):
    """student U's account, 2026-09-15: four of his five courses have no syllabus
    anywhere StudyBuddy can reach -- no file named like one, nothing in modules,
    and the Canvas syllabus page empty -- so the dashboard told him to upload
    one with nowhere to do it. An upload is the source when there is none."""
    import uuid as _uuid
    from sqlalchemy import text as _text
    from studybuddy_server import extraction
    with owner_engine.begin() as c:
        uni = c.execute(_text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(_text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                 "VALUES (:u, :c, 'UPL-1010', 'Uploads') RETURNING id"),
                           {"u": uni, "c": 600000 + _uuid.uuid4().int % 90000}).scalar_one()
    body = ("Course: Uploads 1010\n\nGrading: the final is 100% of the grade.\n\n"
            "Students may not use AI tools on graded work.\n")
    extraction.store_uploaded_syllabus(app_engine, course, "syllabus.txt", body)
    found = extraction.uploaded_syllabus(app_engine, course)
    assert found is not None and found[0] == body and found[1]["filename"] == "syllabus.txt"

    class Canvas:
        def files(self, cid):
            raise AssertionError("Canvas must not be asked when an upload is there")

    class Model:
        def __call__(self, syllabus_text, client):
            from studybuddy.extract.syllabus import SyllabusExtract
            return SyllabusExtract(course_name="Uploads 1010", components=[], key_dates=[])
    monkeypatch.setattr(extraction, "call_model", Model())
    got = extraction.extract_course(app_engine, course, "1", Canvas(), client=None)
    assert got is not None and got.extract.course_name == "Uploads 1010"
    assert extraction.current_extract(app_engine, course).course_name == "Uploads 1010"




def test_an_extract_stored_with_the_old_policy_fields_is_still_read(owner_engine, app_engine):
    """Extracts stored before 2026-10-13 keep ai_policy_mode and ai_policy_quote in their payload: a cache hit
    reads them as an extract with neither, and calls no model (internal review, PR 228)."""
    import json
    course = _course(owner_engine)
    api = FakeAnthropic(GOOD)
    old = {**GOOD.model_dump(), "ai_policy_mode": "CHECK", "ai_policy_quote": "No AI."}
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by, flags) "
                       "VALUES (:c, :h, :p, 'old', '[]')"),
                  {"c": course, "h": extraction.text_hash(api.expected_text), "p": json.dumps(old)})
    got = extraction.ensure_extract(app_engine, course, api.expected_text, None, api)
    assert got.reused and api.calls == 0 and got.extract.course_name == "Physics I"
    assert "ai_policy_mode" not in got.extract.model_dump()
