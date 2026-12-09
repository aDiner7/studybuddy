"""The nightly job records each night, survives a failing step, and keeps
students apart."""
import pytest
import base64
import os
import uuid
from datetime import date
from types import SimpleNamespace

from sqlalchemy import Engine, text

from studybuddy_server import crypto, nightly
from studybuddy_server.canvas_link import link_canvas
from studybuddy_server.db import student_scope
from tests.server.test_extraction import GOOD, FakeAnthropic
from tests.server.test_ingest import FakeCanvas

# A night in the fixtures' term. GOOD's final is 2026-12-15, so from 2026-12-01 the wall clock put it inside
# MOCK_LEAD_DAYS and the night staged its mock papers too; a fixed day keeps the counts off the calendar.
FIXTURE_DAY = date(2026, 9, 20)


def _keys() -> crypto.MasterKeys:
    return crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode())


def _linked(owner_engine: Engine, app_engine: Engine, keys) -> uuid.UUID:
    with owner_engine.begin() as c:
        sid = c.execute(text(
            "INSERT INTO students (google_sub, email) VALUES (:g, 'n@y.edu') RETURNING id"
        ), {"g": uuid.uuid4().hex}).scalar_one()
    link_canvas(app_engine, keys, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    return sid


def _api(monkeypatch):
    api = FakeAnthropic(GOOD)
    api.expected_text = "Rules: Use of AI tools on graded work is prohibited."
    monkeypatch.setattr("studybuddy_server.extraction.fetch_syllabus_text",
                        lambda canvas, cid: (api.expected_text, {"id": 9, "display_name": "s.pdf"}))
    return api


def test_a_clean_night_is_recorded_ok(owner_engine, app_engine, monkeypatch):
    keys = _keys()
    sid = _linked(owner_engine, app_engine, keys)
    api = _api(monkeypatch)
    r = nightly.run_night(app_engine, sid, FakeCanvas(), api, today=FIXTURE_DAY)
    assert r.status == "ok" and r.failed_step is None
    assert r.extracted == 2 and api.calls == 2
    assert r.staged == 2, "one homework brief per dated assignment; a syllabus is staged on the agent path alone"
    with student_scope(app_engine, sid) as c:
        briefs = c.execute(text("SELECT brief FROM work_items WHERE kind = 'homework' ORDER BY title")).scalars().all()
    assert "policy" not in briefs[0]
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT status, failed_step, changes, finished_at FROM runs "
                             "WHERE id = :id"), {"id": r.run_id}).one()
    assert row.status == "ok" and row.finished_at is not None
    assert row.changes and row.changes[0].startswith("Baseline")
    again = nightly.run_night(app_engine, sid, FakeCanvas(), api, today=FIXTURE_DAY)
    assert again.extracted == 0 and api.calls == 2, "the second night reuses the cache"


def test_a_failing_extraction_is_partial_and_ingest_stands(owner_engine, app_engine, monkeypatch):
    keys = _keys()
    sid = _linked(owner_engine, app_engine, keys)
    monkeypatch.setattr("studybuddy_server.extraction.fetch_syllabus_text",
                        lambda canvas, cid: (_ for _ in ()).throw(RuntimeError("canvas 500")))
    r = nightly.run_night(app_engine, sid, FakeCanvas(), FakeAnthropic(GOOD))
    assert r.status == "partial" and r.failed_step == "extract"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM canvas_snapshots WHERE endpoint='assignments'")
                         ).scalar_one() == 2
        row = c.execute(text("SELECT status, failed_step, error FROM runs WHERE id = :id"),
                        {"id": r.run_id}).one()
    assert row.failed_step == "extract" and "canvas 500" in row.error


def test_one_course_failing_to_extract_does_not_stop_the_others(owner_engine, app_engine, monkeypatch):
    """Before 2026-09-16 the extraction loop sat in one try: the first
    course to raise skipped every course after it, every night."""
    keys = _keys()
    sid = _linked(owner_engine, app_engine, keys)
    api = FakeAnthropic(GOOD)
    api.expected_text = "Rules: Use of AI tools on graded work is prohibited."
    seen: list[str] = []

    def fetch(canvas, cid):
        seen.append(cid)
        if len(seen) == 1:
            raise RuntimeError("canvas 500")
        return api.expected_text, {"id": 9, "display_name": "s.pdf"}
    monkeypatch.setattr("studybuddy_server.extraction.fetch_syllabus_text", fetch)
    r = nightly.run_night(app_engine, sid, FakeCanvas(), api)
    # The second course was still fetched (its extract may be a cache hit
    # from an earlier test, since courses are pooled), and the night says
    # where it failed.
    assert len(seen) == 2
    assert r.status == "partial" and r.failed_step == "extract"


