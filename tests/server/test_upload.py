"""The Upload page (00-inbox/2026-09-30-add-page-plan.md, slice 1): files and
a pasted transcript are held with StudyBuddy's guess, nothing is filed before the
student's check, a lecture lands where a paste did and a syllabus where the
Settings form put it, and a filed lecture can be moved or removed."""
import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import text

from studybuddy_server import auth, dashboard, staging, upload
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401  (client is a fixture)

WORDS = " ".join(["lecture"] * 2000)
SYLLABUS = ("ECO 1010 Principles of Economics. Syllabus. Office hours Tuesday. Grading: exams 60 percent. "
            "Attendance is expected. Textbook: Mankiw. Academic integrity applies. " + "Topics follow. " * 20)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
M4A = b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 64


def _docx(body: str, pad: int = 0) -> bytes:
    """A Word file holding `body`, with `pad` bytes of filler that deflate to almost nothing."""
    import io
    import zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{body}</w:t></w:r></w:p>"
                                        f"{' ' * pad}</w:body></w:document>")
    return out.getvalue()


def _csrf(client):
    return auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))


def _up(client, files=(), pasted="", **form):
    return client.post("/upload", data={"csrf": _csrf(client), "text": pasted, **form},
                       files=[("file", (name, data, "application/octet-stream")) for name, data in files] or None)


def _held(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text(
            "SELECT u.id, u.filename, u.state, u.kind, u.day, u.why, u.text, co.code FROM uploads u "
            "LEFT JOIN courses co ON co.id = u.course_id ORDER BY u.created_at, u.filename")).all()


def _file(client, app_engine, sid, **fields):
    """Post 2 for every held row, as the page's form would: kind, course and day per row."""
    form = {"csrf": _csrf(client)}
    for r in _held(app_engine, sid):
        if r.state == "pending":
            form.update({f"kind-{r.id}": r.kind, f"course-{r.id}": "PHY-1021", f"day-{r.id}": "2026-09-16"})
            form.update({f"{k}-{r.id}": v for k, v in fields.items()})
    return client.post("/upload/file", data=form)


def _count(app_engine, sid, table):
    with student_scope(app_engine, sid) as c:
        return c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def _second_course(owner_engine, app_engine, sid, code="ECO-1010-261", name="Principles of Economics (ECO 1010)"):
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        cid = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                             "VALUES (:u, :c, :code, :n) RETURNING id"),
                        {"u": uni, "c": 950000 + uuid.uuid4().int % 900_000_000, "code": code, "n": name}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": cid})
    return cid


def test_what_a_file_is_goes_by_its_bytes_and_captions_lose_their_timings():
    assert upload.sniff("notes.txt", b"plain words") == "text"
    assert upload.sniff("fake.txt", PNG) == "photo" and upload.sniff("a.pdf", b"%PDF-1.7 ...") == "pdf"
    assert upload.sniff("voice.m4a", M4A) == "audio" and upload.sniff("voice.txt", M4A) == "audio"
    assert upload.sniff("deck.key", b"PK\x03\x04...") == "other" and upload.sniff("x.bin", b"\x01\x00\x02\x00") == "other"
    vtt = "WEBVTT\n\n1\n00:00:01.000 --> 00:00:04.000\n<v Prof>Today is torque.\n\n2\n00:00:04.000 --> 00:00:09.000\nIt turns things."
    assert upload.captions(vtt) == "Today is torque.\nIt turns things."
    assert upload.captions("no timings here\n2\nstill here") == "no timings here\n2\nstill here"
    for name, data, code in (("a.m4a", M4A, "audio"), ("a.png", PNG, "photo"), ("a.bin", b"\x01\x00\x02", "unreadable")):
        with pytest.raises(upload.Refused) as no:
            upload.read(name, data)
        assert no.value.code == code


