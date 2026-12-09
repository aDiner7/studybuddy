"""A student can start StudyBuddy in their chat (Ari, 2026-11-23): the chat's Connect page signs them up, and whoami
walks them through Canvas step by step: StudyBuddy for Canvas in Chrome on a computer (decision 2026-11-27)."""
from studybuddy_server import auth, tools
from tests.server.test_app import _sign_in, client  # noqa: F401
from tests.server.test_connector import _connect, _tool
from tests.server.test_onboarding_in_muse import MUSE_REDIRECT


def test_a_chat_first_student_is_walked_through_canvas_in_the_chat(client, app_engine, owner_engine):
    """Signing in at the Connect page is the sign-up; a new student is on the chat path by the sign-up trigger
    (0078), with no switch, and whoami names each Canvas step. StudyBuddy names a school only when it can place the
    student (bound, or their email's domain), never YU by default (Codex gate pass 1, P1): a Gmail student gets the
    general steps and is told to stop if the setup page names another school."""
    from sqlalchemy import text
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    for name, redirect in (("Muse", MUSE_REDIRECT), ("Claude", "")):
        _, tok = _connect(client, name, redirect)
        who, err = _tool(client, tok["access_token"], "whoami")
        assert not err, name
        nxt = who["setup"]["next"]
        assert "yu.instructure.com" not in nxt, "an unplaced student: no YU"
        assert "names a school that is not theirs" in nxt and "support@app.studybuddy.example" in nxt, name
        assert "http://testserver/onboarding" in nxt and "Connect Canvas" in nxt, name     # no listing in tests
        assert "New Access Token" not in nxt and "Never ask for a Canvas token" in nxt, name
        assert "Chrome extension" in nxt and "call whoami again" in nxt, name
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET university_id = (SELECT id FROM universities WHERE slug = 'yu') "
                       "WHERE id = :s"), {"s": sid})
    _, tok = _connect(client, "Claude")
    nxt = _tool(client, tok["access_token"], "whoami")[0]["setup"]["next"]
    assert "names a school that is not theirs" not in nxt, "a student StudyBuddy can place has nothing to check"


def test_no_agent_guide_lets_the_agent_handle_a_token():
    """Codex gate pass 1, P1, and decision 2026-11-27: no guide offers a token, and every one forbids handling one."""
    from pathlib import Path
    static = Path(__file__).resolve().parents[2] / "src" / "studybuddy_server" / "static"
    for f in ("setup.md", "muse.md"):
        body = (static / f).read_text()
        assert "anywhere except StudyBuddy's own form" not in body, f
        assert "Never ask for a Canvas token" in body and "New Access Token" not in body, f


def test_the_canvas_guide_asks_an_unplaced_student_to_check_the_school():
    placed = tools.canvas_guide("https://studybuddy.test", "https://yu.instructure.com")
    assert "support@app.studybuddy.example" not in placed
    plain = tools.canvas_guide("https://studybuddy.test", None)
    assert "None" not in plain and "support@app.studybuddy.example" in plain
