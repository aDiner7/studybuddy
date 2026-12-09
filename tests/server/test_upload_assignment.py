"""Upload an assignment (00-inbox/2026-11-03-code-project-homework-spec.md,
slice 1): a homework PDF that never reached Canvas is filed on the Upload
page under a class and a due date, and becomes a homework item the student's
agent drafts, with the PDF's text as its reading."""
import json
from datetime import date

from sqlalchemy import text

from studybuddy_server import staging, upload
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401  (client is a fixture)
from tests.server.test_upload import _count, _csrf, _file, _held, _pdf, _second_course, _up

HW = ("CS 1 Homework 3: Linked lists. Due: November 12 at 11:59 PM. Implement a singly linked list in "
      "Python. Write a function reverse(head) that returns the new head, and a class Node with fields value "
      "and next. Submit linked_list.py on the course site. ") * 3


def _hw_pdf(body: str = HW) -> bytes:
    lines = [body[i:i + 80] for i in range(0, len(body), 80)]
    stream = b"BT /F1 10 Tf 40 760 Td 12 TL " + b" ".join(
        b"(" + ln.replace("(", "").replace(")", "").encode() + b") '" for ln in lines) + b" ET"
    return _pdf([stream])


def _homework(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT id, course_id, title, brief, source_hash FROM work_items "
                              "WHERE kind = 'homework' AND brief ? 'from_upload'")).all()


def test_an_assignment_is_guessed_with_its_class_and_due_date():
    courses = {"CS-1": "Introduction to Computer Science", "PHY-1021": "Physics I"}
    today = date(2026, 11, 3)
    kind, code, day, why = upload.guess("CS 1 hw3.pdf", HW, False, courses, "PHY-1021", today)
    assert (kind, code, day) == ("assignment", "CS-1", date(2026, 11, 12)) and "assignment" in why.lower()
    assert upload.guess("Homework 4.pdf", "Read chapter 4. " * 30, False, courses, "", today)[0] == "assignment", \
        "the file's name is enough"
    assert upload.guess("ch6.pdf", "Torque is force times lever arm. " * 40, False, courses, "", today)[0] == "material"
    assert upload.due_guess("Due 1/9 by midnight", today) == date(2027, 1, 9), "a date already passed is next year's"
    assert upload.due_guess("No date here at all", today) is None
    assert upload.code_format(HW) == "project" and upload.code_format("Write a two page essay on Locke. " * 10) == "doc"
    assert upload.code_format("Explain Locke's method and the function of government. Implement your argument.") == "doc", \
        "prose words are not code (Codex, 2026-11-03)"
    assert upload.code_format("Write int main() in C++ and compile it.") == "project"


def test_a_second_filing_of_the_same_text_under_another_class_is_refused(client, app_engine, owner_engine):
    """Two filings of one text race to the item (Codex P1, 2026-11-03): the one that finds the item under
    another class is refused, whichever upload row it came from."""
    sid = _seed(owner_engine, app_engine, client)
    _second_course(owner_engine, app_engine, sid)
    _up(client, files=[("hw3.pdf", _hw_pdf())])
    _file(client, app_engine, sid, kind="assignment", day="2026-11-12")
    with student_scope(app_engine, sid) as c:        # as if another filing had won the item but not yet its upload
        c.execute(text("DELETE FROM uploads WHERE student_id = :s"), {"s": sid})
    _up(client, files=[("hw3.pdf", _hw_pdf())])
    _file(client, app_engine, sid, kind="assignment", course="ECO-1010", day="2026-11-12")
    held = _held(app_engine, sid)[0]
    assert (held.state, held.why) == ("pending", upload.REFUSED["twin"])
    [item] = _homework(app_engine, sid)
    assert item.title.startswith("PHY-1021")


def test_a_filed_assignment_is_a_homework_item_with_the_pdf_as_its_reading(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf())])
    held, due = _held(app_engine, sid)[0], upload.due_guess(HW, date.today())     # Nov 12, this year or next
    assert (held.state, held.kind, held.day) == ("pending", "assignment", due) and due.month == 11
    page = client.get("/?tab=upload").text
    assert "<option value=assignment selected>Assignment</option>" in page and f"value='{due:%Y-%m-%d}'" in page
    assert _file(client, app_engine, sid, day="2026-11-12").headers["location"].endswith("up=1")
    [item] = _homework(app_engine, sid)
    brief = item.brief
    assert item.title == "PHY-1021-261: PHY 1021 hw3"
    assert brief["from_upload"] is True and brief["format"] == "project" and "canvas_url" not in brief
    assert brief["due_at"].startswith("2026-11-1") and brief["due_at"].endswith("Z") and "Nov" in brief["due_local"]
    assert brief["readings"][0]["filename"] == "PHY 1021 hw3.pdf" and "a function reverse" in brief["readings"][0]["text"]
    row = _held(app_engine, sid)[0]
    assert (row.state, row.kind, row.day, row.text) == ("filed", "assignment", date(2026, 11, 12), None), \
        "the text lives in the brief, once"
    assert _count(app_engine, sid, "recordings") == 0
    listed = client.get("/?tab=upload").text.split("<div class=uplist>")[1]
    assert "<b>Assignment</b>" in listed and "Due 12 Nov" in listed


