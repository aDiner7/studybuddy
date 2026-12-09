"""The marketing page is what / shows before sign-in, from files the
strict Content-Security-Policy allows."""
import json
import re
from html import unescape
from html.parser import HTMLParser

from studybuddy_server import assets, claims, site
from tests.server.test_dashboard import _seed, client  # noqa: F401


def test_a_visitor_gets_the_marketing_page_with_every_file_hashed(client):
    r = client.get("/")
    page = r.text
    assert r.status_code == 200 and "/auth/google" in page
    # the bar's button and the plan's (the hero's and the phone-only close went, Ari 2026-11-12)
    # Add StudyBuddy to Chrome since 2026-11-27 (extension first): the bar's and the plan's
    assert "waitlist" not in page.lower() and page.count('href="/canvas/ext/start"') >= 2
    assert "/privacy" in page and "/terms" in page and 'href="/earn"' not in page
    assert "<style" not in page and "<script>" not in page and "data:image" not in page and " style=" not in page
    assert "{{" not in page and "fonts.googleapis.com" not in page
    # The entrances are armed by a script in the head, before first paint, and disarmed if landing.js never runs.
    assert page.index(assets.url("landing-boot.js")) < page.index(assets.url("landing.css"))
    assert "<script src='%s'></script>" % assets.url("landing-boot.js") in page
    for name in ("landing-boot.js", "landing.css", "landing.js"):
        assert assets.url(name) in page, name
        f = client.get(assets.url(name))
        assert f.status_code == 200 and f.headers["cache-control"] == "public, max-age=31536000, immutable", name
    assert "default-src 'self'" in r.headers["content-security-policy"]
    # Each face is linked by the server's own hash: a font asked for without it is served no-store, on every visit.
    css = client.get(assets.url("landing.css")).text
    for name in ("landing-bricolage.woff2", "landing-geist.woff2", "landing-archivo.woff2"):
        assert 'url("%s?v=%s")' % (name, assets.version(name)) in css, name
        font = client.get(assets.url(name))
        assert font.headers["content-type"] == "font/woff2" and "immutable" in font.headers["cache-control"]
    assert re.search(r"<html lang=.en.>", page)


def test_the_landing_page_leads_with_what_the_student_gets_and_claims_no_members_it_lacks(client):
    """The redesign of 2026-11-08: StudyBuddy in Canvas and the internships lead, and since 2026-11-22 Muse, ChatGPT and
    Claude are the three equal chats it runs in, with no dashboard; every sample says it is an example (the hero's briefing, the Muse stories, the internship story, the lecture steps).
    Nothing invents a member, a count or a quote."""
    page = client.get("/").text
    assert '<h1 id="hero-h1">StudyBuddy <span class="ser">through college</span></h1>' in page   # Ari, 2026-11-27
    # the three chats, equal (Ari, 2026-11-22), named under the headline as what StudyBuddy connects to (Ari, 2026-11-24)
    assert re.search(r'Connects to <span class="hc-chat-claude">Claude</span><i>, </i><span class="hc-chat-gpt">ChatGPT</span>'
                     r'<i> or </i><span class="hc-chat-muse">Muse</span>', page)
    assert "Paste one link into Muse, ChatGPT or Claude." in page and "StudyBuddy runs on Muse" not in page and "for Muse.<" not in page
    for screen in ("dashboard", "StudyBuddy · review", "StudyBuddy · 38 postings", "Watching for you"):  # no StudyBuddy screen shown
        assert screen not in page, screen
    assert 'class="gh-ctas"' not in page and 'href="/how-it-works"' in page
    assert ">Sample data<" not in page and page.count(">Example<") == 1  # the hero's chat, the one sample (2026-11-24)
    for gone in ("Become a member", "Founding members", 'id="next-no"', "Meet Finn", "Preview only", "Mockup only",
                 "Unpublished design preview", "placeholder"):
        assert gone not in page, gone
    for invented in ("testimonial", "students already", "members already", "join thousands"):
        assert invented not in page.lower(), invented


def test_how_it_works_holds_the_technical_sections_with_every_file_hashed(client):
    r = client.get("/how-it-works")
    page = r.text
    assert r.status_code == 200 and "default-src 'self'" in r.headers["content-security-policy"]
    for kept in ("Your AI does the preparation.", "Set up once.", "Where the line is", "Does StudyBuddy submit anything?"):
        assert kept in page, kept
    # It sells StudyBuddy as the landing page does (Ari, 2026-11-22): the three chats, equal, and no dashboard.
    for gone in ("Everything for the day", "dashboard", 'id="tabs"', "site-today", "3 friends"):
        assert gone not in page, gone
    assert "StudyBuddy gives your AI (Muse, ChatGPT or Claude) the full context of your classes." in page
    # connecting alone promises no scheduled work: the chat helps when asked (Ari, 2026-11-23)
    assert "overnight" not in page and "nightly" not in page and claims.TRIGGER in page
    assert 'href="/about"' not in page and "href='/about'" not in page
    assert '<a class="howlink" href="/">← Back to StudyBuddy</a>' in page
    assert 'href="/signup"' in page and "/auth/google" in page
    assert site.SiteChrome.header() in page and site.SiteChrome.footer() in page
    # The agent is the student's own chat here, as on the landing page (Ari, 2026-11-22): no Finn, named or drawn.
    assert "Finn" not in page and "<svg class='finn'" not in page and "{{FINN}}" not in page
    assert "Ask in your chat" in page and "Your AI helps. You do the work." in page
    assert "<style" not in page and "<script>" not in page and "data:image" not in page and " style=" not in page
    assert "{{" not in page and re.search(r"<html lang=.en.>", page)
    for name in ("site.css", "site.js"):
        assert assets.url(name) in page, name
        f = client.get(assets.url(name))
        assert f.status_code == 200 and f.headers["cache-control"] == "public, max-age=31536000, immutable", name
    assert client.get(assets.url("site-today.jpg")).headers["content-type"] == "image/jpeg"


# Pages that wear the one marketing bar. Launchpad is public too, and keeps its own bar
# because that bar is the recruiting contact.
_CHROME = ("/how-it-works", "/vs/aiapply", "/connector", "/signup", "/privacy", "/terms")


def test_public_pages_share_one_header_and_footer_and_none_link_to_about(client):
    """COAST-207: one bar and one footer. /about is a redirect, not a second landing page.
    Launchpad stays public and keeps the mailtos it had."""
    header, footer = site.SiteChrome.header(), site.SiteChrome.footer()
    # The landing page's bar on every public page (2026-11-09): its links, Sign in, Get started for free.
    assert 'href="/"' in header and "Get started for free" in header and "Join free" not in header
    assert 'href="/#pricing"' in header and "Meet Finn" not in header and "support@app.studybuddy.example" in footer
    for path in _CHROME:
        page = client.get(path).text
        assert page.count(header) == 1 and page.count(footer) == 1, path
        assert 'href="/about"' not in page and "href='/about'" not in page, path
        assert "<style" not in page and " style=" not in page and "<script>" not in page, path
    pad = client.get("/launchpad").text
    assert client.get("/launchpad").status_code == 200
    assert 'href="/about"' not in pad and "href='/about'" not in pad
    assert '<a class="logo" href="/" aria-label="StudyBuddy home">' + site.LOGO + 'StudyBuddy</a>' in pad
    assert header not in pad and footer not in pad
    assert 'href="mailto:owner@example.com"' in pad
    assert 'href="mailto:owner@example.com?subject=Hiring%20with%20StudyBuddy%20Launchpad"' in pad
    assert "subject=Join%20the%20StudyBuddy%20Launchpad%20talent%20pool" in pad
    assert "I'm a student" in pad and "Hire with us" in pad
    gone = client.get("/about")
    assert gone.status_code == 301 and gone.headers["location"] == "/"
    kept = client.get("/about?x=1")
    assert kept.status_code == 301 and kept.headers["location"] == "/?x=1"
    signup = client.get("/signup", headers={"user-agent": "Mozilla/5.0 (Macintosh) Chrome/131.0 Safari/537.36"}).text
    assert "School blocks Google Docs access? <a href='/auth/google?basic=1'>Sign in without it</a>" in signup
    assert "My school blocks Google sign-in" not in signup and "Sign in without Google Docs" not in signup


