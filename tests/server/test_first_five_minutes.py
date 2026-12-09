"""The first five minutes (decision 2026-11-22, Ari: "the aha moment with as little friction as possible"): after
Canvas a new student picks Muse, ChatGPT or Claude, adds StudyBuddy there and sends one message. Nothing is asked on the
site; the chat says their week, writes the first three items, and asks its few questions only after them. The
site then says they are set and names their chat."""
import pytest
from sqlalchemy import text

from studybuddy_server import agentpath, mcp, onboarding, tools
from studybuddy_server.db import student_scope
from tests.server.test_connector import _connect, _tool
from tests.server.test_dashboard import _csrf, client  # noqa: F401
from tests.server.test_onboarding_in_claude import _fresh
from tests.server.test_onboarding_in_muse import MUSE_REDIRECT, _canvas

CHATGPT_REDIRECT = "https://chatgpt.com/connector_platform_oauth_redirect"


def _pick(client, agent):
    r = client.post("/onboarding/agent", data={"agent": agent, "csrf": _csrf(client)})
    assert r.status_code == 303


def test_after_canvas_the_student_picks_one_of_three_and_nothing_is_asked(client, app_engine):
    sid = _fresh(client, app_engine)
    _canvas(client)
    page = client.get("/onboarding").text
    assert "Step 2 of 2" in page, "Canvas, then the chat: no questions page"
    # Muse is shown first and tagged recommended (decision 2026-11-24), shown, not saved; the other two are there.
    assert "<option value=muse selected>Muse (recommended)</option>" in page
    for value, name in (("chatgpt", "ChatGPT"), ("claude", "Claude")):
        assert f"<option value={value}>{name}</option>" in page, value
    assert "Choose…" not in page
    assert "I usually study" not in page and "Make notes for" not in page
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT agent_chosen_at FROM preferences")).scalar() is None, "showing Muse saves nothing"


def test_the_chat_step_watches_before_any_chat_is_picked(client, app_engine):
    """Codex gate pass 1 (2026-11-24): Muse shown but not saved left the page with nothing watching, so a student
    who followed Open Muse without touching the menu stayed on this step. It watches whenever the step shows."""
    _fresh(client, app_engine)
    _canvas(client)
    page = client.get("/onboarding").text
    assert "data-watch" in page, "it watches, silently since 2026-11-24 (no 'moves on' line)"


@pytest.mark.parametrize("agent,shows,hides", [
    ("muse", onboarding.MUSE_WEB, "Add custom MCP server"),
    ("chatgpt", "Add custom MCP server", onboarding.MUSE_WEB),
    ("claude", "Add StudyBuddy to Claude", "Add custom MCP server"),
])
def test_the_pick_is_saved_and_shows_that_chats_steps(client, app_engine, agent, shows, hides):
    sid = _fresh(client, app_engine)
    _canvas(client)
    _pick(client, agent)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT agent FROM preferences WHERE student_id = :s"), {"s": sid}).scalar() == agent
    page = client.get("/onboarding").text
    assert f"data-agent={agent}>" in page, "the picked chat's steps are open"
    chosen = page.split(f"data-agent={agent}>", 1)[1].split("data-agent=", 1)[0]
    assert shows in chosen, agent
    assert "your StudyBuddy page" not in page, "no page in any chat (decision 2026-11-22)"
    assert hides not in chosen


@pytest.mark.parametrize("name,redirect,agent", [("Claude", None, "claude"), ("ChatGPT", CHATGPT_REDIRECT, "chatgpt"),
                                                 ("Muse", MUSE_REDIRECT, "muse")])
def test_after_the_first_call_the_site_says_they_are_set_and_names_their_chat(client, app_engine, name, redirect,
                                                                              agent):
    _fresh(client, app_engine)
    _canvas(client)
    _pick(client, agent)
    _, tok = _connect(client, name, redirect) if redirect else _connect(client, name)
    _tool(client, tok["access_token"], "whoami")
    r = client.get("/onboarding")
    assert r.status_code == 200 and "You're set" in r.text, "no questions page, no hand-over to a dashboard"
    assert f"Talk to {agentpath.APPS[agent]}" in r.text


def test_the_chat_says_the_week_first_and_asks_nothing_before_the_first_notes():
    told = tools.SETUP_NEXT
    week, run = told.index("get_today"), told.index("Start their first run")
    assert week < run, "the week is the first thing the student sees"
    assert "never study" in told and told.index("never study") > told.index("first notes you hand them")
    assert "ask whether there is one they will never study" not in told


