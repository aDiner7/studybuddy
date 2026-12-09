"""Account export and deletion from Settings (decision 2026-09-07, retention)."""
from __future__ import annotations

import io
import json
import uuid
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from studybuddy_server import account, auth, google_mirror
from studybuddy_server.db import shared_scope, student_scope
from studybuddy_server.app import Deps, create_app
from tests.server.test_app import _csrf, _fake_verify, _pass_setup, _prove_ok, _settings, _sign_in


def _app(migrated_db, app_engine, revoked: list, deleted: list) -> tuple[TestClient, Deps]:
    def canvas_delete(url, headers, timeout):
        deleted.append((url, headers["Authorization"]))
        return type("R", (), {"status_code": 200})()

    def google_revoke(url, data, timeout):
        revoked.append(data["token"])
        return type("R", (), {"status_code": 200})()
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                verify=_fake_verify(sub=uuid.uuid4().hex, email="Del@Example.edu"), prove=_prove_ok,
                courses=lambda o, t, u: [], google_revoke=google_revoke, canvas_delete=canvas_delete)
    return TestClient(create_app(deps), follow_redirects=False), deps


def _seed(owner_engine: Engine, sid: uuid.UUID) -> None:
    with owner_engine.begin() as c:
        item = c.execute(text(
            "INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
            "VALUES (:s, 'notes', 'h1', 'Into Thin Air / Chapter 1', '{}') RETURNING id"), {"s": sid}).scalar_one()
        c.execute(text(
            "INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
            "VALUES (:s, :i, 'notes', 1, 'c1', '# Takeaway\nThe mountain does not care.')"), {"s": sid, "i": item})


# The per-student tables deliberately left out of the zip, each with its
# reason. A new one that is not a secret must be added to account.EXPORTED,
# or test_every_per_student_table_is_exported_or_allowlisted fails. Keeping
# the reasons here, keyed to account.SECRET_TABLES, is the "allowlist with a
# reason" pattern (G6 data safety).
EXPORT_ALLOWLIST: dict[str, str] = {
    "student_secrets": "Canvas/Google tokens; a secret is revoked on deletion, never handed back.",
    "sessions": "session token hashes; a credential, not the student's data.",
    "connector_tokens": "connector OAuth token hashes; a credential.",
    "helper_tokens": "helper token hashes; a credential.",
    "oauth_codes": "short-lived OAuth authorization-code hashes; a credential.",
    "oauth_pregrants": "a two-minute press standing in for the Connect press; authorization state, not data.",
    "revoked_families": "revoked token-family ids; a security record, not data.",
    "feeds": "the feed secret hash; a credential.",
    "diagram_cache": "rendered-diagram cache keyed on a source hash; derived and refetchable.",
    "canvas_click_used": "one-time canvas-click nonces; a security record.",
    "companion_use": "a daily count of Mac companion calls; a spending guard, with no content.",
    "companion_links": "the Mac app's live socket lease (generation, machine, sign-in family); a session record.",
    "companion_runs": "screen-run starts and outcomes with their times; a security record, nothing of the screen.",
}


