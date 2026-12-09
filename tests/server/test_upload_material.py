"""Upload, slice 2 (00-inbox/2026-09-30-upload-slice-2-plan.md): a deck or a
reading is the student's own material, kept in `uploads`, staged as one note
of its own, moved or removed like a lecture; PowerPoint, Excel and Word are
read in the child process; /upload alone takes a body up to 25 MB, one large
one at a time, from a live account."""
import io
import uuid
import zipfile

import pytest
from sqlalchemy import text

from studybuddy_server import staging, upload
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401  (client is a fixture)
from tests.server.test_stage_notes import fake_extract  # noqa: F401  (a fixture)
from tests.server.test_upload import SYLLABUS, WORDS, _count, _csrf, _docx, _file, _held, _pdf, _second_course, _up

DECK = "Rotational motion. Torque is force times lever arm. " * 40


def _pptx(slides: list[str], pad: int = 0) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i, body in enumerate(slides, 1):
            z.writestr(f"ppt/slides/slide{i}.xml", f"<p:sld><a:p><a:r><a:t>{body}</a:t></a:r></a:p>{' ' * pad}</p:sld>")
    return out.getvalue()


def _xlsx(cells: list[str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/sharedStrings.xml", "<sst>" + "".join(f"<si><t>{c}</t></si>" for c in cells) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet><sheetData>" + "".join(
            f'<row><c t="s"><v>{i}</v></c></row>' for i in range(len(cells))) + "</sheetData></worksheet>")
    return out.getvalue()


def test_a_document_that_is_not_a_syllabus_is_material_and_a_text_file_is_still_a_lecture():
    courses = {"PHY-1021": "Physics I", "ECO-1010": "Principles of Economics"}
    from datetime import date
    today = date(2026, 9, 16)
    kind, code, day, why = upload.guess("PHY 1021 ch6 rotation.pptx", DECK, False, courses, "ECO-1010", today)
    assert (kind, code, day) == ("material", "PHY-1021", None) and "names Physics I" in why
    assert upload.guess("Lecture 5.pdf", DECK, False, courses, "PHY-1021", today)[:2] == ("material", ""), \
        "slides are named Lecture 5 all the time; with no class named, StudyBuddy asks"
    assert upload.guess("reading.docx", DECK + " Principles of Economics, chapter 3.", False, courses, "", today)[1] == "ECO-1010"
    assert upload.guess("zoom transcript.pdf", DECK, False, courses, "PHY-1021", today)[0] == "lecture"
    assert upload.guess("notes.txt", DECK, True, courses, "PHY-1021", today)[0] == "lecture"
    assert upload.guess("fall.docx", SYLLABUS, False, courses, "", today)[0] == "syllabus"
    assert upload.sniff("deck.pptx", b"PK\x03\x04") == "pptx" and upload.sniff("grades.xlsx", b"PK\x03\x04") == "xlsx"
    assert upload.title("PHY_1021-ch6_rotation.final.pptx") == "PHY 1021 ch6 rotation.final"


def test_powerpoint_excel_and_word_are_read_in_the_child_and_a_hostile_one_is_refused(monkeypatch):
    import time
    body, plain = upload.read("deck.pptx", _pptx(["Torque turns the wheel.", "Angular momentum is conserved."]))
    assert "Torque turns the wheel." in body and "Angular momentum" in body and not plain
    assert "moment of inertia" in upload.read("table.xlsx", _xlsx(["moment of inertia", "kg m squared"]))[0]
    assert "Principles of Economics" in upload.read("fall.docx", _docx(SYLLABUS))[0]
    monkeypatch.setattr(upload, "DOC_SECONDS", 2.0)
    for name, bomb in (("bomb.pptx", _pptx(["x"], pad=400_000_000)), ("bomb.docx", _docx("x", pad=60_000_000))):
        assert len(bomb) < 1_000_000, name
        started = time.monotonic()
        with pytest.raises(upload.Refused) as no:
            upload.read(name, bomb, upload.DOC_SECONDS)
        assert no.value.code == "unreadable" and time.monotonic() - started < 4, name


def test_a_deck_is_held_filed_privately_and_staged_as_its_own_note(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    r = _up(client, files=[("PHY 1021 ch6 rotation.pptx", _pptx([DECK]))])
    assert r.headers["location"] == "/?tab=upload"
    held = _held(app_engine, sid)[0]
    assert (held.state, held.kind, held.code, held.day) == ("pending", "material", "PHY-1021-261", None)
    page = client.get("/?tab=upload").text
    assert "<option value=material selected>Slides or reading</option>" in page
    assert _file(client, app_engine, sid).headers["location"].endswith("up=1")
    row = _held(app_engine, sid)[0]
    assert (row.state, row.kind) == ("filed", "material") and row.text.startswith("[Slide 1]") or "Rotational motion" in row.text
    assert _count(app_engine, sid, "recordings") == 0, "a deck is not a lecture"
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT count(*) FROM course_materials WHERE filename LIKE 'PHY 1021 ch6%'")).scalar_one() == 0, \
            "and never the section's shared material"
    listed = client.get("/?tab=upload").text.split("<div class=uplist>")[1]
    assert "<b>Slides</b>" in listed and "<b>PHY 1021 ch6 rotation</b>" in listed and "Waiting for Finn's next run" in listed
    assert staging.stage_notes(app_engine, sid, client=None)[0] == 1
    assert staging.stage_notes(app_engine, sid, client=None)[0] == 0, "staged once"
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT id, title, brief FROM work_items WHERE title LIKE '%ch6 rotation%'")).one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', 1, 'm', '# Notes', '{}')"), {"s": sid, "i": item.id})
    assert item.title == "PHY-1021-261: PHY 1021 ch6 rotation" and not item.brief.get("from_lecture")
    assert "Rotational motion" in item.brief["materials"][0]["text"] and "this file only" in item.brief["rule"]
    assert "Notes and quiz ready" in client.get("/?tab=upload").text
    # The same deck again is the same material; under a second class it is refused.
    _up(client, files=[("PHY 1021 ch6 rotation.pptx", _pptx([DECK]))])
    _file(client, app_engine, sid)
    assert _count(app_engine, sid, "uploads") == 1
    _second_course(owner_engine, app_engine, sid)
    _up(client, files=[("PHY 1021 ch6 rotation.pptx", _pptx([DECK]))])
    assert _file(client, app_engine, sid, course="ECO-1010").headers["location"].endswith("up=0")
    assert [h.why for h in _held(app_engine, sid) if h.state == "pending"] == [upload.REFUSED["twin"]]
    with owner_engine.begin() as c:                      # a classmate sees none of it
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'cm3@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
    assert _count(app_engine, other, "uploads") == 0