def test_the_guess_uses_only_what_the_code_knows():
    courses = {"PHY-1021": "Physics I", "ECO-1010": "Principles of Economics"}
    today = date(2026, 9, 16)
    # A lecture: the class its name says, else the one that ended last, else the student picks.
    assert upload.guess("phy1021 week 3.txt", WORDS, True, courses, "ECO-1010", today)[:3] == ("lecture", "PHY-1021", today)
    kind, code, day, why = upload.guess("New Recording 12.txt", WORDS, True, courses, "ECO-1010", today)
    assert (kind, code, day) == ("lecture", "ECO-1010", today) and "was your last class today" in why and "2,000 words" in why
    assert upload.guess("New Recording 12.txt", WORDS, True, courses, "", today)[1] == ""
    assert upload.guess("Pasted transcript", SYLLABUS, True, courses, "", today)[0] == "lecture", "a paste is a lecture"
    # A syllabus says so about itself, and goes to the class its text names; never dated.
    assert upload.guess("fall.docx", SYLLABUS, False, courses, "PHY-1021", today)[:3] == ("syllabus", "ECO-1010", None)
    both = SYLLABUS + " See also PHY 1021."
    assert upload.guess("fall.docx", both, False, courses, "PHY-1021", today)[1] == "", "two classes named: ask"
    assert upload.guess("Syllabus.pdf", "Words about nothing. " * 30, False, courses, "", today)[:2] == ("syllabus", "")


def test_the_first_post_holds_the_files_and_files_nothing(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    r = _up(client, files=[("PHY 1021 lecture 3.txt", WORDS.encode()), ("board.png", PNG), ("voice.m4a", M4A),
                           ("stub.txt", b"too few words")])
    assert r.status_code == 303 and r.headers["location"] == "/?tab=upload"
    held = {h.filename: h for h in _held(app_engine, sid)}
    lecture = held["PHY 1021 lecture 3.txt"]
    assert (lecture.state, lecture.kind, lecture.code) == ("pending", "lecture", "PHY-1021-261") and lecture.day is not None
    assert held["board.png"].state == "refused" and held["board.png"].why == upload.REFUSED["photo"]
    assert held["voice.m4a"].why == upload.REFUSED["audio"] and held["stub.txt"].why == upload.REFUSED["thin"]
    assert held["voice.m4a"].text is None
    assert _count(app_engine, sid, "recordings") == 0, "nothing is filed before the check"
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT count(*) FROM course_materials m JOIN courses co ON co.id = m.course_id "
                              "WHERE co.code = 'PHY-1021-261' AND m.filename LIKE 'PHY 1021 lecture%'")).scalar_one() == 0
    page = client.get("/?tab=upload").text
    sheet = page.split("<div class=upsheet>")[1].split("<div class=uplist>")[0]
    assert "Is this right?" in sheet and "action='/upload/file'" in sheet and "<button class='upbtn pri'>File 1</button>" in sheet
    assert f"name=kind-{lecture.id}" in sheet and "<option value=lecture selected>" in sheet
    assert "<option value='PHY-1021' class='ci-" in sheet and "' selected>Physics I</option>" in sheet
    assert "StudyBuddy does not take audio." in sheet and "StudyBuddy does not take photos yet." in sheet
    # The x leaves one out, held or refused; another student's id does nothing.
    client.post("/upload/file", data={"csrf": _csrf(client), "drop": str(held["board.png"].id)})
    client.post("/upload/file", data={"csrf": _csrf(client), "drop": str(lecture.id)})
    assert {h.filename for h in _held(app_engine, sid)} == {"voice.m4a", "stub.txt"}
    # A refusal is said once: the next upload clears the last one's.
    _up(client, pasted=WORDS)
    assert [h.filename for h in _held(app_engine, sid)] == ["Pasted transcript"]


