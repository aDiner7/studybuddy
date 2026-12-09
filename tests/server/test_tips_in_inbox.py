"""The Tips page's three tips as From StudyBuddy messages (Ari, 2026-10-12): sent once, with the welcome,
when the student's agent first calls StudyBuddy, each linking the Tips page. Everyone already connected
got them in the migration (0111)."""
import threading

from sqlalchemy import text

from tests.server.test_dashboard import _csrf, _seed, client  # noqa: F401
from tests.server.test_member_welcome import _join


def _tips(owner_engine, sid) -> list:
    with owner_engine.connect() as c:
        return c.execute(text("SELECT id, body, link FROM messages WHERE student_id = :s AND link = '/tips' "
                              "ORDER BY sent_at DESC"), {"s": sid}).all()


def test_the_tips_arrive_once_with_the_welcome(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert _tips(owner_engine, sid) == [], "signing up is not onboarding: no tips before the agent calls"
    _join(app_engine, owner_engine, sid)
    _join(app_engine, owner_engine, sid)
    tips = _tips(owner_engine, sid)
    assert len(tips) == 3, "one message a tip, sent once"
    assert [t.body.split(".")[0] for t in tips] == [
        "Tip: turn a lecture into notes", "Tip: have your agent work every night", "Tip: save a shortcut to StudyBuddy"]
    inbox = client.get("/").text
    inbox = inbox[inbox.index("id=inboxlist"):]
    assert inbox.count("<a class=mlink href='/?tab=tips'>Open Tips</a>") == 3
    assert inbox.index("member #") < inbox.index("Tip: turn a lecture") < inbox.index("Tip: save a shortcut"), \
        "the welcome first, then the tips in the page's order"
    r = client.post("/inbox/done", data={"csrf": _csrf(client), "id": str(tips[0].id)})
    assert r.status_code == 303
    page = client.get("/").text
    assert "Tip: turn a lecture" not in page and "Tip: have your agent" in page, "Done takes one tip only"
    # Codex P3: a later run neither brings the tip back nor sends a fresh one in its place.
    from studybuddy_server import tools
    tools.whoami(app_engine, sid)
    _join(app_engine, owner_engine, sid)
    assert len(_tips(owner_engine, sid)) == 3
    page = client.get("/").text
    assert "Tip: turn a lecture" not in page and page.count("<a class=mlink href='/?tab=tips'>Open Tips</a>") == 2


def test_a_numbered_student_without_tips_gets_them_at_the_next_whoami(client, app_engine, owner_engine):
    """Codex P2, 2026-10-13: a student numbered before 0111, or skipped by its backfill, was topped up only by
    report_run, since whoami does not claim a number it has. An agent that never closes a run never got them."""
    from studybuddy_server import tools
    sid = _seed(owner_engine, app_engine, client)
    _join(app_engine, owner_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM messages WHERE student_id = :s AND link = '/tips'"), {"s": sid})
    tools.whoami(app_engine, sid)
    assert len(_tips(owner_engine, sid)) == 3
    tools.whoami(app_engine, sid)
    assert len(_tips(owner_engine, sid)) == 3, "topped up once, never doubled"


def _at_0110(pg_cluster):
    import uuid

    from alembic.config import Config
    from sqlalchemy import create_engine

    from alembic import command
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
    command.downgrade(cfg, "0110")
    return cfg, create_engine(url)


def _claim(c, sid) -> None:
    c.execute(text("SELECT set_config('studybuddy.student_id', :s, true)"), {"s": str(sid)})
    c.execute(text("SELECT claim_member_no()"))


def test_0111_sends_the_tips_to_everyone_already_numbered_once(pg_cluster):
    """The numbered and alive get the three tips; the unnumbered wait for their agent's first call,
    and a deleted account gets nothing."""
    from alembic import command
    cfg, owner = _at_0110(pg_cluster)
    with owner.begin() as c:
        ids = {g: c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, :e) RETURNING id"),
                            {"g": g, "e": f"{g}@y.edu"}).scalar_one() for g in ("member", "waiting", "gone")}
        c.execute(text("UPDATE students SET member_no = 1 WHERE id = :s"), {"s": ids["member"]})
        c.execute(text("UPDATE students SET member_no = 2, state = 'deleted' WHERE id = :s"), {"s": ids["gone"]})
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        got = c.execute(text("SELECT student_id, count(*), count(DISTINCT batch) FROM messages "
                             "WHERE link = '/tips' GROUP BY 1")).all()
    assert got == [(ids["member"], 3, 3)], "three tips, each its own batch, to the numbered and alive only"
    owner.dispose()


def test_0111_waits_on_no_live_student_and_the_one_it_skips_gets_the_tips_at_the_next_run(pg_cluster):
    """Review of PR 221: a live run holds its student's row (claim_member_no's FOR UPDATE) while the
    release migrates. The backfill passes that student by rather than wait, and their next run's
    claim tops the tips up; the others get all three at once."""
    from alembic import command
    cfg, owner = _at_0110(pg_cluster)
    with owner.begin() as c:
        ids = {g: c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, :e) RETURNING id"),
                            {"g": g, "e": f"{g}@y.edu"}).scalar_one() for g in ("held", "free")}
        for n, g in enumerate(("held", "free"), 1):
            c.execute(text("UPDATE students SET member_no = :n WHERE id = :s"), {"n": n, "s": ids[g]})
    errors: list = []

    def migrate():
        try:
            command.upgrade(cfg, "0111")    # 0166 comps every account, so it does wait on a held row
        except Exception as e:      # surfaced below, not swallowed
            errors.append(e)

    with owner.connect() as live:
        live.begin()
        _claim(live, ids["held"])
        t = threading.Thread(target=migrate)
        t.start()
        t.join(30)
        assert not t.is_alive(), "the backfill waits on no student a live transaction holds"
        live.commit()
    assert not errors
    command.upgrade(cfg, "head")

    def counts() -> dict:
        with owner.connect() as c:
            return dict(c.execute(text(
                "SELECT s.google_sub, count(m.id) FROM students s LEFT JOIN messages m ON m.student_id = s.id "
                "AND m.link = '/tips' GROUP BY 1")).all())

    assert counts() == {"held": 0, "free": 3}
    with owner.begin() as c:
        _claim(c, ids["held"])
    with owner.begin() as c:
        _claim(c, ids["held"])
        _claim(c, ids["free"])
    assert counts() == {"held": 3, "free": 3}, "topped up once at the next run, never doubled"
    owner.dispose()
