"""The school staging writers lock a student's work items in id order (2026-10-19), the order tools.report_run parks
them in, so a night's clean-up and a run's report cannot each hold a row the other waits on. Each test holds the
lower of two rows the writer deletes; a writer that takes its rows in id order waits on that one holding nothing,
so the higher row is still free. One that went in scan order already holds the higher row."""
import json
import threading
import time
import uuid
from datetime import date

from sqlalchemy import exc, text

from studybuddy_server import staging
from studybuddy_server.db import student_scope
from tests.server import test_stage_mock_exams as mock
from tests.server import test_stage_notes as notes
from tests.server.test_stage_notes import fake_extract  # noqa: F401 - the fixture

LOW, HIGH = uuid.UUID(int=1), uuid.UUID(int=2**128 - 1)


def _scoped(conn, sid) -> None:
    conn.begin()
    conn.execute(text("SELECT set_config('studybuddy.student_id', :s, true)"), {"s": str(sid)})


def _blocked(engine, timeout=10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with engine.connect() as c:
            if c.execute(text("SELECT count(*) FROM pg_locks WHERE NOT granted")).scalar():
                return True
        time.sleep(0.05)
    return False


def _high_still_free(engine, sid, run) -> bool:
    """Hold LOW, start `run`, and once it waits, ask for HIGH without waiting."""
    errors: list[BaseException] = []

    def go():
        try:
            run()
        except BaseException as e:                    # noqa: BLE001 - reported below
            errors.append(e)
    with engine.connect() as hold:
        _scoped(hold, sid)
        assert hold.execute(text("SELECT 1 FROM work_items WHERE id = :i FOR UPDATE"), {"i": LOW}).scalar()
        worker = threading.Thread(target=go, daemon=True)
        worker.start()
        assert _blocked(engine), "the writer never waited on the held row"
        with engine.connect() as probe:
            _scoped(probe, sid)
            try:
                probe.execute(text("SELECT 1 FROM work_items WHERE id = :i FOR UPDATE NOWAIT"), {"i": HIGH})
                free = True
            except exc.OperationalError:
                free = False
            probe.rollback()
        hold.rollback()
    worker.join(15)
    assert not worker.is_alive() and not errors, errors
    return free


def _item(app_engine, sid, course, item_id, kind, h, title, brief, status="queued") -> None:
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO work_items (id, student_id, kind, course_id, source_hash, title, brief, status) "
                       "VALUES (:i, :s, :k, :c, :h, :t, :b, :st)"),
                  {"i": item_id, "s": sid, "k": kind, "c": course, "h": h, "t": title, "b": json.dumps(brief),
                   "st": status})


def _gone(app_engine, sid) -> bool:
    with student_scope(app_engine, sid) as c:
        return not c.execute(text("SELECT count(*) FROM work_items WHERE id = ANY(:i)"), {"i": [LOW, HIGH]}).scalar()


def test_handed_in_homework_goes_in_id_order(owner_engine, app_engine):
    sid, course, cid = notes._student(owner_engine, app_engine, with_files=False)
    for n, item_id in ((1, HIGH), (2, LOW)):          # the higher id first, so a scan meets it first
        url = f"https://canvas/a/{n}"
        with student_scope(app_engine, sid) as c:
            c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                           "VALUES (:s, 'assignments', :i, :c, :p)"),
                      {"s": sid, "i": n, "c": cid, "p": json.dumps(
                          {"id": n, "name": f"HW {n}", "html_url": url, "due_at": "2026-10-30T23:59:00Z",
                           "submission": {"workflow_state": "submitted"}})})
        _item(app_engine, sid, course, item_id, "homework", f"{n}", f"ECO-1010: HW {n}", {"canvas_url": url})
    assert _high_still_free(app_engine, sid, lambda: staging.stage_homework(app_engine, sid))
    assert _gone(app_engine, sid)


def test_an_unticked_class_loses_its_queue_in_id_order(owner_engine, app_engine):
    sid, course, _ = notes._student(owner_engine, app_engine, with_files=False)
    for n, item_id in ((1, HIGH), (2, LOW)):
        _item(app_engine, sid, course, item_id, "homework", f"{n}", f"ECO-1010: HW {n}", {})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE enrolments SET finn_on = false WHERE student_id = :s"), {"s": sid})

    def drop():
        with student_scope(app_engine, sid) as c:
            staging.drop_unticked(c, sid)
    assert _high_still_free(app_engine, sid, drop)
    assert _gone(app_engine, sid)


def test_restaged_chapters_retire_their_old_items_in_id_order(owner_engine, app_engine, fake_extract):
    """Chapter 2 is grouped before Chapter 3, so one delete per chapter took the higher id first and then waited on
    the lower, holding it."""
    sid, course, _ = notes._student(owner_engine, app_engine)
    _item(app_engine, sid, course, HIGH, "notes", "old-2", "ECO-1010: Chapter 2", {})
    _item(app_engine, sid, course, LOW, "notes", "old-3", "ECO-1010: Chapter 3", {})
    assert _high_still_free(app_engine, sid, lambda: staging.stage_notes(app_engine, sid, notes.FakeClient()))
    assert _gone(app_engine, sid)


def test_stale_mock_papers_go_in_id_order(owner_engine, app_engine):
    sid, course = mock._student(owner_engine, app_engine)
    assert staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 21)) >= 2
    with student_scope(app_engine, sid) as c:
        papers = c.execute(text("DELETE FROM work_items WHERE student_id = :s AND kind = 'mock_exam' "
                                "RETURNING course_id, title, brief"), {"s": sid}).all()
    for n, p in enumerate(papers[:2]):                # the higher id first, and first by source hash too
        _item(app_engine, sid, p.course_id, HIGH if n == 0 else LOW, "mock_exam", f"old-{n}", p.title, p.brief)
    mock._note(app_engine, sid, course, "Chapter 3")  # a new source set: the old papers retire
    assert _high_still_free(app_engine, sid, lambda: staging.stage_mock_exams(app_engine, sid, today=date(2026, 9, 22)))
    assert _gone(app_engine, sid)
