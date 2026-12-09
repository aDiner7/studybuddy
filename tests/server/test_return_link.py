"""The way back to the page in Claude (Ari, 2026-10-03): no page can save a bookmark and Claude
cannot open a tab, so Claude hands StudyBuddy the artifact's link when it publishes, and /open on
StudyBuddy's own site sends the student to their latest one. They bookmark /open once."""
import pytest

from tests.server.test_dashboard import _csrf, _seed, client  # noqa: F401

LINK = "https://claude.ai/artifact/4NSwg3dX9UUqAebaVEWzch"      # the form Claude publishes today


def test_open_signed_out_signs_in_and_comes_back(client):
    r = client.get("/open")
    assert r.status_code == 303 and r.headers["location"] == "/auth/google"
    assert "studybuddy_after_login=" in r.headers["set-cookie"] and "/open" in r.headers["set-cookie"]
    client.get("/auth/google")
    back = client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}")
    assert back.headers["location"] == "/open"


def test_a_signed_in_student_is_sent_home_even_with_a_saved_page(client, app_engine, owner_engine):
    """No page in any chat (decision 2026-11-22; Codex gate pass 1 P2): an old bookmark or a saved, confirmed
    artifact link must not open a page whose doors StudyBuddy now refuses. /open goes to the account page."""
    from sqlalchemy import text

    from studybuddy_server.db import student_scope
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE preferences SET artifact_url = :u, artifact_url_confirmed = :u WHERE student_id = :s"),
                  {"u": LINK, "s": sid})
    r = client.get("/open")
    assert r.status_code == 303 and r.headers["location"] == "/"
    old = client.post("/open", data={"url": LINK, "csrf": _csrf(client)})
    assert old.status_code == 303 and old.headers["location"] == "/", "an old question on an open tab goes home too"


def test_the_migration_adds_the_column_and_takes_it_away(pg_cluster):
    import uuid

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    from studybuddy_server import db
    sock = pg_cluster["sock"]
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={sock}", isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={sock}"
    db.migrate(url, app_password="app-pw", billing_password="billing-pw")
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    owner = create_engine(url)
    has = ("SELECT count(*) FROM information_schema.columns "
           "WHERE table_name = 'preferences' AND column_name IN ('artifact_url', 'artifact_url_confirmed')")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 2
    command.downgrade(cfg, "0078")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 0
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 2
    owner.dispose()
