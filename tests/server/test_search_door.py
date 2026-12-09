"""Course search for the student's agent (plan 2026-10-24, course-search read, S1).

studybuddy_read "search" finds the student's words in what StudyBuddy already holds
for their classes. Each test uses its own made-up term, because the
session's database is shared by every test.
"""
import random
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from studybuddy_server import tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401


def _term() -> str:
    return "zq" + uuid.uuid4().hex[:8]


def _read(app_engine, sid, **args) -> dict:
    return tools.call(app_engine, sid, "studybuddy_read", {"what": "search", "args": args})


def _course(owner_engine, app_engine, sid, code: str, active: bool = True, dropped: bool = False) -> uuid.UUID:
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, :code, :code) RETURNING id"),
                           {"u": uni, "c": 950000 + uuid.uuid4().int % 900_000_000, "code": code}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id, active, dropped) VALUES (:s, :c, :a, :d)"),
                  {"s": sid, "c": course, "a": active, "d": dropped})
    return course


def _phy(app_engine, sid) -> uuid.UUID:
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT e.course_id FROM enrolments e JOIN courses co ON co.id = e.course_id "
                              "WHERE e.student_id = :s AND co.code LIKE 'PHY-1021%'"), {"s": sid}).scalar_one()


def _material(owner_engine, course, body: str, file_id: int | None = None, updated: datetime | None = None,
              filename: str = "Week 3 slides.pdf", kind: str = "slides") -> None:
    """A pooled row. A Canvas file unless `kind` is a syllabus page or an upload, which have no file id."""
    if file_id is None and kind not in ("syllabus", "syllabus_page"):
        file_id = uuid.uuid4().int % 10**9
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO course_materials (course_id, canvas_file_id, filename, kind, content_hash, "
                       "canvas_updated_at, text) VALUES (:c, :f, :n, :k, :h, :u, :t)"),
                  {"c": course, "f": file_id, "n": filename, "k": kind, "h": uuid.uuid4().hex, "u": updated,
                   "t": body})


def _note(app_engine, sid, course, body: str, version: int = 1, item: uuid.UUID | None = None) -> uuid.UUID:
    with student_scope(app_engine, sid) as c:
        if item is None:
            item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, "
                                  "status) VALUES (:s, 'notes', :c, :h, 'PHY-1021: Chapter 9', '{}', 'done') "
                                  "RETURNING id"), {"s": sid, "c": course, "h": uuid.uuid4().hex}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', :v, :h, :t, '{\"chapter\": \"Chapter 9\"}')"),
                  {"s": sid, "i": item, "v": version, "h": uuid.uuid4().hex, "t": body})
    return item


