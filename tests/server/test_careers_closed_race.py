"""A closed job (plan 2026-10-19, T1) after Codex pass 5: reopening never restarts the posting search for a job the
student sent or marked not a fit while it was closed, and a close that lands while the night stages work is never
outrun by that staging."""
import json

import pytest
from sqlalchemy import text

from studybuddy_server import careers, careers_form
from studybuddy_server.db import student_scope
from tests.server.test_careers import _admin
from tests.server.test_careers_find_posting import _stuck
pytestmark = pytest.mark.usefixtures("old_path")   # StudyBuddy's own sorter, as test_careers_pack runs it

from tests.server.test_careers_pack import FIT, POSTING, FakeModel, _fit, _items, _ready


def test_reopening_never_restarts_the_search_for_a_job_finished_while_closed(owner_engine, app_engine, billing_engine,
                                                                            migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    gone, sent = _stuck(boss, tok, app_engine, sid, "Data Intern", "Backend Intern")
    assert careers.stage_find(app_engine, sid) == 2
    for key in (gone, sent):
        careers.close(app_engine, sid, key)
    careers.label(app_engine, sid, gone, False)                    # not a fit, said while it was closed
    careers.sent(app_engine, sid, sent, True)                      # applied, said while it was closed
    for key in (gone, sent):
        careers.close(app_engine, sid, key, shut=False)
    assert careers.stage_find(app_engine, sid) == 0
    assert not [i for i in _items(app_engine, sid) if i.kind == "find_posting"]


def test_a_close_during_staging_is_never_outrun(owner_engine, app_engine, billing_engine, migrated_db, monkeypatch):
    """The night reads the job open, the agent closes it from another connection before the night inserts: nothing
    is staged for it. Driven through stage's own path, the close landing between its read and its insert."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    careers.paste(app_engine, sid, POSTING, "")
    careers.score_new(app_engine, sid, FakeModel())
    _fit(boss, tok, app_engine, sid)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET cut = CAST(:j AS jsonb)"), {"j": json.dumps(FIT)})
        key = c.execute(text("SELECT lead_key FROM job_leads")).scalar_one()
        # The fit answer staged its two items already: gone, so the staging below is the one that writes them.
        c.execute(text("DELETE FROM work_items WHERE kind IN ('tailored_resume', 'application_answers')"))
    import threading
    real, closing = careers_form.drafts, []

    def drafts_then_close(form):
        if not closing:                                        # stage has read the job open and is building its items
            # The agent closes it from another connection. Under the student's Careers lock that close waits for
            # staging to commit, then removes what staging wrote (Codex pass 6: one lock, one order).
            t = threading.Thread(target=lambda: careers.close(app_engine, sid, key), daemon=True)
            t.start()
            closing.append(t)
        return real(form)

    monkeypatch.setattr(careers_form, "drafts", drafts_then_close)
    careers.stage(app_engine, sid)
    (t,) = closing
    t.join(10)
    assert not t.is_alive()
    assert not [i for i in _items(app_engine, sid) if i.source_hash == key
                and i.kind in ("tailored_resume", "application_answers")]


def test_work_parked_while_careers_was_off_never_returns_for_a_closed_job(owner_engine, app_engine, billing_engine,
                                                                       migrated_db):
    """Codex pass 6: Careers off parks the queue; a job closed meanwhile kept its parked items, and Careers on again
    put them back in front of the agent."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    key, = _stuck(boss, tok, app_engine, sid, "Data Intern")
    assert careers.stage_find(app_engine, sid) == 1
    careers.switch(app_engine, sid, False)
    careers.close(app_engine, sid, key)
    careers.switch(app_engine, sid, True)
    assert not [i for i in _items(app_engine, sid) if i.source_hash == key and i.kind == "find_posting"]


def _waits_on_the_students_lock(app_engine, sid, run) -> bool:
    """Whether `run` waits while another connection holds the student's Careers lock, and goes on once it is let go."""
    import threading
    done = threading.Event()
    with app_engine.connect() as hold:
        hold.begin()
        careers.careers_lock(hold, sid)
        worker = threading.Thread(target=lambda: (run(), done.set()), daemon=True)
        worker.start()
        waited = not done.wait(1.0)
        hold.rollback()
    finished = done.wait(10)
    return waited and finished


def test_close_staging_and_the_agents_answers_take_one_lock_in_one_order(owner_engine, app_engine, billing_engine,
                                                                        migrated_db):
    """Codex pass 6: close locked the job then its items, an answer the items then the job, so the two could
    deadlock. Every one of them takes the student's Careers lock first, so they run one at a time."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    key, = _stuck(boss, tok, app_engine, sid, "Data Intern")
    assert _waits_on_the_students_lock(app_engine, sid, lambda: careers.stage_find(app_engine, sid))
    (item,) = [i for i in _items(app_engine, sid) if i.kind == "find_posting"]
    assert _waits_on_the_students_lock(app_engine, sid, lambda: careers.take_posting(
        app_engine, sid, item.id, "https://careers.acme.example/jobs/1", POSTING))
    # stage() takes it only when it writes; test_a_close_during_staging_is_never_outrun covers that one.
    # Codex pass 7: every write to several of the student's leads takes it too, or it could deadlock with close.
    from studybuddy_server import board_feed
    assert _waits_on_the_students_lock(app_engine, sid, lambda: board_feed.pull(app_engine, sid))
    def store():
        with student_scope(app_engine, sid) as c:
            careers.store(c, sid, [])
    assert _waits_on_the_students_lock(app_engine, sid, store)
    assert _waits_on_the_students_lock(app_engine, sid, lambda: careers.close(app_engine, sid, key))


def _cancelled():
    import psycopg
    from sqlalchemy.exc import OperationalError
    return OperationalError("SELECT 1", {}, psycopg.errors.DeadlockDetected("deadlock detected"))


def test_close_locks_its_rows_in_one_fixed_order(owner_engine, app_engine, billing_engine, migrated_db):
    """Ari 2026-10-19, after Codex pass 8: close takes a job's listings, then their unwritten items, each by key or id,
    so two writers taking the same rows by the same order cannot wait on each other in a circle."""
    from sqlalchemy import event
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    key, _ = _stuck(boss, tok, app_engine, sid, "Data Intern", "Backend Intern")
    seen = []
    listen = lambda conn, cur, statement, *a: seen.append(" ".join(statement.split()))     # noqa: E731
    event.listen(app_engine, "before_cursor_execute", listen)
    try:
        careers.close(app_engine, sid, key)
    finally:
        event.remove(app_engine, "before_cursor_execute", listen)
    leads = next(i for i, q in enumerate(seen) if "FROM job_leads" in q and "FOR UPDATE" in q)
    items = next(i for i, q in enumerate(seen) if "FROM work_items" in q and "FOR UPDATE" in q)
    assert "ORDER BY lead_key FOR UPDATE" in seen[leads] and "ORDER BY id FOR UPDATE" in seen[items] and leads < items


def test_close_retries_once_when_the_database_cancels_it(owner_engine, app_engine, billing_engine, migrated_db,
                                                       monkeypatch):
    import pytest
    from sqlalchemy.exc import OperationalError, ProgrammingError
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    key, = _stuck(boss, tok, app_engine, sid, "Data Intern")
    real, calls = careers.careers_lock, []

    def lock_failing(errors):
        def lock(c, s):
            calls.append(1)
            if errors:
                raise errors.pop(0)
            return real(c, s)
        return lock

    monkeypatch.setattr(careers, "careers_lock", lock_failing([]))
    assert careers.close(app_engine, sid, key) is True and len(calls) == 1          # first time: no retry
    careers.close(app_engine, sid, key, shut=False)
    calls.clear()
    monkeypatch.setattr(careers, "careers_lock", lock_failing([_cancelled()]))
    assert careers.close(app_engine, sid, key) is True and len(calls) == 2          # cancelled once: done on the retry
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT closed_at FROM job_leads WHERE lead_key = :k"), {"k": key}).scalar_one()
    calls.clear()
    monkeypatch.setattr(careers, "careers_lock", lock_failing([_cancelled(), _cancelled()]))
    with pytest.raises(OperationalError):
        careers.close(app_engine, sid, key)                                         # twice: said, not hidden
    assert len(calls) == 2
    calls.clear()
    other = ProgrammingError("SELECT 1", {}, Exception("not a cancel"))
    monkeypatch.setattr(careers, "careers_lock", lock_failing([other]))
    with pytest.raises(ProgrammingError):
        careers.close(app_engine, sid, key)
    assert len(calls) == 1                                                          # any other error: never retried


def test_a_close_cancelled_between_its_update_and_its_delete_leaves_nothing_changed(
        owner_engine, app_engine, billing_engine, migrated_db, monkeypatch):
    """Codex pass 9 (optional): the database cancels close after it marked the job closed and before it deleted the
    work. The cancelled try must leave no change behind; the retry then does it all."""
    import pytest
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    key, = _stuck(boss, tok, app_engine, sid, "Data Intern")
    assert careers.stage_find(app_engine, sid) == 1
    cancels = [_cancelled(), _cancelled()]
    seen = []

    def cancel_at_the_delete(conn, cur, statement, params, context, many):
        if statement.startswith("DELETE FROM work_items WHERE id IN"):
            seen.append(statement)
            if cancels:
                raise cancels.pop(0)

    def state():
        with student_scope(app_engine, sid) as c:
            closed = c.execute(text("SELECT closed_at FROM job_leads WHERE lead_key = :k"), {"k": key}).scalar_one()
            items = c.execute(text("SELECT count(*) FROM work_items WHERE source_hash = :k AND kind = 'find_posting'"),
                              {"k": key}).scalar_one()
        return closed, items

    before = state()
    assert before[0] is None and before[1] == 1
    event.listen(app_engine, "before_cursor_execute", cancel_at_the_delete)
    try:
        with pytest.raises(OperationalError):
            careers.close(app_engine, sid, key)                  # cancelled at the delete, twice: raised
        assert len(seen) == 2 and state() == before              # the update before each delete was undone
        cancels.append(_cancelled())
        assert careers.close(app_engine, sid, key) is True       # cancelled once: the retry does it all
    finally:
        event.remove(app_engine, "before_cursor_execute", cancel_at_the_delete)
    closed, items = state()
    assert closed is not None and items == 0