def test_reveal_stays_visible_without_motion_and_the_fallback_shows_what_the_observer_misses():
    """Sections after Meet Finn were opacity 0 until an observer that sometimes never fired.
    The hidden state applies only once the script is running and motion is allowed, and a
    timer shows anything still hidden."""
    css = (assets.STATIC / "site.css").read_text()
    js = (assets.STATIC / "site.js").read_text()
    assert ".reveal{opacity:1;transform:none}" in css
    assert "html.motion .reveal{opacity:0" in css
    assert "html:not(.js)" not in css
    assert "classList.add('motion')" in js and "setTimeout(() => reveals.forEach(seen), 2500)" in js
    import shutil
    import subprocess
    from pathlib import Path
    import pytest
    jsdom = Path(__file__).resolve().parents[2] / "tools" / "jsrunner" / "node_modules" / "jsdom"
    if shutil.which("node") is None or not jsdom.exists():
        pytest.skip("node and jsdom needed -- run npm install in tools/jsrunner")
    script = r"""
const {JSDOM} = require(process.argv[1]); let src = ''; process.stdin.on('data', d => src += d);
process.stdin.on('end', () => {
  const [css, js] = JSON.parse(src);
  const run = calm => {
    const w = new JSDOM('<style>' + css + '</style><header class="nav" id="nav"></header>'
      + '<div class="reveal" id="near">Membership</div><div class="reveal" id="far">Founding</div>',
      {runScripts: 'outside-only', pretendToBeVisual: true}).window;
    w.matchMedia = q => ({matches: calm && q.includes('reduce'), addEventListener() {}, addListener() {}});
    w.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} };
    const box = (top, height) => ({top, bottom: top + height, left: 0, right: 10, width: 10, height, x: 0, y: top, toJSON() { return {}; }});
    w.HTMLElement.prototype.getBoundingClientRect = function () { return this.id === 'far' ? box(5000, 200) : box(10, 30); };
    const timers = [];
    w.setTimeout = (fn, ms) => { timers.push([fn, ms || 0]); return timers.length; };
    w.requestAnimationFrame = fn => { timers.push([fn, 16]); return 1; };
    w.eval(js);
    const root = w.document.documentElement, near = w.document.getElementById('near'), far = w.document.getElementById('far');
    const op = el => w.getComputedStyle(el).opacity;
    const before = {motion: root.classList.contains('motion'), nearIn: near.classList.contains('in'), farIn: far.classList.contains('in'), nearOp: op(near), farOp: op(far)};
    timers.forEach(([fn]) => fn());
    return {before, after: {nearIn: near.classList.contains('in'), farIn: far.classList.contains('in'), nearOp: op(near), farOp: op(far)}};
  };
  console.log(JSON.stringify({calm: run(true), motion: run(false)}));
});"""
    out = subprocess.run(["node", "-e", script, str(jsdom)], input=json.dumps([css, js]),
                         capture_output=True, text=True, timeout=30, check=True)
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["calm"]["before"] == {"motion": False, "nearIn": False, "farIn": False, "nearOp": "1", "farOp": "1"}
    assert got["calm"]["after"]["nearIn"] is False and got["calm"]["after"]["farOp"] == "1"
    assert got["motion"]["before"]["motion"] is True and got["motion"]["before"]["farIn"] is False
    assert got["motion"]["before"]["farOp"] == "0"
    assert got["motion"]["after"] == {"nearIn": True, "farIn": True, "nearOp": "1", "farOp": "1"}


def test_launchpad_is_public_and_carries_its_two_mailto_buttons(client):
    """/launchpad: the recruiting page, login-free, in the site's look; the two buttons mail Ari, and
    nothing claims a track record, a client, a count or a fee (task 2026-10-22)."""
    r = client.get("/launchpad")
    page = r.text
    assert r.status_code == 200 and "default-src 'self'" in r.headers["content-security-policy"]
    assert "StudyBuddy Launchpad" in page
    # The marketing look, served from the strict-CSP files: no inline style or script, every file hashed.
    assert "<style" not in page and "<script>" not in page and "data:image" not in page and " style=" not in page
    assert "{{" not in page and re.search(r"<html lang=.en.>", page)
    assert assets.url("site.css") in page and assets.url("site.js") in page
    # Its own title and a 50-160 char description, for a search engine and a share card.
    assert re.search(r"<title>StudyBuddy Launchpad[^<]*</title>", page)
    assert re.search(r'<meta name="?description"? content="[^"]{50,160}">', page)
    assert "width=device-width" in page     # mobile-friendly
    # Hire with us and Join the talent pool both open a mail to Ari; the student one carries the template.
    assert 'href="mailto:owner@example.com?subject=Hiring%20with%20StudyBuddy%20Launchpad"' in page
    assert "subject=Join%20the%20StudyBuddy%20Launchpad%20talent%20pool" in page and "Resume%20or%20LinkedIn" in page
    # No track record, client list, placement count, fee percentage, or school named (task). The
    # mailto bodies are percent-encoded, so look at the visible copy with href values stripped out.
    visible = re.sub(r'href="[^"]*"', "", page)
    assert not re.search(r"\d\s*%", visible), "no fee percentage in the copy"
    low = page.lower()
    assert "yeshiva" not in low
    for banned in ("testimonial", "clients", "placed ", "hires so far", "students placed"):
        assert banned not in low, banned
    # The footers no longer link Launchpad, Connector or Docs (Ari, 2026-11-09: stale); their pages still answer.
    for page in (client.get("/").text, client.get("/how-it-works").text):
        for gone in ('href="/launchpad"', 'href="/connector"', 'href="/docs"'):
            assert gone not in page.split("<footer", 1)[1], gone


def test_the_sky_is_studybuddy_blue(client):
    css = client.get(assets.url("site.css")).text
    assert "#7cc4ff" in css
    for dusk in ("#4a2418", "#5b2f22", "#8a5a4a", "#8e7f80", "#c09a86", "#2a1712"):
        assert dusk not in css, dusk


def _members(owner_engine):
    from sqlalchemy import text
    with owner_engine.connect() as c:
        return c.execute(text("SELECT n FROM member_counter")).scalar_one()


def test_the_card_shows_the_next_member_number_and_follows_the_counter(client, owner_engine, app_engine,
                                                                        billing_engine, migrated_db, monkeypatch):
    """The hero card carries the number the next member will be given (Ari, 2026-10-04): the
    counter plus one, since it only goes up and a deleted member's number is never reused."""
    from tests.server.test_member_number import _run, _student
    site.forget_next()
    n = _members(owner_engine)
    assert client.get("/member/next").json() == {"next": n + 1}
    _run(app_engine, _student(migrated_db, app_engine, billing_engine))
    # Cached for a while, so a busy page does not ask the database on every visit.
    assert client.get("/member/next").json() == {"next": n + 1}
    monkeypatch.setattr(site, "NEXT_FOR", 0)
    assert client.get("/member/next").json() == {"next": n + 2}
    gone = client.get("/about")
    assert gone.status_code == 301 and gone.headers["location"] == "/"


