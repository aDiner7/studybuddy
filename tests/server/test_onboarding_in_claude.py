"""Onboarding in Claude (plan 2026-10-02): for a student on the agent-path
switch, setup starts with Add StudyBuddy to Claude; inside Claude the StudyBuddy page
draws StudyBuddy's own wizard (Canvas, then the questions) through the doors, with
no calendar step; Claude writes the calendar instead, so StudyBuddy's own calendar
writing and feed offer stop for them. Everyone else is served as before."""
import pytest
from sqlalchemy import text

from studybuddy_server import agentpath, auth, calls, dashboard, inclaude, mcp, tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _csrf, _seed, _sign_in, client  # noqa: F401


def _fresh(client, app_engine, switched=True):
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    if switched:
        agentpath.switch(app_engine, sid, True)
    return sid


def _claude_called(app_engine, sid):
    calls.record(app_engine, sid, "studybuddy_read", {"what": "dashboard_page"}, None, {"name": "Claude"})


def _page(app_engine, sid, path="/"):
    return tools.call(app_engine, sid, "studybuddy_read", {"what": "page", "args": {"path": path}})


def _form(app_engine, sid, action, **fields):
    return tools.call(app_engine, sid, "studybuddy_write", {"what": "form", "args": {"action": action, "fields": fields}})


def test_on_the_site_a_switched_student_links_canvas_then_adds_studybuddy_to_claude(client, app_engine):
    """Canvas first (Ari, 2026-10-02): the first Canvas run starts at the paste, so the page in
    Claude has the classes by the time it opens. A student who picked Claude: a new one sets up in Muse
    (decision 2026-11-09, test_onboarding_in_muse)."""
    sid = _fresh(client, app_engine)
    dashboard.save_agent(app_engine, sid, "claude")
    page = client.get("/onboarding").text
    # One guided page (2026-10-29): Canvas carries the weight, with Add StudyBuddy
    # and the questions below it, marked still to come.
    assert "Connect Canvas" in page and "Step 1 of 2" in page, "no questions page (2026-11-22)"
    assert "<li class='step now' id=step2>" in page
    assert "Add StudyBuddy to your chat" in page and "<li class='step todo' id=stepc>" in page
    client.post("/onboarding/canvas", data={"token": "1~abcdefghijklmnopqrstuvwxyz", "csrf": _csrf(client)})
    page = client.get("/onboarding").text
    assert "Add StudyBuddy to your chat" in page and "/mcp" in page and "Set me up" in page and "Step 2 of 2" in page
    assert "rel=noopener data-copies='Set me up with StudyBuddy.'>Open Claude</a>" in page
    assert "Press the button, then Enter." in page and "red caution note" not in page   # short since 2026-11-24


def test_everyone_else_still_starts_with_canvas(client, app_engine):
    _fresh(client, app_engine, switched=False)
    page = client.get("/onboarding").text
    assert "Connect Canvas" in page and "Add StudyBuddy to your chat app" not in page and "Step 1 of 2" in page


def test_the_site_wizard_for_everyone_else_is_unchanged_by_the_claude_header(client, app_engine):
    _fresh(client, app_engine, switched=False)
    assert "Step 1 of 2" in client.get("/onboarding", headers={inclaude.HEADER: inclaude.proof("csrf-secret")}).text


