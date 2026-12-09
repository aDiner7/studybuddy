"""One lock order for every Careers writer (Codex pass 8, 2026-10-19): the resume row, then the student's Careers lock,
then their job leads by key, then their work items by id. A writer that writes several of a student's leads or items
takes the Careers lock before its first write, so two such writers run in turn and cannot deadlock."""
import threading
import time

import pytest
from sqlalchemy import text

from studybuddy_server import answers, careers, resume, tools
from studybuddy_server.db import student_scope
from tests.server.test_careers import _admin
from tests.server.test_careers_closed_race import _waits_on_the_students_lock
from tests.server.test_careers_find_posting import _stuck
from tests.server.test_careers_jev_cut import _posted, typesafe  # noqa: F401 - the fixture
from tests.server.test_careers_pack import RESUME, _items, _ready
from tests.server.test_careers_send import _filled, _seen

pytestmark = pytest.mark.usefixtures("old_path")


def test_the_switch_the_unstage_and_the_jev_take_back_wait_on_the_lock(owner_engine, app_engine, billing_engine,
                                                                       migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, _ = _ready(boss, app_engine)
    assert _waits_on_the_students_lock(app_engine, sid, lambda: careers.switch(app_engine, sid, False))
    assert _waits_on_the_students_lock(app_engine, sid, lambda: careers.switch(app_engine, sid, True))

    def unstage():
        with student_scope(app_engine, sid) as c:
            careers.unstage(c, sid, critique=True)
    assert _waits_on_the_students_lock(app_engine, sid, unstage)


def test_the_jev_take_back_waits_on_the_lock_when_nothing_is_left_to_read(typesafe, owner_engine, app_engine,
                                                                         billing_engine, migrated_db):
    """Jev read every posting already: the fit questions it answered are still taken back, under the lock."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, _ = _posted(boss, app_engine)
    assert careers._jev_cut(app_engine, sid) == 1
    assert _waits_on_the_students_lock(app_engine, sid, lambda: careers._jev_cut(app_engine, sid))


def test_the_run_report_waits_on_the_lock_when_it_parks_work(owner_engine, app_engine, billing_engine, migrated_db):
    from studybuddy_server.tools import ReportRun
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    _stuck(boss, tok, app_engine, sid, "Data Intern", "Backend Intern")
    assert careers.stage_find(app_engine, sid) == 2
    skipped = {str(i.id): "Not on the employer's site." for i in _items(app_engine, sid) if i.kind == "find_posting"}
    assert _waits_on_the_students_lock(app_engine, sid, lambda: tools.report_run(
        app_engine, sid, ReportRun(summary="x", skipped=skipped)))
    assert not [i for i in _items(app_engine, sid) if i.kind == "find_posting" and i.status != "needs_you"]


def test_approving_several_jobs_waits_on_the_lock(monkeypatch, owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    seen, got = _seen(boss, tok, key), []

    def approve():
        with student_scope(app_engine, sid) as c:
            got.append(answers.approve(c, sid, [(key, seen)], "page"))
    assert _waits_on_the_students_lock(app_engine, sid, approve)
    assert got[0]["approved"] == [key]


def _try_lock(engine, sid) -> bool:
    with engine.connect() as c:
        with c.begin():
            return bool(c.execute(text("SELECT pg_try_advisory_xact_lock(hashtextextended('studybuddy.careers:' || "
                                       "CAST(:s AS text), 0))"), {"s": sid}).scalar())


def test_a_new_resume_takes_its_row_before_the_lock(owner_engine, app_engine, billing_engine, migrated_db):
    """resume.confirm holds the resume row, then unstages under the Careers lock; a new file took the lock in unstage
    before its upsert locked the row (T7 hand-over, Codex pass 2 on PR 283), the reverse order. It waits on the row
    first, holding no lock."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, _ = _ready(boss, app_engine)
    done = threading.Event()
    with app_engine.connect() as hold:
        hold.begin()
        hold.execute(text("SELECT set_config('studybuddy.student_id', :s, true)"), {"s": str(sid)})
        hold.execute(text("SELECT 1 FROM resumes WHERE student_id = :s FOR UPDATE"), {"s": sid})
        worker = threading.Thread(target=lambda: (resume.take(app_engine, sid, "resume.txt",
                                                              (RESUME + "\nNew line.").encode()), done.set()), daemon=True)
        worker.start()
        time.sleep(1.0)
        assert not done.is_set()
        assert _try_lock(app_engine, sid)                 # waiting on the row, it holds no Careers lock
        hold.rollback()
    assert done.wait(10)


def _old_alert(owner_engine, sid, key):
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, source, received_at, "
                       "reported_at) VALUES (:s, :k, 'Old', 'Acme', '', 'alert', now(), now() - interval '40 days')"),
                  {"s": sid, "k": key})


def _leads(owner_engine, sid) -> int:
    with owner_engine.connect() as c:
        return c.execute(text("SELECT count(*) FROM job_leads WHERE student_id = :s"), {"s": sid}).scalar_one()


def test_the_morning_prune_takes_one_students_lock_at_a_time(owner_engine, two_students):
    """The 07:00 prune ran as one owner transaction across every student, in no order. Each student is pruned in a
    transaction of their own, under their Careers lock, so it never holds two students' locks."""
    first, second = sorted(two_students)
    for sid in (first, second):
        _old_alert(owner_engine, sid, f"h:old-{sid}")
    done = threading.Event()
    with owner_engine.connect() as hold:
        hold.begin()
        careers.careers_lock(hold, second)
        worker = threading.Thread(target=lambda: (careers.prune(owner_engine), done.set()), daemon=True)
        worker.start()
        time.sleep(1.0)
        assert not done.is_set()                          # waits on the second student's lock
        assert _leads(owner_engine, first) == 0           # the first student's prune is committed already
        hold.rollback()
    assert done.wait(10)
    assert _leads(owner_engine, second) == 0
