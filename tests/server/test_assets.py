"""The design ships as files: the strict Content-Security-Policy blocks an
inline <style>, which is how the first deploy rendered bare (2026-09-11)."""
from sqlalchemy import text

from studybuddy_server import assets, site
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401


def test_the_stylesheet_and_script_are_served_with_a_hash_and_a_year_of_cache(client):
    for name, media in (("studybuddy.css", "text/css"), ("studybuddy.js", "text/javascript")):
        r = client.get(assets.url(name))
        assert r.status_code == 200 and r.headers["content-type"].startswith(media)
        assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert r.headers["etag"] == f'"{assets.version(name)}"'
    assert client.get("/static/studybuddy.css").headers["cache-control"] == "no-store"
    assert client.get("/static/studybuddy.css?v=stale").headers["cache-control"] == "no-store"
    assert client.get("/static/other.css").status_code == 404
    assert client.get("/static/..%2Fapp.py").status_code == 404
    assert ":root{" in client.get("/static/studybuddy.css").text


def test_the_dashboard_fonts_are_self_hosted_at_their_own_hash(client):
    """Inter and Source Serif 4 (SIL OFL), 2026-09-29: the policy allows no font
    from another origin, and a font asked for without its hash is served no-store."""
    css = client.get(assets.url("studybuddy.css")).text
    for name in ("site-inter.woff2", "studybuddy-serif.woff2"):
        assert "url(%s?v=%s)" % (name, assets.version(name)) in css, name
        font = client.get(assets.url(name))
        assert font.headers["content-type"] == "font/woff2" and "immutable" in font.headers["cache-control"], name
    assert '--sans:Inter,' in css and '--serif:"Source Serif 4",' in css
    assert "font-family:ui-serif" not in css            # every display line goes through --serif


def test_every_page_links_the_files_and_carries_no_inline_style(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO preferences (student_id, theme, text_size) VALUES (:s, 'dark', 2) "
                       "ON CONFLICT (student_id) DO UPDATE SET theme = 'dark', text_size = 2"), {"s": sid})
    def bare(path: str) -> str:
        r = client.get(path)
        page = r.text
        assert "<style" not in page and " style='" not in page and ' style="' not in page and "<script>" not in page, path
        csp = r.headers["content-security-policy"]
        assert "default-src 'self'" in csp and "unsafe-inline" not in csp and "style-src" not in csp, path
        return page
    for path in ("/", "/?tab=due", "/?tab=review", "/?tab=classes", "/?tab=status", "/?tab=settings"):
        page = bare(path)
        assert assets.url("studybuddy.css") in page and assets.url("studybuddy.js") in page, path
    # Privacy and terms wear the marketing shell (site.css), not the dashboard's.
    for path in ("/privacy", "/terms"):
        page = bare(path)
        assert assets.url("site.css") in page and assets.url("site.js") in page, path
        assert site.SiteChrome.header() in page and site.SiteChrome.footer() in page, path
    home = client.get("/").text
    assert "<html lang=en data-theme=dark data-type=2>" in home


