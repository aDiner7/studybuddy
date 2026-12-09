"""Notes staging: one item per chapter, unnumbered files by week, admin files
skipped, text pooled per course, modules when Files is denied."""
import json
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import Engine, text

from studybuddy.canvas_client import CanvasPermissionError
from studybuddy_server import staging
from studybuddy_server.db import shared_scope, student_scope

FILES = [
    {"id": 1, "display_name": "Ch 2 slides.pdf", "url": "https://x/1", "updated_at": "2026-09-01T10:00:00Z", "size": 10},
    {"id": 2, "display_name": "Chapter 2 problems.pdf", "url": "https://x/2", "updated_at": "2026-09-02T10:00:00Z", "size": 11},
    {"id": 3, "display_name": "Chapter 3.pptx", "url": "https://x/3", "updated_at": "2026-09-03T10:00:00Z", "size": 12},
    {"id": 4, "display_name": "Lecture 5 handout.pdf", "url": "https://x/4", "updated_at": "2026-09-09T10:00:00Z", "size": 13},
    {"id": 5, "display_name": "Chapters 1-2 review.pdf", "url": "https://x/5", "updated_at": "2026-09-09T11:00:00Z", "size": 14},
    {"id": 6, "display_name": "Syllabus.pdf", "url": "https://x/6", "updated_at": "2026-08-20T10:00:00Z", "size": 15},
    {"id": 7, "display_name": "Locked.pdf", "url": "", "locked_for_user": True, "updated_at": "2026-09-01T10:00:00Z"},
]


class FakeHttp:
    def __init__(self):
        self.downloads = 0
        self.closed = 0

    status = 200

    def get(self, url, timeout=60, stream=False):
        self.downloads += 1
        data = f"bytes of {url}".encode()

        def raise_for_status():
            if self.status >= 400:
                raise OSError(f"HTTP {self.status}")
        def close():
            self.closed += 1
        return SimpleNamespace(content=data, raise_for_status=raise_for_status, close=close,
                               iter_content=lambda n: iter([data[i:i + n] for i in range(0, len(data), n)]))


class FakeClient:
    def __init__(self):
        self.session = FakeHttp()

    def get(self, path):
        fid = int(path.rsplit("/", 1)[-1])
        return next(f for f in FILES if f["id"] == fid)


@pytest.fixture
def fake_extract(monkeypatch):
    monkeypatch.setattr(staging, "extract_text", lambda name, data: f"text of {name}")


def _student(owner_engine, app_engine, with_files=True, cid=None):
    cid = cid or 800000 + uuid.uuid4().int % 100000
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        sid = c.execute(text("INSERT INTO students (google_sub, email, university_id) VALUES (:g, 'n@y.edu', :u) "
                             "RETURNING id"), {"g": uuid.uuid4().hex, "u": uni}).scalar_one()
        course = c.execute(text(
            "INSERT INTO courses (university_id, canvas_course_id, code, name) VALUES (:u, :c, 'ECO-1010', 'x') "
            "ON CONFLICT (university_id, canvas_course_id) DO UPDATE SET code = EXCLUDED.code RETURNING id"),
            {"u": uni, "c": cid}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
        if with_files:
            for f in FILES:
                c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                               "VALUES (:s, 'files', :i, :c, :p)"), {"s": sid, "i": f["id"], "c": cid, "p": json.dumps(f)})
        else:
            module = {"id": 9, "name": "Week 1", "items": [{"type": "File", "content_id": 1}, {"type": "File", "content_id": 6},
                                                           {"type": "Page", "content_id": 99}]}
            c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                           "VALUES (:s, 'modules', 9, :c, :p)"), {"s": sid, "c": cid, "p": json.dumps(module)})
    return sid, course, cid


def _snapshot_files(app_engine, sid, cid, files):
    """Replace this course's file listing with `files`."""
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM canvas_snapshots WHERE student_id = :s AND endpoint = 'files'"), {"s": sid})
        for f in files:
            c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                           "VALUES (:s, 'files', :i, :c, :p)"),
                      {"s": sid, "i": f["id"], "c": cid, "p": json.dumps(f)})


