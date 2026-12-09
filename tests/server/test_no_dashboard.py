"""StudyBuddy runs in Muse, ChatGPT and Claude, in the chat, with no dashboard (decision 2026-11-22): the connector
draws no page in any chat. show_dashboard and ChatGPT's widget are gone, the page-only doors are refused, every
chat is told to answer from get_today, and setup runs in the chat for all three, as it did for Muse. The page code
itself was deleted on its own train (2026-11-22-the-dashboard-code-is-deleted): a page-only door is now a `what`
StudyBuddy does not have."""
import pytest

from studybuddy_server import assets, inclaude, mcp, tools
from tests.server.test_connector import _connect, _rpc, _tool
from tests.server.test_dashboard import client  # noqa: F401
from tests.server.test_onboarding_in_claude import _fresh
from tests.server.test_onboarding_in_muse import MUSE_REDIRECT, _canvas

CHATGPT_REDIRECT = "https://chatgpt.com/connector_platform_oauth_redirect"
CHATS = [("Claude", None), ("ChatGPT", CHATGPT_REDIRECT), ("Muse", MUSE_REDIRECT)]
PAGE_WHATS = ("dashboard", "page", "site_assets", "backdrop", "run_kit", "dashboard_page", "run", "ask_history")
PAGE_WRITES = ("page_error", "form", "ask_turn", "artifact_link", "first_run", "nudge", "job_fit", "write_job")


def _token(client, app_engine, name, redirect, canvas=True):
    sid = _fresh(client, app_engine)
    if canvas:
        _canvas(client)
    _, tok = _connect(client, name, redirect) if redirect else _connect(client, name)
    return sid, tok["access_token"]


@pytest.mark.parametrize("name,redirect", CHATS)
def test_no_chat_is_offered_a_page(client, app_engine, name, redirect):
    _, tok = _token(client, app_engine, name, redirect)
    listed = _rpc(client, tok, "tools/list").json()["result"]["tools"]
    assert "show_dashboard" not in {t["name"] for t in listed}
    assert not any("openai/outputTemplate" in (t.get("_meta") or {}) for t in listed)
    assert _rpc(client, tok, "resources/list").json()["result"]["resources"] == []
    assert "error" in _rpc(client, tok, "resources/read", {"uri": "ui://studybuddy/today.html"}).json()


@pytest.mark.parametrize("what", PAGE_WHATS)
def test_a_page_read_is_gone(client, app_engine, what):
    sid, _ = _token(client, app_engine, "Claude", None)
    assert what not in tools.DOOR_READS and what not in tools.READS
    with pytest.raises(tools.ToolError, match=f"StudyBuddy has nothing called '{what}' to read"):
        tools.call(app_engine, sid, "studybuddy_read", {"what": what})


@pytest.mark.parametrize("what", PAGE_WRITES)
def test_a_page_write_is_gone(client, app_engine, what):
    sid, _ = _token(client, app_engine, "Claude", None)
    assert what not in tools.DOOR_WRITES and what not in tools.WRITES
    with pytest.raises(tools.ToolError, match=f"StudyBuddy has nothing called '{what}' to write"):
        tools.call(app_engine, sid, "studybuddy_write", {"what": what, "args": {}})


def test_the_page_code_is_gone():
    assert not hasattr(tools, "NO_PAGE") and not hasattr(tools, "NO_PAGE_TEXT")
    for name in ("_dashboard", "_dashboard_page", "dashboard_shell", "_page", "_form", "_site_assets", "_backdrop",
                 "_run_kit", "_run_state", "_nudge", "_first_run", "_page_error", "_ask_turn", "_ask_history",
                 "_artifact_link", "_write_job", "SITE"):
        assert not hasattr(tools, name), name
    for name in ("claude-dashboard.html", "claude-runner.js", "claude-ask.js", "claude-shortcut.js", "sky"):
        assert not (assets.STATIC / name).exists(), name
    assert not hasattr(inclaude, "Site") and not hasattr(inclaude, "PAGES") and not hasattr(inclaude, "FORMS")
    assert tools.submit_job_fit and "submit_job_fit" in tools.REGISTRY, "Careers' own fit tool stays"


@pytest.mark.parametrize("app", ["claude", "chatgpt", "muse"])
def test_every_chat_answers_in_the_chat(app):
    told = mcp.instructions(False, True, app)
    for gone in ("dashboard_page", "show_dashboard", "publish the same page", "publish it as given"):
        assert gone not in told, (app, gone)
    assert "call get_today and tell them in the chat" in told


@pytest.mark.parametrize("name,redirect", CHATS)
def test_setup_runs_in_the_chat_for_every_chat(client, app_engine, name, redirect):
    _, tok = _token(client, app_engine, name, redirect)
    who, err = _tool(client, tok, "whoami")
    assert not err
    nxt = who["setup"]["next"]
    assert nxt == tools.SETUP_NEXT, name
    assert "dashboard_page" not in nxt and "show_dashboard" not in nxt


@pytest.mark.parametrize("name,redirect", CHATS)
def test_setup_sends_a_student_without_canvas_to_the_site(client, app_engine, name, redirect):
    _, tok = _token(client, app_engine, name, redirect, canvas=False)
    who, _ = _tool(client, tok, "whoami")
    nxt = who["setup"]["next"]
    assert nxt.startswith("This student has not connected Canvas") and f"{tools.BASE_URL}/onboarding" in nxt
