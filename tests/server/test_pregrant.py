"""Open Muse is the Connect press (decision 2026-11-27): pressing a chat's button on StudyBuddy's page writes a two-minute,
one-use pregrant, and the next signed-in /oauth/authorize issues a code with no page only when the request is that
chat's, by where its codes go. Anything else gets the Connect page, as before."""
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import text

from studybuddy_server import auth, oauth
from tests.server.test_connector import _csrf, _handoff_url, _pkce, _sign_in, client  # noqa: F401

# Each chat's callback as production's oauth_clients hold it (read 2026-11-27: 31 Claude, 19 Muse, 21 ChatGPT clients).
MUSE = "https://agent.meta.ai/api/hatch/oauth/callback"
CLAUDE = "https://claude.ai/api/mcp/auth_callback"
CHATGPT = "https://chatgpt.com/connector/oauth/GfSDfzJAvbYM"


def _register(client, *uris: str) -> str:
    reg = client.post("/oauth/register", json={"client_name": "Agent", "redirect_uris": list(uris)})
    assert reg.status_code == 201, reg.text
    return reg.json()["client_id"]


def _authorize(client, cid: str, redirect: str):
    _, challenge = _pkce()
    return client.get("/oauth/authorize", params={
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "state": "st",
        "code_challenge": challenge, "code_challenge_method": "S256"})


def _open(client, chat: str):
    return client.post("/chat/open", data={"chat": chat, "csrf": _csrf(client)})


def _issued(r, redirect: str) -> bool:
    if "Connect Agent to StudyBuddy?" in r.text:
        return False
    loc = urlsplit(_handoff_url(r))
    assert f"https://{loc.netloc}{loc.path}" == redirect
    q = parse_qs(loc.query)
    return bool(q.get("code")) and q["state"] == ["st"]


def test_the_hosts_are_productions():
    assert oauth.CHAT_HOSTS["agent.meta.ai"] == "muse"
    assert oauth.CHAT_HOSTS["claude.ai"] == "claude"
    assert oauth.CHAT_HOSTS["chatgpt.com"] == "chatgpt"


@pytest.mark.parametrize("chat,redirect", [("muse", MUSE), ("claude", CLAUDE), ("chatgpt", CHATGPT)])
def test_the_press_connects_that_chat_with_no_page(client, chat, redirect):
    _sign_in(client)
    cid = _register(client, redirect)
    r = _open(client, chat)
    assert r.status_code == 200 and "http-equiv=refresh" in r.text      # on to the chat, as a page that navigates
    assert _issued(_authorize(client, cid, redirect), redirect)


def test_the_press_opens_the_chats_own_link(client):
    _sign_in(client)
    for chat, host in (("muse", "muse.ai"), ("claude", "claude.ai"), ("chatgpt", "chatgpt.com")):
        assert urlsplit(_handoff_url(_open(client, chat))).netloc == host


def test_no_press_is_the_connect_page(client):
    _sign_in(client)
    cid = _register(client, MUSE)
    assert not _issued(_authorize(client, cid, MUSE), MUSE)


def test_another_chats_host_is_the_connect_page_and_spends_the_press(client):
    _sign_in(client)
    claude, muse = _register(client, CLAUDE), _register(client, MUSE)
    _open(client, "muse")
    assert not _issued(_authorize(client, claude, CLAUDE), CLAUDE)
    assert not _issued(_authorize(client, muse, MUSE), MUSE)         # the first authorize after the press spent it


def test_a_client_with_one_foreign_redirect_is_the_connect_page(client):
    _sign_in(client)
    cid = _register(client, MUSE, "https://evil.example/cb")
    _open(client, "muse")
    assert not _issued(_authorize(client, cid, MUSE), MUSE)


def test_a_press_is_used_once(client):
    _sign_in(client)
    cid = _register(client, MUSE)
    _open(client, "muse")
    assert _issued(_authorize(client, cid, MUSE), MUSE)
    assert not _issued(_authorize(client, cid, MUSE), MUSE)


def test_a_press_runs_out_after_two_minutes(client, owner_engine):
    _sign_in(client)
    cid = _register(client, MUSE)
    _open(client, "muse")
    _age_pregrants(owner_engine, timedelta(minutes=2, seconds=1))
    assert not _issued(_authorize(client, cid, MUSE), MUSE)


