"""A chapter can be shared with the class (decision 2026-10-06).

A student makes one link to one chapter's notes. A classmate opens it signed
out: the notes, the quiz's questions, and one way in, the sharer's referral
link. Only notes: a draft or a mock exam is refused by the database door, not
the page. The link is unlisted, can be turned off, and goes with the account.
"""
import json
import re
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from studybuddy_server import auth
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import student_scope

from tests.server.test_dashboard import _csrf, _seed, _settings, client  # noqa: F401  (client is a fixture)

QUIZ = [{"question": "Which law links force and mass?", "answer": "SECRET-ANSWER-NEWTON"}]
NOTES = ("# Ch 4\n\n```mermaid\nflowchart TD\n  A --> B\n```\n\n## Takeaway\n\n"
         "Momentum is conserved in a closed system.\n")


def _chapter(app_engine, sid) -> uuid.UUID:
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM work_items WHERE kind = 'notes' LIMIT 1")).scalar_one()
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'notes', :c, :h, 'PHY-1021: Chapter 4', '{}', 'done') RETURNING id"),
                         {"s": sid, "c": course, "h": uuid.uuid4().hex}).scalar_one()
        return c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                              "VALUES (:s, :i, 'notes', 1, :h, :t, :m) RETURNING id"),
                         {"s": sid, "i": item, "h": uuid.uuid4().hex, "t": NOTES,
                          "m": json.dumps({"chapter": "Chapter 4", "quiz": QUIZ})}).scalar_one()


def _share(client, sub, anonymous=False) -> str:
    data = {"csrf": _csrf(client), **({"anonymous": "1"} if anonymous else {})}
    r = client.post(f"/chapter/{sub}/share", data=data)
    assert r.status_code == 303 and r.headers["location"] == f"/chapter/{sub}/share"
    page = client.get(f"/chapter/{sub}/share").text
    return re.search(r"/n/([A-Za-z0-9_-]{20,})", page)[1]


def _visitor(app_engine, migrated_db, sub=None) -> TestClient:
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                verify=lambda code, uri: auth.GoogleIdentity(sub or uuid.uuid4().hex, "v@y.edu", "Vee Visitor"),
                prove=lambda o, t: "4242")
    return TestClient(create_app(deps), follow_redirects=False)


def _row(owner_engine, token):
    with owner_engine.connect() as c:
        return c.execute(text("SELECT views, signups, revoked_at FROM shared_notes WHERE token = :t"),
                         {"t": token}).one()


def test_a_classmate_reads_a_shared_chapter_signed_out(owner_engine, app_engine, client, migrated_db):
    sid = _seed(owner_engine, app_engine, client)
    sub = _chapter(app_engine, sid)
    page = client.get(f"/chapter/{sub}/share").text
    assert "Make a link" in page and "Only share if your course allows sharing notes" in page
    token = _share(client, sub)
    assert len(token) >= 20

    r = _visitor(app_engine, migrated_db).get(f"/n/{token}")
    assert r.status_code == 200
    assert "Momentum is conserved" in r.text and "Dee" in r.text, "the notes, under the sharer's first name"
    assert "Which law links force and mass?" in r.text, "the quiz's questions are open"
    assert "SECRET-ANSWER-NEWTON" not in r.text, "its answers wait for sign-up"
    assert "/diagram/" not in r.text and "flowchart" not in r.text, "a diagram is the sharer's, not drawn here"
    with owner_engine.connect() as c:
        code = c.execute(text("SELECT referral_code FROM students WHERE id = :s"), {"s": sid}).scalar_one()
    assert f"/r/{code}" in r.text, "the one way in is the sharer's referral link"
    assert 'og:description" content="Dee&#x27;s notes for PHY-1021: Chapter 4' in r.text, "the group chat's preview"
    assert "noindex" in r.headers["x-robots-tag"] and "private" in r.headers["cache-control"]
    assert _row(owner_engine, token).views == 1


def test_sharing_again_keeps_the_link_and_anonymous_hides_the_name(owner_engine, app_engine, client, migrated_db):
    sid = _seed(owner_engine, app_engine, client)
    sub = _chapter(app_engine, sid)
    token = _share(client, sub, anonymous=True)
    assert _share(client, sub) == token, "one live link a chapter"
    page = _visitor(app_engine, migrated_db).get(f"/n/{token}").text
    assert "Dee" not in page and "A classmate" in page


def test_an_anonymous_share_carries_no_referral_link(owner_engine, app_engine, client, migrated_db):
    """deepsec, 2026-11-21: the sign-up button went to /r/{code}, whose welcome page names the sharer.
    An anonymous share sends a classmate to /signup and credits no one (Ari, 2026-11-21)."""
    from studybuddy_server import shared_notes
    sid = _seed(owner_engine, app_engine, client)
    token = _share(client, _chapter(app_engine, sid), anonymous=True)
    assert shared_notes.open_link(app_engine, token).referral_code is None
    page = _visitor(app_engine, migrated_db).get(f"/n/{token}").text
    assert "/r/" not in page and "href='/signup'" in page


