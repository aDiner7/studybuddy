"""The page in Claude, lighter and without its dead buttons (audit 2026-10-04,
00-inbox/2026-10-04-artifact-feature-audit.md): a quiz comes when it is opened,
and what only the site could do is left off the page in Claude."""
from pathlib import Path

from tests.server.test_connector import _connect
from tests.server.test_dashboard import _seed, client  # noqa: F401


def test_studybuddy_js_fills_a_quiz_as_it_fills_notes():
    js = Path("src/studybuddy_server/static/studybuddy.js").read_text()
    assert js.count('".nbody[data-src], .qs[data-src]"') == 2


def test_the_site_keeps_them(client, app_engine, owner_engine):
    _seed(owner_engine, app_engine, client)
    _connect(client)
    page = client.get("/?tab=settings").text
    assert "<h2>Recordings</h2>" in page and "Replay setup" in page and "Do my work with" in page


def test_on_the_agent_path_the_google_row_says_claude_keeps_the_calendar():
    base = dict(email="a@b", state="active", base_url="x", hidden="", canvas_user_id=None, canvas_origin="")
    from studybuddy_server.onboarding import Setup, google_block
    said = google_block(Setup(**base, google="ok", google_extras=True, agent_path=True))
    assert "Claude keeps the calendar" in said and "written directly" not in said
    assert "written directly" in google_block(Setup(**base, google="ok", google_extras=True))


