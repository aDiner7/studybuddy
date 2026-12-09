"""Where a new account came from (migration 0172, agent discovery plan 2026-11-11): the sending host or utm_source,
kept in a cookie from a public page and written once on a new account, then counted on the admin dashboard."""
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text

from studybuddy_server import admin, auth, funnel
from studybuddy_server.app import Deps, create_app
from tests.server.test_billing import LINK, _settings
from tests.server.test_dashboard import client  # noqa: F401  (client is a fixture)


def test_the_source_is_a_host_or_a_plain_utm_and_never_studybuddy_itself():
    assert funnel.source("https://chatgpt.com/c/abc?x=1", None, "app.studybuddy.example") == "chatgpt.com"
    assert funnel.source("https://www.reddit.com/r/college/", None, "app.studybuddy.example") == "reddit.com"
    assert funnel.source(None, "ChatGPT.com", "app.studybuddy.example") == "chatgpt.com"
    assert funnel.source("https://app.studybuddy.example/how-it-works", None, "app.studybuddy.example") is None
    assert funnel.source(None, "<script>", "app.studybuddy.example") is None and funnel.source("", "", "x") is None
    # A broken Referer is no sender, and never breaks the page (Codex, 2026-11-11).
    assert funnel.source("https://[", None, "app.studybuddy.example") is None
    assert funnel.source("https://[", "chatgpt.com", "app.studybuddy.example") == "chatgpt.com"
    assert admin.is_ai("chatgpt.com") and admin.is_ai("www.perplexity.ai") and not admin.is_ai("reddit.com")


def test_a_public_page_keeps_the_sender_once_and_only_when_there_is_one(client):
    assert funnel.SOURCE_COOKIE not in client.get("/canvas-ai-for-students").cookies
    r = client.get("/canvas-ai-for-students", headers={"Referer": "https://perplexity.ai/search/x"})
    assert r.cookies.get(funnel.SOURCE_COOKIE) == "perplexity.ai"
    client.cookies.set(funnel.SOURCE_COOKIE, "perplexity.ai")
    again = client.get("/", headers={"Referer": "https://chatgpt.com/"})
    assert funnel.SOURCE_COOKIE not in again.cookies          # the first sender stays
    client.cookies.clear()
    assert client.get("/canvas-ai-for-students", headers={"Referer": "https://["}).status_code == 200
    assert funnel.SOURCE_COOKIE not in client.get("/dashboard", headers={"Referer": "https://chatgpt.com/"}).cookies


def _sign_in(migrated_db, app_engine, billing_engine, sub, email, src):
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda c, uri: auth.GoogleIdentity(sub, email, "F"))
    cl = TestClient(create_app(deps), follow_redirects=False)
    cl.get("/signup", headers={"Referer": f"https://{src}/"})
    cl.get("/auth/google")
    cl.get(f"/auth/google/callback?code=ok&state={cl.cookies.get('studybuddy_oauth_state')}")
    return auth.resolve(app_engine, cl.cookies.get(auth.COOKIE))


def test_a_new_account_keeps_its_source_and_a_second_sign_in_leaves_it(owner_engine, app_engine, billing_engine,
                                                                        migrated_db):
    sub, email = uuid.uuid4().hex, f"s{uuid.uuid4().hex[:6]}@y.edu"
    sid = _sign_in(migrated_db, app_engine, billing_engine, sub, email, "chatgpt.com")
    _sign_in(migrated_db, app_engine, billing_engine, sub, email, "reddit.com")
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT signup_source FROM students WHERE id = :s"), {"s": sid}).scalar() == "chatgpt.com"
    assert admin.activation(billing_engine)["sources"].get("chatgpt.com", 0) >= 1


def test_the_admin_line_puts_the_ai_sign_ups_first():
    line = admin.sources_line({"chatgpt.com": 2, "perplexity.ai": 1, "reddit.com": 3, None: 9})
    assert "From AI: <b>3</b> (chatgpt.com 2, perplexity.ai 1). Other sites: reddit.com 3. No source: 9." in line
    assert admin.sources_line({}) == ""
