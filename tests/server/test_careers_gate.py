"""Careers is invite-only while it is in testing (decision 2026-10-24): an account reaches the Careers connector, and
Careers can be switched on for it, only once an admin has given it access from its page. The other Careers tests run
with the gate off (conftest); here it is on."""
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import careers
from studybuddy_server.db import student_scope
from tests.server.test_admin import _act, _admin, _log, _student
from tests.server.test_careers_mcp import _call
from tests.server.test_connector import _connect, _sid, _sign_in, client  # noqa: F401  (client is a fixture)


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setattr(careers, "GATE", True)


def _granted(app_engine, sid) -> bool:
    with student_scope(app_engine, sid) as c:
        return careers.granted(c, sid)


def _parked(app_engine, sid) -> list[str]:
    with student_scope(app_engine, sid) as c:
        return list(c.execute(text("SELECT status FROM work_items WHERE student_id = :s AND kind = 'job_fit'"),
                              {"s": sid}).scalars())


def test_a_new_account_has_no_careers_access(owner_engine):
    with owner_engine.connect() as c:
        default = c.execute(text("SELECT column_default FROM information_schema.columns "
                                 "WHERE table_name = 'preferences' AND column_name = 'careers_granted'")).scalar()
    assert default == "false"


def test_the_connector_refuses_an_account_without_access(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    for name, args in (("careers_whoami", {}), ("careers_setup", {"plan": {"applications_week": 3}}),
                       ("careers_read", {"what": "playbook"})):
        said, err = _call(client, tok["access_token"], name, args)
        assert err and "invite-only" in said, name
    with student_scope(app_engine, sid) as c:
        assert not careers.is_on(c, sid), "set-up through the connector did not switch Careers on"
    with pytest.raises(careers.NotGranted):
        careers.switch(app_engine, sid, True)


def test_given_access_the_connector_answers_and_taken_away_it_refuses_again(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    assert careers.grant(app_engine, sid, True) and _granted(app_engine, sid)
    assert not careers.grant(app_engine, sid, True), "already given: nothing changed"
    who, err = _call(client, tok["access_token"], "careers_whoami")
    assert not err and who["connector"] == "studybuddy-careers"
    careers.switch(app_engine, sid, True)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                       "VALUES (:s, 'job_fit', 'gate', 'Acme', '{}'::jsonb, 'queued')"), {"s": sid})
    assert careers.grant(app_engine, sid, False) and not _granted(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        assert not careers.is_on(c, sid), "taken away, Careers is switched off"
    assert _parked(app_engine, sid) == ["needs_you"], "its waiting work is parked, as switching off parks it"
    said, err = _call(client, tok["access_token"], "careers_whoami")
    assert err and "invite-only" in said


def test_an_admin_gives_and_takes_away_access_from_the_account_page(owner_engine, app_engine, billing_engine,
                                                                     migrated_db):
    sid = _student(owner_engine, f"g{uuid.uuid4().hex[:6]}@y.edu", state="active")
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    page = cl.get(f"/admin/accounts/{sid}").text
    assert "Give Careers access" in page and "Take Careers access away" not in page
    first = _act(cl, sid, "careers_grant", confirm=False)
    assert "StudyBuddy Careers" in first.text and not _granted(app_engine, sid), "the first press changes nothing"
    assert _act(cl, sid, "careers_grant").status_code == 303 and _granted(app_engine, sid)
    assert "Take Careers access away" in cl.get(f"/admin/accounts/{sid}").text
    assert _act(cl, sid, "careers_revoke").status_code == 303 and not _granted(app_engine, sid)
    assert [a for a, _ in _log(billing_engine, sid)] == ["careers_revoke", "careers_grant"]


def test_only_an_admin_gives_access(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_admin import _client
    sid = _student(owner_engine, f"h{uuid.uuid4().hex[:6]}@y.edu", state="active")
    student = _client(migrated_db, app_engine, billing_engine, f"s{uuid.uuid4().hex[:6]}@y.edu", admin_email="x@y.edu")
    assert _act(student, sid, "careers_grant").status_code == 403
    assert not _granted(app_engine, sid)


def test_the_migration_gives_only_the_admins_access_and_switches_everyone_else_off(pg_cluster, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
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
    command.downgrade(cfg, "0147")
    owner = create_engine(url)
    with owner.begin() as c:
        ids = {who: c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, :e) RETURNING id"),
                              {"g": uuid.uuid4().hex, "e": f"{who}@y.edu"}).scalar_one() for who in ("Ari", "other")}
        c.execute(text("UPDATE preferences SET careers_on = true"))
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                       "VALUES (:s, 'job_fit', 'gate', 'Acme', '{}'::jsonb)"), {"s": ids["other"]})
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", " ari@y.edu ")
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        rows = {r.email: (r.careers_granted, r.careers_on) for r in c.execute(text(
            "SELECT s.email, p.careers_granted, p.careers_on FROM students s JOIN preferences p ON p.student_id = s.id"))}
        status = c.execute(text("SELECT status, needs_you FROM work_items")).one()
    assert rows == {"Ari@y.edu": (True, True), "other@y.edu": (False, False)}
    assert tuple(status) == ("needs_you", careers.PARKED)
    owner.dispose()