def test_a_muse_pick_does_not_give_claude_muses_instructions(client, app_engine):
    # The saved pick names the site's steps; the calling client still decides the instructions.
    sid = _fresh(client, app_engine)
    _canvas(client)
    _pick(client, "muse")
    _, tok = _connect(client, "Claude")
    got = mcp.handle(app_engine, sid, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                     client={"name": "Claude", "chat": "claude"})   # as oauth.bearer_client carries it
    assert mcp.SIGN_MUSE.strip() not in got["result"]["instructions"]


def test_a_student_who_disconnected_is_shown_the_steps_again_not_you_are_set(client, app_engine):
    # Codex gate pass 3 P2 (2026-11-22): "You're set" needs a live connection; after Disconnect all the step is back.
    _fresh(client, app_engine)
    _canvas(client)
    _pick(client, "claude")
    _, tok = _connect(client, "Claude")
    _tool(client, tok["access_token"], "whoami")
    assert "You're set" in client.get("/onboarding").text
    client.post("/connector/revoke", data={"csrf": _csrf(client)})
    page = client.get("/onboarding").text
    assert "You're set" not in page and "Add StudyBuddy to your chat" in page and "Add StudyBuddy to Claude" in page


def test_an_old_chatgpt_account_that_never_picked_is_named_chatgpt(client, app_engine):
    # Codex gate pass 3 P2 (2026-11-22): with no saved pick, the chat is read from the live grant.
    _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, "ChatGPT", CHATGPT_REDIRECT)
    _tool(client, tok["access_token"], "whoami")
    page = client.get("/onboarding").text
    assert "Talk to ChatGPT" in page and "Talk to Claude" not in page


@pytest.mark.parametrize("saved,calling,retry", [("muse", {"name": "ChatGPT", "chat": "chatgpt", "chatgpt": True}, True),
                                                 ("chatgpt", {"name": "Claude", "chat": "claude"}, False)])
def test_the_calling_client_picks_the_instructions_not_the_saved_chat(client, app_engine, saved, calling, retry):
    # Codex gate pass 3 P2 (2026-11-22): the saved pick names the site's steps; the client decides what it is told.
    sid = _fresh(client, app_engine)
    _pick(client, saved)
    got = mcp.handle(app_engine, sid, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, client=calling)
    assert (tools.BLOCKED_RETRY in got["result"]["instructions"]) is retry


def test_home_is_the_account_page_once_the_chat_has_called_with_no_questions_answered(client, app_engine):
    # Codex gate pass 4 P2 (2026-11-22): home no longer waits on the questions the chat asks later.
    _fresh(client, app_engine)
    _canvas(client)
    _pick(client, "claude")
    _, tok = _connect(client, "Claude")
    _tool(client, tok["access_token"], "whoami")
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 200 and "<h2>You're set</h2>" not in r.text, "home, not a bounce to the setup page"


def _view(**kw):
    base = dict(email="a@b.c", state="active", base_url="https://x", hidden="", canvas_user_id=1, canvas_origin=None,
                agent_path=True, agent="claude", agent_chosen=True)
    return onboarding.Setup(**{**base, **kw})



def test_a_student_reconnecting_is_watched_for_the_next_call():
    # Codex gate pass 4 P2: the page that says it moves on by itself watches a reconnection too.
    from datetime import datetime, timezone
    assert onboarding.chat_waiting(_view(first_call=datetime.now(timezone.utc)))
    assert not onboarding.chat_waiting(_view(first_call=datetime.now(timezone.utc), grants=[CLAUDE_GRANT]))


def test_with_no_calling_client_a_saved_muse_pick_keeps_muses_instructions(client, app_engine):
    # Codex gate pass 4 P3: the saved pick is the fallback when no client is known, Muse included.
    sid = _fresh(client, app_engine)
    _pick(client, "muse")
    got = mcp.handle(app_engine, sid, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert mcp.SIGN_MUSE.strip() in got["result"]["instructions"]


CLAUDE_GRANT = {"client_id": "c1", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]}
MUSE_GRANT = {"client_id": "m1", "redirect_uris": [MUSE_REDIRECT]}
GPT_GRANT = {"client_id": "g1", "redirect_uris": [CHATGPT_REDIRECT]}
CAREERS_GRANT = {"client_id": "studybuddy-muse", "redirect_uris": [MUSE_REDIRECT]}


