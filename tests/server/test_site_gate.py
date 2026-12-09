"""The site draws the dashboard for the page in Claude alone (decision 2026-10-03): in a browser a
student is sent to /open and the admin to /admin, and the header that lets the page in Claude
through cannot be sent by a browser. / itself is a small page for the student (2026-10-04): the way
to their StudyBuddy page, and what a browser still does for the account."""
import uuid
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from studybuddy_server import auth, inclaude
from studybuddy_server.app import Deps, create_app
from tests.server.test_dashboard import _csrf, _past_setup, _settings, _sign_in

PAGES = ["/", "/review", f"/chapter/{uuid.uuid4()}", "/week/PHY-1021/2026-09-14", f"/exam/{uuid.uuid4()}",
         f"/work/{uuid.uuid4()}", f"/work/{uuid.uuid4()}/edit"]
# Not /careers: it is the Outbox too, drawn in the browser for the admin, where Send works (decision 2026-10-19).


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setattr(inclaude, "BROWSER_GATE", True)


def _client(app_engine, migrated_db, admins=()):
    s = replace(_settings(migrated_db["app"]), admin_emails=admins)
    deps = Deps(settings=s, engine=app_engine,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "gate@y.edu", "Gate"),
                prove=lambda o, t: "4242")
    return TestClient(create_app(deps), follow_redirects=False)


def _set_up(client, app_engine):
    from studybuddy_server.canvas_link import link_canvas
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    link_canvas(app_engine, _settings("x").master_keys, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    _past_setup(app_engine, sid)
    return sid


def _turned_away(r, path):
    """Not the dashboard: / draws the student's small page, any other page goes to /open."""
    if path == "/":
        return r.status_code == 200 and "data-page=" not in r.text and "action='/auth/signout'" in r.text
    return r.status_code == 303 and r.headers["location"] == "/open"


@pytest.mark.parametrize("path", PAGES[1:])
def test_a_student_in_a_browser_is_sent_to_open(app_engine, migrated_db, path):
    client = _client(app_engine, migrated_db)
    _set_up(client, app_engine)
    r = client.get(path)
    assert r.status_code == 303 and r.headers["location"] == "/open"


@pytest.mark.parametrize("path", PAGES)
def test_the_admin_in_a_browser_is_sent_to_admin(app_engine, migrated_db, path):
    client = _client(app_engine, migrated_db, admins=("gate@y.edu",))
    _set_up(client, app_engine)
    r = client.get(path)
    assert r.status_code == 303 and r.headers["location"] == "/admin"


def test_the_page_in_claude_still_gets_the_dashboard(app_engine, migrated_db):
    client = _client(app_engine, migrated_db)
    _set_up(client, app_engine)
    r = client.get("/", headers={inclaude.HEADER: inclaude.proof("csrf-secret")})
    assert r.status_code == 200 and "data-page=" in r.text


@pytest.mark.parametrize("forged", ["1", "", "csrf"])
def test_a_browser_cannot_forge_the_header(app_engine, migrated_db, forged):
    client = _client(app_engine, migrated_db)
    _set_up(client, app_engine)
    value = _csrf(client) if forged == "csrf" else forged     # the token a student can read off a form
    assert _turned_away(client.get("/", headers={inclaude.HEADER: value}), "/")


def test_signed_out_and_mid_setup_are_as_before(app_engine, migrated_db):
    client = _client(app_engine, migrated_db)
    r = client.get("/")
    assert r.status_code == 200 and "/auth/google" in r.text          # the marketing page
    _sign_in(client)
    r = client.get("/")
    assert r.status_code == 303 and r.headers["location"] == "/onboarding"


def test_open_goes_to_the_account_page_and_stops_there(app_engine, migrated_db):
    # No page in any chat (decision 2026-11-22): the old bookmark lands on the account page, which is no loop.
    client = _client(app_engine, migrated_db)
    _set_up(client, app_engine)
    r = client.get("/open")
    assert r.status_code == 303 and r.headers["location"] == "/"
    home = client.get("/")
    assert home.status_code == 200 and "claude.ai/new" not in home.text


@pytest.mark.parametrize("path", ["/", "/review"])
def test_a_header_no_secret_could_make_fails_closed_not_500(app_engine, migrated_db, path):
    """Codex, 2026-10-03: compare_digest raises on a non-ASCII str."""
    client = _client(app_engine, migrated_db)
    _set_up(client, app_engine)
    assert _turned_away(client.get(path, headers=[(inclaude.HEADER.encode(), "é".encode("latin-1"))]), path)


@pytest.mark.parametrize("path", ["/", "/?tab=settings"])
def test_a_student_at_home_gets_the_way_to_their_page_and_the_account(app_engine, migrated_db, path):
    """/ never bounces a student off the site (2026-10-04): with the page confirmed, /open would go straight
    to claude.ai, and the browser had no Sign out left. The bookmark, /open, still goes straight there."""
    client = _client(app_engine, migrated_db)
    _set_up(client, app_engine)
    r = client.get(path)
    assert r.status_code == 200 and "data-page=" not in r.text and r.headers["cache-control"] == "no-store"
    # The zip leaves the page (decision 2026-11-09); no link to a page in a chat (decision 2026-11-22).
    assert "href='/open'" not in r.text and "href='/settings/export'" not in r.text
    assert "action='/settings/delete'" in r.text and "name=confirm value=yes" in r.text
    out = client.post("/auth/signout", data={"csrf": _csrf(client)})
    assert out.status_code == 303 and out.headers["location"] == "/"
    landing = client.get("/")
    assert landing.status_code == 200 and "action='/auth/signout'" not in landing.text
