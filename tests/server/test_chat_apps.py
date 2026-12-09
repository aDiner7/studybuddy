"""Gmail, Google Calendar and Google Drive in the student's chat app (Ari, 2026-10-10: a friend set up StudyBuddy in
ChatGPT and none of the three was ever connected, and nothing said so). StudyBuddy cannot see the chat app's
connections, so setup asks for all three, each run the agent says which it can use, and Today names what is
missing until it is connected."""
from sqlalchemy import text

from studybuddy_server import mcp, tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _csrf, _seed, client  # noqa: F401
from tests.server.test_onboarding_in_chatgpt import TOKEN, _chatgpt
from tests.server.test_onboarding_in_claude import _claude_called, _fresh, _page


def _connected(app_engine, sid, name):
    """The student's chat app holds a live grant, as one that is calling StudyBuddy does."""
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO oauth_clients (client_id, client_name, redirect_uris) VALUES (:n, :n, '[]') "
                       "ON CONFLICT DO NOTHING"), {"n": name})
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at) "
                       "VALUES (:t, :s, :n, 'refresh', gen_random_uuid(), now() + interval '30 days')"),
                  {"t": f"tok-{sid}", "s": sid, "n": name})


def _apps(app_engine, sid, by=None, **has):
    """The report, made by ChatGPT unless `by` names another client."""
    return tools.call(app_engine, sid, "studybuddy_write", {"what": "apps", "args": has}, by or {"chatgpt": True})


def _set_up(client, app_engine, chatgpt=True):
    sid = _chatgpt(client, app_engine) if chatgpt else _fresh(client, app_engine)
    client.post("/onboarding/canvas", data={"token": TOKEN, "csrf": _csrf(client)})
    _claude_called(app_engine, sid)
    _connected(app_engine, sid, "ChatGPT" if chatgpt else "Claude")
    tools.call(app_engine, sid, "studybuddy_write", {"what": "setup", "args": {
        "night": "no", "gmail": "declined", "drive": "declined"}})
    return sid


def test_the_agent_says_which_apps_it_can_use_and_studybuddy_keeps_it(client, app_engine):
    sid = _set_up(client, app_engine)
    got = _apps(app_engine, sid, gmail=True, calendar=False, drive=False)
    assert got["missing"] == ["Google Calendar", "Google Drive"] and "once" in got["then"]
    with student_scope(app_engine, sid) as c:
        kept = c.execute(text("SELECT chat_apps, chat_apps_at IS NOT NULL FROM preferences WHERE student_id = :s"),
                         {"s": sid}).one()
    assert sorted(kept[0]) == ["gmail"] and kept[1]
    assert _apps(app_engine, sid, gmail=True, calendar=True, drive=True)["missing"] == []
    assert {"what": "apps", "door": "studybuddy_write"}.items() <= next(
        c for c in tools.call(app_engine, sid, "whoami", {})["can"] if c["what"] == "apps").items()


def test_every_run_is_told_to_say_which_apps_it_has():
    for app in ("claude", "chatgpt"):
        told = mcp.instructions(False, True, app)
        assert 'report_apps' in told and told.index('report_apps') < told.index("The mail step:")


def test_every_setup_ask_names_the_three_apps():
    # One setup in every chat (decision 2026-11-22), asked after the first run.
    assert all(a in tools.SETUP_NEXT for a in ("Gmail", "Google Calendar", "Google Drive"))
