"""The directory reviewer's way in (decision 2026-11-03): one fixed account, a password from a
Fly secret, a chooser on a signed-out connect, and sample classes that no night ever runs on."""
import base64
import dataclasses
import os
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from studybuddy_server import auth, crypto, demo, demo_term, jobs
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import student_scope
from studybuddy_server.settings import ServerSettings
from tests.server.test_connector import REDIRECT, _connect, _pkce, _tool

PASSWORD = "correct horse battery staple"


def _client(app_engine: Engine, migrated_db, password: str = PASSWORD) -> TestClient:
    raw = "k1:" + base64.b64encode(os.urandom(32)).decode()
    s = ServerSettings(database_url=migrated_db["app"], base_url="http://testserver",
                       google_client_id="c", google_client_secret="s",
                       master_keys=crypto.MasterKeys.from_env(raw), csrf_secret="csrf-secret",
                       secure_cookies=False, admin_emails=("boss@y.edu",),
                       reviewer_password=auth.reviewer_hash(password) if password else "")
    deps = Deps(settings=s, engine=app_engine, prove=lambda o, t: "4242", courses=lambda o, t, u: [],
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "c@y.edu", "Cy"))
    return TestClient(create_app(deps), follow_redirects=False)


def _authorize_query(cl: TestClient) -> dict:
    cid = cl.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": [REDIRECT]}).json()["client_id"]
    return {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "state": "xyz",
            "code_challenge": _pkce()[1], "code_challenge_method": "S256"}


def _post(cl: TestClient, form: dict):
    """The form as a browser sends it: opened first, so it carries the page's sign-in token."""
    token = re.search(r"name=csrf value='([^']+)'", cl.get("/reviewer").text).group(1)
    return cl.post("/reviewer", data={**form, "csrf": token})


def _reviewer_sid(owner_engine: Engine) -> uuid.UUID:
    with owner_engine.begin() as c:
        return c.execute(text("SELECT id FROM students WHERE google_sub = :s"), {"s": demo.REVIEWER_SUB}).scalar_one()


def test_the_hash_checks_the_password_and_nothing_else():
    stored = auth.reviewer_hash(PASSWORD)
    assert stored.startswith("scrypt$") and PASSWORD not in stored
    assert auth.reviewer_ok(stored, PASSWORD)
    assert not auth.reviewer_ok(stored, PASSWORD + "x") and not auth.reviewer_ok("", PASSWORD)
    assert not auth.reviewer_ok("garbage", PASSWORD)


def test_without_the_secret_there_is_no_reviewer_door(app_engine, migrated_db):
    cl = _client(app_engine, migrated_db, password="")
    assert cl.get("/reviewer").status_code == 404
    assert cl.post("/reviewer", data={"email": demo.REVIEWER_EMAIL, "password": PASSWORD}).status_code == 404
    r = cl.get("/oauth/authorize", params=_authorize_query(cl))
    assert r.status_code == 303 and r.headers["location"] == "/auth/google"


def test_a_signed_out_connect_offers_google_or_reviewer(app_engine, migrated_db):
    cl = _client(app_engine, migrated_db)
    q = _authorize_query(cl)
    r = cl.get("/oauth/authorize", params=q)
    assert r.status_code == 200
    assert "href='/auth/google'" in r.text and "href='/reviewer'" in r.text
    back = urlsplit(cl.cookies.get("studybuddy_after_login").strip('"'))
    assert back.path == "/oauth/authorize" and parse_qs(back.query)["client_id"] == [q["client_id"]]


def test_the_reviewer_signs_in_and_comes_back_to_the_connect(owner_engine, app_engine, migrated_db):
    cl = _client(app_engine, migrated_db)
    q = _authorize_query(cl)
    cl.get("/oauth/authorize", params=q)
    page = cl.get("/reviewer")
    assert page.status_code == 200 and "type=password" in page.text
    r = _post(cl, {"email": demo.REVIEWER_EMAIL.upper(), "password": PASSWORD})
    assert r.status_code == 303 and r.headers["location"].startswith("http://testserver/oauth/authorize?")
    again = cl.get(r.headers["location"])
    assert again.status_code == 200 and f"Signed in as <b>{demo.REVIEWER_EMAIL}</b>" in again.text
    assert cl.get("/admin").status_code in (403, 404)
    with owner_engine.begin() as c:
        granted = c.execute(text("SELECT p.careers_granted FROM students s JOIN preferences p ON p.student_id = s.id "
                                     "WHERE s.google_sub = :s"), {"s": demo.REVIEWER_SUB}).scalar()
    assert not granted


