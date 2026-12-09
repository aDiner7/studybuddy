"""Membership is a permanent number at the first finished run (decision 2026-10-03).

The number comes from one counter row bumped inside the run's transaction:
consecutive, never reused after an account is deleted, never changed, and a
rolled-back run leaves no gap. The database is shared across the suite, so
every assertion is relative to the counter, never an absolute #1.
"""
import threading
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from studybuddy_server import tools
from studybuddy_server.db import student_scope


def _student(migrated_db, app_engine, billing_engine):
    from tests.server.test_billing import _signed_in
    return _signed_in(migrated_db, app_engine, billing_engine, f"m{uuid.uuid4().hex[:6]}@y.edu", agent=True)[1]


def _run(app_engine, sid):
    tools.report_run(app_engine, sid, tools.ReportRun(summary="run", completed=[], skipped={}))


def _no(owner_engine, sid):
    with owner_engine.connect() as c:
        return c.execute(text("SELECT member_no FROM students WHERE id = :s"), {"s": sid}).scalar()


def _counter(owner_engine):
    with owner_engine.connect() as c:
        return c.execute(text("SELECT n FROM member_counter")).scalar_one()


def test_the_first_finished_run_makes_a_member_and_the_next_one_keeps_the_number(
        owner_engine, app_engine, billing_engine, migrated_db):
    a, b = (_student(migrated_db, app_engine, billing_engine) for _ in range(2))
    assert _no(owner_engine, a) is None, "signing up is not joining"
    start = _counter(owner_engine)
    _run(app_engine, a)
    _run(app_engine, b)
    assert (_no(owner_engine, a), _no(owner_engine, b)) == (start + 1, start + 2)
    _run(app_engine, a)
    assert _no(owner_engine, a) == start + 1, "a second run never changes it"
    assert _counter(owner_engine) == start + 2


def test_the_agents_first_call_makes_a_member(owner_engine, app_engine, billing_engine, migrated_db):
    """Ari, 2026-10-11: two students whose agents worked for days never closed a run, so never got a
    card. The number now comes at whoami, the agent's first call, with the welcome, once."""
    sid = _student(migrated_db, app_engine, billing_engine)
    start = _counter(owner_engine)
    assert tools.whoami(app_engine, sid)["member_no"] == start + 1 == _no(owner_engine, sid)
    assert tools.whoami(app_engine, sid)["member_no"] == start + 1, "a second call keeps it"
    _run(app_engine, sid)
    assert _no(owner_engine, sid) == start + 1 and _counter(owner_engine) == start + 1
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM messages WHERE student_id = :s AND body LIKE 'You''re member #%'"),
                         {"s": sid}).scalar_one() == 1, "one welcome"


def test_a_waitlist_students_first_call_opens_the_week_and_makes_a_member(
        owner_engine, app_engine, billing_engine, migrated_db):
    """Codex P1, 2026-10-11: the door locked the student row and then OPEN_WEEK, in its own
    transaction, waited on that lock, so the first whoami of a new account never answered."""
    from tests.server.test_billing import _signed_in
    sid = _signed_in(migrated_db, app_engine, billing_engine, f"w{uuid.uuid4().hex[:6]}@y.edu")[1]
    start = _counter(owner_engine)
    got = {}
    t = threading.Thread(target=lambda: got.update(tools.whoami(app_engine, sid)), daemon=True)
    t.start()
    t.join(20)
    assert not t.is_alive(), "whoami waited on its own lock"
    assert got["account"] == "active" and got["member_no"] == start + 1 == _no(owner_engine, sid)


