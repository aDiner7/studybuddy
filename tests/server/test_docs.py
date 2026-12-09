"""/docs, the connector's guide for students and app directory reviewers, and the age rule in the
privacy policy and terms (decision 2026-11-03)."""
import re

from studybuddy_server import connector, mcp, site, tools
from tests.server.test_dashboard import client  # noqa: F401  (client is a fixture)


def test_the_docs_page_explains_setup_and_every_tool(client):
    page = client.get("/docs")
    assert page.status_code == 200
    text = page.text
    assert "/mcp" in text and "/muse.md" in text
    # Muse, ChatGPT and Claude are three equal chats, and there is no dashboard (2026-11-22).
    intro = re.search(r"<h1>StudyBuddy connector guide</h1><p>(.*?)</p>", text, re.S).group(1)
    setup = re.search(r"<h2>Set up</h2><ol>(.*?)</ol>", text, re.S).group(1)
    for part in (intro, setup, connector.DOCS_DESC):
        assert all(chat in part for chat in ("Muse", "ChatGPT", "Claude")), part
    assert "Show me my dashboard" not in text and "friends" not in intro
    assert "support@app.studybuddy.example" in text and "href='/privacy'" in text
    for tool in tools.describe() + mcp.careers_tools():     # one StudyBuddy connector (decision 2026-11-22)
        row = re.search(rf"<tr><td><code>{tool['name']}</code></td><td>([^<]+)</td><td>([^<]+)</td></tr>", text)
        assert row, f"{tool['name']} has no row on /docs"
        assert row.group(2) == ("Reads" if tool["annotations"]["readOnlyHint"] else "Changes"), tool["name"]


def test_a_new_tool_cannot_ship_without_a_line_on_the_docs_page():
    assert set(connector.TOOL_DOCS) == {t["name"] for t in tools.describe() + mcp.careers_tools()}


def test_the_docs_page_is_public_and_in_the_sitemap(client):
    assert "/docs" in site.PUBLIC
    assert "<loc>http://testserver/docs</loc>" in client.get("/sitemap.xml").text
    assert re.search(r'<meta name="?description"? content="[^"]{50,160}">', client.get("/docs").text)


def test_studybuddy_is_for_thirteen_and_older(client):
    privacy, terms = client.get("/privacy").text, client.get("/terms").text
    assert "under 13" in privacy and "at least 13" in terms


def test_the_terms_no_longer_promise_the_course_ai_rule_on_drafts(client):
    """StudyBuddy stopped reading course AI policies on 2026-10-13; the terms still said every draft shows it."""
    terms = client.get("/terms").text
    assert "AI-use rule at the top" not in terms
    assert "StudyBuddy does not read it" in terms


def test_the_docs_page_says_where_a_change_can_reach_beyond_studybuddy(client):
    """Codex, 2026-11-03: studybuddy_write can share a chapter, drafts reach the
    student's Drive, and in Claude an approved application can be sent: the page must not say nothing leaves StudyBuddy."""
    text = client.get("/docs").text
    assert "nothing reaches Canvas or anyone else" not in text
    assert "Google Drive" in text and "unlisted link" in text
    assert "approved those exact answers" in text


def test_the_docs_page_does_not_promise_drive_copies_of_code(client):
    """Train 30 review (Codex, 2026-11-03): source files and code projects are never copied to Drive (#465);
    a project draft is a zip download from StudyBuddy."""
    text = client.get("/docs").text
    assert "Notes, drafts and mock exams are also copied" not in text
    assert "Code stays in StudyBuddy" in text and "zip" in text