def test_only_your_own_notes_can_be_shared(owner_engine, app_engine, client, two_students):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        draft = c.execute(text("SELECT id FROM submissions WHERE kind = 'doc'")).scalar_one()
        # The door itself refuses a draft: a page that offered the button by mistake changes nothing.
        assert c.execute(text("SELECT share_notes(:s, false, :t)"), {"s": draft, "t": "x" * 22}).scalar() is None
    assert client.post(f"/chapter/{draft}/share", data={"csrf": _csrf(client)}).status_code == 404
    mine = _chapter(app_engine, sid)
    with student_scope(app_engine, two_students[0]) as c:
        assert c.execute(text("SELECT share_notes(:s, false, :t)"), {"s": mine, "t": "y" * 22}).scalar() is None
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM shared_notes WHERE submission_id IN (:a, :b)"),
                         {"a": draft, "b": mine}).scalar() == 0


def test_the_app_role_writes_shares_only_through_the_door(owner_engine, app_engine, client, two_students):
    sid = _seed(owner_engine, app_engine, client)
    sub = _chapter(app_engine, sid)
    _share(client, sub)
    with pytest.raises(ProgrammingError):
        with student_scope(app_engine, sid) as c:
            c.execute(text("INSERT INTO shared_notes (student_id, submission_id, token) VALUES (:s, :i, :t)"),
                      {"s": sid, "i": sub, "t": "z" * 22})
    with pytest.raises(ProgrammingError):
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE shared_notes SET views = 9999"))
    with student_scope(app_engine, two_students[0]) as c:
        assert c.execute(text("SELECT count(*) FROM shared_notes")).scalar() == 0, "another student's link is unseen"


def test_a_turned_off_link_and_a_deleted_account_are_gone(owner_engine, app_engine, client, migrated_db):
    sid = _seed(owner_engine, app_engine, client)
    sub = _chapter(app_engine, sid)
    visitor = _visitor(app_engine, migrated_db)
    token = _share(client, sub)
    r = client.post(f"/chapter/{sub}/share/off", data={"csrf": _csrf(client)})
    assert r.status_code == 303
    assert visitor.get(f"/n/{token}").status_code == 404
    assert "Make a link" in client.get(f"/chapter/{sub}/share").text
    again = _share(client, sub)
    assert again != token and visitor.get(f"/n/{again}").status_code == 200
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM students WHERE id = :s"), {"s": sid})
    assert visitor.get(f"/n/{again}").status_code == 404
    assert visitor.get("/n/not-a-real-token-at-all-xx").status_code == 404


def test_a_sign_up_from_a_shared_link_is_counted_once(owner_engine, app_engine, client, migrated_db):
    sid = _seed(owner_engine, app_engine, client)
    token = _share(client, _chapter(app_engine, sid))
    visitor = _visitor(app_engine, migrated_db)
    page = visitor.get(f"/n/{token}").text
    visitor.get(re.search(r"href='(/r/c[a-z0-9]+)'", page)[1])
    visitor.get("/auth/google")
    visitor.get(f"/auth/google/callback?code=ok&state={visitor.cookies.get('studybuddy_oauth_state')}")
    new = auth.resolve(app_engine, visitor.cookies.get(auth.COOKIE))
    assert new is not None and new != sid
    assert _row(owner_engine, token).signups == 1
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT referred_by FROM students WHERE id = :s"), {"s": new}).scalar() == sid