def test_a_post_from_another_site_signs_nobody_in(app_engine, migrated_db):
    """Login CSRF (Codex, 2026-11-03): a page elsewhere that knows the password must not swap a
    student's session for the reviewer's. The form's token is tied to a cookie only this site sets."""
    cl = _client(app_engine, migrated_db)
    cl.get("/auth/google")
    cl.get(f"/auth/google/callback?code=ok&state={cl.cookies.get('studybuddy_oauth_state')}")
    mine = cl.cookies.get(auth.COOKIE)
    for form in ({}, {"csrf": "forged"}, {"csrf": "é"}):
        r = cl.post("/reviewer", data={"email": demo.REVIEWER_EMAIL, "password": PASSWORD, **form})
        assert r.status_code == 403 and cl.cookies.get(auth.COOKIE) == mine
    other = _client(app_engine, migrated_db)
    stolen = re.search(r"name=csrf value='([^']+)'", other.get("/reviewer").text).group(1)
    r = cl.post("/reviewer", data={"email": demo.REVIEWER_EMAIL, "password": PASSWORD, "csrf": stolen})
    assert r.status_code == 403 and cl.cookies.get(auth.COOKIE) == mine


def test_a_wrong_password_is_refused_and_many_lock_the_door(app_engine, migrated_db):
    cl = _client(app_engine, migrated_db)
    r = _post(cl, {"email": demo.REVIEWER_EMAIL, "password": "nope"})
    assert r.status_code == 401 and auth.COOKIE not in cl.cookies
    r = _post(cl, {"email": "someone@y.edu", "password": PASSWORD})
    assert r.status_code == 401 and auth.COOKIE not in cl.cookies
    for _ in range(demo.MAX_FAILURES):
        _post(cl, {"email": demo.REVIEWER_EMAIL, "password": "nope"})
    r = _post(cl, {"email": demo.REVIEWER_EMAIL, "password": PASSWORD})
    assert r.status_code == 429 and auth.COOKIE not in cl.cookies


def test_the_seeded_reviewer_is_never_run_and_never_queued(owner_engine, app_engine):
    sid = demo.seed_reviewer(owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM jobs WHERE student_id = :s"), {"s": sid})
        c.execute(text("SELECT enqueue_nights(:t)"), {"t": datetime(2030, 1, 1, 23, tzinfo=timezone.utc)})
        assert not c.execute(text("SELECT count(*) FROM jobs WHERE student_id = :s"), {"s": sid}).scalar()
        uni = c.execute(text("SELECT u.slug FROM students s JOIN universities u ON u.id = s.university_id "
                             "WHERE s.id = :s"), {"s": sid}).scalar_one()
        names = sorted(c.execute(text("SELECT co.name FROM enrolments e JOIN courses co ON co.id = e.course_id "
                                      "WHERE e.student_id = :s"), {"s": sid}).scalars())
    assert not jobs.request_now(app_engine, sid)
    assert uni == demo.DEMO_UNIVERSITY["slug"]
    assert names == sorted(n for _, _, n in demo.REVIEWER_COURSES)


def test_reseeding_refreshes_the_work_and_shuts_out_earlier_reviewers(owner_engine, app_engine, migrated_db):
    """A re-seed before each submission also signs out every browser and agent the last reviewer
    connected (security review, 2026-11-03): one directory's reviewer never keeps the next one's account."""
    cl = _client(app_engine, migrated_db)
    first = demo.seed_reviewer(owner_engine)
    _post(cl, {"email": demo.REVIEWER_EMAIL, "password": PASSWORD})
    _, tok = _connect(cl)
    from studybuddy_server import helper
    shortcut = helper.issue(app_engine, first, "shortcut")
    assert helper.bearer_student(app_engine, f"Bearer {shortcut}") == first
    with owner_engine.begin() as c:
        old = set(c.execute(text("SELECT id FROM work_items WHERE student_id = :s"), {"s": first}).scalars())
    assert demo.seed_reviewer(owner_engine) == first
    with owner_engine.begin() as c:
        new = set(c.execute(text("SELECT id FROM work_items WHERE student_id = :s"), {"s": first}).scalars())
        cards = c.execute(text("SELECT count(*) FROM cards WHERE student_id = :s"), {"s": first}).scalar()
        sessions = c.execute(text("SELECT count(*) FROM sessions WHERE student_id = :s"), {"s": first}).scalar()
    assert len(new) == len(old) and not (old & new) and cards == len(demo_term.CARDS) and sessions == 0
    assert cl.get("/oauth/authorize", params=_authorize_query(cl)).status_code == 200   # signed out: the chooser
    r = cl.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": "whoami", "arguments": {}}},
                headers={"Authorization": f"Bearer {tok['access_token']}"})
    assert r.status_code == 401
    assert helper.bearer_student(app_engine, f"Bearer {shortcut}") is None