def test_another_students_press_does_not_count(client):
    _sign_in(client)
    cid = _register(client, MUSE)
    _open(client, "muse")
    client.cookies.clear()
    _sign_in(client)                                    # a new Google id: another student
    assert not _issued(_authorize(client, cid, MUSE), MUSE)


def test_the_press_needs_csrf_and_a_known_chat(client):
    _sign_in(client)
    assert client.post("/chat/open", data={"chat": "muse"}).status_code == 403
    assert client.post("/chat/open", data={"chat": "gemini", "csrf": _csrf(client)}).status_code == 400


def test_a_new_press_replaces_the_last(client, owner_engine):
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM oauth_pregrants"))
    _sign_in(client)
    _open(client, "muse")
    _open(client, "claude")
    with owner_engine.begin() as c:
        rows = c.execute(text("SELECT chat FROM oauth_pregrants")).scalars().all()
    assert rows == ["claude"]


def _age_pregrants(owner_engine, by: timedelta) -> None:
    with owner_engine.begin() as c:
        c.execute(text("UPDATE oauth_pregrants SET expires_at = expires_at - :d, created_at = created_at - :d"),
                  {"d": by})


@pytest.mark.parametrize("chat,redirect", [("claude", "https://claude.ai/share/leaky"),
                                           ("muse", "https://agent.meta.ai/other/callback"),
                                           ("chatgpt", "https://chatgpt.com/g/leaky")])
def test_another_path_on_the_chats_host_is_the_connect_page(client, chat, redirect):
    """Only the chat's own OAuth callback, as production holds it, not any page on its host (security review,
    2026-11-27): a page there that leaks its query would hand the code to whoever registered it."""
    _sign_in(client)
    cid = _register(client, redirect)
    _open(client, chat)
    assert not _issued(_authorize(client, cid, redirect), redirect)


def test_disconnecting_everything_cancels_the_press(client):
    """Codex gate pass 1, P1: a press made before the student revoked every connector does not survive it."""
    _sign_in(client)
    cid = _register(client, MUSE)
    _open(client, "muse")
    client.post("/connector/revoke", data={"csrf": _csrf(client)})
    assert not _issued(_authorize(client, cid, MUSE), MUSE)


def test_a_press_from_before_a_revocation_mints_nothing_that_works(client, owner_engine):
    """The same race inside the door: the grant generation moves on after the press (as revoke_all moves it) and
    the row is somehow still there. The press is from the old generation, so it is refused."""
    _sign_in(client)
    cid = _register(client, MUSE)
    _open(client, "muse")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET auth_generation = auth_generation + 1 "
                       "WHERE id IN (SELECT student_id FROM oauth_pregrants)"))
    assert not _issued(_authorize(client, cid, MUSE), MUSE)


def test_one_press_a_student_is_held_by_the_schema(owner_engine):
    """Codex gate pass 1, P2: two presses at once cannot leave two rows; the student is the key."""
    with owner_engine.begin() as c:
        key = c.execute(text(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid "
            "AND a.attnum = ANY(i.indkey) WHERE i.indrelid = 'oauth_pregrants'::regclass AND i.indisprimary")).scalars().all()
    assert key == ["student_id"]


def test_a_stale_press_writes_nothing_not_even_scopes(client, app_engine, owner_engine):
    """Codex gate pass 2, P1: a press spent, then a revocation, then the code: nothing is issued and the client's
    scopes, shared by every token of the pair, are not touched."""
    _sign_in(client)
    cid = _register(client, MUSE)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    _, challenge = _pkce()
    req = oauth.AuthRequest(cid, "Agent", MUSE, "st", challenge, "full", "muse")
    with owner_engine.begin() as c:
        old = c.execute(text("SELECT auth_generation FROM students WHERE id = :s"), {"s": sid}).scalar()
    oauth.revoke_all(app_engine, sid)
    with pytest.raises(oauth.OAuthError):
        oauth.issue_code(app_engine, sid, req, generation=old)
    with owner_engine.begin() as c:
        assert not c.execute(text("SELECT 1 FROM client_scopes WHERE student_id = :s AND client_id = :c"),
                             {"s": sid, "c": cid}).first()
        assert not c.execute(text("SELECT 1 FROM oauth_codes WHERE student_id = :s AND client_id = :c"),
                             {"s": sid, "c": cid}).first()