def test_the_reader_offers_the_share(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    sub = _chapter(app_engine, sid)
    assert f"href='/chapter/{sub}/share'" in client.get(f"/chapter/{sub}").text


def test_the_admin_sees_the_totals(owner_engine, app_engine, billing_engine, client, migrated_db):
    from studybuddy_server import admin, shared_notes
    before = shared_notes.totals(billing_engine)
    sid = _seed(owner_engine, app_engine, client)
    token = _share(client, _chapter(app_engine, sid))
    _visitor(app_engine, migrated_db).get(f"/n/{token}")
    links, views, signups = shared_notes.totals(billing_engine)
    assert (links - before[0], views - before[1], signups - before[2]) == (1, 1, 0)
    from datetime import datetime, timezone
    page = admin.home([], "", (0, 0, 0), datetime.now(timezone.utc), timezone.utc, shares=(3, 40, 2))
    assert "Shared chapters: 3 link(s), 40 open(s), 2 sign-up(s)" in page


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
    has = "SELECT to_regclass('shared_notes') IS NOT NULL"
    with owner.connect() as c:
        assert c.execute(text(has)).scalar()
        assert not c.execute(text("SELECT has_table_privilege('studybuddy_app', 'shared_notes', 'INSERT')")).scalar()
    with owner.connect() as c:
        assert not c.execute(text("SELECT has_table_privilege('studybuddy_app', 'students', 'INSERT')")).scalar()
    command.downgrade(cfg, "0094")
    with owner.connect() as c:
        assert not c.execute(text(has)).scalar()
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar()
    owner.dispose()


# Codex, 2026-10-06: the doors Codex found open, each shut.

def test_a_turned_off_link_cannot_be_turned_back_on(owner_engine, app_engine, client, migrated_db):
    sid = _seed(owner_engine, app_engine, client)
    sub = _chapter(app_engine, sid)
    token = _share(client, sub)
    client.post(f"/chapter/{sub}/share/off", data={"csrf": _csrf(client)})
    with pytest.raises(ProgrammingError):
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE shared_notes SET revoked_at = NULL WHERE token = :t"), {"t": token})
    assert _row(owner_engine, token).revoked_at is not None
    assert _visitor(app_engine, migrated_db).get(f"/n/{token}").status_code == 404


def test_the_sign_up_count_takes_only_a_referred_student_once(owner_engine, app_engine, client, two_students):
    sid = _seed(owner_engine, app_engine, client)
    token = _share(client, _chapter(app_engine, sid))
    referred, stranger = two_students
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET referred_by = :o WHERE id = :s"), {"o": sid, "s": referred})
    with app_engine.begin() as c:                   # no student in scope: nothing
        c.execute(text("SELECT count_share_signup(:t)"), {"t": token})
    with student_scope(app_engine, stranger) as c:  # not referred by the link's owner: nothing
        c.execute(text("SELECT count_share_signup(:t)"), {"t": token})
    for _ in range(3):                              # referred: once, however often it is called
        with student_scope(app_engine, referred) as c:
            c.execute(text("SELECT count_share_signup(:t)"), {"t": token})
    assert _row(owner_engine, token).signups == 1


def test_a_share_is_not_credited_for_someone_elses_referral(owner_engine, app_engine, client, migrated_db, two_students):
    sid = _seed(owner_engine, app_engine, client)
    token = _share(client, _chapter(app_engine, sid))
    other = two_students[0]
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET referral_code = :c WHERE id = :s"), {"c": f"c{uuid.uuid4().hex[:8]}", "s": other})
        code = c.execute(text("SELECT referral_code FROM students WHERE id = :s"), {"s": other}).scalar_one()
    visitor = _visitor(app_engine, migrated_db)
    visitor.get(f"/n/{token}")                      # B's link sets studybuddy_share ...
    visitor.get(f"/r/{code}")                       # ... then A's referral link sets studybuddy_ref
    visitor.get("/auth/google")
    visitor.get(f"/auth/google/callback?code=ok&state={visitor.cookies.get('studybuddy_oauth_state')}")
    new = auth.resolve(app_engine, visitor.cookies.get(auth.COOKIE))
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT referred_by FROM students WHERE id = :s"), {"s": new}).scalar() == other
    assert _row(owner_engine, token).signups == 0, "A referred them, so B's link is not credited"


def test_the_app_role_cannot_make_a_student_row(app_engine, two_students):
    """Codex, 2026-10-06 (second pass): with table-wide INSERT on students, the app role could delete a
    referred student and put the same id back with referred_by set, and count the sign-up again. A
    student is made only by the sign_in door (0096)."""
    owner, me = two_students[0], uuid.uuid4()     # the scope's own id, so row security alone allows it
    with pytest.raises(ProgrammingError, match="permission denied"):
        with student_scope(app_engine, me) as c:
            c.execute(text("INSERT INTO students (id, google_sub, email, referred_by) VALUES (:m, :g, 'x@y.edu', :r)"),
                      {"m": me, "g": uuid.uuid4().hex, "r": owner})


def _join_through(visitor, token) -> str:
    page = visitor.get(f"/n/{token}").text
    visitor.get(re.search(r"href='(/r/c[a-z0-9]+)'", page)[1])
    visitor.get("/auth/google")
    visitor.get(f"/auth/google/callback?code=ok&state={visitor.cookies.get('studybuddy_oauth_state')}")
    return visitor.cookies.get(auth.COOKIE)


def test_deleting_and_joining_again_never_counts_twice(owner_engine, app_engine, client, migrated_db):
    """Codex, 2026-10-06 (third pass): sign up through a link, delete the account, sign in again with
    the same Google account through the same link. The count is the referred accounts that exist."""
    sid = _seed(owner_engine, app_engine, client)
    token = _share(client, _chapter(app_engine, sid))
    sub = uuid.uuid4().hex
    first = auth.resolve(app_engine, _join_through(_visitor(app_engine, migrated_db, sub), token))
    assert _row(owner_engine, token).signups == 1
    with student_scope(app_engine, first) as c:
        c.execute(text("SELECT delete_account(:s)"), {"s": first})
    assert _row(owner_engine, token).signups == 0, "a deleted account is not a sign-up any more"
    again = auth.resolve(app_engine, _join_through(_visitor(app_engine, migrated_db, sub), token))
    assert again is not None and again != first
    assert _row(owner_engine, token).signups == 1
    with owner_engine.begin() as c:                 # the sharer leaves too: their link and its sign-ups go cleanly
        c.execute(text("DELETE FROM students WHERE id = :s"), {"s": sid})
        assert c.execute(text("SELECT count(*) FROM share_signups WHERE referred_student = :s"), {"s": again}).scalar() == 0