@pytest.mark.parametrize("picked,grants,connected", [
    ("muse", [MUSE_GRANT], True),
    ("muse", [CLAUDE_GRANT], False),            # Codex gate pass 5 P3-1: another chat's grant is not Muse's
    ("muse", [CAREERS_GRANT], False),           # Careers' fixed client cannot reach /mcp
    ("chatgpt", [GPT_GRANT], True),
    ("chatgpt", [CLAUDE_GRANT], False),
    ("claude", [CLAUDE_GRANT, CAREERS_GRANT], True),
    ("claude", [GPT_GRANT], False),
])
def test_set_up_needs_a_live_connection_to_the_picked_chat(picked, grants, connected):
    from datetime import datetime, timezone
    v = _view(agent=picked, first_call=datetime.now(timezone.utc), grants=grants, connections=len(grants))
    assert onboarding.chat_connected(v) is connected and onboarding.set_up(v) is connected
    assert onboarding.chat_waiting(v) is not connected


def test_replay_marks_the_chat_step_done_only_while_connected():
    # Codex gate pass 5 P3-2: Replay setup reads the same rule as the wizard.
    from datetime import datetime, timezone
    called = datetime.now(timezone.utc)
    on = onboarding.replay(_view(first_call=called, grants=[CLAUDE_GRANT], connections=1), ["canvas", "claude"])
    off = onboarding.replay(_view(first_call=called), ["canvas", "claude"])
    assert "<li class='step done' id=reclaude>" in on and "<li class='step done' id=reclaude>" not in off


def test_the_step_watches_with_or_without_a_pick():
    # Codex gate pass 5 P3-4 tied the "moves on" promise to the watch. Since 2026-11-24 the page opens on Muse with no
    # pick saved and watches anyway, and the promise line is gone (Ari: fewer words); the watch stays.
    for v in (_view(agent_chosen=False), _view()):
        assert "moves on by itself" not in onboarding.claude_block(v)[2]
        assert onboarding.chat_waiting(v) == bool(v.canvas_user_id and not onboarding.set_up(v))


@pytest.mark.parametrize("picked", ["muse", "chatgpt", "claude"])
def test_a_grant_studybuddy_cannot_place_counts_for_the_picked_chat(picked):
    # Codex gate pass 6 P2: a chat whose redirect StudyBuddy does not know (ChatGPT's old chat.openai.com, a second Muse
    # host) is not taken for Claude; it counts for whichever chat was picked, so no pick is stranded.
    from datetime import datetime, timezone
    odd = {"client_id": "x1", "redirect_uris": ["https://chat.openai.com/aip/callback"]}
    v = _view(agent=picked, first_call=datetime.now(timezone.utc), grants=[odd], connections=1)
    assert onboarding.chat_connected(v) and onboarding.set_up(v)


def test_picked_one_chat_connected_another_then_switching_the_pick_finishes(client, app_engine):
    # Codex gate pass 6 P3: the way out for a student who connected a different chat than they picked.
    _fresh(client, app_engine)
    _canvas(client)
    _pick(client, "claude")
    _, tok = _connect(client, "ChatGPT", CHATGPT_REDIRECT)
    _tool(client, tok["access_token"], "whoami")
    before = client.get("/stamp/setup").text
    page = client.get("/onboarding").text
    assert "<h2>You're set</h2>" not in page and "Add StudyBuddy to Claude" in page, "the steps again, watched"
    _pick(client, "chatgpt")
    assert client.get("/stamp/setup").text != before, "the watching page sees the change and reloads"
    assert "Talk to ChatGPT" in client.get("/onboarding").text


def test_a_settings_save_keeps_a_muse_pick(client, app_engine):
    # Whole-train review, train 96: Settings' menu and save knew Claude and ChatGPT only, so a save reset Muse.
    sid = _fresh(client, app_engine)
    _pick(client, "muse")
    from studybuddy_server import dashboard
    dashboard.save_settings(app_engine, sid, {"agent": "muse"})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT agent FROM preferences WHERE student_id = :s"), {"s": sid}).scalar() == "muse"


def test_a_muse_pick_in_settings_is_recorded_as_chosen(client, app_engine):
    # Train 96 review pass 2: Settings' "picked" check knew two chats, so a Muse pick there was never marked chosen.
    sid = _fresh(client, app_engine)
    from studybuddy_server import dashboard
    dashboard.save_settings(app_engine, sid, {"agent": "muse"})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT agent_chosen_at IS NOT NULL FROM preferences WHERE student_id = :s"),
                         {"s": sid}).scalar()
