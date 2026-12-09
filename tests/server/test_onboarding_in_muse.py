"""Onboarding in Muse (decision 2026-11-09, new signups set up with Muse): the site keeps Connect Canvas,
whose token never goes through a chat, and hands the student one prompt to paste into Muse. Muse adds StudyBuddy
itself and starts the first run at once; it asks only which classes to leave out, and saves setup with
studybuddy_write "setup" once the run has reported (decision 2026-11-16: no study-time question). Once Muse has called,
the site's page says the student is set and leaves the rest to Muse. A student who already picked Claude or
ChatGPT is served as before."""
import html
from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from studybuddy_server import dashboard, onboarding, tools
from studybuddy_server.db import student_scope
from tests.server.test_connector import _connect, _tool
from tests.server.test_dashboard import _csrf, client  # noqa: F401
from tests.server.test_onboarding_in_claude import _fresh

TOKEN = "1~abcdefghijklmnopqrstuvwxyz"
ANSWERED = {"night": "yes", "gmail": "connected", "drive": "connected"}
MUSE_REDIRECT = "https://agent.meta.ai/api/hatch/oauth/callback"


def _canvas(client):
    client.post("/onboarding/canvas", data={"token": TOKEN, "csrf": _csrf(client)})


def test_a_new_student_is_handed_one_prompt_for_muse(client, app_engine):
    _fresh(client, app_engine)
    page = client.get("/onboarding").text
    assert "Connect Canvas" in page and "Step 1 of 2" in page, "Canvas, then Muse: the questions are Muse's"
    _canvas(client)
    page = client.get("/onboarding").text
    assert "Add StudyBuddy to your chat" in page and "Step 2 of 2" in page
    client.post("/onboarding/agent", data={"agent": "muse", "csrf": _csrf(client)})   # picked (2026-11-22)
    page = client.get("/onboarding").text
    assert onboarding.muse_prompt("http://testserver") in page.replace("&#x27;", "'")
    assert "http://testserver/mcp" in onboarding.muse_prompt("http://testserver")
    assert "send the message, then press <b>Connect</b>." in page and "Read and write" not in page, "no choice (2026-11-19)"
    link = onboarding.muse_link("http://testserver")
    assert f"href='{html.escape(link)}' target=_blank rel=noopener" in page and ">Open Muse</a>" in page, \
        "the step opens Muse with the prompt typed in"
    assert onboarding.MUSE_WEB == "https://muse.ai/", "agent.meta.ai redirects there"
    assert f"data-copies='{html.escape(onboarding.muse_prompt('http://testserver'))}'>Open Muse</a>" in page, \
        "the click copies the prompt too"
    muse = page.split("data-agent=muse>", 1)[1].split("data-agent=", 1)[0]
    assert "Open Claude and set me up" not in muse and "Add custom MCP server" not in muse, "no other app's steps"


def test_the_muse_link_types_the_whole_prompt_and_nothing_else():
    # muse.ai fills its chat box from ?prompt= and does not send it (seen signed in, 2026-11-13).
    from urllib.parse import parse_qs, urlsplit
    link = onboarding.muse_link("https://app.studybuddy.example")
    parts = urlsplit(link)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == onboarding.MUSE_WEB
    assert parse_qs(parts.query) == {"prompt": [onboarding.muse_prompt("https://app.studybuddy.example")]}
    assert " " not in link and "/mcp" not in link, "every character of the prompt is encoded"


def test_a_student_who_already_picked_claude_keeps_claudes_steps(client, app_engine):
    sid = _fresh(client, app_engine)
    dashboard.save_agent(app_engine, sid, "claude")
    _canvas(client)
    page = client.get("/onboarding").text
    assert ">Open Claude</a>" in page and "Set up StudyBuddy in Muse" not in page
    assert "<div class=agent data-agent=claude>" in page, "their pick, not the Muse default"


def test_muse_is_told_to_set_the_student_up_in_the_chat(client, app_engine):
    _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, "Muse", MUSE_REDIRECT)
    who, err = _tool(client, tok["access_token"], "whoami")
    assert not err and who["setup"]["next"] == tools.SETUP_NEXT
    assert "studybuddy_write" in tools.SETUP_NEXT and "\"setup\"" in tools.SETUP_NEXT
    saved, err = _tool(client, tok["access_token"], "studybuddy_write", {"what": "setup", "args": {"window": "afternoon", **ANSWERED}})
    assert not err and saved == {"saved": True, "study": "afternoon"}, "Muse saves through the door, with write access"
    who, _ = _tool(client, tok["access_token"], "whoami")
    assert "setup" not in who, "Canvas and the study time: set up, so Muse is told nothing more"
    assert who["nightly"]["ask"], "the schedule Muse offers, at the hour the study time just set"


