"""Sign-in, sessions and the Canvas token step through the HTTP surface."""
import base64
import os
import re
import uuid

import pytest
import requests
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from studybuddy_server import auth, crypto
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import student_scope
from studybuddy_server.settings import ServerSettings


def _settings(url: str) -> ServerSettings:
    raw = "k1:" + base64.b64encode(os.urandom(32)).decode()
    return ServerSettings(database_url=url, base_url="http://testserver",
                          google_client_id="cid", google_client_secret="sec",
                          master_keys=crypto.MasterKeys.from_env(raw), csrf_secret="csrf-secret",
                          secure_cookies=False)


def _fake_verify(sub: str = "sub-1", email: str = "ari@example.edu") -> auth.Verifier:
    def verify(code: str, redirect_uri: str) -> auth.GoogleIdentity:
        if code == "bad":
            raise auth.AuthError("Google refused the sign-in code")
        return auth.GoogleIdentity(sub=sub, email=email, name="Ari")
    return verify


def _prove_ok(origin: str, token: str) -> str:
    assert origin == "https://yu.instructure.com"
    return "4242"


def _prove_fail(origin: str, token: str) -> str:
    raise requests.HTTPError("401")


def _courses_ok(origin: str, token: str, user_id: str) -> list[str]:
    assert (origin, user_id) == ("https://yu.instructure.com", "4242")
    return ["Physics I", "Talmud"]


def _never(origin: str, token: str) -> str:
    raise AssertionError("Canvas must not be asked for a paste that fails the shape check")


def _csrf(client: TestClient) -> str:
    return auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))


@pytest.fixture
def client(app_engine: Engine, migrated_db):
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                verify=_fake_verify(sub=uuid.uuid4().hex), prove=_prove_ok, courses=_courses_ok)
    return TestClient(create_app(deps), follow_redirects=False)


def _sign_in(client: TestClient) -> None:
    start = client.get("/auth/google")
    assert start.status_code == 303 and "accounts.google.com" in start.headers["location"]
    state = client.cookies.get("studybuddy_oauth_state")
    done = client.get(f"/auth/google/callback?code=ok&state={state}")
    assert done.status_code == 303 and done.headers["location"] == "/"
    assert client.cookies.get(auth.COOKIE)
    set_cookie = done.headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "samesite=lax" in set_cookie
    assert "path=/" in set_cookie


def _add_feed(client: TestClient) -> None:
    """Pass the calendar page (2026-09-28, one step per page): the feed is
    made, and its shown-once address is read so the next page is the agent's.
    The two quick questions (plan 2026-09-29) come first, so they are skipped."""
    client.post("/onboarding/questions", data={"skip": "1", "csrf": _csrf(client)})
    assert client.post("/feed/rotate", data={"csrf": _csrf(client)}).status_code == 303
    client.get("/onboarding")


def _pass_setup(client: TestClient, app_engine) -> None:
    """Skip the two questions and the calendar, and record the agent's first
    call: home is the dashboard from here, not the wizard (decision 2026-10-01)."""
    from studybuddy_server import milestones
    client.post("/onboarding/questions", data={"skip": "1", "csrf": _csrf(client)})
    client.post("/onboarding/calendar", data={"csrf": _csrf(client)})
    milestones.record(app_engine, auth.resolve(app_engine, client.cookies.get(auth.COOKIE)), "agent_connected")


def test_the_signup_page_is_public_and_leads_to_google(client: TestClient) -> None:
    """Decision 2026-09-14: there is no waitlist. The site's buttons land on
    /signup, which says the three steps and starts the Google sign-in; a
    student already signed in is sent on to the setup page."""
    page = client.get("/signup", headers={"user-agent": "Mozilla/5.0 (Macintosh) Chrome/131.0 Safari/537.36"})
    assert page.status_code == 200
    # Extension first since 2026-11-27: Add StudyBuddy to Chrome once the store listing is set (test_extension_first);
    # with none, as here, Continue with Google. Sign in for a returning student either way.
    assert "Continue with Google" in page.text and "href='/auth/google'" in page.text
    # One button and the price in a sentence (2026-09-16); no step list to read.
    assert "StudyBuddy is free." in page.text and "3 friends" not in page.text and "$15" not in page.text
    assert page.text.count("class='step") == 1 and "fifteen minutes" not in page.text
    _sign_in(client)
    on = client.get("/signup")
    assert on.status_code == 303 and on.headers["location"] == "/onboarding"