def test_the_reviewer_password_must_be_long():
    try:
        demo.password_hash("short-password")
    except ValueError:
        pass
    else:
        raise AssertionError("a short reviewer password was hashed")
    assert auth.reviewer_ok(demo.password_hash("x" * demo.MIN_PASSWORD), "x" * demo.MIN_PASSWORD)


def test_the_reviewers_agent_does_the_whole_run(owner_engine, app_engine, migrated_db):
    """The state no other student is in: Canvas linked by id, no token. Every gate must still open."""
    cl = _client(app_engine, migrated_db)
    sid = demo.seed_reviewer(owner_engine)
    _post(cl, {"email": demo.REVIEWER_EMAIL, "password": PASSWORD})
    _, tok = _connect(cl)
    who, err = _tool(cl, tok["access_token"], "whoami")
    assert not err, who
    work, err = _tool(cl, tok["access_token"], "list_work")
    # The demo term's notes were written by a run that reported, so the whole queue is offered, not a first run's
    # three; goal is set, so no setup hold follows.
    # Every assignment but the midterm (no prompt, nothing to draft), and the lecture left to write up.
    assert not err and len(work) == len(demo_term.ASSIGNMENTS) - 1 + 1, work
    notes = next(i for i in work if i["kind"] == "notes")
    item, err = _tool(cl, tok["access_token"], "get_item", {"id": notes["id"]})
    assert not err, item
    good = {"chapter": "Ch 3", "notes_markdown": "## Takeaway\n\nSupply meets demand.\n\n## Core ideas\n\n### Why?",
            "quiz": [{"question": f"q{n}", "answer": "a"} for n in range(5)],
            "mermaid": ["graph TD\n  A[Price] -->|sets| B[Quantity]"]}
    out, err = _tool(cl, tok["access_token"], "submit_notes", {**good, "id": notes["id"]})
    assert not err, out
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM submissions")).scalar_one() == len(demo_term.NOTES) + 1
    home = cl.get("/")
    assert home.status_code != 303 or home.headers["location"] != "/onboarding"