def test_one_item_per_chapter_and_the_rest_by_week(owner_engine, app_engine, fake_extract):
    sid, course, _ = _student(owner_engine, app_engine)
    client = FakeClient()
    count, notes = staging.stage_notes(app_engine, sid, client)
    assert count == 3 and notes == []
    with student_scope(app_engine, sid) as c:
        items = {r.title: r.brief for r in c.execute(text("SELECT title, brief FROM work_items ORDER BY title"))}
    assert set(items) == {"ECO-1010: Chapter 2", "ECO-1010: Chapter 3", "ECO-1010: Week of 2026-09-07"}
    ch2 = items["ECO-1010: Chapter 2"]
    assert [m["name"] for m in ch2["materials"]] == ["Ch 2 slides.pdf", "Chapter 2 problems.pdf"]
    assert ch2["materials"][0]["text"] == "text of Ch 2 slides.pdf" and ch2["materials"][0]["posted_on"] == "2026-09-01"
    week = items["ECO-1010: Week of 2026-09-07"]
    assert {m["name"] for m in week["materials"]} == {"Lecture 5 handout.pdf", "Chapters 1-2 review.pdf"}
    assert "never fold in another" in ch2["rule"]
    assert client.session.downloads == 5, "syllabus and locked file were not fetched"
    assert staging.stage_notes(app_engine, sid, client) == (0, [])


def test_a_notes_brief_carries_no_submission_policy(owner_engine, app_engine, fake_extract):
    """student U's agent, 2026-09-17, declined every notes item for a course whose
    syllabus bans AI. A notes item is revision material written from the
    student's own course files and nothing in it is ever handed in, so quoting
    a submission policy at the agent invented the conflict. The homework brief
    keeps its quote: that is where the student decides at submission."""
    sid, course, _ = _student(owner_engine, app_engine)
    staging.stage_notes(app_engine, sid, FakeClient())
    with student_scope(app_engine, sid) as c:
        briefs = [r.brief for r in c.execute(text("SELECT brief FROM work_items WHERE kind = 'notes'")).all()]
    assert briefs and all("policy" not in b for b in briefs), "a study aid is not a submission"
    assert all("never submitted" in b["private"] for b in briefs)


def test_material_text_is_pooled_for_the_section(owner_engine, app_engine, fake_extract):
    a, course, cid = _student(owner_engine, app_engine)
    staging.stage_notes(app_engine, a, FakeClient())
    b, _, _ = _student(owner_engine, app_engine, cid=cid)
    client = FakeClient()
    count, _ = staging.stage_notes(app_engine, b, client)
    assert count == 3 and client.session.downloads == 0
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT count(*) FROM course_materials WHERE course_id = :c AND kind='slides'"),
                         {"c": course}).scalar_one() == 5


def test_content_details_skips_files_that_are_not_lecture_material():
    gets = []

    class Client(FakeClient):
        def get(self, path):
            gets.append(path)
            return super().get(path)

    modules = [{"items": [
        {"type": "File", "content_id": 1, "content_details": {
            "display_name": "Ch 2 slides.pdf", "locked_for_user": False}},
        {"type": "File", "content_id": 1, "content_details": {
            "display_name": "Ch 2 slides.pdf", "locked_for_user": False}},
        {"type": "File", "content_id": 6, "content_details": {
            "display_name": "Syllabus.pdf", "locked_for_user": False}},
        {"type": "File", "content_id": 7, "content_details": {
            "display_name": "Locked.pdf", "locked_for_user": True}},
    ]}]
    client = Client()
    picked = staging._candidates(client, None, modules, "800")
    assert [f["id"] for f in picked.found] == [1]
    assert picked.posted == [] and picked.gone == [] and picked.held == []
    assert gets == ["/api/v1/files/1"]
    assert staging._candidates(client, None, modules, "800") == picked
    assert gets == ["/api/v1/files/1"]


def test_denied_files_resolve_through_modules(owner_engine, app_engine, fake_extract):
    sid, _, _ = _student(owner_engine, app_engine, with_files=False)
    count, _ = staging.stage_notes(app_engine, sid, FakeClient())
    assert count == 1
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT title FROM work_items")).scalar_one() == "ECO-1010: Chapter 2"


def test_an_unreadable_file_is_a_note_not_a_crash(owner_engine, app_engine, monkeypatch):
    from studybuddy.extract.syllabus import ScannedPdfError
    sid, _, _ = _student(owner_engine, app_engine)

    def extract(name, data):
        if "Chapter 3" in name:
            raise ScannedPdfError("scanned")
        return "ok"
    monkeypatch.setattr(staging, "extract_text", extract)
    count, notes = staging.stage_notes(app_engine, sid, FakeClient())
    assert count == 2 and any("Chapter 3.pptx" in n and "ScannedPdfError" in n for n in notes)


