"""Setup and wording for a student on the agent path who uses ChatGPT (step 4 of the ChatGPT
port, 2026-10-03). Which app is the student's saved choice (Ari): ChatGPT if they picked it,
Claude otherwise, so everyone already set up in Claude is served as before."""
from sqlalchemy import text

from studybuddy_server import agentpath, dashboard, mcp, tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _csrf, _seed, client  # noqa: F401
from tests.server.test_onboarding_in_claude import _claude_called, _form, _fresh, _page

TOKEN = "1~abcdefghijklmnopqrstuvwxyz"


def _chatgpt(client, app_engine):
    sid = _fresh(client, app_engine)
    dashboard.save_agent(app_engine, sid, "chatgpt")
    return sid


def test_after_canvas_a_chatgpt_student_adds_studybuddy_to_chatgpt(client, app_engine):
    _chatgpt(client, app_engine)
    client.post("/onboarding/canvas", data={"token": TOKEN, "csrf": _csrf(client)})
    page = client.get("/onboarding").text
    assert "Add StudyBuddy to your chat" in page and "Step 2 of 2" in page and "/mcp" in page
    assert "Add custom MCP server" in page and "press <b>Create as a plugin</b>, then <b>Connect</b>" in page
    assert "Continue to StudyBuddy" not in page
    # Two steps since 2026-11-24 (Ari): add StudyBuddy (its button under it), then start (its button under it).
    gpt = page[page.index("<div class=agent data-agent=chatgpt>"):].split("<div class=agent data-agent=claude", 1)[0]
    assert gpt.count("<ol class=how") == 1 and gpt.count("<li>") == 2
    assert "href='https://chatgpt.com/?q=Set%20me%20up%20with%20StudyBuddy.'" in page and ">Open ChatGPT</a>" in page
    # Every chat's steps are on the page for the picker; the others are hidden.
    assert "<div class=agent data-agent=claude hidden>" in page and "<div class=agent data-agent=chatgpt>" in page
    assert "<div class=agent data-agent=muse hidden>" in page
    # The choice is on the page: Muse, ChatGPT or Claude (decision 2026-11-22).
    # Ari, 2026-11-23: a free ChatGPT or Claude account adds StudyBuddy, so the menu names no plan.
    # Muse is tagged recommended (Ari, 2026-11-24); a ChatGPT pick keeps ChatGPT selected.
    assert ("<option value=muse>Muse (recommended)</option><option value=chatgpt selected>ChatGPT</option>"
            "<option value=claude>Claude</option>") in page


def test_a_switched_student_who_chose_nothing_picks_a_chat(client, app_engine):
    """Ari's walkthrough, 2026-10-10: step 2 opened on Claude's steps for everyone, a ChatGPT student too. Since
    2026-11-24 a student who picked nothing sees Muse's steps, Muse being recommended; one who picked Claude sees
    Claude's."""
    sid = _fresh(client, app_engine)
    client.post("/onboarding/canvas", data={"token": TOKEN, "csrf": _csrf(client)})
    page = client.get("/onboarding").text
    assert "data-pick-agent" in page and "<option value=muse selected>Muse (recommended)</option>" in page
    assert "data-agent-none" not in page
    dashboard.save_agent(app_engine, sid, "claude")
    page = client.get("/onboarding").text
    assert "Press the button, then Enter." in page and ">Open Claude</a>" in page
    assert "<option value=claude selected>Claude</option>" in page and "<option value=muse>Muse (recommended)</option>" in page


def test_chatgpt_keeps_the_calendar_in_settings_words(client, app_engine):
    _chatgpt(client, app_engine)
    from studybuddy_server import onboarding
    v = onboarding.Setup(email="e", state="active", base_url="https://x.test", hidden="", canvas_user_id=1, canvas_origin=None, agent="chatgpt", agent_path=True)
    assert "ChatGPT keeps your Google Calendar" in onboarding.feed_block(v)[2]


def test_initialize_reads_the_saved_choice(client, app_engine):
    sid = _chatgpt(client, app_engine)
    got = mcp.handle(app_engine, sid, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert tools.BLOCKED_RETRY in got["result"]["instructions"], "ChatGPT is told to resend a blocked write"
    dashboard.save_agent(app_engine, sid, "claude")
    got = mcp.handle(app_engine, sid, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert tools.BLOCKED_RETRY not in got["result"]["instructions"]


def test_the_night_for_a_chatgpt_agent_is_a_scheduled_task():
    from studybuddy_server import onboarding
    from datetime import datetime, timezone
    v = onboarding.Setup(email="e", state="active", base_url="https://x.test", hidden="", canvas_user_id=1, canvas_origin=None, agent="chatgpt",
                         connections=1, clients=["ChatGPT"], agent_calls=[("ChatGPT", datetime.now(timezone.utc))],
                         agent_called=datetime.now(timezone.utc))
    body = onboarding.agent_block(v)[2]
    assert "ChatGPT scheduled task" in body and mcp.TASK_TEMPLATE in body.replace("&#x27;", "'")
    assert "Open Claude's routines" in body, "Claude's routine stays, folded, for a student who switches"


def _connected(app_engine, sid, name):
    """The student's chat app holds a live grant, as one that is calling StudyBuddy does."""
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO oauth_clients (client_id, client_name, redirect_uris) VALUES (:n, :n, '[]') "
                       "ON CONFLICT DO NOTHING"), {"n": name})
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at) "
                       "VALUES (:t, :s, :n, 'refresh', gen_random_uuid(), now() + interval '30 days')"),
                  {"t": f"tok-{sid}", "s": sid, "n": name})