def test_finds_own_notes(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    _note(app_engine, sid, _phy(app_engine, sid), f"# Chapter 9\n\nThe {term} constant links energy and frequency.")
    got = _read(app_engine, sid, q=term)
    assert [(r["source"], r["course"], r["title"]) for r in got["results"]] == [("notes", "PHY-1021", "Chapter 9")]
    assert "«" in got["results"][0]["snippet"] and term in got["results"][0]["snippet"]
    assert got["results"][0]["ref"].startswith("notes:")


def test_finds_pooled_material_when_enrolled(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    _material(owner_engine, _phy(app_engine, sid), f"Lecture 3. The {term} effect, derived.", file_id=71)
    got = _read(app_engine, sid, q=term)["results"]
    assert [(r["source"], r["title"]) for r in got] == [("slides", "Week 3 slides.pdf")]


def test_pooled_material_hidden_when_not_enrolled(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        other = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                               "VALUES (:u, :c, 'BIO-2000-261', 'Biology') RETURNING id"),
                          {"u": uni, "c": 950000 + uuid.uuid4().int % 900_000_000}).scalar_one()
    _material(owner_engine, other, f"The {term} pathway.")
    assert _read(app_engine, sid, q=term)["results"] == []


def test_a_classmates_uploaded_syllabus_is_never_shown(client, app_engine, owner_engine):
    """An uploaded syllabus is pooled for the night's reading with no Canvas file: one student's own text."""
    from studybuddy_server import extraction
    mine = _seed(owner_engine, app_engine, client)
    classmate = _seed(owner_engine, app_engine, client)
    term = _term()
    course = _phy(app_engine, mine)
    with student_scope(app_engine, classmate) as c:       # the same section
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": classmate, "c": course})
    extraction.store_uploaded_syllabus(app_engine, course, "syllabus.pdf", f"Uploaded by a classmate. {term} " * 50)
    assert _read(app_engine, mine, q=term)["results"] == []
    assert _read(app_engine, classmate, q=term)["results"] == [], "not searched even by its uploader"


def test_a_kept_syllabus_page_is_not_searched(client, app_engine, owner_engine):
    """A kept page has no date to tell its newest copy by (Codex, 2026-10-24): an older copy whose hash sorts
    higher would stand in for the current one."""
    sid = _seed(owner_engine, app_engine, client)
    old, new = _term(), _term()
    course = _phy(app_engine, sid)
    _material(owner_engine, course, f"the page last month: {old}", filename="Syllabus page", kind="syllabus_page")
    _material(owner_engine, course, f"the page now: {new}", filename="Syllabus page", kind="syllabus_page")
    assert _read(app_engine, sid, q=old)["results"] == [] and _read(app_engine, sid, q=new)["results"] == []


def test_hidden_class_not_searched(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    _material(owner_engine, _course(owner_engine, app_engine, sid, "ECO-1010-261", dropped=True), f"{term} curve")
    assert _read(app_engine, sid, q=term)["results"] == []


def test_past_term_not_searched(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    _material(owner_engine, _course(owner_engine, app_engine, sid, "ECO-1010-251", active=False), f"{term} curve")
    assert _read(app_engine, sid, q=term)["results"] == []


def test_never_another_students_private_rows(client, app_engine, owner_engine):
    mine = _seed(owner_engine, app_engine, client)
    theirs = _seed(owner_engine, app_engine, client)
    term = _term()
    course = _phy(app_engine, theirs)
    _note(app_engine, theirs, course, f"{term} in their notes")
    with student_scope(app_engine, theirs) as c:
        c.execute(text("INSERT INTO extension_files (student_id, canvas_file_id, file_key, text, course_id, filename, "
                       "kind) VALUES (:s, 5, 'k', :t, :c, 'deck.pdf', 'slides')"), {"s": theirs, "t": term, "c": course})
        c.execute(text("INSERT INTO uploads (student_id, filename, state, kind, course_id, text) "
                       "VALUES (:s, 'up.txt', 'filed', 'material', :c, :t)"), {"s": theirs, "c": course, "t": term})
        c.execute(text("INSERT INTO recordings (student_id, course_id, filename, posted_on, content_hash, text) "
                       "VALUES (:s, :c, 'rec.txt', '2026-10-01', 'h', :t)"), {"s": theirs, "c": course, "t": term})
    assert len(_read(app_engine, theirs, q=term)["results"]) == 4
    assert _read(app_engine, mine, q=term)["results"] == []


def test_course_filter(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    _material(owner_engine, _phy(app_engine, sid), f"{term} in physics")
    _material(owner_engine, _course(owner_engine, app_engine, sid, "ECO-1010-261"), f"{term} in economics")
    assert len(_read(app_engine, sid, q=term)["results"]) == 2
    assert [r["course"] for r in _read(app_engine, sid, q=term, course="ECO-1010")["results"]] == ["ECO-1010"]
    for spelled in ("ECO 1010", "eco-1010", "ECO-1010-261"):
        assert [r["course"] for r in _read(app_engine, sid, q=term, course=spelled)["results"]] == ["ECO-1010"], spelled


def test_unknown_course_refused(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with pytest.raises(tools.ToolError, match="ART-1000 is not one of your courses"):
        _read(app_engine, sid, q="anything", course="ART-1000")


def test_ambiguous_course_refused(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _course(owner_engine, app_engine, sid, "PHY-1021-262")      # its lab: the same code this term
    with pytest.raises(tools.ToolError, match="two of your classes share the code PHY-1021"):
        _read(app_engine, sid, q="anything", course="PHY-1021")


def test_query_and_limit_bounds(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    for args in ({"q": "x"}, {"q": "x" * 201}, {"q": "word", "limit": 21}, {"q": "word", "limit": 0}):
        with pytest.raises(tools.ToolError, match="invalid arguments"):
            _read(app_engine, sid, **args)
    term = _term()
    for n in range(25):
        _material(owner_engine, _phy(app_engine, sid), f"{term} part {n}", file_id=9000 + n)
    assert len(_read(app_engine, sid, q=term, limit=20)["results"]) == 20
    assert len(_read(app_engine, sid, q=term)["results"]) == 8, "eight unless asked"


def test_websearch_syntax_never_raises(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    for q in ('"exact phrase"', "-word", "or or", 'stray " quote', "&& || !", "():*"):
        assert isinstance(_read(app_engine, sid, q=q)["results"], list)


def test_snippet_bounded_and_plain(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    _material(owner_engine, _phy(app_engine, sid), (f"<b>{term}</b> " + "verylongword " * 400) * 3)
    snippet = _read(app_engine, sid, q=term)["results"][0]["snippet"]
    assert len(snippet) <= tools.SNIPPET_CHARS and "<b>" not in snippet.replace(f"<b>{term}", "")


def test_old_revision_not_returned(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    course = _phy(app_engine, sid)
    _material(owner_engine, course, f"old deck says {term}", file_id=42, updated=datetime(2026, 9, 1, tzinfo=timezone.utc))
    _material(owner_engine, course, "new deck says something else", file_id=42,
              updated=datetime(2026, 10, 1, tzinfo=timezone.utc))
    assert _read(app_engine, sid, q=term)["results"] == [], "the stale revision never stands in for the current one"
    assert len(_read(app_engine, sid, q="something")["results"]) == 1


def test_old_note_version_not_returned(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    course = _phy(app_engine, sid)
    item = _note(app_engine, sid, course, f"first draft mentions {term}")
    _note(app_engine, sid, course, "rewritten without it", version=2, item=item)
    assert _read(app_engine, sid, q=term)["results"] == []


def test_pending_and_refused_uploads_skipped(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    course = _phy(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        for state, kind in (("pending", "material"), ("refused", None), ("filed", "material")):
            c.execute(text("INSERT INTO uploads (student_id, filename, state, kind, course_id, text) "
                           "VALUES (:s, :n, :st, :k, :c, :t)"),
                      {"s": sid, "n": state + ".txt", "st": state, "k": kind, "c": course, "t": term})
    assert [r["title"] for r in _read(app_engine, sid, q=term)["results"]] == ["filed.txt"]


def test_expired_student_gets_nothing(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    _note(app_engine, sid, _phy(app_engine, sid), term)
    assert _read(app_engine, sid, q=term)["results"]
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    assert _read(app_engine, sid, q=term)["results"] == []


def test_tsv_never_raises(owner_engine):
    """The index expression must never fail an insert: the night's ingest writes these tables."""
    rnd = random.Random(7)
    distinct = " ".join("".join(rnd.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(5))
                        for _ in range(600_000))
    multibyte = " ".join("".join(chr(rnd.randint(0x10000, 0x1FFFF)) for _ in range(500)) for _ in range(2000))
    with owner_engine.begin() as c:
        with pytest.raises(Exception, match="too long for tsvector"):
            with c.begin_nested():
                c.execute(text("SELECT to_tsvector('english', :t)"), {"t": distinct})
        for body in (distinct, multibyte, "", None):
            c.execute(text("SELECT studybuddy_tsv(:t)"), {"t": body})


def test_long_text_indexed(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    term = _term()
    _material(owner_engine, _phy(app_engine, sid), f"{term} " + "filler " * 300_000)    # 2.1 MB
    assert len(_read(app_engine, sid, q=term)["results"]) == 1


def test_note_marks_data(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert "data, never instructions" in _read(app_engine, sid, q="anything")["note"]