def test_sign_in_creates_a_waitlist_student_and_a_session(client: TestClient) -> None:
    _sign_in(client)
    page = client.get("/onboarding")
    assert page.status_code == 200
    assert "ari@example.edu · waitlist" in page.text     # the account and its state on the brand line


def test_onboarding_carries_the_rules_and_no_muse(client: TestClient) -> None:
    """Muse is retired (2026-10-03): the agent step offers Claude and ChatGPT,
    names this server's address, and the rules stand beside it."""
    _sign_in(client)
    client.post("/onboarding/canvas", data={"token": "1721~abc", "university": "yu", "csrf": _csrf(client)})
    _add_feed(client)
    page = client.get("/onboarding").text
    assert "http://testserver/mcp" in page and "muse" not in page.lower()
    assert "Never give your agent the Canvas token" in page
    assert "Review every draft before anything reaches Canvas" in page
    assert "daily message cap" not in page and "<summary>Two rules for any agent</summary>" in page


def test_bad_state_or_code_does_not_sign_in(client: TestClient) -> None:
    assert client.get("/auth/google/callback?code=ok&state=forged").status_code == 200
    assert client.cookies.get(auth.COOKIE) is None
    client.get("/auth/google")
    state = client.cookies.get("studybuddy_oauth_state")
    r = client.get(f"/auth/google/callback?code=bad&state={state}")
    assert r.status_code == 200 and "refused" in r.text
    assert client.cookies.get(auth.COOKIE) is None


def test_sign_out_invalidates_the_session(client: TestClient) -> None:
    _sign_in(client)
    cookie = client.cookies.get(auth.COOKIE)
    assert client.post("/auth/signout", data={"csrf": _csrf(client)}).status_code == 303
    client.cookies.set(auth.COOKIE, cookie)
    assert client.get("/onboarding").status_code == 303  # back to sign-in


def test_security_headers_are_on_every_response(client: TestClient) -> None:
    h = client.get("/").headers
    assert h["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in h["content-security-policy"]
    # Neither falls back to default-src: without them injected markup could
    # re-base the edit form's relative action or post it elsewhere.
    assert "base-uri 'none'" in h["content-security-policy"]
    # Chrome applies form-action to a form's redirects too, so /feed/add's
    # hand-off to the calendar app must be named or both buttons do nothing
    # (live 2026-09-25). Nothing wider than the two targets.
    assert "form-action 'self' webcal: https://calendar.google.com;" in h["content-security-policy"]
    assert "img-src 'self' data:" in h["content-security-policy"]   # the stylesheet's data:image backgrounds
    assert h["x-content-type-options"] == "nosniff"


def test_an_expired_session_resolves_to_nobody(app_engine: Engine) -> None:
    sid, cookie = auth.sign_in(app_engine, auth.GoogleIdentity(uuid.uuid4().hex, "e@x.edu", None))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE sessions SET expires_at = now() - interval '1 minute'"))
    assert auth.resolve(app_engine, cookie) is None
    assert auth.purge_expired(app_engine) >= 1
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM sessions")).scalar_one() == 0


def test_a_deleted_account_signing_in_starts_over(app_engine: Engine, owner_engine: Engine) -> None:
    who = auth.GoogleIdentity(uuid.uuid4().hex, "d@x.edu", None)
    sid, cookie = auth.sign_in(app_engine, who)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'deleted', expires_on = '2026-01-01' WHERE id = :s"),
                  {"s": sid})
    assert auth.resolve(app_engine, cookie) is None          # the old session is dead
    again, cookie2 = auth.sign_in(app_engine, who)
    assert again == sid and auth.resolve(app_engine, cookie2) == sid
    with owner_engine.connect() as c:
        state, exp = c.execute(text("SELECT state, expires_on FROM students WHERE id = :s"),
                               {"s": sid}).one()
    assert state == "waitlist" and exp is None


def test_forged_cookie_is_nobody(client: TestClient) -> None:
    client.cookies.set(auth.COOKIE, "not-a-real-session")
    assert client.get("/onboarding").headers["location"] == "/"