def test_the_next_number_door_says_only_the_number(client):
    site.forget_next()
    r = client.get("/member/next")
    assert r.status_code == 200 and set(r.json()) == {"next"} and isinstance(r.json()["next"], int)
    assert r.headers["cache-control"] == "public, max-age=%d" % site.NEXT_FOR


def test_a_visit_asks_the_database_nothing(client, app_engine):
    """The page shows no member number since the redesign of 2026-11-08, so a visit reads nothing."""
    from tests.server.test_perf import _counted
    site.forget_next()
    assert _counted(app_engine, lambda: client.get("/")) == 0


def test_the_page_stands_when_the_database_does_not():
    """The marketing page is static; a database outage must not take it down (Codex, PR 116)."""
    assert "Add StudyBuddy to Chrome" in site.html(_Down())


class _Down:
    """A database that fails slowly, counting the attempts."""
    def __init__(self):
        self.tries = 0
    def connect(self):
        import time
        from sqlalchemy.exc import OperationalError
        self.tries += 1
        time.sleep(0.05)
        raise OperationalError("SELECT 1", {}, Exception("down"))


def test_a_failed_refresh_keeps_the_last_number_for_a_while_and_then_none(app_engine, monkeypatch):
    site.forget_next()
    n = site.next_member(app_engine)
    site._next["at"] -= site.NEXT_FOR                               # the reading has aged
    assert site.next_reading(_Down()) == (n, False)                 # the last one seen, not an error
    site._next["at"] -= site.STALE_FOR                              # an outage long past the cap
    site._next["tried"] -= site.NEXT_FOR
    assert site.next_reading(_Down()) == (None, False)
    site.forget_next()
    assert site.next_member(_Down()) is None


def test_an_outage_is_tried_once_a_while_and_no_visitor_waits(app_engine):
    import threading
    import time
    site.forget_next()
    down, seen = _Down(), []
    def go():
        t0 = time.monotonic(); seen.append((site.next_member(down), time.monotonic() - t0))
    ts = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert down.tries == 1 and all(n is None for n, _ in seen)
    assert sorted(s for _, s in seen)[-2] < 0.04                    # only the one asking waited on the connect
    assert site.next_member(down) is None and down.tries == 1       # backing off: no retry within NEXT_FOR


def test_the_door_marks_a_kept_number_uncacheable_and_none_unavailable(client, app_engine, monkeypatch):
    from studybuddy_server import app as app_module   # noqa: F401
    site.forget_next()
    r = client.get("/member/next")
    assert r.status_code == 200 and "max-age" in r.headers["cache-control"]
    site._next["at"] -= site.NEXT_FOR
    site._next["tried"] = __import__("time").monotonic()          # a refresh just failed: backing off
    r = client.get("/member/next")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    site.forget_next()
    site._next["tried"] = __import__("time").monotonic()
    r = client.get("/member/next")
    assert r.status_code == 503 and r.json() == {"next": None} and r.headers["cache-control"] == "no-store"


def test_concurrent_refreshes_ask_once_and_never_go_back(app_engine, monkeypatch):
    import threading
    from tests.server.test_perf import _counted
    site.forget_next()
    seen = []
    def go():
        seen.append(site.next_member(app_engine))
    def burst():
        ts = [threading.Thread(target=go) for _ in range(8)]
        [t.start() for t in ts]; [t.join() for t in ts]
    # One asks; the rest are not held behind it and get what is kept, here nothing yet.
    assert _counted(app_engine, burst) == 1
    got = {n for n in seen if n is not None}
    assert len(got) == 1
    n = got.pop()
    site._next["n"] = n + 5                                         # a higher number already shown
    monkeypatch.setattr(site, "NEXT_FOR", 0)
    assert site.next_member(app_engine) == n + 5                    # a lagging read never moves it back


def test_a_student_still_lands_on_the_dashboard(owner_engine, app_engine, client):
    _seed(owner_engine, app_engine, client)
    page = client.get("/").text
    assert "Become a member — free" not in page and "aria-current=page" in page


def test_the_public_pages_carry_a_canonical_address_a_share_card_and_an_icon(client):
    """Launch basics (2026-10-05): a link pasted into a chat previews as StudyBuddy, the tab shows the mark,
    and each public page names its own address. /about is not a second copy of the landing page."""
    for path, canon in (("/", "/"), ("/how-it-works", "/how-it-works")):
        page = client.get(path).text
        base = re.search(r"<link rel=canonical href='(https?://[^/']+)" + re.escape(canon) + "'>", page)
        assert base, path
        image = re.search(r'<meta property="og:image" content="([^"]+)"', page).group(1)
        assert image == base.group(1) + assets.url("og.jpg"), path
        assert '<meta property="og:title" content="' in page and 'summary_large_image' in page, path
        assert assets.url("favicon.svg") in page and assets.url("apple-touch-icon.png") in page, path
        assert "<style" not in page and " style=" not in page, path
    assert '<meta property="og:description" content="' in client.get("/").text
    for name, media in (("og.jpg", "image/jpeg"), ("favicon.svg", "image/svg+xml"), ("apple-touch-icon.png", "image/png")):
        r = client.get(assets.url(name))
        assert r.status_code == 200 and r.headers["content-type"].startswith(media), name
    ico = client.get("/favicon.ico")
    assert ico.status_code == 200 and ico.headers["content-type"] == "image/x-icon" and ico.content[:4] == b"\0\0\1\0"


def test_every_public_page_says_what_it_is_to_a_search_engine(client):
    """SEO audit (jev-seo, 2026-10-05): the pages outside the landing pair had no description, canonical
    address, share card or language, /signup had no H1, and the homepage no structured data."""
    for path in ("/signup", "/connector", "/privacy", "/terms", "/how-it-works"):
        page = client.get(path).text
        assert re.search(r'<meta name="?description"? content="[^"]{50,160}">', page), path
        assert re.search(r"<link rel=canonical href='https?://[^/']+" + re.escape(path) + "'>", page), path
        assert '<meta property="og:image" content="' in page, path
        assert re.search(r'<html lang="?en', page), path
    assert re.search(r"<h1>[^<]+</h1>", client.get("/signup").text)
    ld = re.search(r'<script type="application/ld\+json">(.+?)</script>', client.get("/").text).group(1)
    assert {node["@type"] for node in json.loads(ld)["@graph"]} == {"Organization", "WebSite", "SoftwareApplication"}   # the app and its price (2026-11-11)
    assert "application/ld+json" not in client.get("/how-it-works").text     # the homepage carries it, once


def test_robots_and_the_sitemap_list_only_the_public_pages(client):
    robots = client.get("/robots.txt")
    assert robots.status_code == 200 and robots.text.startswith("User-agent: *\nAllow: /\n")
    sitemap_url = re.search(r"Sitemap: (\S+)", robots.text).group(1)
    assert sitemap_url.endswith("/sitemap.xml")
    xml = client.get("/sitemap.xml")
    assert xml.status_code == 200 and xml.headers["content-type"].startswith("application/xml")
    locs = re.findall(r"<loc>https?://[^/<]+(/[^<]*)</loc>", xml.text)
    assert locs == list(site.PUBLIC)
    for p in locs:
        assert client.get(p).status_code == 200, p


def test_a_browser_at_a_wrong_address_gets_a_page_and_everyone_else_the_json(client):
    page = client.get("/no-such-page", headers={"Accept": "text/html,application/xhtml+xml"})
    assert page.status_code == 404 and page.headers["content-type"].startswith("text/html")
    assert "That page isn’t here." in page.text and 'href="/"' in page.text and "noindex" in page.text
    assert "<style" not in page.text and " style=" not in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]
    api = client.get("/no-such-page", headers={"Accept": "application/json"})
    assert api.status_code == 404 and api.json() == {"detail": "Not Found"}


