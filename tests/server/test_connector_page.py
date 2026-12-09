"""/connector: the public page that says what StudyBuddy does inside Muse, ChatGPT
and Claude (plan 00-inbox/2026-10-04-connector-page-plan.md; three equal chats 2026-11-22)."""
from __future__ import annotations

import re

from tests.server.test_dashboard import client  # noqa: F401  (client is a fixture)
from tests.server.test_perf import _counted


def test_the_connector_page_is_public_static_and_names_the_address(app_engine, client):
    r = client.get("/connector")
    assert r.status_code == 200
    page = r.text
    assert "<h1>StudyBuddy, inside Muse, ChatGPT and Claude.</h1>" in page
    for heading in ("In your chat", "What it touches", "Where the line is", "Set up"):
        assert heading in page, heading
    assert re.search(r"<code>https?://[^<]+/mcp</code><button class=copybtn type=button data-copy>Copy</button>", page)
    assert "add StudyBuddy to Chrome to connect Canvas" in page and "Paste one token" not in page   # decision 2026-11-27
    assert "/static/site.css?v=" in page and "/static/connector.css?v=" in page and "/static/earn.js?v=" in page
    assert "<style" not in page and " style=" not in page and "<script>" not in page   # the policy allows nothing inline
    assert _counted(app_engine, lambda: client.get("/connector")) == 0                  # nobody's page: nothing is read
    css = client.get(re.search(r"/static/connector.css\?v=[0-9a-f]+", page).group())
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")


def test_the_connector_page_is_listed_for_search(client):
    """The three chats are equal again (2026-11-22): the page is in the sitemap and no longer marked noindex."""
    from studybuddy_server import site
    assert "/connector" in site.PUBLIC and "/connector<" in client.get("/sitemap.xml").text
    assert "noindex" not in client.get("/connector").text


def test_the_mcp_endpoint_is_untouched(client):
    assert client.get("/mcp").status_code == 405