def _at_0104(pg_cluster):
    """A fresh database migrated to head and taken back to 0104; returns its alembic config and owner engine."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine

    from studybuddy_server import db
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={pg_cluster['sock']}",
                       isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={pg_cluster['sock']}"
    db.migrate(url, app_password="app-pw", billing_password="billing-pw")
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    command.downgrade(cfg, "0104")
    return cfg, create_engine(url)


def _calls(owner, *gs):
    """Students by google_sub with whoami calls on the given days; returns their ids."""
    with owner.begin() as c:
        ids = {g: c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, :e) RETURNING id"),
                            {"g": g, "e": f"{g}@y.edu"}).scalar_one() for g, _ in gs}
        for g, at in gs:
            c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok) VALUES (:s, :a, 'whoami', true)"),
                      {"s": ids[g], "a": at})
    return ids


def test_agents_that_called_but_never_closed_a_run_are_numbered_by_their_first_call(pg_cluster):
    """0105 numbers everyone whose agent has called StudyBuddy and who has no number, in the order of
    their first call, and welcomes them; no one else is touched."""
    from alembic import command
    cfg, owner = _at_0104(pg_cluster)
    with owner.begin() as c:
        ids = {g: c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, :e) RETURNING id"),
                            {"g": g, "e": f"{g}@y.edu"}).scalar_one() for g in ("member", "later", "earlier", "never")}
        c.execute(text("UPDATE member_counter SET n = 8"))
        c.execute(text("UPDATE students SET member_no = 1 WHERE id = :s"), {"s": ids["member"]})
        for g, at in (("member", "2026-10-01"), ("later", "2026-10-07"), ("later", "2026-10-09"), ("earlier", "2026-10-05")):
            c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok) VALUES (:s, :a, 'whoami', true)"),
                      {"s": ids[g], "a": at})
    command.upgrade(cfg, "0105")
    with owner.connect() as c:
        nos = dict(c.execute(text("SELECT google_sub, member_no FROM students")).all())
        sent = dict(c.execute(text("SELECT s.google_sub, m.body || ' ' || m.link FROM messages m "
                                   "JOIN students s ON s.id = m.student_id")).all())
        counter = c.execute(text("SELECT n FROM member_counter")).scalar_one()
    assert nos == {"member": 1, "earlier": 9, "later": 10, "never": None}
    assert counter == 10
    assert sent.keys() == {"earlier", "later"}, "only the newly numbered are welcomed"
    assert sent["earlier"].startswith("You're member #9. StudyBuddy is human-first")
    assert sent["later"].endswith(" /member/card")
    owner.dispose()


def _upgrade_beside(cfg, hold):
    """Runs 0105 in a thread while `hold` (an open transaction) keeps its locks; returns once 0105 is done."""
    from alembic import command
    errors = []

    def migrate():
        try:
            command.upgrade(cfg, "0105")
        except Exception as e:      # surfaced below, not swallowed
            errors.append(e)

    t = threading.Thread(target=migrate)
    t.start()
    t.join(30)
    assert not t.is_alive(), "the backfill waits on no student a live transaction holds"
    assert not errors
    return hold


def _nos(owner):
    with owner.connect() as c:
        return dict(c.execute(text("SELECT google_sub, member_no FROM students")).all())


def test_0105_skips_a_student_a_live_claim_holds_and_the_claim_numbers_them(pg_cluster):
    """Codex P1, pass 2: the backfill holding the counter while waiting on a row a live claim held, and
    the claim waiting on the counter, was a deadlock that would fail the Fly release."""
    cfg, owner = _at_0104(pg_cluster)
    with owner.begin() as c:
        c.execute(text("UPDATE member_counter SET n = 8"))
    ids = _calls(owner, ("earlier", "2026-10-07"), ("later", "2026-10-05"))
    # A live run on "later" has taken the door's first lock, its student row, and not yet the counter.
    with owner.begin() as live:
        live.execute(text("SELECT set_config('studybuddy.student_id', :s, true)"), {"s": str(ids["later"])})
        live.execute(text("SELECT member_no FROM students WHERE id = :s FOR UPDATE"), {"s": ids["later"]})
        _upgrade_beside(cfg, live)
        assert live.execute(text("SELECT claim_member_no()")).scalar() == 10
    with owner.connect() as c:
        welcomed = c.execute(text("SELECT count(*) FROM messages WHERE student_id = :s"), {"s": ids["later"]}).scalar()
    assert _nos(owner) == {"earlier": 9, "later": 10}, "the busy student is numbered by their own claim"
    assert welcomed == 1
    owner.dispose()


def test_0105_skips_a_payer_and_does_not_block_their_referral(pg_cluster):
    """Codex P1, pass 4: a payment holds payer B and inserts a referral crediting A, whose foreign key
    check must not wait behind the backfill while the backfill waits on B."""
    cfg, owner = _at_0104(pg_cluster)
    ids = _calls(owner, ("referrer", "2026-10-05"), ("payer", "2026-10-05"))
    with owner.begin() as pay:
        pay.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": ids["payer"]})
        _upgrade_beside(cfg, pay)
        pay.execute(text("INSERT INTO referrals (student_id, referred_student_id, session_id) VALUES (:a, :b, :x)"),
                    {"a": ids["referrer"], "b": ids["payer"], "x": uuid.uuid4().hex})
    assert _nos(owner) == {"referrer": 1, "payer": None}, "the payer is left to their next whoami"
    owner.dispose()


def test_0105_skips_a_student_whose_run_is_being_reported(pg_cluster):
    """Codex P1, pass 5: report_run's runs insert holds KEY SHARE on the student through its foreign key,
    then start_trial_clock asks for FOR UPDATE; the backfill's member_no update must not sit between."""
    cfg, owner = _at_0104(pg_cluster)
    ids = _calls(owner, ("reporting", "2026-10-05"))
    with owner.begin() as run:
        run.execute(text("INSERT INTO runs (student_id, kind) VALUES (:s, 'connector')"), {"s": ids["reporting"]})
        _upgrade_beside(cfg, run)
        run.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": ids["reporting"]})
    assert _nos(owner) == {"reporting": None}
    owner.dispose()