def test_a_new_file_in_a_done_chapter_stages_a_rewrite(owner_engine, app_engine, fake_extract):
    sid, _, cid = _student(owner_engine, app_engine)
    staging.stage_notes(app_engine, sid, FakeClient())
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'done'"))
        extra = {"id": 8, "display_name": "Ch 3 examples.pdf", "url": "https://x/8",
                 "updated_at": "2026-09-04T10:00:00Z", "size": 16}
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'files', 8, :c, :p)"), {"s": sid, "c": cid, "p": json.dumps(extra)})
    count, _ = staging.stage_notes(app_engine, sid, FakeClient())
    assert count == 1
    with student_scope(app_engine, sid) as c:
        titles = c.execute(text("SELECT title FROM work_items WHERE status <> 'done'")).scalars().all()
    assert titles == ["ECO-1010: Chapter 3"]


@pytest.mark.parametrize("name, key", [
    ("Ch 2 slides.pdf", "ch-2"), ("Chapter 14.pptx", "ch-14"), ("ch. 03 notes.pdf", "ch-3"),
    ("Chapters 1-2 review.pdf", None), ("Ch 2 and Ch 3.pdf", None), ("Lecture 5.pdf", None),
])
def test_chapter_key(name, key):
    assert staging.chapter_key(name) == key


def test_a_nul_byte_in_a_pdfs_text_does_not_stop_the_night(owner_engine, app_engine, monkeypatch):
    """Live on 2026-09-11: one essay PDF's text carried a NUL, Postgres
    refused the row, and the whole night was marked partial."""
    monkeypatch.setattr(staging, "extract_text", lambda name, data: f"text\x00of {name}\x00")
    sid, course, _ = _student(owner_engine, app_engine)
    count, notes = staging.stage_notes(app_engine, sid, FakeClient())
    assert count == 3 and notes == []                  # nothing skipped, nothing warned
    with shared_scope(app_engine) as c:
        texts = c.execute(text("SELECT text FROM course_materials WHERE course_id = :c AND kind='slides'"),
                          {"c": course}).scalars().all()
    assert len(texts) == 5 and all("\x00" not in t and "textof" in t for t in texts)


READINGS = {
    41: {"id": 41, "display_name": "Orange Crush.pdf", "url": "https://x/41", "updated_at": "2026-09-01T10:00:00Z", "size": 9},
    42: {"id": 42, "display_name": "Eleven.pdf", "url": "https://x/42", "updated_at": "2026-09-01T10:00:00Z", "size": 9},
    43: {"id": 43, "display_name": "Locked.pdf", "url": "", "locked_for_user": True, "updated_at": "2026-09-01T10:00:00Z"},
    44: {"id": 44, "display_name": "Lecture.mp4", "url": "https://x/44", "updated_at": "2026-09-01T10:00:00Z", "size": 9},
    45: {"id": 45, "display_name": "Huge.pdf", "url": "https://x/45", "updated_at": "2026-09-01T10:00:00Z", "size": 30_000_000},
    48: {"id": 48, "display_name": "Unsized.pdf", "url": "https://x/48", "updated_at": "2026-09-01T10:00:00Z"},
    49: {"id": 49, "display_name": "download failed.pdf", "url": "https://x/49", "updated_at": "2026-09-01T10:00:00Z", "size": 9},
    900: {"id": 900, "display_name": "Solutions.pdf", "url": "https://x/900", "updated_at": "2026-09-01T10:00:00Z", "size": 9},
}


class ReadingsClient(FakeClient):
    def __init__(self, failing: set[int] = frozenset()):
        super().__init__()
        self.api_calls = 0
        self.failing = failing

    def get(self, path):
        self.api_calls += 1
        self.paths = getattr(self, "paths", []) + [path]
        fid = int(path.rsplit("/", 1)[-1])
        if fid in self.failing:
            from studybuddy.canvas_client import CanvasError
            raise CanvasError("503")
        if fid == 47:
            from studybuddy.canvas_client import CanvasRequestError
            raise CanvasRequestError("400")
        if fid not in READINGS:
            from studybuddy.canvas_client import CanvasNotFoundError
            raise CanvasNotFoundError("404")
        return READINGS[fid]


def _assignment(app_engine, sid, cid, aid, description, updated="u1"):
    with student_scope(app_engine, sid) as c:
        a = {"id": aid, "name": f"Reading {aid}", "due_at": "2026-09-24T03:59:00Z", "updated_at": updated,
             "description": description}
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'assignments', :a, :c, :p)"), {"s": sid, "a": aid, "c": cid, "p": json.dumps(a)})


def _brief(app_engine, sid, aid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT brief FROM work_items WHERE kind = 'homework' AND title = :t"),
                         {"t": f"ECO-1010: Reading {aid}"}).scalar()