def test_a_filed_deck_moves_or_goes_with_its_note(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _second_course(owner_engine, app_engine, sid)
    _up(client, files=[("reading 3.pdf", _pdf([b"BT /F1 12 Tf 72 720 Td (" + b"supply and demand curve " * 30 + b") Tj ET\n"] * 3))])
    assert _held(app_engine, sid)[0].code is None
    assert _file(client, app_engine, sid).headers["location"].endswith("up=1")
    assert staging.stage_notes(app_engine, sid, client=None)[0] == 1
    rid = _held(app_engine, sid)[0].id
    page = client.get("/?tab=upload").text
    form = page.split(f"id=uc-{rid}")[1].split("</form>")[0]
    assert "name=src value=upload" in form and "type=date" not in form, "a deck has a class and no day"

    def change(**fields):
        return client.post("/upload/change", data={"csrf": _csrf(client), "src": "upload", "id": str(rid),
                                                   "course": "PHY-1021", **fields}).headers["location"]
    assert change() == "/?tab=upload&up=same"
    assert change(course="ECO-1010") == "/?tab=upload&up=moved&saved=1"   # a move says Saved (300dd4f)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE title LIKE '%reading 3%'")).scalar_one() == 0
    assert staging.stage_notes(app_engine, sid, client=None)[0] == 1
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT title FROM work_items WHERE title LIKE '%reading 3%'")).scalar_one() == "ECO-1010-261: reading 3"
    assert change(remove="1") == "/?tab=upload&up=removed"
    assert _count(app_engine, sid, "uploads") == 0
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE title LIKE '%reading 3%'")).scalar_one() == 0
    # Another student's material is out of reach.
    with owner_engine.begin() as c:
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'cm4@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
        theirs = c.execute(text("INSERT INTO uploads (student_id, filename, state, kind, text, content_hash) "
                                "VALUES (:o, 'theirs.pdf', 'filed', 'material', 'x', 'h') RETURNING id"), {"o": other}).scalar_one()
    r = client.post("/upload/change", data={"csrf": _csrf(client), "src": "upload", "id": str(theirs), "remove": "1"})
    assert r.headers["location"].endswith("up=course") and _count(app_engine, other, "uploads") == 1


def test_a_reading_too_long_for_one_note_is_refused_to_be_split(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("tome.docx", _docx("word " * 90_000))])
    assert _held(app_engine, sid)[0].why == upload.REFUSED["split"]