def test_muse_runs_first_and_offers_the_night_after_it():
    # Decision 2026-11-16, superseding Ari's 2026-11-10 order: the first notes before any question or offer.
    told = tools.SETUP_NEXT
    assert told.index("first run") < told.index("report_run") < told.index("nightly.ask")
    assert told.index("\"setup\"") < told.index("nightly.ask"), "setup is saved before whoami gives the night's hour"
    assert "when they usually study" not in told and "hide_course" in told
    assert told.index("nightly.ask") < told.index("`lectures`"), "the lecture offer follows the night's (Ari, 2026-11-16)"


def test_muse_asks_for_gmail_and_drive_before_saving_setup():
    # Ari, 2026-11-19: a friend's Muse never asked; Claude's script always did.
    told = tools.SETUP_NEXT
    assert "Gmail" in told and "Google Drive" in told
    assert told.index("report_run") < told.index("Gmail") < told.index("\"setup\"")


def test_setup_refuses_without_the_students_answers(client, app_engine):
    sid = _fresh(client, app_engine)
    _canvas(client)
    with pytest.raises(tools.ToolError):
        tools.call(app_engine, sid, "studybuddy_write", {"what": "setup", "args": {}})


def test_setup_with_no_study_time_keeps_the_evening(client, app_engine):
    sid = _fresh(client, app_engine)
    _canvas(client)
    got = tools.call(app_engine, sid, "studybuddy_write", {"what": "setup", "args": ANSWERED})
    assert got == {"saved": True, "study": "evening"}
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT goal, run_hour FROM preferences WHERE student_id = :s"), {"s": sid}).one()
    assert (row.goal, row.run_hour) == ("improve", onboarding.night_hour("evening"))


def test_during_setup_muse_is_not_told_to_hold_the_work(client, app_engine):
    # WORK_WAITING_MUSE says do nothing until the student says yes; the setup script says start now.
    from tests.server.test_connector import _stage
    sid = _fresh(client, app_engine)
    _canvas(client)
    _stage(app_engine, sid, kind="homework", title="HW", brief={"due_at": None})
    _, tok = _connect(client, "Muse", MUSE_REDIRECT)
    who, _ = _tool(client, tok["access_token"], "whoami")
    assert "setup" in who and "work_waiting" not in who


def test_the_consent_page_offers_no_read_only_choice(client, app_engine):
    # Ari, 2026-11-19: Read only only made Muse fail at setup; the page asks one question, Connect or Cancel.
    from tests.server.test_connector import _pkce
    _fresh(client, app_engine)
    for name, redirect in (("Muse", MUSE_REDIRECT), ("Claude", "https://claude.ai/api/mcp/auth_callback")):
        cid = client.post("/oauth/register", json={"client_name": name, "redirect_uris": [redirect]}).json()["client_id"]
        _, challenge = _pkce()
        page = client.get("/oauth/authorize", params={
            "client_id": cid, "redirect_uri": redirect, "response_type": "code", "state": "x",
            "code_challenge": challenge, "code_challenge_method": "S256"}).text
        assert f"Connect {name} to StudyBuddy?" in page and "name=access" not in page and "Read only" not in page, name
        assert "works in Careers" in page and "narrow" in page, "the page names the whole grant (security review)"


def test_muse_before_canvas_sends_the_student_back_to_the_site(client, app_engine):
    _fresh(client, app_engine)
    _, tok = _connect(client, "Muse", MUSE_REDIRECT)
    who, _ = _tool(client, tok["access_token"], "whoami")
    nxt = who["setup"]["next"]
    assert nxt.startswith("This student has not connected Canvas") and "http://testserver/onboarding" in nxt


def test_claude_is_still_told_to_publish_the_page(client, app_engine):
    _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, "Claude")
    who, _ = _tool(client, tok["access_token"], "whoami")
    assert who["setup"]["next"] == tools.SETUP_NEXT


def test_setup_saves_the_study_time_as_the_questions_page_does(client, app_engine):
    sid = _fresh(client, app_engine)
    _canvas(client)
    got = tools.call(app_engine, sid, "studybuddy_write", {"what": "setup", "args": {"window": "morning", **ANSWERED}})
    assert got["saved"] and got["study"] == "morning"
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT goal, study_window, run_hour FROM preferences WHERE student_id = :s"),
                        {"s": sid}).one()
    assert (row.goal, row.study_window, row.run_hour) == ("improve", "morning", onboarding.night_hour("morning"))
    with pytest.raises(tools.ToolError):
        tools.call(app_engine, sid, "studybuddy_write", {"what": "setup", "args": {"window": "midnight", **ANSWERED}})


