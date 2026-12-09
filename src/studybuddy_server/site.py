"""The marketing page, served at / to whoever is not signed in.

Authored in the studybuddy-site-design repo and copied into static/ by
scripts/site_sync.sh as site.html plus its stylesheet, script, font and
eight screenshots (the four tabs, each at desktop and phone width). The
template keeps placeholders for those files so they can carry the same
hashed, year-cached URLs as the dashboard's own assets, and the page
passes the strict Content-Security-Policy without an exception.
"""
from __future__ import annotations

import json
import re
import threading
import time
from functools import lru_cache
from html import escape

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from studybuddy_server import assets, claims, finn

TABS = {"TODAY": "today", "ASSIGN": "assignments", "REVIEW": "review", "NOTES": "notes"}
SHOTS = {key + k: tab + m for key, tab in TABS.items() for k, m in (("", ""), ("_M", "-m"))}


def share(title: str, base: str, path: str, desc: str | None = None) -> str:
    """What a link preview, a search engine and a browser tab read (launch basics, 2026-10-05):
    the canonical address, the share card, and the icon. `title` and `desc` arrive escaped."""
    url = base + path
    tags = [f"<link rel=canonical href='{url}'>",
            "<link rel=icon href='/favicon.ico' sizes='48x48'>",
            f"<link rel=icon href='{assets.url('favicon.svg')}' type='image/svg+xml'>",
            f"<link rel=apple-touch-icon href='{assets.url('apple-touch-icon.png')}'>",
            '<meta property="og:type" content="website">', '<meta property="og:site_name" content="StudyBuddy">',
            f'<meta property="og:title" content="{title}">', f'<meta property="og:url" content="{url}">',
            f'<meta property="og:image" content="{base}{assets.url("og.jpg")}">',
            '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
            '<meta name="twitter:card" content="summary_large_image">',
            f"<link rel=llms-txt href='{base}/llms.txt'>"]
    if desc:
        tags.append(f'<meta property="og:description" content="{desc}">')
    return "\n".join(tags)


def head(title: str, desc: str, base: str, path: str) -> str:
    """The description and share() for a page the server writes itself (SEO audit, 2026-10-05)."""
    return f'<meta name="description" content="{escape(desc)}">' + share(escape(title), base, path, escape(desc))


# The landing page's mark (site.html): a wave, drawn black on the white bar.
LOGO = ('<svg viewBox="0 0 26 26" fill="none" aria-hidden="true"><path d="M2 15c3.5 0 3.5-5 7-5s3.5 5 7 5 3.5-5 7-5" '
        'stroke="#0a0a0a" stroke-width="2.6" stroke-linecap="round"/></svg>')


class SiteChrome:
    """The one header and footer on the public pages (COAST-207).

    Launchpad is the exception: its bar and footer carry the recruiting
    mailtos, which stay as written. Its logo still points at /.
    """

    @staticmethod
    def header() -> str:
        return (
            '<header class="nav" id="nav" data-site-chrome="header"><div class="wrap">'
            f'<a class="logo" href="/" aria-label="StudyBuddy home">{LOGO}StudyBuddy</a>'
            '<nav><a href="/how-it-works">How it works</a>'
            '<a href="/#pricing">Pricing</a>'
            '<a href="/#faq">FAQ</a></nav>'
            '<div class="nav-cta"><a class="in" href="/auth/google">Sign in</a>'
            '<a class="btn btn-light" href="/signup"><span>Get started for free</span></a></div>'
            "</div></header>"
        )

    @staticmethod
    def footer() -> str:
        return (
            '<footer class="foot" data-site-chrome="footer"><div class="wrap">'
            "<span>StudyBuddy</span>"
            '<span><a href="mailto:support@app.studybuddy.example">support@app.studybuddy.example</a>'
            '<a href="/how-it-works">How it works</a>'
            '<a href="/terms">Terms</a>'
            '<a href="/privacy">Privacy</a></span>'
            "</div></footer>"
        )

    @staticmethod
    def document(title: str, body: str, base: str, path: str, desc: str, *,
                 css_before: str = "", css_after: str = "", js_after: str = "",
                 html_attrs: str = "", body_class: str = "") -> str:
        """A public page in the marketing shell: this header, this footer, site.css."""
        cls = f" class='{body_class}'" if body_class else ""
        return (
            "<!DOCTYPE html>\n<html lang=en" + html_attrs + ">\n<head>\n"
            "<meta charset=utf-8>\n"
            "<meta name=viewport content='width=device-width, initial-scale=1, viewport-fit=cover'>\n"
            f"<title>{escape(title)}</title>\n"
            f"{head(title, desc, base, path)}\n"
            "<meta name=theme-color content='#ffffff'>\n"
            f"{css_before}<link rel=stylesheet href='{assets.url('site.css')}'>{css_after}\n"
            "</head>\n"
            f"<body{cls}>\n{SiteChrome.header()}\n{body}\n{SiteChrome.footer()}\n"
            f"<script defer src='{assets.url('site.js')}'></script>{js_after}\n"
            "</body>\n</html>\n"
        )