def test_a_lecture_takes_the_class_that_ended_last_or_asks(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)      # PHY-1021 on Wednesday 16 September, 10:00-11:15
    after, before = datetime(2026, 9, 16, 11, 40), datetime(2026, 9, 16, 8, 0)
    upload.take(app_engine, sid, after, [("New Recording 12.txt", WORDS.encode())], "")
    one = _held(app_engine, sid)[0]
    assert one.code == "PHY-1021-261" and one.day == date(2026, 9, 16) and "was your last class today" in one.why
    client.post("/upload/file", data={"csrf": _csrf(client), "drop": str(one.id)})
    upload.take(app_engine, sid, before, [("New Recording 13.txt", WORDS.encode())], "")
    two = _held(app_engine, sid)[0]
    assert two.code is None and "could not tell which class" in two.why
    page = dashboard.render(dashboard.load(app_engine, sid, before, []), before, "upload", "tok")
    row = page.split(f"id=um-{two.id}")[1].split("</li>")[0]
    assert page.split(f"id=um-{two.id}")[0].endswith("class=upmore "), "the row sits before its checkbox"
    assert row.startswith(" checked"), "a file StudyBuddy could not place opens by itself on a phone"
    assert "<option value='' selected>Which class?</option>" in row and "required" in row


def test_the_second_post_files_a_lecture_and_the_night_stages_it(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert _up(client, pasted=WORDS).status_code == 303
    r = _file(client, app_engine, sid)
    assert r.status_code == 303 and r.headers["location"] == "/?tab=upload&up=1"
    with student_scope(app_engine, sid) as c:
        m = c.execute(text("SELECT filename, posted_on FROM recordings")).one()
    assert m.posted_on == date(2026, 9, 16) and m.filename.startswith("2026-09-16-")
    assert _held(app_engine, sid) == [], "a filed lecture's record is its recording"
    page = client.get("/?tab=upload&up=1").text
    assert "Filed 1. Each one says below what happens next." in page
    listed = page.split("<div class=uplist>")[1]
    assert "<b>Lecture of 16 Sep</b>" in listed and "Waiting for Finn's next run" in listed and "<span>1</span>" in listed
    count, _ = staging.stage_notes(app_engine, sid, client=None)
    assert count == 1
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT title FROM work_items WHERE kind='notes' AND title LIKE '%Lecture of%'")
                         ).scalar_one() == "PHY-1021-261: Lecture of 16 September 2026"
    _up(client, pasted=WORDS)
    _file(client, app_engine, sid)
    assert _count(app_engine, sid, "recordings") == 1, "the same text again is one recording"
    with owner_engine.begin() as c:                      # a classmate sees none of it
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'cm@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
    _up(client, pasted=WORDS)
    assert _count(app_engine, other, "recordings") == 0 and _count(app_engine, other, "uploads") == 0


def test_what_cannot_be_filed_stores_nothing_and_says_why(client, app_engine, owner_engine, monkeypatch):
    sid = _seed(owner_engine, app_engine, client)
    _up(client, pasted=" ".join(["word"] * 149))
    assert _held(app_engine, sid)[0].why == upload.REFUSED["short"]
    _up(client, pasted="word " * 80_001)
    assert _held(app_engine, sid)[0].why == upload.REFUSED["long"]
    for fields, why in (({"course": "ECO-1010"}, "course"), ({"day": "16/09/2026"}, "date")):
        _up(client, pasted=WORDS)
        assert _file(client, app_engine, sid, **fields).headers["location"] == "/?tab=upload&up=0"
        row = _held(app_engine, sid)[0]
        assert (row.state, row.why, row.text) == ("pending", upload.REFUSED[why], WORDS), "it waits, and says why"
        assert "<li class='uprow bad'>" in client.get("/?tab=upload&up=0").text
        client.post("/upload/file", data={"csrf": _csrf(client), "drop": str(row.id)})
    _up(client, pasted=WORDS)
    assert _file(client, app_engine, sid, course="").headers["location"].endswith("up=0")
    assert _held(app_engine, sid)[0].state == "pending", "no class picked: it waits too"
    assert client.post("/upload", data={"csrf": "", "text": WORDS}).status_code == 403
    assert client.post("/upload/file", data={"csrf": ""}).status_code == 403
    assert client.post("/upload/change", data={"csrf": ""}).status_code == 403
    assert _count(app_engine, sid, "recordings") == 0
    eleven = [(f"n{i}.txt", WORDS.encode()) for i in range(11)]
    _up(client, files=eleven)
    held = _held(app_engine, sid)
    assert sum(h.state == "pending" and h.filename.startswith("n") for h in held) == 10 and any(h.why == upload.REFUSED["many"] for h in held)
    # Over the server's body ceiling the student gets the page saying so, not the middleware's JSON.
    r = _up(client, pasted="word " * 420_000)
    assert r.status_code == 303 and r.headers["location"] == "/?tab=upload&up=big"
    assert "more than StudyBuddy takes at once" in client.get("/?tab=upload&up=big").text
    assert _count(app_engine, sid, "recordings") == 0