def test_once_muse_has_called_the_site_says_the_student_is_set(client, app_engine):
    _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, "Muse", MUSE_REDIRECT)
    _tool(client, tok["access_token"], "whoami")
    r = client.get("/onboarding", follow_redirects=False)
    assert r.status_code == 200, "no handover to the dashboard: Muse is where the student works"
    assert "You're set" in r.text and "Talk to Muse" in r.text
    assert "href='/'" not in r.text.split("<footer")[0] and "tab=settings" not in r.text
    assert onboarding.muse_prompt("http://testserver") in r.text.replace("&#x27;", "'"), "the prompt, to paste again"


def test_while_waiting_for_muse_the_page_watches_for_its_first_call(client, app_engine):
    _fresh(client, app_engine)
    _canvas(client)
    v = onboarding.Setup(email="a@b.c", state="active", base_url="x", hidden="", canvas_user_id=1,
                         canvas_origin=None, agent_path=True, agent="muse", agent_chosen=True)
    assert onboarding.current_step(v) == "claude" and onboarding.chat_waiting(v)
    client.post("/onboarding/agent", data={"agent": "muse", "csrf": _csrf(client)})
    page = client.get("/onboarding").text
    assert "data-watch" in page and "<noscript><meta http-equiv=refresh" in page, "a refresh only without script"


def _view(**kw):
    base = dict(email="a@b.c", state="active", base_url="x", hidden="", canvas_user_id=1, canvas_origin=None,
                agent_path=True, agent_chosen=False)
    return onboarding.Setup(**{**base, **kw})


def test_a_student_with_claude_connected_but_no_pick_keeps_the_picker():
    """Codex, 2026-11-09: connected to Claude, never picked, no call yet: not a Muse student."""
    v = _view(connections=1, clients=["Claude"], grants=[{"client_id": "c1", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]}])
    assert not onboarding.muse_path(v)
    assert "data-pick-agent" in onboarding.claude_block(v)[2]


def test_a_claude_student_who_adds_muse_keeps_their_own_setup(client, app_engine):
    """Codex, 2026-11-09: Muse as a second connector does not turn a Claude student into a Muse one."""
    v = _view(first_call=datetime.now(timezone.utc), goal="improve", connections=2, grants=[{"client_id": "c1", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]}, {"client_id": "m1", "redirect_uris": [MUSE_REDIRECT]}])
    assert not onboarding.muse_path(v) and onboarding.current_step(v) == "done"
    _fresh(client, app_engine)
    _canvas(client)
    _connect(client, "Claude")
    _, tok = _connect(client, "Muse", MUSE_REDIRECT)
    _tool(client, tok["access_token"], "whoami")
    r = client.get("/onboarding", follow_redirects=False)
    # Set in a chat either way (decision 2026-11-22): the page names the one they connected first.
    assert "You're set" in r.text and "Talk to Claude" in r.text and "Talk to Muse" not in r.text


def test_an_ended_muse_account_is_not_told_it_is_set(client, app_engine, owner_engine):
    """Codex, 2026-11-09: an expired account goes to the page with the way to subscribe."""
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, "Muse", MUSE_REDIRECT)
    _tool(client, tok["access_token"], "whoami")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    r = client.get("/onboarding", follow_redirects=False)
    assert "You're set" not in r.text


def test_every_canvas_step_names_the_extension_and_no_token():
    """Decision 2026-11-27: StudyBuddy for Canvas is the only way in. Every branch says where to go and what to press:
    Add StudyBuddy to Chrome in Chrome with the listing live, the Web Store and Connect Canvas in Chrome without it, and
    Chrome on a computer anywhere else. No branch offers a token."""
    from studybuddy_server import onboarding
    for origin in ("https://yu.instructure.com", None):
        for ext in ("", "https://chromewebstore.google.com/detail/studybuddy/x"):
            for chrome in (False, True):
                v = _view(canvas_user_id=None, canvas_origin=origin)
                v.chrome = chrome
                old, onboarding.EXTENSION_URL = onboarding.EXTENSION_URL, ext
                try:
                    body = onboarding.canvas_block(v)[2]
                finally:
                    onboarding.EXTENSION_URL = old
                case = (origin, ext, chrome)
                assert "token" not in body.lower() and "/onboarding/canvas" not in body, case
                if chrome and ext:
                    assert "Add StudyBuddy to Chrome" in body and "Already added? Connect" in body, case
                elif chrome:
                    assert "StudyBuddy for Canvas" in body and "Connect Canvas" in body, case
                else:
                    assert "Chrome on your computer" in body, case