def app_schema(base: str) -> dict:
    """StudyBuddy as an app with its price, for an agent to quote (agent discovery plan, 2026-11-11). The trial and
    the price are billing's: free (decision 2026-11-21)."""
    return {"@type": "SoftwareApplication", "@id": f"{base}/#app", "name": "StudyBuddy", "url": f"{base}/",
            "applicationCategory": "EducationalApplication", "operatingSystem": "Web",
            "description": "Gives a student's own Muse, ChatGPT or Claude the context of their Canvas classes, so when asked it keeps them up to "
                           "date and helps with their work: notes, practice quizzes and help on assignments. Never submits anything.",
            "publisher": {"@id": f"{base}/#org"},
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD",
                       "description": "Free"}}


def _schema(base: str) -> str:
    """Who StudyBuddy is, for a search engine: the homepage's structured data (SEO audit, 2026-10-05). A data
    block, never run, so the Content-Security-Policy that forbids inline script does not apply."""
    org, site = {"@id": f"{base}/#org"}, {"@id": f"{base}/#site"}
    graph = [{"@type": "Organization", **org, "name": "StudyBuddy", "url": f"{base}/",
              "logo": f"{base}{assets.url('apple-touch-icon.png')}"},
             {"@type": "WebSite", **site, "name": "StudyBuddy", "url": f"{base}/", "publisher": org}, app_schema(base)]
    return '<script type="application/ld+json">%s</script>' % json.dumps(
        {"@context": "https://schema.org", "@graph": graph}).replace("<", "\\u003c")


def _head(page: str, base: str, path: str) -> str:
    """share() built from the page's own title and description, so the site repo's copy stays the
    only copy; the homepage adds who StudyBuddy is."""
    title = re.search(r"<title>([^<]*)</title>", page).group(1)
    desc = re.search(r'<meta name="description" content="([^"]*)"', page)
    landing = f"\n{_schema(base)}\n<link rel=alternate type=text/markdown href='{base}/index.md'>"
    return share(title, base, path, desc and desc.group(1)) + (landing if path == "/" else "")