def test_an_expired_account_cannot_upload(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    assert _up(client, pasted=WORDS).status_code == 403, "an expired account is read-only"
    assert _count(app_engine, sid, "uploads") == 0


def test_a_lecture_goes_to_this_terms_class_not_last_terms(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)      # PHY-1021-261, which becomes last term's
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE enrolments SET active = false WHERE student_id = :s"), {"s": sid})
    now_id = _second_course(owner_engine, app_engine, sid, "PHY-1021-300", "Physics I (PHY 1021)")
    _up(client, pasted=WORDS)
    assert _file(client, app_engine, sid).headers["location"].endswith("up=1")
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT course_id FROM recordings")).scalar_one() == now_id


def test_a_syllabus_goes_where_the_settings_form_put_it(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)      # PHY-1021 has its syllabus read
    eco = _second_course(owner_engine, app_engine, sid)
    _up(client, files=[("fall-2026.docx", _docx(SYLLABUS))])
    held = _held(app_engine, sid)[0]
    assert (held.kind, held.code, held.day) == ("syllabus", "ECO-1010-261", None) and "names Principles of Economics" in held.why
    assert _file(client, app_engine, sid, course="ECO-1010").headers["location"].endswith("up=1")
    with shared_scope(app_engine) as c:
        m = c.execute(text("SELECT filename, kind FROM course_materials WHERE course_id = :c AND canvas_file_id IS NULL"),
                      {"c": eco}).one()
    assert (m.filename, m.kind) == ("fall-2026.docx", "syllabus")
    row = _held(app_engine, sid)[0]
    assert (row.state, row.text) == ("filed", None), "the row stays as the student's record, without the text"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM jobs WHERE kind = 'now'")).scalar_one() == 1, "a run is queued to read it"
    listed = client.get("/?tab=upload").text.split("<div class=uplist>")[1]
    assert "<b>fall-2026.docx</b>" in listed and "Reading it now, a few minutes" in listed and "for=uc-" not in listed
    # A class whose syllabus is already read takes no second one.
    _up(client, files=[("Syllabus again.txt", SYLLABUS.encode())])
    assert _file(client, app_engine, sid, course="PHY-1021").headers["location"].endswith("up=0")
    assert [h.why for h in _held(app_engine, sid) if h.state == "pending"] == [upload.REFUSED["have"]]


def test_a_filed_lecture_moves_or_goes_with_its_notes(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    eco = _second_course(owner_engine, app_engine, sid)
    _up(client, pasted=WORDS)
    _file(client, app_engine, sid)
    assert staging.stage_notes(app_engine, sid, client=None)[0] == 1
    with student_scope(app_engine, sid) as c:
        rec = c.execute(text("SELECT id FROM recordings")).scalar_one()
        item = c.execute(text("SELECT id FROM work_items WHERE title LIKE '%Lecture of%'")).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', 1, 'z', '# Notes', '{}')"), {"s": sid, "i": item})
    page = client.get("/?tab=upload").text
    assert "Notes and quiz ready" in page and f"id=uc-{rec}" in page and "action='/upload/change'" in page

    def change(**form):
        return client.post("/upload/change", data={"csrf": _csrf(client), "id": str(rec), "course": "PHY-1021",
                                                   "day": "2026-09-16", **form}).headers["location"]
    assert change() == "/?tab=upload&up=same"
    assert change(course="NOPE-1") == "/?tab=upload&up=course" and change(day="soon") == "/?tab=upload&up=date"
    assert _count(app_engine, sid, "submissions") == 3, "nothing is touched by a change that changes nothing"
    # A Save that moved it says Saved (Ari, 2026-10-01); one that changed nothing, a refusal and Remove do not.
    assert change(course="ECO-1010", day="2026-09-15") == "/?tab=upload&up=moved&saved=1"
    with student_scope(app_engine, sid) as c:
        moved = c.execute(text("SELECT course_id, posted_on FROM recordings")).one()
        assert c.execute(text("SELECT count(*) FROM work_items WHERE title LIKE '%Lecture of%'")).scalar_one() == 0
    assert (moved.course_id, moved.posted_on) == (eco, date(2026, 9, 15))
    assert staging.stage_notes(app_engine, sid, client=None)[0] == 1
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT title FROM work_items WHERE title LIKE '%Lecture of%'")
                         ).scalar_one() == "ECO-1010-261: Lecture of 15 September 2026", "one note, under the new class"
    assert "Moved. Its notes are written again" in client.get("/?tab=upload&up=moved").text
    assert change(remove="1") == "/?tab=upload&up=removed"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM recordings")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM work_items WHERE title LIKE '%Lecture of%'")).scalar_one() == 0
    assert _count(app_engine, sid, "submissions") == 2, "the seed's own draft and chapter are untouched"