def _per_student_tables(owner_engine: Engine) -> set[str]:
    with owner_engine.connect() as c:
        return {r[0] for r in c.execute(text(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind = 'r' AND EXISTS (SELECT 1 FROM pg_attribute a "
            "WHERE a.attrelid = c.oid AND a.attname = 'student_id' AND NOT a.attisdropped)"))}


def test_export_allowlist_matches_the_code_and_states_reasons() -> None:
    assert set(EXPORT_ALLOWLIST) == account.SECRET_TABLES, (
        "EXPORT_ALLOWLIST and account.SECRET_TABLES disagree; update both together")
    for name, reason in EXPORT_ALLOWLIST.items():
        assert reason and reason.strip(), f"allowlist entry {name} needs a reason"


def test_every_per_student_table_is_exported_or_allowlisted(owner_engine: Engine) -> None:
    """Every table with a student_id column is either in the export zip or
    named a secret with a reason. A new private table that is neither fails here."""
    per_student = _per_student_tables(owner_engine)
    missing = per_student - set(account.EXPORTED) - account.SECRET_TABLES
    assert missing == set(), f"per-student tables missing from the export: {sorted(missing)}"
    assert set(account.EXPORTED) & account.SECRET_TABLES == set(), (
        "a table is both exported and named secret")
    # No stale names on either list: everything exported or hidden is a real
    # per-student table (so a dropped or de-scoped table cannot linger).
    assert set(account.EXPORTED) <= per_student, (
        f"EXPORTED names that are not per-student tables: {sorted(set(account.EXPORTED) - per_student)}")
    assert account.SECRET_TABLES <= per_student, (
        f"SECRET_TABLES names that are not per-student tables: {sorted(account.SECRET_TABLES - per_student)}")


def test_export_then_delete_revokes_destroys_and_removes(migrated_db, app_engine: Engine,
                                                        owner_engine: Engine) -> None:
    revoked, deleted = [], []
    client, deps = _app(migrated_db, app_engine, revoked, deleted)
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    token = "1721~abcDEF123xyz"
    assert client.post("/onboarding/canvas", data={"token": token, "university": "yu",
                                                    "csrf": _csrf(client)}).status_code == 200
    _pass_setup(client, app_engine)
    google_mirror.store(app_engine, deps.settings.master_keys, sid, "refresh-xyz", "s@gmail.com")
    _seed(owner_engine, sid)

    r = client.get("/settings/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "tables/students.json" in names and "tables/submissions.json" in names
    assert "tables/student_secrets.json" not in names and "tables/sessions.json" not in names
    work = [n for n in names if n.startswith("work/Into-Thin-Air-Chapter-1-")]
    assert len(work) == 1 and work[0].endswith("/notes-v1.md")
    assert z.read(work[0]).decode().startswith("# Takeaway")
    assert json.loads(z.read("tables/students.json"))[0]["email"] == "Del@Example.edu"
    assert b"refresh-xyz" not in r.content and token.encode() not in r.content

    page = client.get("/?tab=settings").text
    assert "/settings/export" in page and "Delete my account" in page

    # Two presses, no typed email (2026-09-29): the first opens "Yes, delete", only the second posts it.
    assert "name=confirm value=yes" in page and "placeholder=" not in page.split("Delete my account")[1][:400]
    for bad_confirm in ("", "del@example.edu"):
        bad = client.post("/settings/delete", data={"csrf": _csrf(client), "confirm": bad_confirm})
        assert bad.status_code == 400 and auth.resolve(app_engine, client.cookies.get(auth.COOKIE)) == sid

    cookie = client.cookies.get(auth.COOKIE)
    ok = client.post("/settings/delete", data={"csrf": _csrf(client), "confirm": "yes"})
    assert ok.status_code == 200 and "Your account is deleted" in ok.text and "Revoke them yourself" not in ok.text
    # Not a dead end (Ari, 2026-10-01): the page links home, which is the marketing page once signed out.
    assert "<a href='/'>" in ok.text
    assert deleted == [("https://canvas.yu.edu/api/v1/users/self/tokens/1721", f"Bearer {token}")] \
        or deleted[0][0].endswith("/api/v1/users/self/tokens/1721")
    assert revoked == ["refresh-xyz"]
    assert auth.resolve(app_engine, cookie) is None
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM students WHERE id = :s"), {"s": sid}).scalar() == 0
        for table in ("student_secrets", "submissions", "work_items", "sessions", "enrolments"):
            assert c.execute(text(f"SELECT count(*) FROM {table} WHERE student_id = :s"),
                             {"s": sid}).scalar() == 0, table
    client.cookies.set(auth.COOKIE, cookie)
    assert client.post("/settings/delete", data={"csrf": auth.csrf_token("csrf-secret", cookie),
                                                 "confirm": "yes"}).status_code == 403


def test_a_token_without_a_hint_is_not_sent_anywhere() -> None:
    calls = []
    assert account.destroy_canvas_token("nohint", "https://c", delete=lambda *a, **k: calls.append(a)) is False
    assert calls == []


def test_deletion_of_an_unlinked_account_still_removes_it(app_engine: Engine, owner_engine: Engine,
                                                         migrated_db) -> None:
    from tests.server.test_app import _settings as st
    with owner_engine.begin() as c:
        sid = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'u@x.edu') RETURNING id"),
                        {"g": uuid.uuid4().hex}).scalar_one()
    done = account.delete_account(app_engine, st(migrated_db["app"]).master_keys, sid,
                                  canvas_delete=lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    assert done == {"canvas": False, "google": False, "connector": 0, "helper": 0, "deleted": True}


def test_the_door_only_deletes_the_student_the_connection_is_scoped_to(app_engine: Engine,
                                                                       two_students) -> None:
    a, b = two_students
    with student_scope(app_engine, a) as c:
        assert c.execute(text("SELECT delete_account(:s)"), {"s": b}).scalar_one() == 0
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT delete_account(:s)"), {"s": b}).scalar_one() == 0
    with student_scope(app_engine, b) as c:
        assert c.execute(text("SELECT delete_account(:s)"), {"s": b}).scalar_one() == 1


def test_a_failed_revocation_is_told_to_the_student(migrated_db, app_engine: Engine, owner_engine: Engine) -> None:
    revoked, deleted = [], []
    client, deps = _app(migrated_db, app_engine, revoked, deleted)
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    client.post("/onboarding/canvas", data={"token": "9~zz", "university": "yu", "csrf": _csrf(client)})
    google_mirror.store(app_engine, deps.settings.master_keys, sid, "refresh-1", "s@gmail.com")
    deps2 = Deps(settings=deps.settings, engine=app_engine, verify=deps.verify, prove=_prove_ok, courses=deps.courses,
                 google_revoke=lambda url, data, timeout: type("R", (), {"status_code": 400})(),
                 canvas_delete=lambda url, headers, timeout: (_ for _ in ()).throw(TimeoutError))
    client2 = TestClient(create_app(deps2), follow_redirects=False)
    client2.cookies.set(auth.COOKIE, client.cookies.get(auth.COOKIE))
    r = client2.post("/settings/delete", data={"csrf": _csrf(client2), "confirm": "yes"})
    assert r.status_code == 200 and "Revoke them yourself" in r.text and "Canvas:" in r.text and "Google:" in r.text
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM students WHERE id = :s"), {"s": sid}).scalar() == 0


def test_a_token_student_s_first_extension_listing_cancels_the_token_at_canvas(migrated_db, app_engine):
    """Codex pass 8, P2 (decision 2026-11-27): the listing that moves a token student to the extension deletes the
    old token at Canvas after it answers, so no working credential is left with nobody holding it."""
    from tests.server.test_extension import _cid, _snapshot
    revoked, deleted = [], []
    client, _ = _app(migrated_db, app_engine, revoked, deleted)
    _sign_in(client)
    client.post("/onboarding/canvas", data={"token": "1721~oldtokenvalue", "university": "yu", "csrf": _csrf(client)})
    page = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    token = page.text.split("name=studybuddy-extension-token content='")[1].split("'")[0]
    r = client.post("/canvas/ext/snapshot", content=_snapshot(_cid(), user=4242).model_dump_json(),
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    assert deleted == [("https://yu.instructure.com/api/v1/users/self/tokens/1721", "Bearer 1721~oldtokenvalue")]
    r = client.post("/canvas/ext/snapshot", content=_snapshot(_cid(), user=4242).model_dump_json(),
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and len(deleted) == 1, "nothing left to cancel"