def _fill(name: str, base: str = "", path: str = "/", fields: dict[str, str] | None = None) -> str:
    """`fields` fills a page's own placeholders, already escaped (the referral welcome page's WHO). They are filled
    last, in one pass, so a value is never read as a placeholder itself (Codex pass 1: a name like {{WHO}})."""
    page = claims.fill((assets.STATIC / name).read_text())
    page = page.replace("{{CSS}}", _head(page, base, path) + f"\n<link rel=stylesheet href='{assets.url('site.css')}'>")
    page = page.replace("{{JS}}", f"<script defer src='{assets.url('site.js')}'></script>")
    page = page.replace("{{HEADER}}", SiteChrome.header()).replace("{{FOOTER}}", SiteChrome.footer())
    page = page.replace("{{HERO_MP4}}", assets.url("site-hero.mp4")).replace("{{HERO_JPG}}", assets.url("site-hero.jpg"))
    page = page.replace("{{HERO_M_MP4}}", assets.url("site-hero-m.mp4")).replace("{{HERO_M_JPG}}", assets.url("site-hero-m.jpg"))
    page = page.replace("{{FINN}}", finn.avatar())
    # The landing page (redesign 2026-11-08) carries its own files instead of site.css and site.js.
    page = page.replace("{{HEAD}}", _head(page, base, path)).replace("{{FONT_DISPLAY}}", assets.url("landing-bricolage.woff2"))
    page = page.replace("{{LANDING_BOOT}}", f"<script src='{assets.url('landing-boot.js')}'></script>")
    page = page.replace("{{LANDING_CSS}}", f"<link rel=stylesheet href='{assets.url('landing.css')}'>")
    page = page.replace("{{LANDING_JS}}", f"<script defer src='{assets.url('landing.js')}'></script>")
    for key, tab in SHOTS.items():
        page = page.replace("{{%s}}" % key, assets.url(f"site-{tab}.jpg"))
    fields = fields or {}
    assert set(re.findall(r"{{(\w+)}}", page)) <= {"NEXT"} | set(fields)
    if fields:
        page = re.sub(r"{{(%s)}}" % "|".join(map(re.escape, fields)), lambda m: fields[m.group(1)], page)
    return page


@lru_cache(maxsize=1)
def _landing(base: str) -> str:
    return _fill("site.html", base, "/")


# The next member number (Ari, 2026-10-04): the counter plus one, because it only goes up
# and a deleted member's number is retired (migration 0080). Kept NEXT_FOR seconds, so a
# busy page asks the database once in that time rather than on every visit.
NEXT_FOR = 30
STALE_FOR = 300   # how long a number read before an outage may still be shown
_next: dict[str, float] = {}
_refresh = threading.Lock()     # one refresh at a time: requests run on a thread pool (Codex, PR 116)


def forget_next() -> None:
    _next.clear()


def _kept(now: float) -> int | None:
    """The last number read, while it is young enough to show; None after that, or before any."""
    return int(_next["n"]) if "n" in _next and now - _next["at"] < STALE_FOR else None


def next_reading(engine) -> tuple[int | None, bool]:
    """(the next number, whether it was read in the last NEXT_FOR seconds). One visitor at a time
    asks the database, at most once per NEXT_FOR; everyone else, and everyone during an outage,
    gets the kept number without waiting (Codex, PR 116)."""
    now = time.monotonic()
    if "n" in _next and now - _next["at"] < NEXT_FOR:
        return int(_next["n"]), True
    if now - _next.get("tried", -NEXT_FOR) < NEXT_FOR or not _refresh.acquire(blocking=False):
        return _kept(now), False
    try:
        _next["tried"] = now
        try:
            with engine.connect() as c:
                n = c.execute(text("SELECT members_so_far()")).scalar_one() + 1
        except SQLAlchemyError:
            return _kept(time.monotonic()), False        # the marketing page was static: it never fails for this
        _next.update(at=time.monotonic(), n=max(n, _next.get("n", 0)))     # never back
        return int(_next["n"]), True
    finally:
        _refresh.release()


def next_member(engine) -> int | None:
    return next_reading(engine)[0]


def html(engine, base: str = "") -> str:
    """The landing page: StudyBuddy in Canvas, the internships, and the trial (redesign 2026-11-08). It no longer
    shows the next member number, so a visit reads nothing from the database; /next still answers."""
    return _landing(base)


def vs_aiapply(base: str = "") -> str:
    """/vs/aiapply: StudyBuddy beside AIApply, every claim about AIApply cited (plan 2026-10-12, step 8)."""
    return _fill("vs-aiapply.html", base, "/vs/aiapply")


def how(base: str = "") -> str:
    """/how-it-works: what StudyBuddy does and how, moved off the landing page whole."""
    return _fill("how-it-works.html", base, "/how-it-works")


@lru_cache(maxsize=1)
def launchpad(base: str = "") -> str:
    """/launchpad: StudyBuddy Launchpad, the recruiting service that places vetted students and new
    grads into NYC startup roles. Employers pay only on hire; students never pay (2026-10-22)."""
    return _fill("launchpad.html", base, "/launchpad")