def test_the_night_clears_what_was_never_filed(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO uploads (student_id, filename, state, kind, text, created_at) VALUES "
                       "(:s, 'old.txt', 'pending', 'lecture', 'x', now() - interval '2 days'), "
                       "(:s, 'no.m4a', 'refused', NULL, NULL, now() - interval '2 days'), "
                       "(:s, 'new.txt', 'pending', 'lecture', 'x', now()), "
                       "(:s, 'syllabus.txt', 'filed', 'syllabus', NULL, now() - interval '9 days')"), {"s": sid})
    assert "old.txt" not in client.get("/?tab=upload").text, "a stale row is not offered again"
    assert upload.sweep(app_engine, sid) == 2
    assert {h.filename for h in _held(app_engine, sid)} == {"new.txt", "syllabus.txt"}


def test_upload_is_a_page_in_the_nav_and_the_paste_fold_is_gone(client, app_engine, owner_engine):
    _seed(owner_engine, app_engine, client)
    page = client.get("/?tab=upload").text
    nav = page.split("<nav class=rail")[1].split("</nav>")[0]
    assert "<label class=pgbtn for=pg-upload aria-current=page>" in nav and "<span>Upload</span>" in nav
    assert nav.index("for=pg-inbox") < nav.index("for=pg-upload") < nav.index("clsbtn")
    assert "<path d='M12 5v14M5 12h14'/>" in nav, "its icon is a plus"
    assert "<input type=radio name=pg id=pg-upload class=pgin checked>" in page
    sheet = page.split("<div class=upsheet>")[1].split("<div class=uplist>")[0]
    assert "enctype=multipart/form-data" in sheet and "type=file" in sheet and " multiple " in sheet
    assert "<textarea id=uptext name=text" in sheet and "Or paste a transcript" in sheet
    assert "Nothing uploaded yet." in page
    assert "id=lecture" not in page and "Paste a lecture" not in page and "/settings/lecture" not in page
    assert client.post("/settings/lecture", data={"csrf": _csrf(client)}).status_code in (404, 405)



# What the in-house review of 2026-09-30 found, each as the case it broke.

def _first_button(form: str) -> str:
    return form.split("<button", 1)[1].split(">", 1)[0]


def test_enter_in_a_field_files_or_saves_and_never_drops_or_removes(client, app_engine, owner_engine):
    """A form's first submit button is what Enter presses. It was the x on
    the check and Remove on Change: Enter in a date deleted the lecture."""
    sid = _seed(owner_engine, app_engine, client)
    _up(client, pasted=WORDS)
    _file(client, app_engine, sid)
    _up(client, pasted=WORDS + " again")
    page = client.get("/?tab=upload").text
    check = page.split("<form class=upcheck")[1].split("</form>")[0]
    assert "name=drop" in check and "name=drop" not in _first_button(check)
    edit = page.split("<form class=upedit")[1].split("</form>")[0]
    assert "name=remove" in edit and "name=remove" not in _first_button(edit)