def test_a_failing_ingest_is_failed_and_skips_extraction(owner_engine, app_engine, monkeypatch):
    keys = _keys()
    sid = _linked(owner_engine, app_engine, keys)
    api = _api(monkeypatch)
    r = nightly.run_night(app_engine, sid, FakeCanvas(bound_to="9999"), api)
    assert r.status == "failed" and r.failed_step == "ingest" and api.calls == 0


def test_a_manual_run_expires_accounts_on_the_schedulers_date(app_engine, billing_engine, monkeypatch):
    """Codex gate pass 1 (2026-12-01): `python -m studybuddy_server.nightly` passes no date, and the expiry and purge
    sweep took the server's UTC date, a day ahead of the scheduler's every evening Eastern. It takes the
    scheduler's own bookkeeping date (jobs.due_on) instead."""
    from datetime import date

    from studybuddy_server import billing, jobs
    seen = []
    monkeypatch.setattr(jobs, "due_on", lambda now, tz=None: date(2099, 12, 31))
    monkeypatch.setattr(billing, "nightly_accounts", lambda db, today, *a: seen.append(today) or (0, 0))
    monkeypatch.setattr(nightly, "linked_students", lambda engine: [])
    nightly.run_all(app_engine, None, None, billing_db=billing_engine)
    assert seen == [date(2099, 12, 31)]


def test_run_all_isolates_students(owner_engine, app_engine, monkeypatch):
    keys = _keys()
    a = _linked(owner_engine, app_engine, keys)
    b = _linked(owner_engine, app_engine, keys)
    api = _api(monkeypatch)

    def client_for(engine, k, sid):
        if sid == a:
            raise RuntimeError("token unreadable")
        return FakeCanvas()
    results = nightly.run_all(app_engine, keys, api, client_for=client_for)
    assert isinstance(results[a], str) and "token unreadable" in results[a]
    assert results[b].status == "ok"
    with student_scope(app_engine, b) as c:
        assert c.execute(text("SELECT count(*) FROM runs")).scalar_one() == 1
    with student_scope(app_engine, a) as c:
        assert c.execute(text("SELECT count(*) FROM runs")).scalar_one() == 0


def test_a_night_whose_canvas_token_is_refused_is_a_failed_run_not_a_crashed_job(owner_engine, app_engine, monkeypatch):
    """COAST-120: a revoked token answers 401 to the licence check inside
    client_for, before run_night opened a run. The job crashed, Sentry heard
    an error each attempt, and no run row said why."""
    from studybuddy.canvas_client import CanvasAuthError
    keys = _keys()
    sid = _linked(owner_engine, app_engine, keys)
    api = _api(monkeypatch)

    def client_for(engine, k, s):
        raise CanvasAuthError("401 -- token invalid, expired, or revoked.")
    r = nightly.night_for(app_engine, sid, keys, api, client_for=client_for)
    assert r.status == "failed" and r.failed_step == "ingest" and api.calls == 0
    with student_scope(app_engine, sid) as c:
        run = c.execute(text("SELECT status, failed_step, error, finished_at FROM runs")).one()
    assert run.status == "failed" and run.failed_step == "ingest" and run.finished_at is not None
    assert run.error.startswith("CanvasAuthError:")


def test_linked_students_excludes_expired_and_unlinked(owner_engine, app_engine):
    keys = _keys()
    linked = _linked(owner_engine, app_engine, keys)
    with owner_engine.begin() as c:
        unlinked = c.execute(text(
            "INSERT INTO students (google_sub, email) VALUES (:g, 'u@y.edu') RETURNING id"
        ), {"g": uuid.uuid4().hex}).scalar_one()
        expired = c.execute(text(
            "INSERT INTO students (google_sub, email, state) VALUES (:g, 'x@y.edu', 'expired') "
            "RETURNING id"), {"g": uuid.uuid4().hex}).scalar_one()
    link_canvas(app_engine, keys, expired, "yu", "1~abc", prove=lambda o, t: "1")
    ids = set(nightly.linked_students(app_engine))
    assert linked in ids and unlinked not in ids and expired not in ids