# The public pages a search engine may list; everything else needs a session.
PUBLIC = ("/", "/how-it-works", "/connector", "/canvas-ai-for-students", "/vs/aiapply", "/launchpad", "/docs", "/privacy",
          "/terms", "/index.md", "/muse.md", "/canvas-ai-for-students.md")


def robots(base: str) -> str:
    return f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n"


def sitemap(base: str) -> str:
    urls = "".join(f"<url><loc>{base}{p}</loc></url>" for p in PUBLIC)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'


@lru_cache(maxsize=1)
def markdown() -> str:
    """/index.md: the landing page for an agent, the way Resend serves /pricing.md (2026-10-08)."""
    return claims.fill((assets.STATIC / "site.md").read_text())


def setup(base: str) -> str:
    """/setup.md: the setup steps for an agent helping a student, from onboarding.py's own (2026-10-11)."""
    return (assets.STATIC / "setup.md").read_text().replace("{base}", base)


def muse(base: str) -> str:
    """/muse.md: the setup steps for Muse, which a student pastes into Muse to be set up (Ari, 2026-11-09). Its
    end is setup.md's, from the shared marker on (decision 2026-11-26), so the two cannot drift."""
    shared = (assets.STATIC / "setup.md").read_text().split("<!-- shared -->", 1)[1].strip()
    return (assets.STATIC / "muse.md").read_text().replace("{shared}", shared).replace("{base}", base)


def llms(base: str) -> str:
    """/llms.txt: what an agent should know about StudyBuddy and where to read more (llmstxt.org)."""
    return f"""# StudyBuddy

> StudyBuddy gives a student's own AI the full context of their classes: when asked, their Muse, ChatGPT or Claude keeps them up to date and helps with notes, practice quizzes and assignments. The student decides \
what stays. StudyBuddy never submits anything.

StudyBuddy is for a student acting for themselves: it reads only the Canvas account whose token the student adds. Every \
draft stays a draft until the student rewrites it and hands it in; the course's AI policy is the student's to know \
and apply.

## Pages

- [Landing page]({base}/index.md): what StudyBuddy is and what a student gets, in Markdown
- [How it works]({base}/how-it-works): what StudyBuddy does, setup, and where data goes
- [Canvas AI you can set up yourself]({base}/canvas-ai-for-students.md): for a student whose school has not \
installed a Canvas AI: what StudyBuddy does, what it never does, price, and other tools, with sources
- [StudyBuddy vs AIApply]({base}/vs/aiapply): StudyBuddy beside AIApply, with sources
- [Set up with Muse]({base}/muse.md): paste this address into Muse and it sets StudyBuddy up with the student
- [Sign up]({base}/signup): free; sign in with Google, add a Canvas token, connect Muse (free), ChatGPT or Claude
- [Setup guide for Claude or ChatGPT]({base}/setup.md): the setup steps for a student in Claude or ChatGPT
- [Connector]({base}/connector): what StudyBuddy does inside Muse, ChatGPT and Claude

## Connector

- MCP server: {base}/mcp (OAuth; the student signs in to their own StudyBuddy account)

## Optional

- [Terms]({base}/terms)
- [Privacy]({base}/privacy)
"""


def not_found() -> str:
    """A wrong address in a browser: a page in the site's look, not the API's JSON."""
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<title>Not found — StudyBuddy</title>\n<meta name=\"robots\" content=\"noindex\">\n"
            f"<link rel=icon href='/favicon.ico' sizes='48x48'>\n<link rel=stylesheet href='{assets.url('site.css')}'>\n"
            "</head>\n<body>\n" + SiteChrome.header() + "\n<main class=\"hero\"><div class=\"wrap\">\n"
            "<h1>That page isn’t here.</h1>\n<p class=\"lede\">The link may be old, or the address mistyped.</p>\n"
            "<a class=\"btn btn-light\" href=\"/\">Back to StudyBuddy</a>\n</div></main>\n"
            + SiteChrome.footer() + f"\n<script defer src='{assets.url('site.js')}'></script>\n</body>\n</html>\n")
