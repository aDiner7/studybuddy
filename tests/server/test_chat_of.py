"""Which chat a connection is, one rule (follow-up to train 96's Codex gate passes 3-7): oauth.chat_of reads a
client's redirects, and setup, Careers and the connector's instructions all ask it, never their own copy."""
from datetime import datetime, timezone

import pytest

from studybuddy_server import careers_mcp, mcp, oauth, onboarding
from tests.server.test_dashboard import client  # noqa: F401

CLAUDE = "https://claude.ai/api/mcp/auth_callback"
MUSE = "https://agent.meta.ai/api/hatch/oauth/callback"
GPT = "https://chatgpt.com/connector_platform_oauth_redirect"


@pytest.mark.parametrize("uris,chat", [
    ([CLAUDE], "claude"),
    (["https://claude.com/api/mcp/auth_callback"], "claude"),
    ([CLAUDE, "https://claude.com/api/mcp/auth_callback"], "claude"),
    ([MUSE], "muse"),
    ([GPT], "chatgpt"),
    (["http://localhost:6274/oauth/callback"], ""),
    ([CLAUDE, "http://localhost:6274/oauth/callback"], ""),        # a claude.ai redirect beside one StudyBuddy can't place
    (["https://chat.openai.com/aip/callback"], ""),                 # ChatGPT's old host: unknown, not ChatGPT
    ([CLAUDE, GPT], ""),
    (["https://evil.example\\@claude.ai/cb"], ""),
    (["https://evil.example@claude.ai/cb"], ""),
    (["https://claude.ai.evil.com/cb"], ""),
    (["https://api.claude.ai/cb"], ""),
    (["http://claude.ai/cb"], ""),
    ([], ""),
    (None, ""),
    ([7], ""),
])
def test_chat_of_names_a_chat_only_when_every_redirect_is_its_own(uris, chat):
    assert oauth.chat_of(uris) == chat


def test_is_muse_and_is_chatgpt_are_the_same_rule():
    for uris in ([MUSE], [GPT], [CLAUDE], [MUSE, CLAUDE], ["https://chat.openai.com/aip/callback"]):
        assert oauth.is_muse(uris) == (oauth.chat_of(uris) == "muse")
        assert oauth.is_chatgpt(uris) == (oauth.chat_of(uris) == "chatgpt")


def _view(**kw):
    base = dict(email="a@b.c", state="active", base_url="https://x", hidden="", canvas_user_id=1, canvas_origin=None,
                agent_path=True, agent_chosen=False)
    return onboarding.Setup(**{**base, **kw})


def _g(uri, cid="c1"):
    return {"client_id": cid, "redirect_uris": [uri]}


@pytest.mark.parametrize("grants,chat", [
    ([], ""),
    ([_g("http://localhost:1/cb")], ""),                            # unknown alone is no longer named Claude
    ([_g(CLAUDE)], "claude"),
    ([_g(MUSE)], "muse"),
    ([_g(GPT)], "chatgpt"),
    ([_g(MUSE), _g(CLAUDE)], "claude"),                             # Muse only when it is the one chat known
    ([_g(MUSE), _g(GPT)], "chatgpt"),
    ([_g(CLAUDE), _g(GPT)], "chatgpt"),
    ([_g(MUSE), _g("http://localhost:1/cb")], "muse"),              # was Claude, when unknown counted as Claude
    ([_g(MUSE, onboarding.CAREERS_CLIENT)], ""),                    # Careers' fixed client connects no chat
    ([_g(MUSE, onboarding.CAREERS_CLIENT), _g(CLAUDE)], "claude"),
])
def test_with_no_pick_the_chat_is_the_one_its_grants_show(grants, chat):
    assert onboarding.chat(_view(grants=grants, connections=len(grants))) == chat


def test_a_pick_wins_over_the_grants():
    assert onboarding.chat(_view(agent="muse", agent_chosen=True, grants=[_g(GPT)])) == "muse"


def test_an_unknown_only_student_with_no_pick_is_set_and_told_their_chat_not_claude():
    v = _view(grants=[_g("http://localhost:1/cb")], connections=1, first_call=datetime.now(timezone.utc))
    assert onboarding.set_up(v)
    page = onboarding.chat_done(v)
    assert "Talk to your chat" in page and "Claude" not in page


def test_careers_has_one_fixed_client_constant():
    assert careers_mcp.MUSE_CLIENT is onboarding.CAREERS_CLIENT


@pytest.mark.parametrize("uris,chat", [([CLAUDE], "claude"), ([MUSE], "muse"), ([GPT], "chatgpt"),
                                       (["http://localhost:1/cb"], "")])
def test_the_connector_carries_the_callers_chat(client, app_engine, uris, chat):
    from tests.server.test_connector import _connect
    from tests.server.test_onboarding_in_claude import _fresh
    sid = _fresh(client, app_engine)
    _, tok = _connect(client, "Agent", uris[0])
    who = oauth.bearer_client(app_engine, sid, f"Bearer {tok['access_token']}")
    assert who["chat"] == chat
    assert bool(who.get("muse")) == (chat == "muse") and bool(who.get("chatgpt")) == (chat == "chatgpt")


def test_an_unknown_caller_is_told_the_picked_chats_instructions(client, app_engine):
    from tests.server.test_first_five_minutes import _pick
    from tests.server.test_onboarding_in_claude import _fresh
    from tests.server.test_onboarding_in_muse import _canvas
    sid = _fresh(client, app_engine)
    _canvas(client)
    _pick(client, "muse")
    told = mcp._told(app_engine, sid, {"id": "x", "chat": ""})
    assert told == mcp._told(app_engine, sid, {"id": "x", "chat": "muse", "muse": True})
    assert told != mcp._told(app_engine, sid, {"id": "x", "chat": "claude"})