def test_the_panel_excerpt_stays_inside_the_notes_section():
    from studybuddy_server.dashboard import _excerpt
    assert _excerpt("# Ch 2\n\n## NOTES\n\n**Force** equals mass times acceleration.\n\nMore.\n\n## QUIZ\n\nQ. What is F?\nA. ma") == \
        "Force equals mass times acceleration."
    assert _excerpt("# Ch 2\n\n## NOTES\n\n## QUIZ\n\nA. The answer is 42") == ""     # no prose before the quiz
    assert _excerpt("# Ch 2\n\nA. The answer is 42") == ""                            # no notes section at all
    # Codex pass J: an indented or tab-spaced quiz heading is still a boundary.
    assert _excerpt("## NOTES\n\n  ## QUIZ\n\nA. The answer is 42.") == ""
    assert _excerpt("## NOTES\n\n##\tQUIZ\n\nA. The answer is 42.") == ""
    assert _excerpt("## NOTES\n\nSee issue #3 for context.\n\n## QUIZ\n\nA. 42") == "See issue #3 for context."
    assert _excerpt("## NOTES\r\n\r\n## QUIZ\r\n\r\nA. 42") == ""                 # Windows line endings
    assert _excerpt("## NOTES\n## QUIZ\nA. 42") == ""                                # heading on the very next line
    # Codex pass K: underlined headings are sections too.
    assert _excerpt("## NOTES\n\nQUIZ\n====\nA. The answer is 42.") == ""
    assert _excerpt("## NOTES\n\nThe idea.\n\nQuiz\n----\n\nA. 42") == "The idea."
    assert _excerpt("## NOTES\n\nThe idea.\n\n---\n\nStill notes.") == "The idea."      # a rule after a blank is not a heading; the first paragraph stands
    # Codex pass L: a heading inside a blockquote or a list item is still a heading.
    assert _excerpt("## NOTES\n\n> ## QUIZ\n> A. The answer is 42.") == ""
    assert _excerpt("## NOTES\n\n- ## QUIZ\n- A. 42") == ""
    assert _excerpt("## NOTES\n\n> Quiz\n> ----\n> A. 42") == ""
    assert _excerpt("## NOTES\n\n> A quoted thought.\n\n## QUIZ\n\nA. 42") == "A quoted thought."
    # Codex pass M: containers nest.
    assert _excerpt("## NOTES\n\n> - > ## QUIZ\n>   > A. The answer is 42.") == ""
    assert _excerpt("## NOTES\n\n1. > - Quiz\n   > - ----\n   > - A. 42") == ""
    # Codex pass N: an empty heading, and a hash with no space, both end the notes.
    assert _excerpt("## NOTES\n\n##\nA. The answer is 42.") == ""
    assert _excerpt("## NOTES\n\n#QUIZ\nA. 42") == ""
    # Codex pass O: a rule line that is also a list marker (`- ` with a trailing space) underlines the line above.
    assert _excerpt("## NOTES\n\n=\n- \nA. answer 42.") == ""
    assert _excerpt("## NOTES\n\nQuiz\n> - \nA. 42") == ""
    assert _excerpt("## NOTES\n\n" + "word " * 200).endswith("…")


def test_the_panel_never_shows_a_stored_quiz_answer(client, app_engine, owner_engine):
    """Defence in depth under the Markdown scanner: the quiz answers are in
    the submission's meta, and an excerpt that carries one is dropped."""
    from datetime import datetime
    from studybuddy_server import dashboard
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content = :t WHERE kind = 'notes'"),
                  {"t": "# Ch 2\n\n## NOTES\n\nThe answer is ma, as the quiz says.\n\n## QUIZ\n\nQ. What is F?\nA. ma"})
    view = dashboard.load(app_engine, sid, datetime(2026, 9, 14, 9, 0))
    assert view.next_note and view.next_note["excerpt"] == ""
    # Codex pass P: whitespace inside the answer collapses on the page, so it collapses in the check too.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content = :t, meta = :m WHERE kind = 'notes'"),
                  {"t": "# Ch 2\n\n## NOTES\n\nThe answer is New  York, as the quiz says.\n\n## QUIZ\n",
                   "m": '{"chapter": "Chapter 2", "quiz": [{"question": "Where?", "answer": "New York"}]}'})
    view = dashboard.load(app_engine, sid, datetime(2026, 9, 14, 9, 0))
    assert view.next_note and view.next_note["excerpt"] == ""
    # Codex pass S: a non-breaking hyphen in the prose against a plain one in the answer, through the guard.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content = :t, meta = :m WHERE kind = 'notes'"),
                  {"t": "# Ch 2\n\n## NOTES\n\nAn inverse\u2011square law describes this relationship.\n\n## QUIZ\n",
                   "m": '{"chapter": "Chapter 2", "quiz": [{"question": "Which law?", "answer": "inverse-square law"}]}'})
    view = dashboard.load(app_engine, sid, datetime(2026, 9, 14, 9, 0))
    assert view.next_note and view.next_note["excerpt"] == ""
    # Codex pass T: a Unicode minus in the prose against an ASCII one in the answer, through the guard.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content = :t, meta = :m WHERE kind = 'notes'"),
                  {"t": "# Ch 2\n\n## NOTES\n\nThe vertical acceleration is \u22129.8 m/s\u00b2.\n\n## QUIZ\n",
                   "m": '{"chapter": "Chapter 2", "quiz": [{"question": "What is it?", "answer": "-9.8 m/s\u00b2"}]}'})
    view = dashboard.load(app_engine, sid, datetime(2026, 9, 14, 9, 0))
    assert view.next_note and view.next_note["excerpt"] == ""