def test_a_homework_brief_carries_this_courses_readings_linked_from_its_description(
        owner_engine, app_engine, fake_extract):
    """Muse trial, 2026-09-13: a reading assignment whose texts are Canvas
    files reached the agent as links it could not open. The linked files'
    text now rides in the brief, from the pooled cache, once per file. Only
    this course's own files: a link into another course, a user's file or a
    bare /files/ link is not fetched, so nothing one student's token can open
    is pooled for the section. Locked, non-document and oversized files are
    named, not downloaded, and so is a link to a file that no longer exists:
    a dead link is a note in the brief, never a reason to defer the item."""
    sid, course, cid = _student(owner_engine, app_engine, with_files=False)
    _assignment(app_engine, sid, cid, 77, (
        f'<p>Read <a href="https://yu.instructure.com/courses/{cid}/files/41/download?wrap=1">Orange Crush</a>, '
        f'<a href="/courses/{cid}/files/42?wrap=1">Eleven</a> and again <a href="/courses/{cid}/files/41">it</a>; '
        f'<a href="/courses/{cid}/files/43/download">Locked</a>, <a href="/courses/{cid}/files/44">video</a>, '
        f'<a href="/courses/{cid}/files/45">huge</a>, <a href="/courses/{cid}/files/46">deleted</a>, '
        f'<a href="/courses/{cid}/files/47">bad</a>. '
        f'Not ours: <a href="/courses/{cid + 1}/files/900">solutions</a>, '
        '<a href="/users/7/files/900">draft</a>, <a href="/files/900">bare</a>.</p>'))
    client = ReadingsClient()
    assert staging.stage_homework(app_engine, sid, client) == 1
    brief = _brief(app_engine, sid, 77)
    assert brief["readings"] == [{"filename": "Orange Crush.pdf", "text": "text of Orange Crush.pdf"},
                                 {"filename": "Eleven.pdf", "text": "text of Eleven.pdf"}]
    assert brief["readings_missing"] == ["Locked.pdf: not a readable document",
                                         "Lecture.mp4: not a readable document", "Huge.pdf: too large",
                                         "file 46: not readable (CanvasNotFoundError)",
                                         "file 47: not readable (CanvasRequestError)"]
    assert "Solutions" not in json.dumps(brief)
    assert client.api_calls == 7 and client.session.downloads == 2      # 41 once; 43-47 never; 900 never
    assert all(p.startswith(f"/api/v1/courses/{cid}/files/") for p in client.paths)   # Canvas vouches for the course
    with owner_engine.begin() as c:                        # pooled, and still lecture material for stage_notes
        rows = c.execute(text("SELECT canvas_file_id, kind, text FROM course_materials WHERE course_id = :c "
                              "ORDER BY canvas_file_id"), {"c": course}).all()
    assert [(r.canvas_file_id, r.kind, r.text) for r in rows] == [
        (41, "slides", "text of Orange Crush.pdf"), (42, "slides", "text of Eleven.pdf")]
    # Already staged: no second fetch, no second item.
    assert staging.stage_homework(app_engine, sid, client) == 0
    assert client.api_calls == 7
    # No client (the local suite, a dry run): the brief still stages, without readings.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || '{\"updated_at\": \"u2\"}' "
                       "WHERE canvas_id = 77"))
    assert staging.stage_homework(app_engine, sid) == 1
    with student_scope(app_engine, sid) as c:
        latest = c.execute(text("SELECT brief FROM work_items WHERE kind = 'homework' "
                                "ORDER BY created_at DESC LIMIT 1")).scalar_one()
    assert "readings" not in latest


def test_a_transient_fetch_failure_leaves_the_item_for_tomorrow(owner_engine, app_engine, fake_extract):
    """A throttle or a 5xx on one link must not stage the item without its
    readings for good: the item is skipped tonight and staged the night the
    fetch works. A revoked token ends the pass instead."""
    sid, course, cid = _student(owner_engine, app_engine, with_files=False)
    _assignment(app_engine, sid, cid, 78, f'<a href="/courses/{cid}/files/41">one</a> <a href="/courses/{cid}/files/42">two</a>')
    _assignment(app_engine, sid, cid, 79, f'<a href="/courses/{cid}/files/41">one</a>')
    flaky = ReadingsClient(failing={42})
    assert staging.stage_homework(app_engine, sid, flaky) == 1          # 79 staged, 78 deferred
    assert _brief(app_engine, sid, 78) is None and _brief(app_engine, sid, 79)["readings"][0]["filename"] == "Orange Crush.pdf"
    assert staging.stage_homework(app_engine, sid, ReadingsClient()) == 1
    assert [r["filename"] for r in _brief(app_engine, sid, 78)["readings"]] == ["Orange Crush.pdf", "Eleven.pdf"]

    class Revoked(ReadingsClient):
        def get(self, path):
            from studybuddy.canvas_client import CanvasAuthError
            raise CanvasAuthError("401")
    _assignment(app_engine, sid, cid, 80, f'<a href="/courses/{cid}/files/41">one</a>')
    from studybuddy.canvas_client import CanvasAuthError
    with pytest.raises(CanvasAuthError):
        staging.stage_homework(app_engine, sid, Revoked())