def test_upload_alone_takes_a_large_body_from_a_live_account_one_at_a_time(client, app_engine, owner_engine):
    from studybuddy_server import app as app_module
    sid = _seed(owner_engine, app_engine, client)
    out = io.BytesIO()                                  # a Word file over the 2 MB every other route keeps
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{DECK}</w:t></w:r></w:p></w:body></w:document>")
        z.writestr("word/media/image1.png", __import__("os").urandom(3_000_000))
    big = out.getvalue()
    files = [("PHY 1021 big deck.docx", big)]
    assert _up(client, files=files).headers["location"] == "/?tab=upload"
    assert _held(app_engine, sid)[0].state == "pending", "a 3 MB upload is read"
    # Every other route keeps its 2 MB.
    assert client.post("/feedback", data={"csrf": _csrf(client), "body": "x" * 2_100_000}).status_code == 413
    # Over 25 MB the page says so; the body is never read.
    over = client.post("/upload", content=b"x", headers={"content-length": str(27_000_000),
                                                         "content-type": "multipart/form-data; boundary=x"})
    assert over.status_code == 303 and over.headers["location"] == "/?tab=upload&up=big"
    # One large upload at a time across the server.
    assert app_module.LARGE_UPLOAD.acquire(blocking=False)
    try:
        assert _up(client, files=files).headers["location"] == "/?tab=upload&up=busy"
        assert _up(client, pasted=WORDS).headers["location"] == "/?tab=upload", "a small one is not held up"
    finally:
        app_module.LARGE_UPLOAD.release()
    assert "Another large upload is being read" in client.get("/?tab=upload&up=busy").text
    # A signed-out or expired account sends no large body.
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    assert _up(client, files=files).status_code == 413
    client.cookies.clear()
    assert client.post("/upload", data={"csrf": "x"}, files=[("file", ("a.docx", big, "application/octet-stream"))]).status_code == 413
    assert app_module.LARGE_UPLOAD.acquire(blocking=False), "every path gives the turn back"
    app_module.LARGE_UPLOAD.release()


# What the in-house review of slice 2 found (2026-09-30), each as the case it broke.

def test_a_deck_named_like_a_canvas_chapter_keeps_its_note(owner_engine, app_engine, fake_extract):
    """The chapter pass deletes an unwritten notes item whose title matches a
    chapter's and whose hash differs. An upload called "Chapter 3.pdf" was
    staged and deleted in the same run, every night."""
    from tests.server.test_stage_notes import FakeClient, _student
    sid, course, _ = _student(owner_engine, app_engine)
    body = "words about demand and supply " * 100
    with student_scope(app_engine, sid) as c:
        uid = c.execute(text("INSERT INTO uploads (student_id, filename, state, kind, course_id, text, content_hash) "
                             "VALUES (:s, 'Chapter 3.pdf', 'filed', 'material', :c, :t, :h) RETURNING id"),
                        {"s": sid, "c": course, "t": body, "h": upload.material_hash(body)}).scalar_one()
    counts = [staging.stage_notes(app_engine, sid, FakeClient())[0] for _ in range(3)]
    assert counts[1:] == [0, 0], "nothing is staged again on the nights after"
    with student_scope(app_engine, sid) as c:
        mine = c.execute(text("SELECT brief FROM work_items WHERE source_hash = :h"),
                         {"h": upload.material_hash(body)}).scalar_one()
        titles = c.execute(text("SELECT count(*) FROM work_items WHERE title LIKE '%Chapter 3'")).scalar_one()
        assert uid in [r["id"] for r in upload.listing(c, sid)]
    assert mine["from_upload"] is True and titles == 2, "the upload's note and Canvas's chapter, side by side"


def test_a_deck_of_many_large_slides_is_refused_before_it_fills_the_child():
    import time
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        slide = "<p:sld><a:t>" + "a" * 4_000_000 + "</a:t></p:sld>"      # each under the per-slide cap
        for i in range(1, 31):
            z.writestr(f"ppt/slides/slide{i}.xml", slide)
    data = out.getvalue()
    assert len(data) < 500_000
    started = time.monotonic()
    with pytest.raises(upload.Refused) as no:
        upload.read("many.pptx", data)
    assert no.value.code == "unreadable" and time.monotonic() - started < 5
    # The worker's own reads of Canvas's files keep room for a real data sheet.
    from studybuddy.extract import syllabus
    assert syllabus.ZIP_MEMBER_MAX > 20_000_000 > syllabus.UNTRUSTED_MEMBER
    unclosed = io.BytesIO()
    with zipfile.ZipFile(unclosed, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/sharedStrings.xml", "<sst>" + "<si><t>x</t>" * 600_000 + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet><sheetData><row><c><v>1</v></c></row></sheetData></worksheet>")
    started = time.monotonic()
    syllabus._xlsx_text(unclosed.getvalue())
    assert time.monotonic() - started < 2, "unclosed <si> tags are read in one pass"