def test_the_same_file_again_is_the_same_item(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    for _ in range(2):
        _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf())])
        _file(client, app_engine, sid, day="2026-11-12")
    assert len(_homework(app_engine, sid)) == 1
    assert sum(1 for r in _held(app_engine, sid) if r.state == "filed") == 1
    _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf())])
    _file(client, app_engine, sid, day="2026-11-19")
    [item], [row] = _homework(app_engine, sid), _held(app_engine, sid)
    assert "19 Nov" in item.brief["due_local"] and row.day == date(2026, 11, 19), "the date picked last holds on both"


def test_an_assignment_needs_a_due_date_and_a_class_finn_works_on(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("hw3.pdf", _hw_pdf(HW.replace("Due: November 12 at 11:59 PM. ", "")))])
    assert _held(app_engine, sid)[0].day is None
    assert _file(client, app_engine, sid, kind="assignment", day="").headers["location"].endswith("up=0")
    assert _held(app_engine, sid)[0].why == upload.REFUSED["due"]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE enrolments SET finn_on = false WHERE student_id = :s"), {"s": sid})
    _file(client, app_engine, sid, kind="assignment", day="2026-11-12")
    assert _held(app_engine, sid)[0].why == upload.REFUSED["off"] and _homework(app_engine, sid) == []


def test_canvas_never_sweeps_an_uploaded_assignment_and_remove_takes_it_away(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf())])
    _file(client, app_engine, sid, day="2026-11-12")
    with student_scope(app_engine, sid) as c:      # Canvas says its own Problem set 2 was handed in
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || CAST(:p AS jsonb) "
                       "WHERE student_id = :s AND endpoint = 'assignments'"),
                  {"s": sid, "p": json.dumps({"submission": {"workflow_state": "submitted"}})})
    staging.stage_homework(app_engine, sid, client=None)
    assert len(_homework(app_engine, sid)) == 1, "no Canvas page, so nothing on Canvas can hand it in"
    filed = next(r for r in _held(app_engine, sid) if r.state == "filed")
    r = client.post("/upload/change", data={"csrf": _csrf(client), "id": str(filed.id), "src": "upload",
                                            "course": "PHY-1021", "remove": "1"})
    assert r.status_code == 303 and _homework(app_engine, sid) == [] and _held(app_engine, sid) == []


def test_a_stale_filing_of_an_upload_already_gone_creates_nothing(client, app_engine, owner_engine):
    """A second request that read the row before the first filed it and the student removed it (Codex P1,
    2026-11-03): the upload is gone, so no homework comes back."""
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf())])
    row = _held(app_engine, sid)[0]
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM uploads WHERE id = :i"), {"i": row.id})
    upload._file_assignment(app_engine, sid, "PHY-1021", row.id, row.filename, row.text, "2026-11-12")
    assert _homework(app_engine, sid) == []


def test_refiling_a_kept_draft_with_a_new_date_moves_its_deadline(client, app_engine, owner_engine):
    """Removed with a draft written, the item stays; the same text filed again under a new date is that
    item, due then (Codex P2, 2026-11-03)."""
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf())])
    _file(client, app_engine, sid, day="2026-11-12")
    [item] = _homework(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'source', 1, 'x', 'print(1)', '{}')"), {"s": sid, "i": item.id})
    filed = next(r for r in _held(app_engine, sid) if r.state == "filed")
    client.post("/upload/change", data={"csrf": _csrf(client), "id": str(filed.id), "src": "upload", "remove": "1"})
    assert len(_homework(app_engine, sid)) == 1, "a written draft stays"
    _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf())])
    _file(client, app_engine, sid, day="2026-11-20")
    [again] = _homework(app_engine, sid)
    assert again.id == item.id and again.brief["due_at"].startswith("2026-11-2") and "20 Nov" in again.brief["due_local"]
    assert _held(app_engine, sid)[0].day == date(2026, 11, 20)


def test_remove_waits_for_a_filing_of_the_same_text(client, app_engine, owner_engine):
    """Removal takes the filing's lock (Codex P1, pass 3): while a filing of this text holds it, the
    upload stays; once the filing commits, the removal runs."""
    import threading
    import time
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf())])
    _file(client, app_engine, sid, day="2026-11-12")
    filed = _held(app_engine, sid)[0]
    with student_scope(app_engine, sid) as c:
        digest = c.execute(text("SELECT content_hash FROM uploads WHERE id = :i"), {"i": filed.id}).scalar_one()
    done = threading.Event()
    with student_scope(app_engine, sid) as c:
        upload._lock_assignment(c, sid, digest)
        worker = threading.Thread(target=lambda: (upload._remove_assignment(app_engine, sid, filed.id), done.set()))
        worker.start()
        time.sleep(0.5)
        assert not done.is_set(), "removal waits on the filing's lock"
    worker.join(5)
    assert done.is_set() and _held(app_engine, sid) == [] and _homework(app_engine, sid) == []