def test_get_calendar_names_each_event_for_the_sync(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    got = tools.call(app_engine, sid, "get_calendar", {"days": 14})
    assert got["events"] and all(e["uid"] for e in got["events"])


def test_coasts_own_calendar_writing_skips_a_switched_student(client, app_engine, owner_engine, monkeypatch):
    from studybuddy_server import google_mirror
    sid = _seed(owner_engine, app_engine, client)
    agentpath.switch(app_engine, sid, True)
    monkeypatch.setattr(google_mirror, "services", lambda *a, **k: (None, object()))
    wrote = []
    monkeypatch.setattr(google_mirror, "mirror_calendar", lambda *a, **k: wrote.append(1))
    from datetime import date
    google_mirror.nightly(app_engine, None, sid, "c", "s", date.today())
    assert not wrote, "Claude writes this student's calendar"


def test_today_offers_no_calendar_feed_to_a_switched_student(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert "Add to iPhone calendar" in client.get("/").text
    agentpath.switch(app_engine, sid, True)
    assert "Add to iPhone calendar" not in client.get("/").text


def test_each_calendar_event_has_its_own_safe_id(client, app_engine, owner_engine):
    """Live 2026-10-03: uids carry an '@', which the address scrub blanked, so 55 events shared
    one id and every sync added them again. The id is now a hash: unique, and nothing to scrub."""
    sid = _seed(owner_engine, app_engine, client)
    events = tools.call(app_engine, sid, "get_calendar", {"days": 14})["events"]
    uids = [e["uid"] for e in events]
    assert len(uids) == len(set(uids)) and all("@" not in u and "removed" not in u for u in uids)
    assert uids == [e["uid"] for e in tools.call(app_engine, sid, "get_calendar", {"days": 14})["events"]], "stable"


def test_after_adding_studybuddy_one_click_starts_setup_in_claude(client, app_engine):
    sid = _fresh(client, app_engine)
    dashboard.save_agent(app_engine, sid, "claude")
    client.post("/onboarding/canvas", data={"token": "1~abcdefghijklmnopqrstuvwxyz", "csrf": _csrf(client)})
    page = client.get("/onboarding").text
    assert "href='https://claude.ai/new?q=Set%20me%20up%20with%20StudyBuddy.'" in page, "a chat opened with the words typed"
    assert "data-copies='Set me up with StudyBuddy.'" in page, "and the click copies the words (no copy box since 2026-11-24)"
    assert "https://claude.ai/customize/connectors?modal=add-custom-connector" in page, "the add box itself, still"


def test_whoami_tells_claude_the_next_setup_step_for_a_switched_student(client, app_engine):
    """Live 2026-10-03: asked to "set me up", Claude followed the tools described as Onboarding (timetable,
    prior GPA). whoami, the first call of every run, now names the step instead."""
    sid = _fresh(client, app_engine)
    got = tools.call(app_engine, sid, "whoami", {})
    nxt = got["setup"]["next"]       # Canvas on the site first, walked through in the chat (2026-11-23)
    assert nxt.startswith("This student has not connected Canvas") and f"{tools.BASE_URL}/onboarding" in nxt
    descs = {t["name"]: t["description"] for t in tools.describe()}
    for name in ("submit_timetable", "submit_prior_gpa"):
        assert not descs[name].startswith("Onboarding") and "only when the student" in descs[name], name


def test_whoami_names_no_setup_step_for_everyone_else(client, app_engine, owner_engine):
    sid = _fresh(client, app_engine, switched=False)
    assert "setup" not in tools.call(app_engine, sid, "whoami", {})
    done = _seed(owner_engine, app_engine, client)
    agentpath.switch(app_engine, done, True)
    assert "setup" not in tools.call(app_engine, done, "whoami", {}), "set up already"


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")


def test_replay_setup_shows_every_step_on_the_agent_path(client, app_engine):
    """Codex, 2026-10-08: Settings' Replay setup raised KeyError 'claude' for every student on the
    agent path; the Add StudyBuddy step had no block in replay."""
    sid = _fresh(client, app_engine)
    client.post("/onboarding/canvas", data={"token": "1~abcdefghijklmnopqrstuvwxyz", "csrf": _csrf(client)})
    from tests.server.test_connector import _connect, _tool
    _, tok = _connect(client, "Claude")         # a live connection: replay reads set_up's rule (2026-11-22)
    _tool(client, tok["access_token"], "whoami")
    r = client.get("/onboarding?replay=1")
    assert r.status_code == 200
    page = r.text
    assert "Your setup" in page and "Canvas connected" in page
    assert "Add StudyBuddy to your chat" in page and "Meet" not in page, "no questions page (2026-11-22)"
    assert "<li class='step done' id=reclaude>" in page, "added, so ticked, not shown as the step to do"
    # The wizard's skin hides a done step's title and greys its buttons, for one step a page; replay is every
    # step at once, so it shows the titles and keeps Continue a filled button (2026-10-08).
    from pathlib import Path
    css = (Path(tools.__file__).parent / "static" / "studybuddy.css").read_text()
    assert "main.page .wizard.replay .step.done h2{display:block}" in css
    assert ".wizard.replay .done .body button.primary{color:var(--ground)" in css