def test_a_read_waits_two_seconds_for_its_turn_not_its_whole_budget():
    import time
    from studybuddy.extract import syllabus
    assert syllabus._ONE_PDF_CHILD.acquire(blocking=False)
    try:
        started = time.monotonic()
        with pytest.raises(upload.Refused) as busy:
            upload.read("queued.pptx", _pptx([DECK]), 10.0)
        assert busy.value.code == "wait" and time.monotonic() - started < 3.5, "busy, not out of time"
    finally:
        syllabus._ONE_PDF_CHILD.release()


def test_a_large_upload_survives_an_odd_cookie_and_a_stalled_one_gives_its_turn_back(client, app_engine, owner_engine,
                                                                                    monkeypatch):
    import asyncio
    from studybuddy_server import app as app_module, auth
    sid = _seed(owner_engine, app_engine, client)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{DECK}</w:t></w:r></w:p></w:body></w:document>")
        z.writestr("word/media/image1.png", __import__("os").urandom(3_000_000))
    session = client.cookies.get(auth.COOKIE)
    client.cookies.clear()
    r = client.post("/upload", data={"csrf": auth.csrf_token("csrf-secret", session)},
                    files=[("file", ("PHY 1021 big.docx", out.getvalue(), "application/octet-stream"))],
                    headers={"cookie": f'prefs={{"a":[1]}}; a[b]=1; {auth.COOKIE}={session}'})
    assert r.status_code == 303 and r.headers["location"] == "/?tab=upload", "one odd cookie does not hide the session"
    assert _held(app_engine, sid)[0].state == "pending"

    # A body that is declared and never arrives: the turn comes back after the time limit.
    monkeypatch.setattr(app_module, "RECEIVE_SECONDS", 0.2)
    sent = []

    async def stalled():
        await asyncio.sleep(30)

    async def send(message):
        sent.append(message)

    async def never(scope, receive, send):
        raise AssertionError("the app is not called for a body that never came")
    ceiling = app_module.BodyCeiling(never, app_module.MAX_BODY, may_upload=lambda cookie: True)
    scope = {"type": "http", "method": "POST", "path": "/upload", "headers": [(b"content-length", b"20000000")]}
    asyncio.run(ceiling(scope, stalled, send))
    assert sent[0]["status"] == 408
    assert app_module.LARGE_UPLOAD.acquire(blocking=False), "the turn is given back"
    app_module.LARGE_UPLOAD.release()


def test_a_run_stages_what_the_student_uploaded_without_waiting_for_the_night(client, app_engine, owner_engine):
    """Ari, 2026-10-01: a lecture uploaded at noon, Do my work pressed at
    five, and the agent found nothing: only the 02:00 rebuild staged an
    upload. Every run opens with whoami, so whoami stages what the student
    gave StudyBuddy themselves, a lecture or a file, from the tables alone."""
    from datetime import date
    from studybuddy_server import helper, tools
    sid = _seed(owner_engine, app_engine, client)
    helper.paste(app_engine, sid, "PHY-1021", date(2026, 9, 16).isoformat(), "Torque is force times lever arm. " * 60)
    _up(client, files=[("PHY 1021 ch6 rotation.pptx", _pptx([DECK]))])
    _file(client, app_engine, sid)

    def waiting() -> int:
        with student_scope(app_engine, sid) as c:
            return c.execute(text("SELECT count(*) FROM work_items WHERE kind = 'notes' AND status = 'queued'")).scalar_one()
    assert waiting() == 0
    # Billing on and the free week not started: StudyBuddy drafts nothing, as at night (decision 2026-09-25).
    with student_scope(app_engine, sid) as c:
        state = c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar_one()
    assert state != "active"
    assert tools.call(app_engine, sid, "whoami", {}, paywall="https://studybuddy.test")["staged"] == {} and waiting() == 0
    me = tools.call(app_engine, sid, "whoami", {})
    assert me["staged"] == {"notes": 2} and waiting() == 2
    titles = {w["title"] for w in tools.call(app_engine, sid, "list_work", {"kind": "notes"})}
    assert titles == {"PHY-1021-261: Lecture of 16 September 2026", "PHY-1021-261: PHY 1021 ch6 rotation"}
    # A second run, and the night after it, stage neither again.
    assert tools.call(app_engine, sid, "whoami", {})["staged"] == {"notes": 2} and waiting() == 2
    assert staging.stage_notes(app_engine, sid, client=None)[0] == 0
