"""/canvas-ai-for-students and its Markdown twin: the page that answers "is there a Canvas AI I can set up
myself?" for a student or their agent (agent discovery plan, 2026-11-11)."""
import json
import re

from studybuddy_server import answer, site
from tests.server.test_dashboard import client  # noqa: F401  (client is a fixture)
from tests.server.test_perf import _counted


def _ld(page: str) -> list[dict]:
    return [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]


def test_the_answer_page_is_public_static_and_listed(app_engine, client):
    r = client.get("/canvas-ai-for-students")
    assert r.status_code == 200
    page = r.text
    assert "<h1>A Canvas AI you set up yourself.</h1>" in page and "href='/signup'" in page
    assert re.search(r'<meta name="?description"? content="[^"]{50,160}">', page)
    assert "<style" not in page and " style=" not in page and "<script>" not in page
    assert _counted(app_engine, lambda: client.get("/canvas-ai-for-students")) == 0
    assert "/canvas-ai-for-students" in site.PUBLIC
    sitemap = client.get("/sitemap.xml").text
    for path in ("/canvas-ai-for-students", "/canvas-ai-for-students.md", "/muse.md", "/index.md"):
        assert f"<loc>http://testserver{path}</loc>" in sitemap, path
        assert client.get(path).status_code == 200, path
    assert "http://testserver/canvas-ai-for-students.md" in client.get("/llms.txt").text
    assert "<link rel=alternate type=text/markdown href='http://testserver/canvas-ai-for-students.md'>" in page


def test_every_claim_about_another_tool_cites_its_source(client):
    page = client.get("/canvas-ai-for-students").text
    body = page[page.index("<main"):page.index("id=sources")]
    pinned = {"enabled by a Canvas administrator,": "s1", "are installed by one.": "s2",
              "was a beta for Superhuman Go users when it was announced.": "s3"}
    for claim, source in pinned.items():
        at = body.index(claim)
        assert f'href="#{source}"' in body[at:at + len(claim) + 40], claim
    for n in re.findall(r'href="#s(\d)"', page):
        assert f'id="s{n}"' in page
    # Muse, ChatGPT and Claude are three equal chats (2026-11-22); nothing about grades (decision 2026-09-02).
    assert all(chat in body for chat in ("Muse", "ChatGPT", "Claude"))
    assert not re.search(r"\bgrades?\b", body, re.I)


def test_the_faq_on_the_page_its_data_and_its_twin_agree(client):
    page = client.get("/canvas-ai-for-students").text
    graph = {g["@type"]: g for block in _ld(page) for g in block["@graph"]}
    faq = [(q["name"], q["acceptedAnswer"]["text"]) for q in graph["FAQPage"]["mainEntity"]]
    assert faq == list(answer.FAQ)
    md = client.get("/canvas-ai-for-students.md")
    assert md.headers["content-type"].startswith("text/markdown")
    for q, a in answer.FAQ:
        assert f"<h3>{q}</h3>".replace("'", "&#x27;") in page and f"### {q}\n{a}" in md.text, q
    assert "[1]" in md.text and "https://blog.superhuman.com/coursework-helper/" in md.text
    offer = graph["SoftwareApplication"]["offers"]
    assert (offer["price"], offer["priceCurrency"]) == ("0", "USD") and offer["description"] == "Free"
    # no unconditional nightly promise in the structured data either (Codex pass 2, 2026-11-22)
    assert "every night it prepares" not in graph["SoftwareApplication"]["description"]
    # the twin's calls to action match the page: free, no trial, and a way in from each chat (Codex pass 1, 2026-11-22)
    assert "trial" not in md.text.lower() and "/muse.md)" in md.text and "/setup.md)" in md.text


def test_the_homepage_names_the_app_and_its_price(client):
    graph = {g["@type"]: g for block in _ld(client.get("/").text) for g in block["@graph"]}
    assert {"Organization", "WebSite", "SoftwareApplication"} <= set(graph)
    assert graph["SoftwareApplication"]["offers"]["price"] == "0"