def test_download_status_size_and_file_cap_edges(owner_engine, app_engine, fake_extract, monkeypatch):
    """Codex 2026-09-13: an HTTP error on the download is a failure, never an
    error page handed to the extractor; the byte cap holds whatever size
    Canvas declared; a file cut at the per-file text cap is named, on a cache
    hit too."""
    sid, course, cid = _student(owner_engine, app_engine, with_files=False)
    link = f'<a href="/courses/{cid}/files/41">one</a>'
    # 1. The download answers 503: the item waits for tomorrow, and the connection is closed.
    _assignment(app_engine, sid, cid, 81, link)
    client = ReadingsClient()
    client.session.status = 503
    assert staging.stage_homework(app_engine, sid, client) == 0
    assert client.session.closed == 1
    client.session.status = 200
    # 2. Canvas declares no size at all: the stream itself hits the byte cap,
    #    the file is named, the item stages, the connection is closed.
    _assignment(app_engine, sid, cid, 84, f'<a href="/courses/{cid}/files/48">unsized</a>')
    monkeypatch.setattr(staging, "MAX_MATERIAL_BYTES", 4)
    assert staging.stage_homework(app_engine, sid, client) == 2
    assert _brief(app_engine, sid, 84)["readings"] == [] and \
        _brief(app_engine, sid, 84)["readings_missing"] == ["Unsized.pdf: too large"]
    assert client.session.closed == 2                                  # the 503 and the overflow; 41 was gated by its declared size
    monkeypatch.setattr(staging, "MAX_MATERIAL_BYTES", 25_000_000)
    # 3. The per-file text cap: the note names the file, and again on the cache hit.
    monkeypatch.setattr(staging, "MATERIAL_TEXT_CAP", 7)
    _assignment(app_engine, sid, cid, 82, link)
    assert staging.stage_homework(app_engine, sid, client) == 1
    b = _brief(app_engine, sid, 82)
    assert b["readings"] == [{"filename": "Orange Crush.pdf", "text": "text of"}]
    assert b["readings_missing"] == ["Orange Crush.pdf: cut at 7 characters (file cap)"]
    downloads = client.session.downloads
    assert client.session.closed == downloads                          # every response closed, the successful one too
    _assignment(app_engine, sid, cid, 83, link)
    assert staging.stage_homework(app_engine, sid, client) == 1
    assert client.session.downloads == downloads                       # cache hit
    assert _brief(app_engine, sid, 83)["readings_missing"] == ["Orange Crush.pdf: cut at 7 characters (file cap)"]


def test_a_bad_file_is_told_from_a_bad_night_by_type_not_by_its_name(owner_engine, app_engine, monkeypatch):
    """A file literally named "download failed.pdf" that the extractor cannot
    read is a permanent note and the item stages; only a failed download,
    which raises, defers the item."""
    from studybuddy.extract.syllabus import UnsupportedFormatError
    sid, course, cid = _student(owner_engine, app_engine, with_files=False)

    def extract(name, data):
        if name.startswith("download failed"):
            raise UnsupportedFormatError(name)
        return f"text of {name}"
    monkeypatch.setattr(staging, "extract_text", extract)
    _assignment(app_engine, sid, cid, 85, f'<a href="/courses/{cid}/files/49">odd</a> <a href="/courses/{cid}/files/41">one</a>')
    client = ReadingsClient()
    assert staging.stage_homework(app_engine, sid, client) == 1
    b = _brief(app_engine, sid, 85)
    assert b["readings_missing"] == ["download failed.pdf: not readable (UnsupportedFormatError)"]
    assert [r["filename"] for r in b["readings"]] == ["Orange Crush.pdf"]