def test_a_misnamed_syllabus_is_extracted_on_the_first_night(owner_engine, app_engine, monkeypatch):
    """student H's IDS-3000 posted "Bus Intel Capstone -IDS- 3000 - 241 -
    Pemberton -Fall 26.docx" and nothing named like a syllabus (2026-09-16).
    The content fallback reads stored material text, and the notes pass
    that stores it ran after extraction, so a new student's first night
    found nothing to read and the course waited a day for its extract."""
    from tests.server.test_extraction import SYLLABUS_LIKE
    from tests.server.test_stage_notes import FakeHttp
    from studybuddy_server import extraction, staging
    keys = _keys()
    sid = _linked(owner_engine, app_engine, keys)
    name = "Bus Intel Capstone -IDS- 3000 - 241 - Pemberton -Fall 26.docx"

    base = 700000 + uuid.uuid4().int % 100000     # courses of its own: the pooled 101/102 may hold an extract

    class Canvas(FakeCanvas):
        session = FakeHttp()

        def all_enrolled_courses(self):
            return [{**co, "id": base + i} for i, co in enumerate(super().all_enrolled_courses())]

        def assignments(self, cid):
            return []

        def files(self, cid):
            return [{"id": 700 + int(cid), "display_name": name, "filename": name, "url": "https://x/g",
                     "locked_for_user": False, "updated_at": "2026-08-20T00:00:00Z"}]
    monkeypatch.setattr(extraction, "fetch_syllabus_text", lambda canvas, cid: None)
    monkeypatch.setattr(staging, "extract_text", lambda n, data: SYLLABUS_LIKE)
    api = FakeAnthropic(GOOD)
    api.expected_text = SYLLABUS_LIKE
    api.override = GOOD
    r = nightly.run_night(app_engine, sid, Canvas(), api)
    assert r.status == "ok", r.failed_step
    with student_scope(app_engine, sid) as c:
        n = c.execute(text(
            "SELECT count(*) FROM enrolments e JOIN courses co ON co.id = e.course_id "
            "JOIN course_extracts x ON x.id = co.current_extract_id "
            "WHERE e.student_id = :s AND x.content_hash = :h"),
            {"s": sid, "h": extraction.text_hash(SYLLABUS_LIKE)}).scalar_one()
    assert n == 2, "both courses read their misnamed syllabus the night it was stored"


def test_the_night_stages_nothing_before_the_free_week(owner_engine, app_engine, monkeypatch):
    """Decision 2026-09-25: with billing on, the night still reads Canvas for
    an account that has not started its week, and drafts nothing for it."""
    keys = _keys()
    sid = _linked(owner_engine, app_engine, keys)
    r = nightly.run_night(app_engine, sid, FakeCanvas(), _api(monkeypatch), today=FIXTURE_DAY, paywall=True)
    assert r.status == "ok" and r.staged == 0 and r.changes, "Canvas was read"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'active', expires_on = current_date + 10 WHERE id = :s"), {"s": sid})
    assert nightly.run_night(app_engine, sid, FakeCanvas(), _api(monkeypatch), today=FIXTURE_DAY,
                             paywall=True).staged == 2


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")


def test_a_failing_unticked_sweep_never_hides_a_failed_ingest(owner_engine, app_engine, monkeypatch):
    """Codex pass 4 (2026-10-09): step 0 is logged, not a failed step, so ingest's failure still fails the night."""
    keys = _keys()
    sid = _linked(owner_engine, app_engine, keys)
    api = _api(monkeypatch)

    def boom(c, s):
        raise RuntimeError("sweep")
    monkeypatch.setattr(nightly.staging, "drop_unticked", boom)
    r = nightly.run_night(app_engine, sid, FakeCanvas(bound_to="9999"), api)
    assert r.status == "failed" and r.failed_step == "ingest"