def test_a_burst_of_guesses_checks_no_more_passwords_than_the_brake_allows(app_engine, migrated_db, monkeypatch):
    """Each check is a 16 MiB scrypt (Codex, 2026-11-03): a burst reserves its tries before checking,
    and only a few checks run at once, so it cannot slip past the brake or flood the machine's memory."""
    import threading
    import time
    checks, real = [], auth.reviewer_ok

    def slow(stored, password):
        checks.append(1)
        time.sleep(0.2)
        return real(stored, password)
    monkeypatch.setattr(auth, "reviewer_ok", slow)
    app = _client(app_engine, migrated_db).app
    codes: list[int] = []
    threads = [threading.Thread(target=lambda: codes.append(
        _post(TestClient(app, follow_redirects=False), {"email": demo.REVIEWER_EMAIL, "password": "nope"}).status_code))
        for _ in range(3 * demo.MAX_FAILURES)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(checks) <= demo.MAX_FAILURES and set(codes) <= {401, 429} and 429 in codes


def test_a_sign_in_turned_away_as_busy_is_not_counted_as_a_wrong_one(app_engine, migrated_db, monkeypatch):
    """Codex, 2026-11-03: a try refused only because two checks were running must not stay in the brake,
    or a burst of right passwords would shut the door on the next one."""
    import threading
    import time
    real = auth.reviewer_ok

    def slow(stored, password):
        time.sleep(0.2)
        return real(stored, password)
    monkeypatch.setattr(auth, "reviewer_ok", slow)
    app = _client(app_engine, migrated_db).app
    codes: list[int] = []
    threads = [threading.Thread(target=lambda: codes.append(
        _post(TestClient(app, follow_redirects=False), {"email": demo.REVIEWER_EMAIL, "password": PASSWORD}).status_code))
        for _ in range(3 * demo.MAX_FAILURES)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert 303 in codes and 429 in codes
    later = TestClient(app, follow_redirects=False)
    for _ in range(demo.MAX_FAILURES - 1):          # real wrong guesses, still under the brake
        assert _post(later, {"email": demo.REVIEWER_EMAIL, "password": "nope"}).status_code == 401
    assert _post(later, {"email": demo.REVIEWER_EMAIL, "password": PASSWORD}).status_code == 303


def test_a_refresh_that_cannot_revoke_publishes_nothing_new(owner_engine, monkeypatch):
    """Codex, 2026-11-03: old access is ended before the new work lands, so a failed revoke leaves the
    old week in place rather than handing fresh work to agents that should have been cut off."""
    from studybuddy_server import oauth
    sid = demo.seed_reviewer(owner_engine)
    with owner_engine.begin() as c:
        before = set(c.execute(text("SELECT id FROM work_items WHERE student_id = :s"), {"s": sid}).scalars())

    def broken(engine, student_id):
        raise RuntimeError("revoke failed")
    monkeypatch.setattr(oauth, "revoke_all", broken)
    try:
        demo.seed_reviewer(owner_engine)
    except RuntimeError:
        pass
    else:
        raise AssertionError("the refresh went on without revoking")
    with owner_engine.begin() as c:
        after = set(c.execute(text("SELECT id FROM work_items WHERE student_id = :s"), {"s": sid}).scalars())
    assert after == before


def test_the_reviewer_can_file_a_homework_pdf_for_a_sample_class(owner_engine, app_engine, migrated_db):
    """Train 28 review (Codex, 2026-11-03): the sample classes carry codes the way Canvas writes them,
    SUBJ-NUMBER, so the Upload page's class matches what filing checks and a reviewer's homework PDF lands."""
    from studybuddy_server import upload
    from tests.server.test_upload import _held, _up
    from tests.server.test_upload_assignment import _homework, _hw_pdf
    cl = _client(app_engine, migrated_db)
    sid = demo.seed_reviewer(owner_engine)
    _post(cl, {"email": demo.REVIEWER_EMAIL, "password": PASSWORD})
    with student_scope(app_engine, sid) as c:
        offered = sorted(upload._courses(c, sid)[0])
    assert offered and set(offered) <= helper_codes(app_engine, sid)
    before = len(_homework(app_engine, sid))
    _up(cl, files=[("hw3.pdf", _hw_pdf())])
    row = next(r for r in _held(app_engine, sid) if r.state == "pending")
    r = cl.post("/upload/file", data={"csrf": auth.csrf_token("csrf-secret", cl.cookies.get(auth.COOKIE)),
                                      f"kind-{row.id}": "assignment", f"course-{row.id}": offered[0],
                                      f"day-{row.id}": "2030-01-15"})
    assert r.status_code == 303
    assert [h.state for h in _held(app_engine, sid) if h.id == row.id] == ["filed"]
    assert len(_homework(app_engine, sid)) == before + 1


def helper_codes(app_engine, sid):
    from studybuddy_server import helper
    return helper.course_codes(app_engine, sid)