def test_the_school_connector_refuses_careers_work_without_access(client, app_engine):
    from tests.server.test_connector import _tool
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    token = tok["access_token"]
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                              "VALUES (:s, 'job_fit', 'gate', 'Acme', '{}'::jsonb) RETURNING id"), {"s": sid}).scalar_one()
    for name, args in (("submit_job_fit", {"id": str(item)}), ("get_item", {"id": str(item)}),
                       ("submit_draft", {"id": str(item), "kind": "doc", "content": "x"}),
                       ("studybuddy_write", {"what": "company_research", "args": {}}),
                       ("studybuddy_write", {"what": "voice", "args": {}}), ("company_research", {}),
                       ("studybuddy_read", {"what": "careers"})):
        said, err = _tool(client, token, name, args)
        assert err and "invite-only" in said, name
    said, err = _tool(client, token, "get_item", {"id": str(uuid.uuid4())})
    assert err and "invite-only" not in said, "an item that is not Careers work is refused as it always was"
    careers.grant(app_engine, sid, True)
    said, err = _tool(client, token, "get_item", {"id": str(item)})
    assert not err, said


def test_the_careers_pages_refuse_an_admin_without_access(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_admin import _client
    from tests.server.test_connector import _csrf
    email = f"c{uuid.uuid4().hex[:6]}@y.edu"
    cl = _client(migrated_db, app_engine, billing_engine, email, admin_email=email)
    assert cl.get("/careers", follow_redirects=False).status_code == 403
    assert cl.get("/careers/applications", follow_redirects=False).status_code == 403
    r = cl.post("/careers/outcome", data={"csrf": _csrf(cl), "key": "k", "mark": "offer"}, follow_redirects=False)
    assert r.status_code == 403
    assert cl.post("/careers/switch", data={"csrf": _csrf(cl), "on": "1"}, follow_redirects=False).status_code == 403


def test_the_migration_gives_nobody_access_without_admin_emails(pg_cluster, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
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
    command.downgrade(cfg, "0147")
    owner = create_engine(url)
    with owner.begin() as c:
        c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'a@y.edu')"), {"g": uuid.uuid4().hex})
        c.execute(text("UPDATE preferences SET careers_on = true"))
    monkeypatch.delenv("STUDYBUDDY_ADMIN_EMAILS", raising=False)
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text("SELECT careers_granted, careers_on FROM preferences")).one() == (False, False)
    owner.dispose()


def test_school_forms_and_pages_are_not_careers_work(client, app_engine):
    from studybuddy_server import tools
    _sign_in(client)
    sid = _sid(client, app_engine)
    for name, args in (("studybuddy_write", {"what": "form", "args": {"action": "/onboarding/canvas", "fields": {}}}),
                       ("studybuddy_write", {"what": "form", "args": {"action": f"/review/{uuid.uuid4()}", "fields": {}}}),
                       ("form", {"action": "/settings/classes"}), ("studybuddy_read", {"what": "page", "args": {"path": "/"}}),
                       ("list_work", {}), ("whoami", {}), ("get_item", {"id": str(uuid.uuid4())})):
        assert not tools._careers_refused(app_engine, sid, name, args), name


def test_a_careers_draft_is_not_found_without_access_and_found_with_it(client, app_engine):
    _sign_in(client)
    sid = _sid(client, app_engine)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              "VALUES (:s, 'tailored_resume', 'gate', 'Acme', '{}'::jsonb, 'done') RETURNING id"),
                         {"s": sid}).scalar_one()
        sub = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                             "VALUES (:s, :i, 'doc', 1, 'h', '# Resume') RETURNING id"), {"s": sid, "i": item}).scalar_one()
    for path in (f"/work/{sub}", f"/work/{sub}/edit", f"/work/{sub}.md"):
        assert client.get(path, follow_redirects=False).status_code == 404, path
    careers.grant(app_engine, sid, True)
    assert client.get(f"/work/{sub}", follow_redirects=False).status_code != 404


def test_taken_away_a_careers_drafts_diagrams_are_not_served_and_a_school_ones_are(client, app_engine):
    from studybuddy_server import documents
    _sign_in(client)
    sid = _sid(client, app_engine)
    careers.grant(app_engine, sid, True)
    job, school = "graph TD; Offer-->Pay", "graph TD; Cell-->Mitosis"
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              "VALUES (:s, 'offer_review', 'gate', 'Acme', '{}'::jsonb, 'done') RETURNING id"),
                         {"s": sid}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                       "VALUES (:s, :i, 'doc', 1, 'h', :t)"), {"s": sid, "i": item, "t": f"```mermaid\n{job}\n```\n"})
        for src in (job, school):
            c.execute(text("INSERT INTO diagram_cache (student_id, source_hash, png) VALUES (:s, :h, :p)"),
                      {"s": sid, "h": documents.source_hash(src), "p": png})
    assert client.get(f"/diagram/{documents.source_hash(job)}.png").status_code == 200
    careers.grant(app_engine, sid, False)
    assert client.get(f"/diagram/{documents.source_hash(job)}.png").status_code == 404
    assert client.get(f"/diagram/{documents.source_hash(school)}.png").status_code == 200


def test_a_careers_diagram_drawn_after_access_is_taken_away_is_not_kept(client, app_engine):
    from studybuddy_server import documents
    from tests.server.test_diagrams import PNG
    _sign_in(client)
    sid = _sid(client, app_engine)
    careers.grant(app_engine, sid, True)

    def revoked_mid_render(source: str) -> bytes:      # the admin takes access away while the picture is drawn
        careers.grant(app_engine, sid, False)
        return PNG
    src = "graph TD; Offer-->Signing"
    assert documents.DiagramCache(app_engine, sid, revoked_mid_render, careers=True).png(src) is not None, \
        "this download still gets its picture"
    assert client.get(f"/diagram/{documents.source_hash(src)}.png").status_code == 404, "but it is not kept"
    school = "graph TD; Atom-->Bond"
    assert documents.DiagramCache(app_engine, sid, lambda s: PNG).png(school) is not None
    assert client.get(f"/diagram/{documents.source_hash(school)}.png").status_code == 200, "a school one is"