def test_removing_one_copy_of_a_lecture_keeps_the_other_classes_notes(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _second_course(owner_engine, app_engine, sid)
    # The page refuses a second copy, but the phone shortcut files where it is told.
    from studybuddy_server import helper
    for course in ("PHY-1021", "ECO-1010"):
        helper.paste(app_engine, sid, course, "2026-09-16", WORDS)
    assert staging.stage_notes(app_engine, sid, client=None)[0] == 1, "one text, one note"
    with student_scope(app_engine, sid) as c:
        item, noted = c.execute(text("SELECT w.id, co.code FROM work_items w JOIN courses co ON co.id = w.course_id "
                                     "WHERE w.title LIKE '%Lecture of%'")).one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', 1, 'z', '# Notes', '{}')"), {"s": sid, "i": item})
        other = c.execute(text("SELECT r.id FROM recordings r JOIN courses co ON co.id = r.course_id "
                               "WHERE co.code <> :c"), {"c": noted}).scalar_one()
    assert client.get("/?tab=upload").text.count("Notes and quiz ready") == 1, "only the copy the note was written from"
    r = client.post("/upload/change", data={"csrf": _csrf(client), "id": str(other), "remove": "1"})
    assert r.headers["location"].endswith("up=removed") and _count(app_engine, sid, "recordings") == 1
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE id = :i"), {"i": item}).scalar_one() == 1


def test_a_word_file_reads_and_one_that_inflates_is_refused():
    body, is_text = upload.read("fall.docx", _docx(SYLLABUS))
    assert "Principles of Economics" in body and not is_text
    bomb = _docx("x", pad=60_000_000)
    assert len(bomb) < 200_000
    with pytest.raises(upload.Refused) as no:
        upload.read("bomb.docx", bomb)
    assert no.value.code == "unreadable"


def test_what_another_student_owns_is_out_of_reach(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with owner_engine.begin() as c:
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'cm2@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()
        held = c.execute(text("INSERT INTO uploads (student_id, filename, kind, text) VALUES (:o, 'theirs.txt', 'lecture', :t) "
                              "RETURNING id"), {"o": other, "t": WORDS}).scalar_one()
        rec = c.execute(text("INSERT INTO recordings (student_id, course_id, filename, posted_on, content_hash, text) "
                             "VALUES (:o, :c, 'theirs', '2026-09-16', 'theirs', 'said') RETURNING id"),
                        {"o": other, "c": course}).scalar_one()
    csrf = _csrf(client)
    client.post("/upload/file", data={"csrf": csrf, "drop": str(held)})
    client.post("/upload/file", data={"csrf": csrf, f"kind-{held}": "lecture", f"course-{held}": "PHY-1021",
                                      f"day-{held}": "2026-09-16"})
    for form in ({"remove": "1"}, {"course": "PHY-1021", "day": "2026-09-01"}):
        r = client.post("/upload/change", data={"csrf": csrf, "id": str(rec), **form})
        assert r.headers["location"].endswith("up=course")
    assert _count(app_engine, other, "uploads") == 1 and _count(app_engine, sid, "recordings") == 0
    with student_scope(app_engine, other) as c:
        assert c.execute(text("SELECT posted_on FROM recordings")).scalar_one() == date(2026, 9, 16)


def test_a_lecture_cannot_move_to_last_terms_class_and_a_shared_code_asks(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    old = _second_course(owner_engine, app_engine, sid, "BIO-1011-251", "Biology (BIO 1011)")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE enrolments SET active = false WHERE course_id = :c"), {"c": old})
    _up(client, pasted=WORDS)
    _file(client, app_engine, sid)
    with student_scope(app_engine, sid) as c:
        rec = c.execute(text("SELECT id FROM recordings")).scalar_one()
    r = client.post("/upload/change", data={"csrf": _csrf(client), "id": str(rec), "course": "BIO-1011",
                                            "day": "2026-09-16"})
    assert r.headers["location"].endswith("up=course"), "the night stages nothing for a class that is over"
    # Two current classes sharing a code: the held file waits and says so.
    _second_course(owner_engine, app_engine, sid, "PHY-1021-L01", "Physics I Lab")
    _up(client, pasted=WORDS + " more")
    assert _file(client, app_engine, sid).headers["location"].endswith("up=0")
    assert _held(app_engine, sid)[0].why == upload.REFUSED["twice"]


def test_a_stray_up_parameter_does_not_break_the_page(client, app_engine, owner_engine):
    _seed(owner_engine, app_engine, client)
    for said in ("\u00b2", "9" * 5000, "nope", "-1"):
        assert client.get("/", params={"tab": "upload", "up": said}).status_code == 200


def test_guesses_the_review_caught():
    courses = {"PHY-1021": "Physics I", "FIN-2505": "Investments"}
    today = date(2026, 9, 2)
    first_day = "Welcome. " + SYLLABUS + " So that is the syllabus, an example exam is posted. " + WORDS
    # A first lecture walks through the syllabus: a text file or a paste is still a lecture.
    assert upload.guess("Sept 2.txt", first_day, True, courses, "PHY-1021", today)[0] == "lecture"
    assert upload.guess("Sept 2.docx", first_day, False, courses, "PHY-1021", today)[0] == "syllabus"
    for name in ("PHY_1021_lecture3.txt", "PHY1021_week3.txt", "phy-1021 notes.txt"):
        assert upload.named_class(name, courses, by_name=False) == "PHY-1021", name
    assert upload.named_class("FIN 2505_INVESTMENTS_Marsh_Fall 26.docx", courses, by_name=False) == "FIN-2505"
    assert upload.named_class("PHY 10210.txt", courses, by_name=False) == ""
    spoken = "WEBVTT\n\n1\n00:00:01.000 --> 00:00:04.000\nNote that torque is on the exam.\n1905\n\nNOTE made by Zoom\n"
    assert upload.captions(spoken) == "Note that torque is on the exam.\n1905"
    assert upload.read("win.txt", ("caf\u00e9 " * 50).encode("cp1252"))[0].startswith("caf\u00e9")
    assert upload.read("word.txt", ("torque " * 50).encode("utf-16"))[0].startswith("torque")


def _pdf(streams: list[bytes]) -> bytes:
    """A PDF with one page per content stream, each stream deflated."""
    import zlib
    n = len(streams)
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n)).encode()
    font = 3 + 2 * n
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % n]
    for i, raw in enumerate(streams):
        packed = zlib.compress(raw, 9)
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                    b"/Resources << /Font << /F1 %d 0 R >> >> >>" % (4 + 2 * i, font))
        objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(packed) + packed + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return bytes(out)