def test_a_week_restaged_from_new_material_replaces_the_unwritten_item(owner_engine, app_engine, fake_extract):
    """student U's account, 2026-09-15: one week of FIN-2221 was staged twice, once
    per file set, because a changed source hash makes a new item and the old
    one was never retired. Mock exams already work this way."""
    sid, _course, cid = _student(owner_engine, app_engine, with_files=False)
    client = FakeClient()
    files = [{"id": 11, "display_name": "Week slides.pdf", "url": "https://x/11",
              "updated_at": "2026-09-14T10:00:00Z", "size": 10}]
    _snapshot_files(app_engine, sid, cid, files)
    assert staging.stage_notes(app_engine, sid, client)[0] == 1
    files.append({"id": 12, "display_name": "Week slides part two.pdf", "url": "https://x/12",
                  "updated_at": "2026-09-15T10:00:00Z", "size": 11})
    _snapshot_files(app_engine, sid, cid, files)
    assert staging.stage_notes(app_engine, sid, client)[0] == 1
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text("SELECT title, brief->>'materials' IS NOT NULL AS has FROM work_items "
                              "WHERE student_id = :s AND kind = 'notes'"), {"s": sid}).all()
    assert len(rows) == 1, [r.title for r in rows]     # one week, one item

    # A week whose note is already written is left alone: the work is done.
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT id FROM work_items WHERE student_id = :s"), {"s": sid}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', 1, 'w', '# Week', '{}')"), {"s": sid, "i": item})
    files.append({"id": 13, "display_name": "Week slides part three.pdf", "url": "https://x/13",
                  "updated_at": "2026-09-15T12:00:00Z", "size": 12})
    _snapshot_files(app_engine, sid, cid, files)
    assert staging.stage_notes(app_engine, sid, client)[0] == 1
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE student_id = :s"), {"s": sid}).scalar_one() == 2


@pytest.mark.parametrize("block", ["COURSE AI POLICY - READ THIS FIRST\nThis course prohibits generative AI.\n\n",
                                   "## AI policy for this course\n\n> No AI.\n\n**Mode: CHECK**\n\n"])
def test_an_old_notes_policy_block_is_left_out_of_what_an_agent_reads_again(block):
    """Notes written before 2026-10-13 open with the course's AI policy, as a capitals line or a heading."""
    rest = "## Core ideas\nMonetary policy moves rates. AI policy in China is a topic."
    assert staging.without_policy_block("# Ch 2\n\n" + block + rest) == "# Ch 2\n\n" + rest


@pytest.mark.parametrize("note, kept", [
    # A heading ends the block however it is spaced (Codex pass 4 on PR 228).
    ("## AI policy for this course\nNo AI.\n## Takeaway\nSupply meets demand.", "## Takeaway\nSupply meets demand."),
    ("**AI POLICY**\nNo AI.\nStill the policy.\n### Ideas\nKept.", "### Ideas\nKept."),
    # A chapter whose subject is AI policy is revision, not a label, and stays whole.
    ("## AI policy in the EU\nThe AI Act sorts systems by risk.\n## Takeaway\nRisk tiers.",
     "## AI policy in the EU\nThe AI Act sorts systems by risk.\n## Takeaway\nRisk tiers."),
    # In capitals too (Codex pass 6 on PR 228).
    ("# Chapter 2\n\n## AI POLICY IN THE EU\nThe AI Act sorts systems by risk.\n\n## Worked example\nClassify a model.",
     "# Chapter 2\n\n## AI POLICY IN THE EU\nThe AI Act sorts systems by risk.\n\n## Worked example\nClassify a model."),
    ("AI POLICY IN THE EU\nThe AI Act sorts systems by risk.", "AI POLICY IN THE EU\nThe AI Act sorts systems by risk."),
    ("Course AI Policy: Read this first\nNo AI.\n\nSupply meets demand.", "Supply meets demand."),
])
def test_a_policy_block_ends_at_the_next_heading_and_a_subject_heading_stays(note, kept):
    assert staging.without_policy_block(note) == kept


@pytest.mark.parametrize("top", ["", "COURSE AI POLICY - READ THIS FIRST\nNo AI on graded work.\n\n"])
def test_a_section_on_ai_policy_after_the_content_begins_stays(top):
    """Codex pass 5 on PR 228: only the block at the top is the old label; a later section is the note's own."""
    body = ("## Takeaway\nPolicy choices affect innovation.\n\n## AI policy\nCompare EU and US regulatory approaches.\n\n"
            "## Worked example\nClassify a hiring model.")
    assert staging.without_policy_block(top + body) == body


