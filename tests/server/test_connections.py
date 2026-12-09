"""The Connections tab (decision 2026-11-03): every account the student's agent uses, one row each, in a tab of its
own, with the lines that name a missing account linking to it."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from studybuddy_server import accounts, auth, careers_mcp, dashboard
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _csrf, _seed, client  # noqa: F401  (client is a fixture)

NY = ZoneInfo("America/New_York")
MON = datetime(2026, 11, 2, 15, 0, tzinfo=timezone.utc)
TUE = datetime(2026, 11, 3, 15, 0, tzinfo=timezone.utc)


def _view(prefs: dict, connected: int = 1, in_claude: bool = False) -> dashboard.View:
    view = dashboard.View(student={"connected": connected, "agents": {"claude"} if connected else set()},
                          prefs={"agent": "claude", **prefs}, courses=[], events=[], items=[], last_run=None,
                          token_expires=None)
    view.in_claude = in_claude
    return view


@pytest.mark.parametrize("raw, kept", [
    ("https://www.linkedin.com/in/ari-diner", "https://www.linkedin.com/in/ari-diner"),
    ("linkedin.com/in/ari-diner/", "https://www.linkedin.com/in/ari-diner"),
    ("  http://linkedin.com/in/ari_d  ", "https://www.linkedin.com/in/ari_d"),
    ("https://www.linkedin.com/company/studybuddy", None),
    ("https://www.linkedin.com/in/ari?trk=x", None),
    ("https://evil.example/linkedin.com/in/ari", None),
    ("https://www.linkedin.com.evil.example/in/ari", None),
    ("javascript:alert(1)//linkedin.com/in/ari", None),
    # Escapes only for a non-ASCII letter's bytes: an encoded dot or slash cannot climb out of /in/ (Codex, 2026-11-03).
    ("https://www.linkedin.com/in/ren%C3%A9-d", "https://www.linkedin.com/in/ren%C3%A9-d"),
    ("https://www.linkedin.com/in/%2e%2e", None),
    ("https://www.linkedin.com/in/ari%2fadmin", None),
])
def test_only_a_profile_link_is_kept(raw, kept):
    assert accounts.linkedin_url(raw) == kept


def test_a_row_says_only_what_the_agent_last_reported():
    keys = accounts.SCHOOL
    never = {r.key: r.tone for r in accounts.rows({}, keys, "claude", NY)}
    assert never == {"gmail": "new", "calendar": "new", "drive": "new"}
    said = {"chat_apps": ["gmail", "drive"], "chat_apps_at": MON, "chat_apps_app": "claude"}
    got = {r.key: r for r in accounts.rows(said, keys, "claude", NY)}
    assert (got["gmail"].tone, got["calendar"].tone, got["drive"].tone) == ("ready", "check", "ready")
    assert got["calendar"].stat == "Your agent said on 2 Nov, in Claude, that it cannot use it."
    assert got["gmail"].action == "" and "Connect Google Calendar in Claude" in got["calendar"].action
    # Claude's report says nothing of ChatGPT (Codex, 2026-10-10): after a switch, every row is unchecked again.
    assert {r.tone for r in accounts.rows(said, keys, "chatgpt", NY)} == {"new"}


def test_gmail_takes_the_latest_of_the_two_reports():
    prefs = {"chat_apps": [], "chat_apps_at": MON, "chat_apps_app": "claude",
             "careers_accounts": ["gmail"], "careers_accounts_at": TUE, "careers_accounts_app": "chatgpt"}
    gmail, = accounts.rows(prefs, ("gmail",), "claude", NY)
    assert gmail.tone == "ready" and "in ChatGPT" in gmail.stat


def test_the_tab_lists_studybuddy_then_google_and_careers_only_when_open():
    school = dashboard._tab_connections(_view({}), "tok")
    assert "data-page=connections" in school
    ids = [k for k in ("studybuddy", "gmail", "calendar", "drive", "happenstance", "linkedin") if f"id=acct-{k}" in school]
    assert ids == ["studybuddy", "gmail", "calendar", "drive"]
    careers = dashboard._tab_connections(_view({"careers_granted": True, "linkedin_url": "https://www.linkedin.com/in/a"}), "tok")
    for k in ("happenstance", "apollo", "cosign", "linkedin"):
        assert f"id=acct-{k}" in careers
    assert careers.count("id=acct-gmail") == 1, "Gmail is one row, whichever report named it"
    assert "action='/connections/linkedin'" in careers and "value='https://www.linkedin.com/in/a'" in careers
    assert "password" not in careers.lower()


def test_disconnect_is_off_the_page_inside_claude():
    assert "action='/connector/revoke'" in dashboard._tab_connections(_view({}), "tok")
    assert "/connector/revoke" not in dashboard._tab_connections(_view({}, in_claude=True), "tok")
    unconnected = dashboard._tab_connections(_view({}, connected=0), "tok")
    assert "Not connected" in unconnected and "href='/onboarding#step4'" in unconnected


def test_the_badge_counts_what_the_agent_cannot_use():
    said = {"chat_apps": ["gmail"], "chat_apps_at": MON, "chat_apps_app": "claude"}
    assert dashboard._unlinked(_view(said)) == 2                  # Calendar and Drive
    assert dashboard._unlinked(_view(said, connected=0)) == 3      # and StudyBuddy itself
    assert dashboard._unlinked(_view({})) == 0                     # nothing said yet is not a failure


def test_settings_and_the_missing_app_line_point_to_connections():
    view = _view({"chat_apps": ["gmail"], "chat_apps_at": MON, "chat_apps_app": "claude"}, in_claude=True)
    assert "<label class=golab for=pg-connections>See Connections</label>" in dashboard._apps_line(view, "Finn")


def test_the_tab_draws_on_the_page_and_the_profile_link_saves(owner_engine, app_engine, client):  # noqa: F811
    sid = _seed(owner_engine, app_engine, client)
    page = client.get("/?tab=connections").text
    assert "id=pg-connections class=pgin checked" in page and "for=pg-connections" in page
    assert client.get("/connections").headers["location"] == "/?tab=connections"
    csrf = _csrf(client)
    # Nothing without the session's token.
    assert client.post("/connections/linkedin", data={"csrf": "no", "linkedin_url": "linkedin.com/in/dee"}).status_code == 403
    bad = client.post("/connections/linkedin", data={"csrf": csrf, "linkedin_url": "https://linkedin.com/company/x"})
    assert bad.status_code == 400
    ok = client.post("/connections/linkedin", data={"csrf": csrf, "linkedin_url": "linkedin.com/in/dee-y"})
    assert ok.status_code == 303 and ok.headers["location"] == "/?tab=connections#acct-linkedin"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT linkedin_url FROM preferences WHERE student_id = :s"),
                         {"s": sid}).scalar() == "https://www.linkedin.com/in/dee-y"
        c.execute(text("UPDATE preferences SET careers_granted = true WHERE student_id = :s"), {"s": sid})
    who = careers_mcp._whoami(app_engine, sid, None)
    assert who["linkedin_url"] == "https://www.linkedin.com/in/dee-y" and "Never open it" in who["linkedin_url_rule"]
    # An emptied box forgets it.
    client.post("/connections/linkedin", data={"csrf": csrf, "linkedin_url": ""})
    assert "linkedin_url" not in careers_mcp._whoami(app_engine, sid, None)
    # Disconnect from the tab comes back to the tab.
    assert client.post("/connector/revoke", data={"csrf": csrf, "back": "connections"}).headers["location"] == "/?tab=connections"
    assert auth.resolve(app_engine, client.cookies.get(auth.COOKIE)) == sid


def test_both_account_pages_read_gmail_the_same(owner_engine, app_engine, client):  # noqa: F811
    """Careers said Monday it had Gmail; Tuesday's report_apps, in the same app, says it has not. Connections and Careers
    › Connectors both say Not connected (Codex, 2026-11-03: Careers read its own report alone)."""
    from studybuddy_server import careers, careers_tabs
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE preferences SET careers_granted = true, careers_accounts = ARRAY['gmail'], "
                       "careers_accounts_at = :m, careers_accounts_app = 'claude', chat_apps = ARRAY[]::text[], "
                       "chat_apps_at = :t, chat_apps_app = 'claude' WHERE student_id = :s"), {"s": sid, "m": MON, "t": TUE})
    page = client.get("/?tab=connections").text
    gmail = page[page.index("id=acct-gmail"):page.index("id=acct-calendar")]
    tab = careers_tabs.connectors(app_engine, sid, NY)
    row = tab.split(f"id={careers.anchor('acct:gmail')}>")[1].split("</details></div>")[0]
    assert "Not connected" in gmail and "Not connected" in row and "Connect Gmail in Claude" in row
    assert "0 of 4 connected" in tab, "the head counts the rows as they read"
    # A school report alone counts too: Gmail yes, never said to Careers.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE preferences SET careers_accounts = NULL, careers_accounts_at = NULL, chat_apps = ARRAY['gmail'] "
                       "WHERE student_id = :s"), {"s": sid})
    assert "1 of 4 connected" in careers_tabs.connectors(app_engine, sid, NY)