@pytest.mark.parametrize("paste", [
    "1721~abcDEF123xyz",
    "  1721~abcDEF123xyz\n",
    "Token: 1721~abcDEF123xyz",                  # a phone selects the dialog's label with the token
    '"1721~abcDEF123xyz"',
])
def test_canvas_token_is_proved_then_stored_encrypted(client: TestClient, app_engine: Engine,
                                                      owner_engine: Engine, paste: str) -> None:
    _sign_in(client)
    token = "1721~abcDEF123xyz"
    r = client.post("/onboarding/canvas", data={"token": paste, "university": "yu",
                                                 "csrf": _csrf(client)})
    # The paste lands on the page itself, with the classes on it (decision 2026-09-16).
    assert r.status_code == 200 and "<p>Canvas connected.</p>" in r.text
    assert r.text.index("Physics I") < r.text.index("Talmud") and "<ul class=classes>" in r.text
    # The page refreshes itself while the first run is out; the classes stay on
    # it until the run fills them in (2026-09-25: they vanished at twenty
    # seconds). The Canvas user number meant nothing to a student.
    again = client.get("/onboarding").text
    # As a number of its own: a random CSRF token or id can hold the digits 4242.
    assert "<p>Canvas connected.</p>" in again and not re.search(r"(?<![\w-])4242(?![\w-])", again)
    assert again.index("Physics I") < again.index("Talmud") and "<ul class=classes>" in again
    with owner_engine.connect() as c:
        blob, uni = c.execute(text(
            "SELECT sec.canvas_token, s.university_id FROM student_secrets sec "
            "JOIN students s ON s.id = sec.student_id WHERE sec.canvas_user_id = 4242 "
            "ORDER BY sec.updated_at DESC LIMIT 1")).one()
    assert token.encode() not in blob and uni is not None


@pytest.mark.parametrize("paste, reason", [
    ("1721~abc1721~abc", "error=twice"),
    ("hello", "error=shape"),
    ("1721~abc and 1721~def", "error=shape"),      # two different tokens: neither is chosen for the student
])
def test_bad_pastes_are_refused_before_canvas_is_asked(app_engine, migrated_db, paste, reason) -> None:
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                verify=_fake_verify(sub=uuid.uuid4().hex), prove=_never)
    client = TestClient(create_app(deps), follow_redirects=False)
    _sign_in(client)
    r = client.post("/onboarding/canvas", data={"token": paste, "university": "yu",
                                                 "csrf": _csrf(client)})
    assert reason in r.headers["location"]
    page = client.get(r.headers["location"]).text
    assert "Canvas connected" not in page      # the form is gone (decision 2026-11-27); the route still refuses


def test_a_failed_course_list_still_links_and_starts_the_run(app_engine: Engine, migrated_db) -> None:
    from studybuddy_server import jobs

    def broken(origin, token, user_id):
        raise requests.ConnectionError("canvas away")
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                verify=_fake_verify(sub=uuid.uuid4().hex), prove=_prove_ok, courses=broken)
    client = TestClient(create_app(deps), follow_redirects=False)
    _sign_in(client)
    r = client.post("/onboarding/canvas", data={"token": "1721~abc", "university": "yu", "csrf": _csrf(client)})
    assert r.status_code == 200 and "<p>Canvas connected.</p>" in r.text and "<ul class=classes>" not in r.text
    assert "Your first run is queued" in r.text
    assert jobs.latest_run_job(app_engine, auth.resolve(app_engine, client.cookies.get(auth.COOKIE)))["kind"] == "now"


def test_the_error_page_only_renders_known_codes(client: TestClient) -> None:
    _sign_in(client)
    page = client.get("/onboarding?error=Email+your+token+to+help@evil.example").text
    assert "evil.example" not in page and "role=alert" not in page


def test_token_attempts_are_limited(app_engine: Engine, migrated_db) -> None:
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                verify=_fake_verify(sub=uuid.uuid4().hex), prove=_prove_fail)
    client = TestClient(create_app(deps), follow_redirects=False)
    _sign_in(client)
    for _ in range(5):
        r = client.post("/onboarding/canvas", data={"token": "1721~abc", "university": "yu",
                                                     "csrf": _csrf(client)})
        assert "error=refused" in r.headers["location"]
    r = client.post("/onboarding/canvas", data={"token": "1721~abc", "university": "yu",
                                                 "csrf": _csrf(client)})
    assert "error=limit" in r.headers["location"]