def test_an_uploaded_pdf_is_read_in_a_child_that_is_killed_when_it_misbehaves(monkeypatch):
    """A 51 KB PDF whose one stream inflates to 20 MB cost a gigabyte and
    fifteen seconds; a /Contents array of one stream thirty times, or a form
    drawn twenty times, got around a cap on pypdf's streams (review,
    2026-09-30). The read is a child process with a deadline and a memory
    limit, so none of them can hold the server."""
    import time

    import pypdf.filters as filters
    from studybuddy.extract import syllabus
    page = b"BT /F1 12 Tf 72 720 Td (" + (b"torque turns the wheel " * 12) + b") Tj ET\n"
    before = filters.ZLIB_MAX_OUTPUT_LENGTH
    body, plain = upload.read("notes.pdf", _pdf([page] * 3))
    assert body.count("torque") == 36 and not plain
    assert filters.ZLIB_MAX_OUTPUT_LENGTH == before, "the server's own pypdf is never touched"
    op = b"BT /F1 12 Tf (a) Tj ET\n"
    big = op * (1_900_000 // len(op))
    array = _pdf([big]).replace(b"/Contents 4 0 R", b"/Contents [" + b"4 0 R " * 30 + b"]")
    form = _pdf([b"/X0 Do\n" * 200, big])
    form = form.replace(b"/Resources << /Font << /F1 7 0 R >> >> >>", b"/Resources << /XObject << /X0 6 0 R >> >> >>", 1)
    # The form carries its own font: without one pypdf drew nothing, the file read in about the second
    # allowed, and this failed one run in ten (2026-10-01). With it each draw is a second more.
    form = form.replace(b"6 0 obj\n<< /Length", b"6 0 obj\n<< /Type /XObject /Subtype /Form /BBox [0 0 612 792] "
                        b"/Resources << /Font << /F1 7 0 R >> >> /Length", 1)
    assert b"/Subtype /Form" in form and b"/X0 6 0 R" in form
    monkeypatch.setattr(upload, "DOC_SECONDS", 1.0)
    for name, bomb in (("stream.pdf", _pdf([op * (20 * 1024 * 1024 // len(op))])), ("array.pdf", array), ("form.pdf", form)):
        assert len(bomb) < 100_000, name
        started = time.monotonic()
        with pytest.raises(upload.Refused) as no:
            upload.read(name, bomb, upload.DOC_SECONDS)
        assert no.value.code == "unreadable" and time.monotonic() - started < 3, name
    with pytest.raises(upload.Refused):
        upload.read("long.pdf", _pdf([page] * 301))
    with pytest.raises(upload.Refused) as late:
        upload.read("late.pdf", _pdf([page]), 0)
    assert late.value.code == "slow"
    # One reader at a time: six at once used more memory than the machine has. A read
    # that cannot get its turn within its time is refused as slow, and the turn comes back.
    assert syllabus._ONE_PDF_CHILD.acquire(blocking=False)
    try:
        started = time.monotonic()
        with pytest.raises(upload.Refused) as busy:
            upload.read("queued.pdf", _pdf([page]), 0.3)
        assert busy.value.code == "wait" and 0.25 < time.monotonic() - started < 1.5
    finally:
        syllabus._ONE_PDF_CHILD.release()
    assert upload.read("after.pdf", _pdf([page] * 3))[0].count("torque") == 36
    assert syllabus._ONE_PDF_CHILD.acquire(blocking=False), "every path gives the turn back"
    syllabus._ONE_PDF_CHILD.release()
    with pytest.raises(upload.Refused):
        upload.read("notes.rtf", b"{\\rtf1\\ansi " + b"torque " * 100 + b"}")
    assert syllabus.extract_text("canvas.pdf", _pdf([page] * 3)).count("torque") == 36, "the worker's own read is unchanged"


def test_one_upload_has_one_budget_for_all_its_pdfs(client, app_engine, owner_engine, monkeypatch):
    sid = _seed(owner_engine, app_engine, client)
    page = b"BT /F1 12 Tf 72 720 Td (" + (b"torque turns the wheel " * 12) + b") Tj ET\n"
    monkeypatch.setattr(upload, "REQUEST_SECONDS", 0.0)
    _up(client, files=[("a.pdf", _pdf([page] * 3)), ("PHY 1021 notes.txt", WORDS.encode())])
    held = {h.filename: h for h in _held(app_engine, sid)}
    assert held["a.pdf"].why == upload.REFUSED["slow"] and held["PHY 1021 notes.txt"].state == "pending"


def test_the_same_words_under_a_second_class_are_not_filed_twice(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _second_course(owner_engine, app_engine, sid)
    _up(client, pasted=WORDS)
    _file(client, app_engine, sid)
    _up(client, pasted=WORDS)
    assert _file(client, app_engine, sid, course="ECO-1010").headers["location"].endswith("up=0")
    assert _held(app_engine, sid)[0].why == upload.REFUSED["twin"] and _count(app_engine, sid, "recordings") == 1