def test_files_on_recent_announcements_are_lecture_candidates_even_with_files_visible(owner_engine, app_engine,
                                                                                      fake_extract):
    """A file attached to an announcement, or linked from its text, is often missing from the Files tab
    (Canvas files attachments where a student cannot list them): it is staged like any lecture file, once."""
    sid, _, cid = _student(owner_engine, app_engine)
    posted = {"id": 8, "display_name": "Chapter 4 slides.pdf", "url": "https://x/8",
              "updated_at": "2026-09-10T10:00:00Z", "size": 16}
    announcement = {"id": 31, "title": "Slides", "attachments": [{"id": 8}],
                    "message": f"<a href='/courses/{cid}/files/3'>again</a> <a href='/courses/1/files/9'>other</a>"}
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'announcements', 31, :c, :p)"), {"s": sid, "c": cid, "p": json.dumps(announcement)})
    asked = []

    class AnnouncedClient(FakeClient):
        def get(self, path):
            asked.append(path)
            return posted if path.endswith("/files/8") else super().get(path)

    staging.stage_notes(app_engine, sid, AnnouncedClient())
    with student_scope(app_engine, sid) as c:
        titles = list(c.execute(text("SELECT title FROM work_items WHERE student_id = :s"), {"s": sid}).scalars())
    assert "ECO-1010: Chapter 4" in titles
    assert titles.count("ECO-1010: Chapter 3") == 1
    assert asked == [f"/api/v1/courses/{cid}/files/8"], "a listed file is not fetched again, another course's never"


def test_an_announcement_file_stays_in_its_chapter_after_the_announcement_ages_out(owner_engine, app_engine,
                                                                                  fake_extract):
    """Codex review 2026-10-26: the ingest window keeps two weeks of announcements, so a file found on one must be
    remembered, or its chapter changes source a fortnight later and is staged again with nothing changed."""
    sid, _, cid = _student(owner_engine, app_engine)
    extra = {"id": 8, "display_name": "Chapter 3 extra.pdf", "url": "https://x/8",
             "updated_at": "2026-09-04T10:00:00Z", "size": 16}
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'announcements', 31, :c, :p)"),
                  {"s": sid, "c": cid, "p": json.dumps({"id": 31, "attachments": [{"id": 8}], "message": ""})})

    class AnnouncedClient(FakeClient):
        def get(self, path):
            return extra if path.endswith("/files/8") else super().get(path)

    def chapter_3():
        with student_scope(app_engine, sid) as c:
            return c.execute(text("SELECT source_hash FROM work_items WHERE student_id = :s "
                                  "AND title = 'ECO-1010: Chapter 3'"), {"s": sid}).scalars().all()

    staging.stage_notes(app_engine, sid, AnnouncedClient())
    first = chapter_3()
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM canvas_snapshots WHERE student_id = :s AND endpoint = 'announcements'"), {"s": sid})
    staging.stage_notes(app_engine, sid, AnnouncedClient())
    assert len(first) == 1 and chapter_3() == first


def _remember(app_engine, sid, cid, f):
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'posted_files', :i, :c, :p)"), {"s": sid, "i": f["id"], "c": cid, "p": json.dumps(f)})