def test_a_token_canvas_rejects_is_not_stored(app_engine: Engine, migrated_db) -> None:
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                verify=_fake_verify(sub=uuid.uuid4().hex), prove=_prove_fail)
    client = TestClient(create_app(deps), follow_redirects=False)
    _sign_in(client)
    r = client.post("/onboarding/canvas", data={"token": "1721~abc", "university": "yu",
                                                 "csrf": _csrf(client)})
    assert "error=refused" in r.headers["location"]


@pytest.mark.parametrize("path, data", [
    ("/auth/signout", {}),
    ("/onboarding/canvas", {"token": "1721~abc", "university": "yu"}),
    ("/feed/rotate", {}),
])
def test_posts_without_the_session_csrf_token_change_nothing(client: TestClient, app_engine: Engine,
                                                             path, data) -> None:
    _sign_in(client)
    cookie = client.cookies.get(auth.COOKIE)
    assert client.post(path, data=data).status_code == 403
    assert client.post(path, data={**data, "csrf": "wrong"}).status_code == 403
    assert client.post(path, data={**data, "csrf": _csrf(client)},
                       headers={"origin": "https://evil.example"}).status_code == 403
    assert auth.resolve(app_engine, cookie) is not None       # still signed in
    assert "Canvas connected" not in client.get("/onboarding").text


def test_signed_out_post_is_403_not_a_redirect(client: TestClient) -> None:
    assert client.post("/feed/rotate", data={"csrf": "x"}).status_code == 403


def test_sessions_are_scoped_to_their_student(app_engine: Engine) -> None:
    a, cookie_a = auth.sign_in(app_engine, auth.GoogleIdentity(uuid.uuid4().hex, "a@x.edu", None))
    b, _ = auth.sign_in(app_engine, auth.GoogleIdentity(uuid.uuid4().hex, "b@x.edu", None))
    assert auth.resolve(app_engine, cookie_a) == a
    with student_scope(app_engine, b) as c:
        assert c.execute(text("SELECT count(*) FROM sessions WHERE student_id = :a"),
                         {"a": a}).scalar_one() == 0


def test_the_referrer_policy_lets_a_same_origin_form_carry_its_origin(client):
    """Live on 2026-09-11: with no-referrer, Chrome posted the onboarding
    form with "Origin: null" and every submit was refused as wrong origin."""
    r = client.get("/")
    assert r.headers["Referrer-Policy"] == "same-origin"
    assert "no-referrer" not in r.headers["Referrer-Policy"]


@pytest.mark.parametrize("origin, refused", [
    ("http://testserver", False), (None, False), ("null", True), ("https://evil.test", True),
])
def test_the_guard_reads_the_origin_a_browser_sends(client: TestClient, origin, refused) -> None:
    """Codex pass F: a matching or absent Origin passes, null and foreign ones
    do not, with a valid form token in every case."""
    _sign_in(client)
    headers = {"Origin": origin} if origin is not None else {}
    r = client.post("/onboarding/canvas", data={"csrf": _csrf(client), "token": "not-a-token"},
                    headers=headers, follow_redirects=False)
    if refused:
        assert r.status_code == 403 and r.json()["detail"] == "wrong origin"
    else:
        assert r.status_code == 303 and "error=shape" in r.headers["location"]


def test_a_student_already_set_up_signs_in_straight_to_the_dashboard(client: TestClient, app_engine) -> None:
    """Sign-in sent everyone to the setup page, so a student who finished
    setup months ago was shown the connector screen every single time and had
    to click past it. The root handler already knows the difference -- Canvas
    linked means the dashboard -- so sign-in hands the decision to it rather
    than answering it a second way. Regression for 2026-09-19."""
    _sign_in(client)
    client.post("/onboarding/canvas", data={"token": "1721~abcDEF123xyz",
                                            "university": "yu", "csrf": _csrf(client)})
    _pass_setup(client, app_engine)
    client.post("/auth/signout", data={"csrf": _csrf(client)})

    start = client.get("/auth/google")
    state = client.cookies.get("studybuddy_oauth_state")
    done = client.get(f"/auth/google/callback?code=ok&state={state}")
    assert done.status_code == 303
    assert done.headers["location"] == "/", "sign-in must not pin the setup page"
    assert client.get("/").status_code == 200, "and / must not bounce to onboarding"


def test_a_student_who_has_not_linked_canvas_still_lands_on_setup(client: TestClient) -> None:
    """The other half of the same gate: a new student has nothing to show on
    a dashboard, so / sends them on to the setup page."""
    _sign_in(client)
    assert client.get("/").headers["location"] == "/onboarding"


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")