def test_a_page_on_another_host_moves_to_the_one_address_and_connectors_stay(client):
    """app.studybuddy.example (2026-10-05): www and the fly.dev name send pages to STUDYBUDDY_BASE_URL's host;
    what a connector, a calendar feed or Fly's health check holds keeps answering in place."""
    for host in ("www.testserver", "studybuddy-school.fly.dev"):
        r = client.get("/how-it-works?x=1", headers={"host": host}, follow_redirects=False)
        assert r.status_code == 301 and r.headers["location"] == "http://testserver/how-it-works?x=1", host
        for kept in ("/mcp", "/.well-known/oauth-protected-resource", "/health", "/feed/nope.ics"):
            assert client.get(kept, headers={"host": host}, follow_redirects=False).status_code != 301, (host, kept)
        assert client.post("/feedback", headers={"host": host}, follow_redirects=False).status_code != 301
    assert client.get("/", follow_redirects=False).status_code == 200
    # A connector's authorization moves whole, query and all, so the sign-in it needs
    # happens on the host Google returns to (Codex, PR 123).
    r = client.get("/oauth/authorize?client_id=c&state=s", headers={"host": "studybuddy-school.fly.dev"},
                   follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "http://testserver/oauth/authorize?client_id=c&state=s"
    # The home host spelled another way is still home: no redirect to itself.
    for same in ("TESTSERVER", "testserver:80", "testserver:443"):
        assert client.get("/how-it-works", headers={"host": same}, follow_redirects=False).status_code == 200, same


def test_an_agent_reads_the_landing_page_as_markdown_and_finds_llms_txt(client):
    """Like Resend's /pricing.md (2026-10-08): the landing page in Markdown at /index.md, an index at
    /llms.txt, and both linked from the page's head."""
    page = client.get("/").text
    assert re.search(r"<link rel=alternate type=text/markdown href='https?://[^/']+/index\.md'>", page)
    assert re.search(r"<link rel=llms-txt href='https?://[^/']+/llms\.txt'>", page)
    md = client.get("/index.md")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    # site.md is written by hand, so it fails here when the page gains a heading it lacks.
    norm = lambda t: " ".join(t.replace("\u2019", "'").split())
    html = (assets.STATIC / "site.html").read_text()
    headings = [norm(re.sub(r"<[^>]+>", "", h)) for h in re.findall(r"(?s)<h[1-3][^>]*>(.*?)</h[1-3]>", html)]
    assert headings and all(h in norm(md.text) for h in headings), headings
    assert "$15" not in md.text and "$4.99" not in md.text and "3 friends" not in md.text and "**Free.**" in md.text
    llms = client.get("/llms.txt")
    assert llms.status_code == 200 and llms.headers["content-type"].startswith("text/plain")
    assert llms.text.startswith("# StudyBuddy\n\n> ") and re.search(r"https?://\S+/mcp\b", llms.text)
    for path in re.findall(r"\]\(https?://[^/)]+(/[^)]*)\)", llms.text):
        assert client.get(path).status_code == 200, path
    # StudyBuddy quotes no course AI policy (decision 2026-10-13): no page an agent reads says it does.
    for doc in (md.text, llms.text, client.get("/setup.md").text):
        assert "AI policy" not in doc.replace("AI policy is the student's to know", "")


def test_llms_txt_names_the_three_chats_as_equals():
    """Muse, ChatGPT and Claude are three equal chats (Ari, 2026-11-22): /llms.txt names all three where it names
    the student's AI, lists /connector, and says StudyBuddy is free with no friends condition."""
    out = site.llms("https://app.studybuddy.example")
    summary = out.split("\n\n")[1]
    signup = next(line for line in out.splitlines() if line.startswith("- [Sign up]"))
    for line in (summary, signup):
        assert all(chat in line for chat in ("Muse", "ChatGPT", "Claude")), line
    assert "/connector)" in out and "friends" not in out


def test_muse_reads_its_setup_steps_at_muse_md(client, monkeypatch):
    """/muse.md (Ari, 2026-11-09): a student pastes the address into Muse and Muse sets StudyBuddy up with them. Listed in
    /llms.txt; written by hand, so it fails here when the Canvas step or the connect page gains a label it lacks."""
    from studybuddy_server import connect, follow, onboarding
    assert re.search(r"\]\(https?://[^/)]+/muse\.md\)", client.get("/llms.txt").text)
    md = client.get("/muse.md")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert "{base}" not in md.text and re.search(r"https?://\S+/mcp\n", md.text)
    for said in ("whoami", "`instructions`", "`setup.next`", "nightly.ask", "Never ask for a Canvas token"):
        assert said in md.text, said
    assert "AI policy" not in md.text and "ChatGPT plan" not in md.text
    # Every label the student must find on the Canvas step, every branch (extension offered or not, Chrome or not).
    monkeypatch.setattr(follow, "STUDYBUDDY", "studybuddy")
    tag = r"(?s)<(?:b|button|summary|a)\b[^>]*>(.*?)</(?:b|button|summary|a)>"
    for ext, chrome in ((False, False), (True, False), (True, True)):     # the extension-first screen needs both
        monkeypatch.setattr(onboarding, "EXTENSION_URL", "https://chromewebstore.test/studybuddy" if ext else "")
        v = onboarding.Setup(email="a@b.c", state="active", base_url="https://studybuddy.test", hidden="", canvas_user_id=None,
                             canvas_origin="https://canvas.test", agent_path=True, classes=[(1, "Biology", True)],
                             chrome=chrome)
        labels = {" ".join(re.sub(r"<[^>]+>", "", m).split()) for m in re.findall(tag, onboarding.canvas_block(v)[2])}
        missing = {l for l in labels - {"", "Pause clip"} if l not in md.text}
        assert not missing, missing
    # The connect page, read from the page itself: its title, every legend and button, and the two grants
    # (no access choice since 2026-11-19: connecting grants read and write).
    page = connect.consent("Muse", "a@b.c", "", "", "https://agent.meta.ai/cb", "muse-client")
    found = lambda pat, html: {" ".join(re.sub(r"<[^>]+>", "", m).split()) for m in re.findall(pat, html)}
    labels = (found(r"(?s)<(?:h1|legend|button)\b[^>]*>(.*?)</(?:h1|legend|button)>", page)
              | found(r"(?s)<label>.*?<b>(.*?)</b>", page))
    assert {"Connect Muse to StudyBuddy?", "Connect Muse", "Cancel"} <= labels and "Read only" not in md.text
    assert not {l for l in labels if f"**{l}**" not in md.text}, labels
    assert "Signed in as" in page and "**Signed in as**" in md.text and "agent.meta.ai" in md.text


def test_an_agent_reads_the_setup_steps_at_setup_md(client, monkeypatch):
    """/setup.md (2026-10-11): the setup guide for an agent helping a student, listed in /llms.txt. It is
    written by hand, so it fails here when the wizard gains a label, a field or a step the guide lacks."""
    from studybuddy_server import follow, onboarding, tools
    llms = client.get("/llms.txt").text
    assert re.search(r"\]\(https?://[^/)]+/setup\.md\)", llms)
    md = client.get("/setup.md")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert "{base}" not in md.text and re.search(r"https?://\S+/mcp\n", md.text)
    assert onboarding.SET_ME_UP in md.text and onboarding.muse_prompt("http://testserver") in md.text
    # Every label the student must find: bold words, fieldset legends and buttons, with the follow gate on.
    monkeypatch.setattr(follow, "STUDYBUDDY", "studybuddy")
    v = onboarding.Setup(email="a@b.c", state="active", base_url="https://studybuddy.test", hidden="", canvas_user_id=None,
                         canvas_origin="https://canvas.test", agent_path=True, classes=[(1, "Biology", True)])
    steps = "".join([onboarding.canvas_block(v)[2], onboarding._muse_steps(v), onboarding._claude_steps(v),
                     onboarding._chatgpt_steps(v)])
    labels = {" ".join(re.sub(r"<[^>]+>", "", m).split())
              for m in re.findall(r"(?s)<(?:b|legend|button)\b[^>]*>(.*?)</(?:b|legend|button)>", steps)} - {"", "Pause clip"}   # the demo clip's control, not a step
    labels -= {v.base_url + "/mcp"}        # the address ChatGPT's form takes: the guide gives it as {base}/mcp
    assert {"Connect", "Add custom MCP server", "Create as a plugin"} <= labels
    assert "I usually study" not in md.text, "no questions on the site (decision 2026-11-22)"
    assert "Follow StudyBuddy on Instagram" not in labels       # after the first run now (G1, 2026-10-22)
    assert all(lbl in md.text for lbl in labels), sorted(lbl for lbl in labels if lbl not in md.text)
    # The follow gate is retired (decision 2026-11-08): the guide no longer mentions it.
    assert "Instagram follow" not in md.text
    assert "handle is required" not in md.text
    # The chat apps the agent asks for before StudyBuddy's setup, in Claude and in ChatGPT.
    for app in ("Gmail", "Google Calendar", "Google Drive"):
        assert app in tools.SETUP_NEXT and app in md.text, app
    # The guide's sections in the wizard's own order, walked through current_step.
    # Extension first (decision 2026-11-27): Chrome and the sign-up, then the chat, then the first run, the site's
    # wizard's own order (Canvas, then the chat).
    for state in ({}, {"canvas_user_id": 1}):
        assert onboarding.current_step(onboarding.Setup(**{**v.__dict__, **state})) in ("canvas", "claude")
    at = [md.text.index(h) for h in ("## 1. Add StudyBuddy to Chrome", "## 2. Open the chat", "## 3. First run")]
    assert at == sorted(at), at
    paths = re.findall(r"\]\(http://testserver(/[^)]*)\)", md.text)     # StudyBuddy's own links, not claude.ai's
    assert len(paths) >= 5, paths
    for path in paths:
        assert client.get(path).status_code == 200, path


def test_the_comparison_page_cites_every_claim_about_aiapply_and_claims_nothing_unbuilt(client):
    """Plan 2026-10-12, step 8: StudyBuddy beside AIApply, factual and cited; no outcome promised for StudyBuddy and no feature
    that is not live (Codex, PR 219: every claim, the hero and the close included, pinned to its source)."""
    import re
    r = client.get("/vs/aiapply")
    assert r.status_code == 200
    page = r.text
    body = page[page.index("<main"):page.index('id="sources"')]
    # Each sentence about AIApply, or about others' data, carries the footnote it rests on.
    pinned = {"applies for you from its own servers.": "s2", "$49 a month for 100 applications": "s1",
              "“for application submissions”": "s2", "Auto Apply inbox that AIApply manages": "s3",
              "interview, offer or hire 5.8% of the time, against 3.73%": "s4",
              "flags suspected spam and bot applications for recruiters to review and filter.": "s5"}
    for claim, source in pinned.items():
        at = body.index(claim)
        assert f'href="#{source}"' in body[at:at + len(claim) + 120], claim
    for n in re.findall(r'href="#s(\d)"', page):
        assert f'id="s{n}"' in page
    # Nothing promised for StudyBuddy, nothing unbuilt, nothing the sources do not say.
    for banned in ("Land more", "1.7 million", "using an AIApply email address", "is not more interviews",
                   "sign-in codes", "only after sign-in", "apply for roles in bulk",
                   "Interview prep", "follow-up"):
        assert banned.lower() not in page.lower(), banned
    assert not re.search(r"StudyBuddy[^.]*\b(get|land|win)s?\b[^.]*(interview|offer|job)", body)
    assert "/vs/aiapply" in client.get("/sitemap.xml").text and "/vs/aiapply" in client.get("/llms.txt").text


def test_how_it_works_draws_finn_at_rest_without_its_props():
    """Codex, 2026-10-14: site.css drew the pencil, paper, envelope, bubbles and both eyes at once; the
    page loads only site.css, so its Finn must hide what studybuddy.css hides."""
    import shutil
    import subprocess
    from pathlib import Path
    import pytest
    from studybuddy_server import finn
    jsdom = Path(__file__).resolve().parents[2] / "tools" / "jsrunner" / "node_modules" / "jsdom"
    if shutil.which("node") is None or not jsdom.exists():
        pytest.skip("node and jsdom needed -- run npm install in tools/jsrunner")
    css = (assets.STATIC / "site.css").read_text()
    script = ("const {JSDOM} = require(process.argv[1]); let s = ''; process.stdin.on('data', d => s += d);"
              "process.stdin.on('end', () => { const [css, svg] = JSON.parse(s);"
              " const w = new JSDOM('<style>' + css + '</style><div class=card>' + svg + '</div>').window;"
              " console.log(JSON.stringify(['happy', 'paper', 'pencil', 'envelope', 'bubbles', 'eye'].map(c =>"
              " w.getComputedStyle(w.document.querySelector('.finn .' + c)).opacity))); });")
    out = subprocess.run(["node", "-e", script, str(jsdom)], input=json.dumps([css, finn.avatar()]),
                         capture_output=True, text=True, timeout=30, check=True)
    assert json.loads(out.stdout) == ["0", "0", "0", "0", "0", "1"]


def test_the_teaser_offers_its_controls_when_a_phone_will_not_autoplay():
    """Ari, 2026-10-14: on a phone the teaser sat still. Low Power Mode refuses autoplay and Reduce Motion
    pauses it; either way the student gets the video's own play button, not a frozen frame."""
    import shutil
    import subprocess
    from pathlib import Path
    import pytest
    jsdom = Path(__file__).resolve().parents[2] / "tools" / "jsrunner" / "node_modules" / "jsdom"
    if shutil.which("node") is None or not jsdom.exists():
        pytest.skip("node and jsdom needed -- run npm install in tools/jsrunner")
    js = (assets.STATIC / "site.js").read_text()
    script = r"""
const {JSDOM} = require(process.argv[1]); let src = ''; process.stdin.on('data', d => src += d);
process.stdin.on('end', async () => {
  const out = [];
  for (const [refuse, calm] of [[true, false], [false, false], [false, true]]) {
    const w = new JSDOM('<video class=hero-video autoplay muted playsinline></video>', {runScripts: 'outside-only', pretendToBeVisual: true}).window;
    w.matchMedia = q => ({matches: calm && q.includes('reduce'), addEventListener() {}, addListener() {}});
    w.IntersectionObserver = class { observe() {} unobserve() {} };
    w.HTMLMediaElement.prototype.play = () => refuse ? Promise.reject(new Error('NotAllowedError')) : Promise.resolve();
    w.HTMLMediaElement.prototype.pause = () => {};
    try { w.eval(src); } catch (e) {}
    await new Promise(r => setTimeout(r, 20));
    out.push(w.document.querySelector('video').controls);
  }
  console.log(JSON.stringify(out));
});"""
    run = subprocess.run(["node", "-e", script, str(jsdom)], input=js, capture_output=True, text=True, timeout=30, check=True)
    assert json.loads(run.stdout.strip().splitlines()[-1]) == [True, False, True]


def test_the_landing_page_says_the_trial_and_the_price_and_that_muse_is_free(client):
    """The redesign of 2026-11-08, priced free on 2026-11-16, and free with no friends condition on 2026-11-22
    (Ari: the referral gate is off for now)."""
    page = client.get("/").text
    assert "$4.99" not in page and "3 friends" not in page
    assert '<div class="amt">Free</div>' in page and "Muse is free to sign up for." in page
    assert "Free as a founding member" not in page and "Join free" not in page and "$15" not in page


def test_the_apps_page_rules_stop_at_the_shared_header():
    # Train 12 review: on /signup, studybuddy.css's .wrap made the header as tall as the screen, on top of the sign-in link.
    # The drawn page is proved by verify-studybuddy's bar for /signup; this keeps the rule from being tidied away.
    assert "[data-site-chrome] .wrap{min-height:0" in (assets.STATIC / "site.css").read_text()


def test_the_hero_is_one_claude_chat_with_its_cards_and_stands_still_without_motion():
    """Ari, 2026-11-24: the stories went, and the hero carries them: Claude's look from the launch film, one chat that
    keeps going, each step's two cards around the phone. With motion off (or a late script) the first exchange and its
    two cards stand, Pause stays hidden, and nothing is added; with motion the thread grows and never clears. No line
    says StudyBuddy submits or sends anything, and the student presses Submit."""
    import shutil
    import subprocess
    from pathlib import Path
    import pytest
    html = (assets.STATIC / "site.html").read_text()
    hero = re.search(r'(?s)<section class="gh st-hero".*?</section>', html).group(0)
    js_all = (assets.STATIC / "landing.js").read_text()
    lines = re.findall(r"\{app:'(\w+)',.*?\}", js_all)
    assert lines and set(lines) == {"Claude"} and "<b id=\"ar-app\">Claude</b>" in hero and ">Example<" in hero
    steps = sorted({int(n) for n in re.findall(r'data-step="(\d)"', hero)})
    assert steps == list(range(len(lines))), "a card pair for every exchange"
    for claim in ("StudyBuddy submits", "submits it for you", "sends it for you", "StudyBuddy applies"):
        assert claim not in hero and claim not in js_all, claim
    assert "press Submit" in js_all
    assert ".hc-card:not([data-step=\"0\"]){display:none}" in (assets.STATIC / "landing.css").read_text()
    jsdom = Path(__file__).resolve().parents[2] / "tools" / "jsrunner" / "node_modules" / "jsdom"
    if shutil.which("node") is None or not jsdom.exists():
        pytest.skip("node and jsdom needed -- run npm install in tools/jsrunner")
    js = "var studybuddyLate=false;" + re.search(r"(?s)/\* The hero's phone.*?\n\}\)\(\);\n", js_all).group(0)
    script = r"""
const {JSDOM} = require(process.argv[1]); let src = ''; process.stdin.on('data', d => src += d);
process.stdin.on('end', () => {
  const [hero, js] = JSON.parse(src);
  const run = calm => {
    const w = new JSDOM('<html class="js"><body>' + hero + '</body></html>', {runScripts: 'outside-only', pretendToBeVisual: true}).window;
    w.matchMedia = q => ({matches: calm && q.includes('reduce'), addEventListener() {}, addListener() {}});
    w.IntersectionObserver = class { constructor(fn) { this.fn = fn; } observe() { this.fn([{isIntersecting: true}]); } };
    const live = []; w.setTimeout = (fn, ms) => { live.push(fn); return live.length; };
    w.eval(js);
    for (let i = 0; i < 60 && live.length; i++) live.shift()();  // two exchanges past the first, short of the trim
    const d = w.document;
    return {pauseHidden: d.getElementById('ar-pause').hidden, live: d.getElementById('ar-stage').classList.contains('hc-live'),
            mine: d.querySelectorAll('.hc-me').length, first: d.querySelector('.hc-me').textContent};
  };
  console.log(JSON.stringify({calm: run(true), moving: run(false)}));
});"""
    out = subprocess.run(["node", "-e", script, str(jsdom)], input=json.dumps([hero, js]),
                         capture_output=True, text=True, timeout=30, check=True)
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["calm"] == {"pauseHidden": True, "live": False, "mine": 1, "first": "Plan my week"}
    assert got["moving"]["live"] and not got["moving"]["pauseHidden"] and got["moving"]["mine"] > 1
    assert got["moving"]["first"] == "Plan my week", "the thread is one chat: it is never cleared"


# Who-did-what claims, read the same way from every representation a visitor or a crawler meets: the rendered
# page, its metadata and JSON-LD, the Markdown twins with their formatting removed, and the hero's script strings.
# A "unit" is a heading and the text under it (a heading's actor often owns the paragraph's promise); units are
# split from one another by a blank line, sentences by a newline.
_INLINE = {"a", "abbr", "b", "br", "code", "em", "i", "mark", "s", "small", "span", "strong", "sub", "sup", "time",
           "u"}


def _json_strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [s for item in items for s in _json_strings(item)]


class _Text(HTMLParser):
    """Rendered text with inline formatting joined, block tags as sentence breaks, headings opening a unit; meta
    content, alt, aria-label, title attributes and JSON-LD strings collected as units of their own."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.extra: list[str] = []
        self._raw: str | None = None
        self._ld = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        self.extra += [a[k] for k in ("content", "alt", "aria-label", "title") if a.get(k)]
        if tag in ("script", "style"):
            self._raw, self._ld, self._buf = tag, a.get("type") == "application/ld+json", []
        elif tag not in _INLINE:
            self.out.append("\n\n" if re.fullmatch(r"h[1-6]", tag) else "\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == self._raw:
            if self._ld:
                self.extra += _json_strings(json.loads("".join(self._buf)))
            self._raw = None
        elif tag not in _INLINE:
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        (self._buf if self._raw else self.out).append(data if self._raw else re.sub(r"\s+", " ", data))


def _html_units(page: str) -> list[str]:
    parser = _Text()
    parser.feed(page)
    parser.close()
    return "".join(parser.out).split("\n\n") + parser.extra


def _md_units(text: str) -> list[str]:
    text = re.sub(r"<[^>]+>", "", unescape(text))                           # entities and inline HTML render
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)                  # a link keeps its words
    text = re.sub(r"^\s*(?:[-*+>]|\d+\.)\s+", "", text, flags=re.M)          # list and quote markers
    text = re.sub(r"\*\*|__|(?<!\w)[*_](?=\S)|(?<=\S)[*_](?!\w)|`", "", text)  # emphasis, wherever it splits words
    text = re.sub(r"\n\s*\n", "\n", text)                                    # a paragraph is a sentence break...
    return re.sub(r"^#+\s*", "\n\n", text, flags=re.M).split("\n\n")         # ...and a heading opens a unit


def _hero_units(js: str) -> list[str]:
    lines = re.findall(r"\{app:'\w+',.*?\}", js)
    strings = [a or b for line in lines for a, b in re.findall(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"", line)]
    strings = [re.sub(r"\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})|\\(.)",                  # the value, not the spelling
                      lambda m: chr(int(m[1] or m[2], 16)) if m[1] or m[2] else m[3], s) for s in strings]
    return [u for s in strings for u in _html_units(s)]


_ACTORS = ((r"studybuddy for chrome|studybuddy", "studybuddy"), (r"muse", "muse"), (r"chatgpt|claude", "chat"),
           (r"(?:your|the|their|its|a student's|the student's) (?:own )?(?:ai|chat|agent)", "chat"))


def _actor_at(words: list[str], i: int) -> tuple[str, int] | None:
    for pattern, label in _ACTORS:
        for size in (4, 3, 2, 1):
            if re.fullmatch(pattern, " ".join(words[i:i + size])) and i + size <= len(words):
                return label, size
    return None

_AUX = {"can", "could", "will", "would", "may", "also", "then", "now", "already", "itself", "only", "just", "still",
        "first", "even", "automatically", "quietly"}
_NEG = {"never", "not", "doesn't", "don't", "won't", "can't", "cannot", "no", "nor"}
_WORK = set("write writes wrote written writing draft drafts drafted drafting quiz quizzes quizzed tutor tutors "
            "tutored fill fills filled tailor tailors tailored apply applies applied prepare prepares prepared find "
            "finds found judge judges judged".split())
_READ = set("read reads sees saw seen pull pulls pulled match matches matched make makes made check checks checked "
            "watch watches watched scan scans scanned open opens opened know knows".split())
_PUSH = set("tell tells told message messages messaged text texts ping pings notify notifies remind reminds alert "
            "alerts".split())
_VERBS = _WORK | _READ | _PUSH | set("is are was has have had gives give hands brings connects keeps stages plans runs does adds "
                                     "works sorts asks learns marks lays gets puts sends turns".split())
_PRIVATE = re.compile(r"e?mails?\b|\binbox|\bgmail|\bdrive\b|transcripts?|lectures?|postings?")


def _claims(unit: str) -> list[tuple[str, str, str]]:
    """(actor, verb, the words after it) for every verb with a known actor, negated claims left out. A name is
    the subject only when a verb follows it ("your StudyBuddy account" is not StudyBuddy acting); the subject carries across
    "and" and commas to the next verb; "it" is the sentence's own subject so far, else the sentence before's."""
    found, previous = [], None
    asserted = re.sub(r"[^.;:?!\n—]*\?", "", unit.replace("’", "'").lower())   # a question claims nothing
    for sentence in re.split(r"[.;:!\n—]", asserted):
        words = re.findall(r"[a-z0-9'_]+|,", sentence)
        subject = latest = first = None
        negated, i = False, 0
        while i < len(words):
            actor = _actor_at(words, i)
            if actor:
                i += actor[1]
                after = next((w for w in words[i:] if w not in _AUX | _NEG), "")
                subject = latest = actor[0] if after in _VERBS else None
                negated = False
                continue
            word = words[i]
            if word == "it" and i + 1 < len(words) and (words[i + 1] in _VERBS | _AUX | _NEG):
                subject, negated = latest or previous, False
            elif word in _NEG:
                negated = True
            elif word in _VERBS and subject:
                if not negated:   # the object runs to the next actor, verb or clause conjunction
                    end = next((j for j in range(i + 1, len(words)) if _actor_at(words, j) or words[j] in _VERBS
                                or words[j] in ("but", "while", "whereas", "though")), len(words))
                    found.append((subject, word, " ".join(words[i + 1:end])))
                first, negated = first or subject, False   # a negation belongs to one verb
            i += 1
        for before, participle in re.findall(r"(.*?)\b(\w+) by studybuddy\b", sentence):   # "drafted by StudyBuddy"
            if set(re.findall(r"[a-z']+", before)) & _NEG:
                continue
            if participle in _WORK or (participle in _READ and _PRIVATE.search(sentence)):
                found.append(("studybuddy", participle, sentence))
        previous = first or previous
    return found


def _wrong_credit(unit: str) -> list[str]:
    """What a unit says StudyBuddy does that the student's AI does, or what it says every chat does that only Muse
    is known to do (message first)."""
    wrong = []
    for actor, verb, rest in _claims(unit):
        if actor == "studybuddy" and (verb in _WORK or verb in _READ and _PRIVATE.search(rest)
                                 or verb == "does" and re.match(r"(?:the |your )?(?:preparation|prep|drafting|"
                                                                r"writing|homework)\b", rest)):
            wrong.append(f"StudyBuddy {verb} {rest}")
        if actor == "chat" and verb in _PUSH and not re.search(r"\b(?:when|if|once) you (?:ask|open)", rest):
            wrong.append(f"every chat {verb} {rest}")
    for sentence in re.split(r"[.;:?!\n—]", unit.replace("’", "'").lower()):
        if re.search(r"\ba message (?:when|as soon|the moment)|\bwhile you sleep\b", sentence) \
                and "muse" not in sentence:
            wrong.append(sentence.strip())
        # what StudyBuddy hands the AI is Canvas (Codex pass 5)
        if any(a == "studybuddy" and v in ("gives", "hands", "brings") for a, v, _ in _claims(sentence)) \
                and "context" in sentence and re.search(r"e?mail|lecture|\bdrive\b",
                                                        re.split(r",? and your ai", sentence)[0]):
            wrong.append(sentence.strip())
    return wrong


def _public_units(client) -> dict[str, list[str]]:
    units = {path: _html_units(client.get(path).text)
             for path in ("/", "/how-it-works", "/connector", "/docs", "/canvas-ai-for-students")}
    units |= {path: _md_units(client.get(path).text)
              for path in ("/index.md", "/canvas-ai-for-students.md", "/llms.txt")}
    units["landing.js"] = _hero_units((assets.STATIC / "landing.js").read_text())
    return units


# Each wrong claim in each representation the old tag-stripping regex missed (Codex pass 8), and lines that
# must stay legal. A wrong fixture is also checked planted inside a real page's output.
_WRONG = {
    "meta": ('<meta name="description" content="StudyBuddy reads your school email every night.">', _html_units),
    "json-ld": ('<script type="application/ld+json">{"@type":"WebApplication","description":"StudyBuddy drafts your '
                'essays."}</script>', _html_units),
    "html bold": ("<p><b>StudyBuddy</b> drafts your essays.</p>", _html_units),
    "html split word": ("<p>StudyBuddy <b>dra</b>fts your essays.</p>", _html_units),
    "markdown bold": ("**StudyBuddy** writes your notes.", _md_units),
    "markdown italic": ("StudyBuddy *reads* your *Gmail*.", _md_units),
    "pronoun": ("<p>StudyBuddy is the context layer for your AI. It drafts your essays.</p>", _html_units),
    "coordinated verb": ("<p>StudyBuddy reads your Canvas and drafts your essays.</p>", _html_units),
    "coordinated object": ("<p>StudyBuddy reads your Canvas and your lecture transcripts.</p>", _html_units),
    "modal": ("<p>StudyBuddy can draft your essays.</p>", _html_units),
    "perfect": ("<p>StudyBuddy has drafted your application.</p>", _html_units),
    "passive": ("<p>Your essay, drafted by StudyBuddy.</p>", _html_units),
    "finds": ("<p>StudyBuddy finds internships and applies for you.</p>", _html_units),
    "heading owns the paragraph": ("<h3>Your chat tells you what to start</h3><p>With the first step.</p>",
                                   _html_units),
    "message when it's time": ("<h3>What to start</h3><p>A message when it's time.</p>", _html_units),
    "chatgpt pushes": ("ChatGPT messages you when a posting opens.", _md_units),
    "curly negation is still a claim": ("<p>StudyBuddy doesn’t just read: it drafts your essays.</p>", _html_units),
    "hero script": ("{app:'Claude',studybuddy:1,via:'StudyBuddy read your professor\\'s email',ask:'x',reply:'<b>ok</b>'}",
                    _hero_units),
    # Codex follow-up pass 1
    "source newline": ("<p>StudyBuddy\n  drafts your essays.</p>", _html_units),
    "markdown entity": ("StudyBuddy reads your G&#109;ail.", _md_units),
    "script escape": ("{app:'Muse',via:'x',ask:'y',reply:'StudyBuddy dra\\u0066ts your essays.'}", _hero_units),
    "negation ends at its verb": ("<p>StudyBuddy never writes essays but reads your Gmail.</p>", _html_units),
    "a noun for the work": ("<h2>StudyBuddy does the preparation.</h2>", _html_units),
    "muse elsewhere waives nothing": ("<p>A message when it's time in ChatGPT. Muse is optional.</p>", _html_units),
}
_RIGHT = {
    "the split sentence": "<p>StudyBuddy reads your Canvas every night, and your AI reads your Drive and your mail.</p>",
    "negated": "<p>StudyBuddy never writes your essays. StudyBuddy doesn’t run the model.</p>",
    "pronoun is the AI": "<p>Your AI works from what StudyBuddy reads. It drafts your essays.</p>",
    "muse messages first": "<h3>Ask what to start</h3><p>Muse can also message you when it's time.</p>",
    "studybuddy hands canvas": "<p>StudyBuddy gives your AI the context of your Canvas, and your AI adds your mail.</p>",
    "possessive": "<p>Your chat's own Gmail connector reads your mail. Every draft stays in your StudyBuddy account.</p>",
    "a question": "<p>Does StudyBuddy write my essays? Your AI drafts them.</p>",
    # Codex follow-up pass 1
    "a later negation": "<p>StudyBuddy reads your Canvas but does not read your Gmail.</p>",
    "a negated passive": "<p>Your essay was not drafted by StudyBuddy.</p>",
    "asked, not pushed": "<p>Your AI tells you what to start when you ask.</p>",
    "the AI gives context": "<p>Your AI gives you context from your Gmail.</p>",
}


def test_the_claim_reader_catches_a_wrong_credit_in_every_representation(client):
    page = client.get("/").text
    missed = []
    for name, (fixture, units) in _WRONG.items():
        if not any(_wrong_credit(u) for u in units(fixture)):
            missed.append(name)
        elif units is _html_units:   # planted in a real page, it still surfaces
            planted = page.replace("</body>", fixture + "</body>", 1)
            if planted == page or not any(_wrong_credit(u) for u in _html_units(planted)):
                missed.append(f"{name} (planted)")
    flagged = [name for name, fixture in _RIGHT.items() if any(_wrong_credit(u) for u in _html_units(fixture))]
    assert not missed and not flagged, (missed, flagged)


def test_studybuddy_is_credited_only_with_what_it_reads(client):
    """StudyBuddy itself reads Canvas and the job boards; the student's AI reads Drive, school mail and transcripts,
    writes, drafts, quizzes, judges postings and applies, on its nightly run or when asked, and only Muse is known
    to message first (Codex passes 1-8, 2026-11-22). Checked through one claim reader on every public
    representation: the rendered pages, their metadata and JSON-LD, the Markdown twins, /llms.txt and the hero."""
    units = _public_units(client)
    home = _html_units(client.get("/").text)
    assert any("Canvas" in u for u in home[-12:]), "the meta description and JSON-LD were read"
    assert len(units["landing.js"]) >= 6 * 4, "the six hero lines were read"
    wrong = {where: [w for u in found for w in _wrong_credit(u)] for where, found in units.items()}
    assert not {where: w for where, w in wrong.items() if w}, json.dumps(wrong, indent=1)
    # the AI's work is promised only with its trigger, on the page and in its twin
    for where in ("/", "/index.md", "/how-it-works"):
        assert claims.TRIGGER in " ".join(" ".join(units[where]).split()), where
    # in the hero the StudyBuddy mark sits only on the lines where StudyBuddy did the reading
    for line in re.findall(r"\{app:'\w+',.*?\}", (assets.STATIC / "landing.js").read_text()):
        assert ("studybuddy:1" in line) == bool(re.search(r"via:['\"](?:Read your Canvas through StudyBuddy|StudyBuddy for Chrome)",
                                                     line)), line
    connector = client.get("/connector").text
    assert "<h3>StudyBuddy reads</h3>" in connector and "<h3>Your AI reads</h3>" in connector
    # the phone films were recorded from the Muse-only copy: a phone reads the same timelines a computer does
    page = client.get("/").text
    assert "st-vid" not in page and "band-school" not in page and "band-internships" not in page


_SCHEDULED = re.compile(r"\bnightly\b|every night|each night|overnight|last night|the night it|in the morning|every morning|the morning it",
                        re.I)


def test_no_public_page_promises_a_scheduled_run(client):
    """The scheduled run is an extra a student sets up in their own chat and most never do, so no public page
    promises work at night (Ari, 2026-11-23): the AI helps when asked."""
    units = _public_units(client)
    # the agent guides and the AIApply page too (train 103 review): a field name in backticks (`nightly`,
    # `nightly.ask`) is the agent's API, not a promise, so code spans are left out of what is read
    units |= {path: _md_units(re.sub(r"`[^`\n]+`", "", client.get(path).text)) for path in ("/muse.md", "/setup.md")}
    units["/vs/aiapply"] = _html_units(client.get("/vs/aiapply").text)
    said = {where: [u for u in found if _SCHEDULED.search(u)] for where, found in units.items()}
    assert not {where: u for where, u in said.items() if u}, json.dumps(said, indent=1)


def test_the_page_is_five_sections_and_its_twin_keeps_their_order(client):
    """Ari, 2026-11-24: the page was too much to read. The hero, Without/With StudyBuddy, three setup steps, the price
    and four questions; the stories, the tiles and the time estimates went, and the twin says the same."""
    page = client.get("/").text
    order = [page.index(f'id="{s}"') for s in ("top", "with", "how", "pricing", "faq")]
    assert order == sorted(order)
    for gone in ('id="what"', 'id="chats"', 'id="lecture"', 'id="careers"', 'id="time"', "apps-title", 'href="#lecture"'):
        assert gone not in page, gone
    ww = page[page.index('id="with"'):page.index('id="how"')]
    assert "<h3>Without StudyBuddy</h3>" in ww and "<h3>With StudyBuddy</h3>" in ww
    assert ww.count("<li>") == 6   # three rows a side, read as pairs
    assert page[page.index('id="how"'):page.index('id="pricing"')].count("<li>") == 3
    assert page[page.index('id="faq"'):].count("<details") == 4
    twin = client.get("/index.md").text
    heads = ["### Without StudyBuddy", "### With StudyBuddy", "## Set up in three steps.", "## Try it on your classes.",
             "## Good questions."]
    assert [twin.index(h) for h in heads] == sorted(twin.index(h) for h in heads)
    for gone in ("## Your AI, inside your Canvas.", "## Works with what you already use.", "## From lecture to exam day."):
        assert gone not in twin, gone


def test_a_phone_reads_at_the_top_that_studybuddy_is_a_chrome_extension_set_up_on_a_computer(client):
    """Ari, 2026-12-01: the creators' email says StudyBuddy is a Chrome extension set up on a computer with Chrome, free
    to try where the school uses Canvas, and the page it links says the same. On a phone the line stands above the
    hero's phone; a computer keeps the one-line hero (2026-11-27), and every device reads it below the phone."""
    page = client.get("/").text
    hero = re.search(r'(?s)<section class="gh st-hero".*?</section>', page).group(0)
    line = re.search(r'<p class="hc-needs onphone">([^<]*)</p>', hero)
    assert line and "Chrome extension" in line.group(1) and "computer with Chrome" in line.group(1)
    assert "Canvas" in line.group(1) and "free to try" in line.group(1)
    assert hero.index("onphone") < hero.index('class="hc-phone"')
    below = re.search(r'<p class="hc-needs">([^<]*)</p>', hero).group(1)
    assert "Chrome extension" in below and "Mac or PC" in below and "Canvas" in below
    css = client.get(assets.url("landing.css")).text
    assert ".onphone{display:none}" in css
    assert "@media (hover:none) and (pointer:coarse){.onphone{display:block}}" in css
    faq = page[page.index('id="faq"'):]
    assert "StudyBuddy is a Chrome extension, so set it up on a computer with Chrome" in faq
    assert "StudyBuddy is a Chrome extension, so set it up on a computer with Chrome" in client.get("/index.md").text