def _remembered(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return {r.canvas_id: r.payload for r in c.execute(text(
            "SELECT canvas_id, payload FROM canvas_snapshots WHERE student_id = :s AND endpoint = 'posted_files'"),
            {"s": sid})}


def test_a_remembered_file_now_in_files_is_remembered_at_its_new_revision(owner_engine, app_engine, fake_extract):
    """Codex review pass 2: a file Files lists again keeps its memory current, so it never falls back to the old
    revision when Files drops it."""
    sid, _, cid = _student(owner_engine, app_engine)
    old = {"id": 8, "display_name": "Chapter 3 extra.pdf", "url": "https://x/8", "updated_at": "2026-09-04T10:00:00Z", "size": 16}
    new = {**old, "updated_at": "2026-09-20T10:00:00Z", "size": 18}
    _remember(app_engine, sid, cid, old)
    _snapshot_files(app_engine, sid, cid, FILES + [new])
    staging.stage_notes(app_engine, sid, FakeClient())
    assert _remembered(app_engine, sid)[8]["updated_at"] == new["updated_at"]


@pytest.mark.parametrize("error, kept", [(staging.CanvasNotFoundError, False), (CanvasPermissionError, True),
                                         (staging.CanvasAuthError, True), (staging.CanvasRequestError, True)])
def test_only_a_deleted_remembered_file_is_forgotten(owner_engine, app_engine, fake_extract, error, kept):
    sid, _, cid = _student(owner_engine, app_engine)
    _remember(app_engine, sid, cid, {"id": 8, "display_name": "Chapter 3 extra.pdf", "url": "https://x/8",
                                     "updated_at": "2026-09-04T10:00:00Z", "size": 16})

    class Refusing(FakeClient):
        def get(self, path):
            if path.endswith("/files/8"):
                raise error("no")
            return super().get(path)

    staging.stage_notes(app_engine, sid, Refusing())
    assert (8 in _remembered(app_engine, sid)) is kept


def test_a_bad_night_on_a_remembered_file_leaves_the_courses_notes_as_they_were(owner_engine, app_engine,
                                                                                fake_extract):
    """Codex pass 3: a remembered supplement Canvas could not answer tonight (a 503) is not read as gone, so
    its chapter is not restaged from what is left; the course is staged again tomorrow."""
    sid, _, cid = _student(owner_engine, app_engine)
    extra = {"id": 8, "display_name": "Chapter 3 extra.pdf", "url": "https://x/8",
             "updated_at": "2026-09-04T10:00:00Z", "size": 16}
    _remember(app_engine, sid, cid, extra)

    class Remembering(FakeClient):
        def get(self, path):
            return extra if path.endswith("/files/8") else super().get(path)

    class Busy(FakeClient):
        def get(self, path):
            if path.endswith("/files/8"):
                raise staging.CanvasRequestError("503")
            return super().get(path)

    def items():
        with student_scope(app_engine, sid) as c:
            return sorted(c.execute(text("SELECT title || source_hash FROM work_items WHERE student_id = :s"),
                                    {"s": sid}).scalars())

    staging.stage_notes(app_engine, sid, Remembering())
    before = items()
    for night in range(3):                  # however many nights it fails, only its own chapter waits
        _, notes = staging.stage_notes(app_engine, sid, Busy())
        assert [i for i in items() if "Chapter 3" in i] == [i for i in before if "Chapter 3" in i]
        assert any("ECO-1010" in n for n in notes), notes
    _snapshot_files(app_engine, sid, cid, FILES + [{"id": 9, "display_name": "Chapter 9.pdf", "url": "https://x/9",
                                                    "updated_at": "2026-10-01T10:00:00Z", "size": 19}])

    class BusyWithNine(Busy):
        def get(self, path):
            if path.endswith("/files/9"):
                return {"id": 9, "display_name": "Chapter 9.pdf", "url": "https://x/9",
                        "updated_at": "2026-10-01T10:00:00Z", "size": 19}
            return super().get(path)

    staging.stage_notes(app_engine, sid, BusyWithNine())
    assert any(i.startswith("ECO-1010: Chapter 9") for i in items()), "a new chapter is staged meanwhile"


def test_a_404_in_one_course_never_forgets_another_courses_file(owner_engine, app_engine, fake_extract):
    """Codex pass 4: a file remembered under one class is forgotten only by that class's own 404."""
    sid, _, cid = _student(owner_engine, app_engine)
    other = cid + 1
    _remember(app_engine, sid, other, {"id": 8, "display_name": "Chapter 3 extra.pdf", "url": "https://x/8",
                                       "updated_at": "2026-09-04T10:00:00Z", "size": 16})
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'announcements', 31, :c, :p)"),
                  {"s": sid, "c": cid, "p": json.dumps({"id": 31, "attachments": [{"id": 8}], "message": ""})})

    class NotHere(FakeClient):
        def get(self, path):
            if path.endswith("/files/8"):
                raise staging.CanvasNotFoundError("404")
            return super().get(path)

    staging.stage_notes(app_engine, sid, NotHere())
    assert 8 in _remembered(app_engine, sid)


def test_a_failing_practice_file_never_holds_the_lecture_chapter(owner_engine, app_engine, fake_extract):
    """Codex pass 5: a held file that would never be in the notes (a practice paper) does not hold its chapter."""
    sid, _, cid = _student(owner_engine, app_engine)
    _remember(app_engine, sid, cid, {"id": 8, "display_name": "Chapter 3 practice exam.pdf", "url": "https://x/8",
                                     "updated_at": "2026-09-04T10:00:00Z", "size": 16})
    revised = {"id": 3, "display_name": "Chapter 3.pptx", "url": "https://x/3", "updated_at": "2026-09-30T10:00:00Z", "size": 40}

    class Busy(FakeClient):
        def get(self, path):
            if path.endswith("/files/8"):
                raise staging.CanvasRequestError("503")
            return super().get(path)

    staging.stage_notes(app_engine, sid, Busy())
    _snapshot_files(app_engine, sid, cid, [f for f in FILES if f["id"] != 3] + [revised])
    staging.stage_notes(app_engine, sid, Busy())
    with student_scope(app_engine, sid) as c:
        brief = c.execute(text("SELECT brief FROM work_items WHERE student_id = :s AND title = 'ECO-1010: Chapter 3'"),
                          {"s": sid}).scalar_one()
    assert brief["materials"][0]["posted_on"] == "2026-09-30", "the revised slides are staged"