def test_a_courses_colour_survives_another_course_arriving():
    from studybuddy_server.dashboard import View, _tints
    def view(*codes):
        return View(student={}, prefs={}, courses=[{"code": c, "name": c} for c in codes], events=[], items=[],
                    last_run=None, token_expires=None)
    before = _tints(view("PHY-1021-241", "POL-1101-231"))
    after = _tints(view("ECO-1010-261", "PHY-1021-241", "POL-1101-231"))
    assert before["PHY-1021"] == after["PHY-1021"] and before["POL-1101"] == after["POL-1101"]
    assert all(v.startswith("ci-") and 1 <= int(v[3:]) <= 8 for v in after.values())


def test_the_answer_guard_compares_what_a_reader_sees():
    """Codex pass Q: emphasis, entities, invisible characters, soft hyphens,
    Unicode composition and case never let a stored answer past the guard."""
    from studybuddy_server.dashboard import _canon
    assert _canon("**New York**") == _canon("New  York") == "new york"
    assert _canon("caf\u00e9") == _canon("cafe\u0301")
    assert _canon("New&nbsp;York") == "new york" and _canon("New\u00adYork\u200b") == "newyork"
    assert _canon("Stra\u00dfe").casefold() == _canon("STRASSE")
    # Codex pass R: invisibles are removed before composition, and curly quotes equal straight ones.
    assert _canon("cafe\u00ad\u0301") == _canon("caf\u00e9")
    assert _canon("Newton\u2019s law") == _canon("Newton's law")
    assert _canon("\u201cforce\u201d \u2014 mass") == _canon('"force" - mass')
    # Codex pass S: the typographic and non-breaking hyphens too.
    assert _canon("inverse\u2010square") == _canon("inverse\u2011square") == _canon("inverse-square")
    # Codex pass T: the Unicode minus sign is a hyphen to a reader.
    assert _canon("\u22129.8 m/s\u00b2") == _canon("-9.8 m/s2")


def test_the_canvas_clip_is_served_in_ranges_as_safari_asks_for_it(client):
    """Safari, every iPhone included, will not play a <video> whose server
    ignores Range (2026-09-29)."""
    size = len(assets.asset("canvas-token.mp4")[0])
    r = client.get(assets.url("canvas-token.mp4"), headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and r.headers["content-type"] == "video/mp4"
    assert r.headers["content-range"] == f"bytes 0-99/{size}" and len(r.content) == 100
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.headers["etag"] == f'"{assets.version("canvas-token.mp4")}"'
    whole = client.get("/static/canvas-token.mp4?v=stale")
    assert whole.status_code == 200 and len(whole.content) == size and whole.headers["cache-control"] == "no-store"
    assert client.get(assets.url("canvas-token.jpg")).headers["content-type"] == "image/jpeg"
    assert client.get("/static/other.mp4").status_code == 404


def test_every_setup_clip_is_served_in_ranges(client):
    for name in ("canvas-token", "cal-iphone", "cal-google", "agent-claude", "agent-claude-phone", "agent-chatgpt"):
        r = client.get(assets.url(name + ".mp4"), headers={"Range": "bytes=0-9"})
        assert r.status_code == 206 and len(r.content) == 10, name
        assert client.get(assets.url(name + ".jpg")).headers["content-type"] == "image/jpeg", name