def test_a_rolled_back_run_leaves_no_gap(owner_engine, app_engine, billing_engine, migrated_db):
    sid = _student(migrated_db, app_engine, billing_engine)
    start = _counter(owner_engine)
    with pytest.raises(RuntimeError):
        with student_scope(app_engine, sid) as c:
            assert c.execute(text("SELECT claim_member_no()")).scalar() == start + 1
            raise RuntimeError("the run failed after the claim")
    assert _counter(owner_engine) == start and _no(owner_engine, sid) is None
    _run(app_engine, sid)
    assert _no(owner_engine, sid) == start + 1


def test_a_deleted_members_number_is_never_handed_out_again(owner_engine, app_engine, billing_engine, migrated_db):
    gone, next_ = (_student(migrated_db, app_engine, billing_engine) for _ in range(2))
    _run(app_engine, gone)
    taken = _no(owner_engine, gone)
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM students WHERE id = :s"), {"s": gone})
    _run(app_engine, next_)
    assert _no(owner_engine, next_) == taken + 1


def test_two_runs_finishing_together_get_two_consecutive_numbers(owner_engine, app_engine, billing_engine, migrated_db):
    a, b = (_student(migrated_db, app_engine, billing_engine) for _ in range(2))
    start = _counter(owner_engine)
    errors = []

    def run(sid):
        try:
            _run(app_engine, sid)
        except Exception as e:      # surfaced below, not swallowed
            errors.append(e)

    # Hold the counter row so both runs reach the claim and queue on it together.
    with owner_engine.begin() as hold:
        hold.execute(text("SELECT n FROM member_counter FOR UPDATE"))
        threads = [threading.Thread(target=run, args=(s,)) for s in (a, b)]
        for t in threads:
            t.start()
        threads[0].join(1.0)
        assert threads[0].is_alive() and threads[1].is_alive(), "both runs wait on the counter"
    for t in threads:
        t.join(30)
    assert not errors
    assert sorted([_no(owner_engine, a), _no(owner_engine, b)]) == [start + 1, start + 2]


def test_the_app_cannot_write_a_number_or_claim_for_another_student(
        owner_engine, app_engine, billing_engine, migrated_db):
    sid = _student(migrated_db, app_engine, billing_engine)
    with pytest.raises(ProgrammingError):
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE students SET member_no = 1 WHERE id = :s"), {"s": sid})
    with pytest.raises(ProgrammingError):
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE member_counter SET n = 0"))
    new = uuid.uuid4()                  # nor set one on a new row: since 0096 the app makes no student row at all
    with pytest.raises(ProgrammingError):
        with student_scope(app_engine, new) as c:
            c.execute(text("INSERT INTO students (id, google_sub, email, member_no) VALUES (:s, :g, :e, 999999)"),
                      {"s": new, "g": f"g{new.hex}", "e": f"{new.hex[:8]}@y.edu"})
    assert _no(owner_engine, new) is None
    with app_engine.begin() as c:       # no student in scope: the door does nothing
        assert c.execute(text("SELECT claim_member_no()")).scalar() is None
    assert _no(owner_engine, sid) is None


def test_the_migration_goes_down_and_back_up(pg_cluster):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from studybuddy_server import db
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={pg_cluster['sock']}",
                       isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={pg_cluster['sock']}"
    db.migrate(url, app_password="app-pw", billing_password="billing-pw")
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    owner = create_engine(url)
    has = "SELECT to_regclass('member_counter') IS NOT NULL"
    with owner.connect() as c:
        assert c.execute(text(has)).scalar()
        assert not c.execute(text("SELECT has_table_privilege('studybuddy_app', 'member_counter', 'SELECT')")).scalar()
    command.downgrade(cfg, "0079")
    with owner.connect() as c:
        assert not c.execute(text(has)).scalar()
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text("SELECT n FROM member_counter")).scalar() == 0
    owner.dispose()
