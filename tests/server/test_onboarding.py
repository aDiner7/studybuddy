"""The setup page: one action per step, the current step marked, every
URL and prompt behind a copy button, nothing inline (the strict CSP)."""
import pytest
from sqlalchemy import text

from studybuddy_server import auth
from studybuddy_server.db import student_scope
from tests.server.test_app import _add_feed, _csrf, _pass_setup, _sign_in, client  # noqa: F401


def _sid(client, app_engine):
    return auth.resolve(app_engine, client.cookies.get(auth.COOKIE))


def _link(client, answer: bool = True) -> None:
    """Paste a token, and (by default) skip the two quick questions (plan
    2026-09-29): the next page is the calendar's (billing off)."""
    assert client.post("/onboarding/canvas",
                       data={"token": "1234~abcDEF", "university": "yu", "csrf": _csrf(client)}).status_code == 200
    if answer:
        assert client.post("/onboarding/questions", data={"skip": "1", "csrf": _csrf(client)}).status_code == 303


def test_the_canvas_step_has_no_token_clip(client):
    """The token's clip went with the token (decision 2026-11-27): the Canvas step is the extension's buttons."""
    _sign_in(client)
    page = client.get("/onboarding").text
    canvas = page[page.index("id=step2"):page.index("id=step4")]
    assert "<video" not in canvas and "canvas-token" not in canvas
    assert "<video" not in client.get("/?tab=settings").text

def test_a_new_student_sees_canvas_as_the_current_step(client):
    _sign_in(client)
    page = client.get("/onboarding").text
    # One guided page (2026-10-29): every step in sequence, Canvas the one that
    # carries the weight, the rest below it marked still to come.
    assert page.count("class='step now'") == 1 and "<li class='step now' id=step2>" in page
    # No questions step (decision 2026-11-26): Canvas, then the agent.
    assert page.count("class='step todo'") == 1 and "id=stepq" not in page and "id=step4" in page
    assert page.index("id=step2") < page.index("id=step4")
    for later in ("Signed in with Google", "Subscribe your calendar", "Optional", "Start your free week"):
        assert later not in page       # the retired sign-in, the calendar (G1), Optional and the free week
    assert "Step 1 of 2" in page and "Chrome on your computer" in page      # the test client is not Chrome
    assert "Paste the token" not in page and "New Access Token" not in page    # decision 2026-11-27
    assert "Open your dashboard" not in page     # nothing to open before Canvas is linked
    # The agent step, past Canvas (no calendar step since G1): a menu of the two (Muse retired 2026-10-03),
    # Claude shown by default and ChatGPT folded away.
    _link(client)
    _add_feed(client)
    page = client.get("/onboarding").text
    # One guided page (2026-10-29): Canvas stays on the page, done, above the agent step; the calendar is still
    # no step (G1), and there is no questions step (decision 2026-11-26).
    assert "Step 2 of 2" in page and "Subscribe your calendar" not in page
    assert "<li class='step done' id=step2>" in page and "Canvas connected." in page
    assert "<li class='step now' id=step4>" in page
    assert "<select name=agent data-pick-agent><option value=claude selected>Claude</option><option value=chatgpt>ChatGPT</option></select>" in page
    assert "<div class=agent data-agent=claude>" in page and "<div class=agent data-agent=chatgpt hidden>" in page
    assert "muse" not in page.lower()
    # Claude's install link, name and address prefilled (G1; claude.com/docs/connectors/building/directory-vs-custom).
    assert ("href='https://claude.ai/customize/connectors?modal=add-custom-connector&amp;connectorName=studybuddy&amp;"
            "connectorUrl=http%3A%2F%2Ftestserver%2Fmcp' target=_blank") in page
    # The trial's first Claude user pasted the address into a chat and was on the Free plan (2026-09-15).
    # No plan lines at all (Ari, 2026-11-24), so no paid plan named either.
    assert "Any Claude plan" not in page and "Pro, Max or Team" not in page
    # ChatGPT is back (2026-09-29). As walked on Ari's Plus account 2026-10-09 and 2026-10-14: Plugins > Add >
    # Add custom MCP server > Create as a plugin. Developer mode only if that item is missing: OpenAI says it is
    # not needed (help.openai.com, read 2026-10-14), but a friend's iPad account still needed it (Ari, 2026-10-14).
    # Short since 2026-11-24 (Ari): one line for ChatGPT's whole add, no fallbacks, the address copied by the button.
    assert "Any ChatGPT plan" not in page and "Plus or Pro" not in page and "<b>Add custom MCP server</b>" in page
    assert "press <b>Create as a plugin</b>, then <b>Connect</b>" in page and "Create MCP App" not in page
    assert "href='https://chatgpt.com/plugins' target=_blank" in page and "data-copies='http://testserver/mcp'" in page
    # Developer mode is named again, as one line for an account that lacks the item (Ari, 2026-11-27: field by field).
    assert "turn on <b>Developer mode</b>" in page and page.count("/mcp</code>") == 1, "the old agent step keeps one address box"
    # The plan and phone-afterwards lines are gone (Ari, 2026-11-24): only the steps and where to add StudyBuddy.
    assert "best on a computer" not in page and "works in ChatGPT on your phone" not in page
    assert "works in Claude on your phone" not in page
    assert "<style" not in page and " style=" not in page and "<script>" not in page
    # The chat steps have no copy boxes since 2026-11-24 (Ari); this old agent step keeps one for the address.
    assert page.count("data-copies=") >= 1 and page.count("/mcp</code>") == 1


def test_the_page_after_the_paste_refreshes_to_the_setup_page(client):
    """The paste answers on POST /onboarding/canvas and a run is open, so the
    page refreshes itself; a bare refresh re-requested that URL as a GET and
    the student saw Method Not Allowed twenty seconds in (live 2026-09-25).
    The refresh is the fallback without script now (test_a11y)."""
    _sign_in(client)
    r = client.post("/onboarding/canvas", data={"token": "1234~abcDEF", "university": "yu", "csrf": _csrf(client)})
    assert r.status_code == 200 and "<noscript><meta http-equiv=refresh content='20;url=/onboarding'></noscript>" in r.text


def test_google_calendar_opens_in_its_own_tab_and_apple_stays(client):
    """Google Calendar took the setup tab, and Back from it never came home
    (live 2026-09-25): the student was left in Google with step 4 undone.
    webcal: opens the Calendar app and leaves the page, so Apple stays.

    Not target=_blank on the form: a browser that cannot open a tab (the
    desktop app's pane, some in-app browsers) re-sent it as a GET, and the
    student saw Method Not Allowed. The script asks for the address as JSON
    and opens it; without a tab it goes in this one, and without the script
    the form still posts here."""
    from studybuddy_server.onboarding import feed_buttons
    html = feed_buttons("")
    apple, google = html.split("</form>")[:2]
    assert "value=apple" in apple and "data-feed-tab" not in apple
    assert "value=google" in google and "data-feed-tab" in google and "target=" not in html
    _sign_in(client)
    _link(client)
    r = client.post("/feed/add", data={"app": "google", "csrf": _csrf(client)}, headers={"Accept": "application/json"})
    assert r.status_code == 200 and r.json()["url"].startswith("https://calendar.google.com/calendar/r?cid=")
    assert client.post("/feed/add", data={"app": "google", "csrf": _csrf(client)}).status_code == 303
    js = open("src/studybuddy_server/static/studybuddy.js").read()
    assert "form[data-feed-tab]" in js and 'window.open("", "_blank")' in js and 'location.assign("/onboarding")' in js


def test_switching_agents_shows_their_steps_without_a_reload():
    """The menu posted the form on every change and the page came back
    jumped (2026-09-25): the script now shows the chosen agent's steps in
    place and saves the choice behind them. Without it the form still posts."""
    js = open("src/studybuddy_server/static/studybuddy.js").read()
    block = js[js.index("select[data-pick-agent]") - 400:js.index("select[data-pick-agent]") + 900]
    assert "requestSubmit" not in block and "div.agent[data-agent]" in block and "fetch(" in block


def test_no_token_error_shows_on_setup(client):
    """No token form, so no token error under it (decision 2026-11-27)."""
    _sign_in(client)
    assert "does not look like a Canvas token" not in client.get("/onboarding?error=shape").text

def test_once_canvas_is_linked_the_agent_is_the_step(client, app_engine):
    """G1 (2026-10-22): no calendar step before the first artifact; Today offers it after. No questions step
    (decision 2026-11-26): the paste goes straight to the agent."""
    _sign_in(client)
    r = client.post("/onboarding/canvas", data={"token": "1234~abcDEF", "university": "yu", "csrf": _csrf(client)})
    assert r.status_code == 200
    assert "Step 2 of 2" in r.text and r.text.index("Canvas connected.") < r.text.index("class='step now'")
    assert "I usually study" not in r.text and "id=stepq" not in r.text
    page = client.get("/onboarding").text
    assert "<li class='step done' id=step2>" in page and "Canvas connected." in page
    assert "<li class='step now' id=step4>" in page and page.index("id=step2") < page.index("id=step4")
    assert "Open your dashboard" not in page     # not before the last page (decision 2026-10-01)
    assert "Connect your agent" in page and "Subscribe your calendar" not in page
    # A feed made from here is still shown once, on its own page, before the wizard goes on.
    r = client.post("/feed/rotate", data={"csrf": _csrf(client)})
    assert r.status_code == 303
    page = client.get("/onboarding").text
    assert ".ics</code>" in page and "shown once" in page and "data-copy" in page
    assert "Step 2 of 3" in page and "<a class=btn href='/onboarding'>Continue</a>" in page
    page = client.get("/onboarding").text
    assert "Step 2 of 2" in page and "Connect your agent" in page
    assert "<li class='step done' id=step2>" in page and "Canvas connected." in page   # still on the page, done
    assert "Open your dashboard" not in page     # setup ends at the agent's first call, and hands over by itself


def test_setup_is_one_guided_page_with_every_step_in_sequence(client):
    """Decision 2026-10-29: /onboarding shows every step at once, in order,
    each marked done, now or to come, so the student walks down one page
    instead of being moved page to page. Each section draws its own body.
    Two steps since 2026-11-26: Canvas, then the agent."""
    _sign_in(client)
    page = client.get("/onboarding").text
    assert page.count("<li class='step ") == 2
    assert page.index("id=step2") < page.index("id=step4") and "id=stepq" not in page
    assert "<li class='step now' id=step2>" in page and page.count("class='step now'") == 1
    assert page.count("class='step todo'") == 1
    # The current step carries the working controls: StudyBuddy for Canvas (decision 2026-11-27).
    assert "Connect Canvas" in page and "action='/onboarding/canvas'" not in page
    # The step to come is previewed by its title, not yet actionable.
    assert "Connect your agent" in page and "Meet Finn" not in page
    assert "<select name=agent data-pick-agent>" not in page and "I usually study" not in page
    # The progress rail across the top names every step, in order.
    rail = page[page.index("class=progress"):page.index("</ol>", page.index("class=progress"))]
    assert rail.index("Canvas") < rail.index("First run") and "Your classes" not in rail
    assert "Step 1 of 2" in page


def test_the_guided_page_advances_the_current_step_as_each_is_submitted(client, app_engine):
    """The one page re-renders after each POST with the finished step marked
    done and the next one current; the steps before it stay on the page, done.
    The funnel keeps a view for each step the student was shown as current."""
    from studybuddy_server import funnel
    _sign_in(client)
    assert "<li class='step now' id=step2>" in client.get("/onboarding").text   # Canvas current
    # Paste the token: Canvas goes done, the agent becomes current, same page (no questions, 2026-11-26).
    r = client.post("/onboarding/canvas", data={"token": "1234~abcDEF", "university": "yu", "csrf": _csrf(client)})
    assert r.status_code == 200
    assert "<li class='step done' id=step2>" in r.text and "<li class='step now' id=step4>" in r.text
    client.get("/onboarding")
    ev = funnel.events(app_engine, _sid(client, app_engine))
    assert ("canvas", "view") in ev and ("agent", "view") in ev
    # A missing CSRF token is still refused on every write.
    assert client.post("/onboarding/canvas", data={"token": "1234~abcDEF", "university": "yu"}).status_code == 403


def test_the_agent_connector_is_offered_once_canvas_is_linked(client):
    """No questions step (decision 2026-11-26, superseding Codex 2026-10-29's wait for Meet Finn): the study time
    and goal keep their defaults, so the agent's connector is the current step as soon as Canvas is linked."""
    _sign_in(client)
    page = client.get("/onboarding").text
    assert "Add StudyBuddy to Claude" not in page                  # not before Canvas
    assert client.post("/onboarding/canvas",
                       data={"token": "1234~abcDEF", "university": "yu", "csrf": _csrf(client)}).status_code == 200
    page = client.get("/onboarding").text
    assert "<li class='step now' id=step4>" in page and "Add StudyBuddy to Claude" in page


def test_a_secret_is_cleared_only_by_the_page_that_shows_it(owner_engine, app_engine, billing_engine, migrated_db):
    """The wizard shows one step (2026-09-28), so a shown-once cookie that
    lands on a page not showing it must survive: a new helper token (Settings
    only). The free week is no longer a step (2026-09-29), so the feed shows at once."""
    from fastapi.testclient import TestClient
    from studybuddy_server import auth as a
    from studybuddy_server.app import Deps, create_app
    from tests.server.test_billing import LINK, _settings
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda code, uri: a.GoogleIdentity(__import__("uuid").uuid4().hex, "h@y.edu", "H"))
    c = TestClient(create_app(deps), follow_redirects=False)
    c.get("/auth/google")
    c.get(f"/auth/google/callback?code=ok&state={c.cookies.get('studybuddy_oauth_state')}")
    csrf = lambda: a.csrf_token("csrf-secret", c.cookies.get(a.COOKIE))
    assert c.post("/onboarding/canvas", data={"token": "1721~abc", "university": "yu", "csrf": csrf()}).status_code == 200
    c.post("/onboarding/questions", data={"skip": "1", "csrf": csrf()})
    # Settings opens once setup is done (2026-10-01): the calendar skipped, the agent's first call made.
    c.post("/onboarding/calendar", data={"csrf": csrf()})
    __import__("studybuddy_server.milestones").milestones.record(app_engine, a.resolve(app_engine, c.cookies.get(a.COOKIE)),
                                                            "agent_connected")
    # A helper token with no back= goes where recordings live, and is shown there.
    r = c.post("/helper/token", data={"csrf": csrf()})
    assert r.status_code == 303 and r.headers["location"] == "/?tab=settings&s=connectors"
    assert "shown once" in c.get("/?tab=settings").text
    # A feed rotated from Settings: the calendar step shows it once, then clears it.
    r = c.post("/feed/rotate", data={"csrf": csrf()})
    step = c.get("/onboarding")
    assert ".ics</code>" in step.text and "studybuddy_feed_once" in step.headers.get("set-cookie", "")


def test_the_setup_page_wears_the_saved_theme_and_text_size(client, app_engine):
    """Inside Claude, setup wears the saved theme and text size, as the dashboard; on the site it is
    always the landing page's white (2026-11-09; black from 2026-10-08), with the text size kept."""
    from studybuddy_server import auth, inclaude
    claude = {inclaude.HEADER: inclaude.proof("csrf-secret")}
    _sign_in(client)
    assert "data-theme" not in client.get("/onboarding", headers=claude).text     # system by default
    student = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, student) as c:
        c.execute(text("INSERT INTO preferences (student_id, theme, text_size) VALUES (:s, 'light', 1) "
                       "ON CONFLICT (student_id) DO UPDATE SET theme = 'light', text_size = 1"), {"s": student})
    assert client.get("/onboarding", headers=claude).text.startswith("<!doctype html><html lang=en data-theme=light data-type=1>")
    assert client.get("/onboarding").text.startswith("<!doctype html><html lang=en data-theme=light data-skin=site data-type=1>")


def test_the_agent_menu_saves_the_preference_and_shows_that_agents_steps(client, app_engine):
    _sign_in(client)
    _link(client)
    _add_feed(client)
    r = client.post("/onboarding/agent", data={"agent": "claude", "csrf": _csrf(client)})
    assert r.status_code == 303 and r.headers["location"] == "/onboarding#step4"
    page = client.get("/onboarding").text
    assert "<option value=claude selected>" in page
    assert "<div class=agent data-agent=claude>" in page and "<div class=agent data-agent=chatgpt hidden>" in page
    with student_scope(app_engine, _student(client, app_engine)) as c:
        assert c.execute(text("SELECT agent FROM preferences")).scalar() == "claude"
    # ChatGPT is back in the menu (2026-09-29): a saved ChatGPT shows its own steps.
    client.post("/onboarding/agent", data={"agent": "chatgpt", "csrf": _csrf(client)})
    page = client.get("/onboarding").text
    assert "<option value=chatgpt selected>" in page
    assert "<div class=agent data-agent=chatgpt>" in page and "<div class=agent data-agent=claude hidden>" in page
    # An unknown value falls back to Claude (Muse is a pick again, 2026-11-22); a missing CSRF token is refused.
    for gone in ("hal",):
        client.post("/onboarding/agent", data={"agent": "chatgpt", "csrf": _csrf(client)})
        assert client.post("/onboarding/agent", data={"agent": gone, "csrf": _csrf(client)}).status_code == 303
        assert "<option value=claude selected>" in client.get("/onboarding").text
    assert client.post("/onboarding/agent", data={"agent": "claude"}).status_code == 403


def _student(client, app_engine):
    from studybuddy_server import auth
    return auth.resolve(app_engine, client.cookies.get(auth.COOKIE))


def test_the_token_paste_starts_the_first_run_and_the_page_reports_it(client, app_engine):
    """Trial, 2026-09-15: pasting the token stored it and started nothing,
    so a new account sat empty until 01:00 the next morning."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from studybuddy_server import jobs
    _sign_in(client)
    # Nothing to run before Canvas is linked: a press queues no job at all.
    assert client.post("/onboarding/run", data={"csrf": _csrf(client)}).status_code == 303
    assert jobs.latest_run_job(app_engine, _sid(client, app_engine)) is None
    assert client.post("/onboarding/canvas",
                       data={"token": "1234~abcDEF", "university": "yu", "csrf": _csrf(client)}).status_code == 200
    sid = _sid(client, app_engine)
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT kind, status, due_on FROM jobs WHERE student_id = :s"), {"s": sid}).one()
    assert row.kind == "now" and row.status == "queued"
    assert row.due_on == datetime.now(ZoneInfo("America/New_York")).date()
    page = client.get("/onboarding").text
    assert "Your first run is queued" in page and "starts within a minute" in page
    assert "data-watch=" in page                        # the page follows it without a press
    assert "action='/onboarding/run'" not in page       # nothing to press while one is open

    # Running, then finished: the page says so and stops refreshing itself.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE jobs SET status = 'running' WHERE student_id = :s"), {"s": sid})
    assert "Your first run is going now" in client.get("/onboarding").text
    with student_scope(app_engine, sid) as c:
        run = c.execute(text("INSERT INTO runs (student_id, kind, finished_at, status) "
                             "VALUES (:s, 'nightly', '2026-09-15 14:20+00', 'ok') RETURNING id"), {"s": sid}).scalar_one()
        c.execute(text("UPDATE jobs SET status = 'done', run_id = :r WHERE student_id = :s"), {"r": run, "s": sid})
    page = client.get("/onboarding").text
    assert "Your last run finished" in page and "data-watch=" not in page and "http-equiv=refresh" not in page
    assert "action='/onboarding/run'" in page and "<button>Refresh from Canvas</button>" in page

    # The button queues one more, and only one for the day.
    assert client.post("/onboarding/run", data={"csrf": _csrf(client)}).status_code == 303
    assert jobs.request_now(app_engine, sid) is False
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM jobs WHERE student_id = :s AND kind = 'now'"),
                         {"s": sid}).scalar_one() == 1


def test_a_course_with_no_syllabus_can_be_given_one(client, app_engine, owner_engine):
    """The spec has promised this since it was written (hosted-behavior 3.4):
    courses with no syllabus are listed and the student may upload one. student U
    had four such courses and no way to do it."""
    from studybuddy_server import jobs
    _sign_in(client)
    assert client.post("/onboarding/canvas",
                       data={"token": "1234~abcDEF", "university": "yu", "csrf": _csrf(client)}).status_code == 200
    sid = _sid(client, app_engine)
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, 770077, 'UPL-2020', 'No syllabus here') RETURNING id"),
                           {"u": uni}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
        c.execute(text("DELETE FROM jobs WHERE student_id = :s"), {"s": sid})
    _pass_setup(client, app_engine)

    page = client.get("/").text
    assert "no readable syllabus" in page and "action='/settings/syllabus'" in page
    assert "enctype=multipart/form-data" in page

    body = b"Course: Uploads\n\nStudents may not use AI tools on graded work.\n" * 8
    r = client.post("/settings/syllabus", data={"csrf": _csrf(client), "code": "UPL-2020"},
                    files={"file": ("syllabus.txt", body, "text/plain")})
    assert r.status_code == 303 and "uploaded=UPL-2020" in r.headers["location"], r.headers["location"]
    with student_scope(app_engine, sid) as c:
        stored = c.execute(text("SELECT filename, kind FROM course_materials WHERE course_id = :c"),
                           {"c": course}).one()
        assert stored.filename == "syllabus.txt" and stored.kind == "syllabus"
        # A run is queued so the reading happens in a minute, not at 01:00.
        assert c.execute(text("SELECT count(*) FROM jobs WHERE student_id = :s AND kind = 'now'"),
                         {"s": sid}).scalar_one() == 1
    assert "Reading your syllabus" in client.get("/").text

    # What it refuses: a file type it cannot read, a course that is not theirs,
    # and anything too small to be a syllabus.
    bad = client.post("/settings/syllabus", data={"csrf": _csrf(client), "code": "UPL-2020"},
                      files={"file": ("notes.exe", b"MZ" * 200, "application/octet-stream")})
    assert bad.status_code == 303 and "error=type" in bad.headers["location"]
    foreign = client.post("/settings/syllabus", data={"csrf": _csrf(client), "code": "NOT-MINE"},
                          files={"file": ("syllabus.txt", body, "text/plain")})
    assert foreign.status_code == 303 and "error=course" in foreign.headers["location"]
    thin = client.post("/settings/syllabus", data={"csrf": _csrf(client), "code": "UPL-2020"},
                       files={"file": ("syllabus.txt", b"too short", "text/plain")})
    assert thin.status_code == 303 and "error=unreadable" in thin.headers["location"]


def test_today_names_the_classes_with_no_syllabus_until_each_is_handled(client, app_engine, owner_engine):
    """Ari, 2026-09-16: the upload lives under Settings behind the menu, so a
    student will not find it unaided. Today names the classes still missing a
    syllabus and links there; the list shrinks as each is uploaded or marked
    as having none, and the line goes when nothing is left."""
    _sign_in(client)
    assert client.post("/onboarding/canvas",
                       data={"token": "1234~abcDEF", "university": "yu", "csrf": _csrf(client)}).status_code == 200
    sid = _sid(client, app_engine)
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        ids = [c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                              "VALUES (:u, :c, :k, :n) RETURNING id"),
                         {"u": uni, "c": 880000 + i, "k": k, "n": n}).scalar_one()
               for i, (k, n) in enumerate((("ENG-2841-361", "Arthurian Literature"),
                                           ("TAL-3003-BM3", "Talmud")))]
    with student_scope(app_engine, sid) as c:
        for cid in ids:
            c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": cid})
    _pass_setup(client, app_engine)

    def today() -> str:
        page = client.get("/").text
        # Not the lecture box, whose class picker names every class (Today since 2026-09-29).
        # The notice lives in the Inbox's From StudyBuddy since 2026-09-29.
        return "".join(s for s in __import__("re").findall(r"<section[^>]*data-page=inbox[^>]*>.*?</section>", page,
                                                            __import__("re").S) if "id=lecture" not in s)

    now = today()
    assert "2 of your classes have no syllabus" in now
    assert "Arthurian Literature" in now and "Talmud" in now
    assert "href='/?tab=settings&amp;s=syllabi'" in now
    assert "class='note alarm'" not in now.split("have no syllabus")[0][-200:]   # quiet, not an alarm

    # The Settings section is where the link lands, with the way out per class.
    settings = client.get("/?tab=settings").text
    assert "id=syllabi" in settings
    assert settings.count("action='/settings/no-syllabus'") == 2

    # Marking one class as having no syllabus takes it off Today.
    r = client.post("/settings/no-syllabus", data={"csrf": _csrf(client), "code": "TAL-3003"})
    assert r.status_code == 303
    now = today()
    assert "1 of your classes has no syllabus" in now and "Talmud" not in now
    assert "You said this class has no syllabus" in client.get("/?tab=settings").text

    # Undo puts it back.
    client.post("/settings/no-syllabus", data={"csrf": _csrf(client), "code": "TAL-3003", "undo": "1"})
    assert "2 of your classes have no syllabus" in today()

    # An upload waiting to be read is not "missing": Today says it is being read.
    body = b"Course: Arthurian Literature\n\nStudents may not use AI tools on graded work.\n" * 8
    client.post("/settings/syllabus", data={"csrf": _csrf(client), "code": "ENG-2841"},
                files={"file": ("syllabus.txt", body, "text/plain")})
    now = today()
    assert "1 of your classes has no syllabus" in now and "Arthurian" not in now.split("no syllabus")[1].split(". ")[0]
    assert "Reading the syllabus you uploaded" in now

    # Handled every way: marked, and read. The line is gone.
    client.post("/settings/no-syllabus", data={"csrf": _csrf(client), "code": "TAL-3003"})
    with owner_engine.begin() as c:
        xid = c.execute(text("INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by) "
                             "VALUES (:c, 'h', :p, 't') RETURNING id"),
                        {"c": ids[0], "p": '{"course_name": "Arthurian Literature", "components": [], "key_dates": []}'}
                        ).scalar_one()
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"), {"x": xid, "c": ids[0]})
    now = today()
    assert "no syllabus" not in now and "Reading the syllabus" not in now

    # Only their own classes can be marked.
    bad = client.post("/settings/no-syllabus", data={"csrf": _csrf(client), "code": "NOT-MINE"})
    assert bad.status_code == 303 and "error=course" in bad.headers["location"]


def test_sign_in_and_the_token_paste_record_their_milestones(client, app_engine):
    """Decision 2026-09-16: the funnel is measured, not claimed."""
    from studybuddy_server import milestones
    _sign_in(client)
    sid = _sid(client, app_engine)
    assert list(milestones.reached(app_engine, sid)) == ["signed_in"]
    assert client.post("/onboarding/canvas",
                       data={"token": "1234~abcDEF", "university": "yu", "csrf": _csrf(client)}).status_code == 200
    assert list(milestones.reached(app_engine, sid)) == ["signed_in", "canvas_linked"]


def test_the_agent_step_is_earned_by_a_call_and_lost_after_three_nights():
    """Connected is not working (2026-09-17). The page reloads itself only
    while it is waiting for that first call, and stops once it has come."""
    from datetime import datetime, timedelta, timezone
    from studybuddy_server.onboarding import Setup, agent_pending, agent_running
    now = datetime(2026, 9, 17, 12, 0, tzinfo=timezone.utc)

    def setup(connections, called, first=True):
        return Setup(email="a@y.edu", state="active", base_url="http://t", hidden="", canvas_user_id=1,
                     canvas_origin=None, connections=connections, agent_called=called,
                     first_call=called if first else None)
    assert not agent_running(setup(0, None), now) and not agent_pending(setup(0, None)), "nothing connected: not this step's wait"
    assert not agent_running(setup(1, None), now) and agent_pending(setup(1, None)), "authorised and silent"
    assert agent_running(setup(1, now - timedelta(hours=5)), now)
    assert agent_running(setup(1, now - timedelta(days=2, hours=23)), now)
    assert not agent_running(setup(1, now - timedelta(days=3, minutes=1)), now), "three quiet nights reopen it"
    # student U, 2026-09-17: one run by hand on Monday, fourteen items waiting, and on
    # Wednesday his page still said "Your agent is running" while Ari's alert had
    # flagged him since morning. With work waiting the step keeps the alert's
    # clock: work staged at 01:00 is due at 02:00, so 36 quiet hours is two
    # missed nights. With nothing waiting a quiet agent is normal.
    def waiting(called):
        v = setup(1, called); v.waiting = 14; return v
    assert agent_running(waiting(now - timedelta(hours=35)), now)
    assert not agent_running(waiting(now - timedelta(hours=37)), now), "two missed nights, with work waiting"
    assert agent_running(setup(1, now - timedelta(hours=37)), now), "nothing waiting: the gentler rule stands"
    # The night is optional (2026-09-28, the Do my work button): a call pressed
    # today earns the step, schedule or none, and the page stops reloading.
    first = setup(1, now - timedelta(hours=1))
    assert agent_running(first, now) and not agent_pending(first, now)
    # Stamped by the handshake alone, with no tool call yet: not earned.
    shake = setup(1, now - timedelta(minutes=5), first=False)
    assert not agent_running(shake, now) and agent_pending(shake, now)
    

def test_do_my_work_opens_the_agent_with_the_run_prompt():
    """2026-09-28: the student powers the run with their own plan. Claude and
    ChatGPT open a chat with the prompt in the box. Muse is retired
    (2026-10-03): anything else opens Claude."""
    from urllib.parse import unquote
    from studybuddy_server.mcp import RUN_NOW_PROMPT, TASK_TEMPLATE
    from studybuddy_server.onboarding import run_agent, run_now
    assert RUN_NOW_PROMPT != TASK_TEMPLATE and "report_run" in RUN_NOW_PROMPT and "nightly" not in RUN_NOW_PROMPT
    claude = run_now("claude")
    assert "href='https://claude.ai/new?q=" in claude and ">Do my work with Claude</a>" in claude
    assert unquote(claude.split("?q=")[1].split("'")[0]) == RUN_NOW_PROMPT
    assert "href='https://chatgpt.com/?q=" in run_now("chatgpt") and "Do my work with ChatGPT" in run_now("chatgpt")
    assert run_now("muse") == run_now("claude")
    # The agent connected wins over the preference (2026-09-17: both trial
    # students connected Claude and never touched their preference).
    assert run_agent({"claude"}, "chatgpt") == "claude" and run_agent({"chatgpt"}, "claude") == "chatgpt"
    assert run_agent(set(), "chatgpt") == "chatgpt"
    assert run_agent({"muse"}, "muse") == "claude" and run_agent({"some client"}, "nonsense") == "claude"


def test_the_agent_steps_say_the_hour_after_coasts_own():
    """Ari, 2026-09-17: the routine step names the agent's hour, one after
    StudyBuddy's run; by default 3:00 AM. (The Muse paste that also named it is
    retired, 2026-10-03.)"""
    # The Claude routine step, shown once an agent is connected, says the hour on its clock.
    from studybuddy_server import onboarding
    v = onboarding.Setup(email="s@y.edu", state="active", base_url="http://t", hidden="", canvas_user_id=1,
                         canvas_origin="https://c", has_feed=True, connections=1, agent="claude", run_hour=23,
                         run_tz="America/Chicago", goal="maintain")
    assert "change it to <b>12:00 AM</b>" in onboarding.render(v)
    v.run_hour = 2
    assert "change it to <b>3:00 AM</b>" in onboarding.render(v)


def _settled(client, owner_engine) -> None:
    """A student past every gate, some time ago: Canvas linked, a calendar
    feed made, and an agent whose first night ran ten days back.

    The wizard is visited once afterwards, as the real flow does, so the
    one-shot feed URL is displayed and its cookie cleared."""
    _sign_in(client)
    _link(client)
    client.post("/feed/rotate", data={"csrf": _csrf(client)})
    client.get("/onboarding")
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO milestones (student_id, name, at) "
                       "SELECT :s, n, now() - interval '10 days' FROM unnest(ARRAY['agent_connected', 'agent_scheduled']) n"),
                  {"s": auth.resolve(owner_engine, client.cookies.get(auth.COOKIE))})


def test_settings_carries_the_connections_not_a_link_to_another_page(client, owner_engine):
    """Ari, 2026-09-19: the connectors belong in Settings. They are rendered
    by the setup page's own block functions, so the two cannot drift."""
    _settled(client, owner_engine)
    page = client.get("/?tab=settings").text
    assert "<h2>AI &amp; connectors</h2>" in page
    assert "Canvas connected." in page          # the Canvas block
    assert "Add to iPhone calendar" in page               # the feed block
    assert "Connect Google" in page                       # the Google block
    assert "New token" in page                            # the recordings block
    assert "href='/canvas/ext/connect'" in page          # Canvas through Chrome (decision 2026-10-12)
    # The link out to the wizard is gone, and with it its stale promise of
    # "the nightly schedule", which Settings has had all along.
    assert "Calendar feed, Canvas token, connector and the nightly schedule" not in page


def test_every_connection_form_in_settings_comes_back_to_settings(client, owner_engine):
    """Pinned "/onboarding" meant Disconnect threw the student onto the
    wizard. back=settings rides in the CSRF field every block already has."""
    _settled(client, owner_engine)
    page = client.get("/?tab=settings").text
    assert page.count("<input type=hidden name=back value=settings>") >= 3
    # And the wizard's own copies carry no back, so it still returns to itself.
    assert "name=back value=settings" not in client.get("/onboarding", follow_redirects=False).text

    for action in ("/helper/revoke", "/google/disconnect", "/connector/revoke"):
        r = client.post(action, data={"csrf": _csrf(client), "back": "settings"})
        assert r.status_code == 303 and r.headers["location"] == "/?tab=settings&s=connectors", action
        r = client.post(action, data={"csrf": _csrf(client)})
        assert r.headers["location"] == "/onboarding", f"{action} without back"


def test_a_secret_rotated_from_settings_is_readable_by_settings(client, owner_engine):
    """The one-shot cookies were scoped path=/onboarding. Rotated from
    Settings that cookie never reaches the dashboard, and only the hash is
    stored -- so the feed URL would be lost for good."""
    _settled(client, owner_engine)
    r = client.post("/feed/rotate", data={"csrf": _csrf(client), "back": "settings"})
    assert r.headers["location"] == "/?tab=settings&s=connectors"
    assert "path=/;" in (r.headers["set-cookie"].replace(" ", "") + ";").lower()
    r = client.post("/helper/token", data={"csrf": _csrf(client), "back": "settings"})
    assert "path=/;" in (r.headers["set-cookie"].replace(" ", "") + ";").lower()
    # The wizard keeps its narrower path.
    r = client.post("/feed/rotate", data={"csrf": _csrf(client)})
    assert "path=/onboarding" in r.headers["set-cookie"].lower()


def test_a_settled_student_asking_for_the_wizard_is_sent_to_settings(client, owner_engine):
    """The wizard is for setting up; Settings is for managing what is set up."""
    _settled(client, owner_engine)
    r = client.get("/onboarding", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/?tab=settings"


def test_the_wizard_follows_any_first_call_and_a_revoke(client, owner_engine, app_engine):
    """Codex, 2026-09-28. An agent that goes straight to list_work has
    called: setup finishes on it, not only on whoami. And a student who
    disconnects every agent on the first day is not bounced between the
    wizard and Today: they land on Settings, where the connect steps are."""
    from tests.server.test_connector import _connect, _rpc
    _sign_in(client)
    _link(client)
    client.post("/feed/rotate", data={"csrf": _csrf(client)})
    client.get("/onboarding")
    _, tok = _connect(client)
    # The connect handshake is not a call (Codex pass 2, 2026-09-28): every
    # request stamps the token, initialize and tools/list included, and a tick
    # for connecting is the trap of 2026-09-17.
    assert _rpc(client, tok["access_token"], "initialize", {}).status_code == 200
    assert _rpc(client, tok["access_token"], "tools/list", {}).status_code == 200
    page = client.get("/onboarding", follow_redirects=False)
    assert page.status_code == 200 and "Do your first run" in page.text and "data-watch=" in page.text
    assert _rpc(client, tok["access_token"], "tools/call", {"name": "list_work", "arguments": {}}).status_code == 200
    # The handover line, once a student: another account's cookie in this browser does not skip it.
    client.cookies.set("studybuddy_opened", "someone-else", domain="testserver.local", path="/onboarding")
    assert client.get("/onboarding", follow_redirects=False).status_code == 200
    r = client.get("/onboarding", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert client.post("/connector/revoke", data={"csrf": _csrf(client)}).status_code == 303
    r = client.get("/onboarding", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/?tab=settings"
    assert "You're set" not in client.get("/").text


def test_youre_set_waits_for_the_whole_setup():
    """Codex, 2026-09-28: a first call made before the calendar is linked is
    not a finished setup, so Today does not say so."""
    from datetime import datetime, timedelta, timezone
    from studybuddy_server.onboarding import Setup, just_set
    now = datetime.now(timezone.utc)
    v = Setup(email="a@y.edu", state="active", base_url="http://t", hidden="", canvas_user_id=1, canvas_origin=None,
              connections=1, agent_called=now, first_call=now - timedelta(hours=1))
    assert just_set(v, now), "the feed is no gate since G1 (2026-10-22): Today offers it after the first run"
    v.canvas_user_id = None
    assert not just_set(v, now), "no Canvas yet"
    v.canvas_user_id = 1
    v.plan, v.state = "month", "expired"
    assert just_set(v, now), "the free week is no gate (2026-09-29): it opens with the agent's first call (2026-10-02)"


def test_the_run_prompt_is_escaped_in_every_attribute(monkeypatch):
    """Codex, 2026-09-28: the prompt reaches an href and a data-task; any
    quote, ampersand or bracket in it must come back out exactly."""
    from html.parser import HTMLParser
    from urllib.parse import unquote
    from studybuddy_server import mcp
    from studybuddy_server.onboarding import run_now
    nasty = """Say "hi" & 'bye' <b>now</b> ?q=1&x=2 #frag"""
    monkeypatch.setattr(mcp, "RUN_NOW_PROMPT", nasty)

    class Attrs(HTMLParser):
        def __init__(self):
            super().__init__(); self.found = []
        def handle_starttag(self, tag, attrs):
            self.found.append((tag, dict(attrs)))
    for agent in ("claude", "chatgpt"):
        p = Attrs(); p.feed(run_now(agent))
        tag, attrs = p.found[0]
        got = unquote(attrs["href"].split("q=", 1)[1]) if tag == "a" else attrs["data-task"]
        assert got == nasty, agent
        assert len(p.found) == 1, "nothing leaked out of the attribute into markup"


def test_the_wizard_finishes_on_the_agents_first_call(client, owner_engine, app_engine):
    """Canvas and the calendar done, the agent is the step left: the gate
    sent the student to Settings before step 4, mid-pick, and from every
    "Connect your agent" link on the dashboard (live 2026-09-25). Connected
    is not done (2026-09-17); the first real call is, pressed from the Do my
    work button the same day, and the nightly schedule is optional
    (2026-09-28). The student lands on Today with a line saying so."""
    from studybuddy_server import milestones
    from tests.server.test_connector import _connect, _rpc
    _sign_in(client)
    _link(client)
    client.post("/feed/rotate", data={"csrf": _csrf(client)})
    client.get("/onboarding")
    assert client.get("/onboarding", follow_redirects=False).status_code == 200
    r = client.post("/onboarding/agent", data={"agent": "claude", "csrf": _csrf(client)})
    page = client.get(r.headers["location"].split("#")[0], follow_redirects=False)
    assert page.status_code == 200 and "<option value=claude selected>" in page.text
    _, tok = _connect(client)
    page = client.get("/onboarding", follow_redirects=False)
    assert page.status_code == 200 and "Do your first run" in page.text
    step = page.text.split("id=step4")[1]
    assert "href='https://claude.ai/new?q=" in step and "Do my work with Claude" in step
    # The routine is on the page under the button (decision 2026-10-01), offered, not required.
    assert "<h3>Make it nightly</h3>" in step
    assert step.index("Do my work with Claude") < step.index("New routine")
    assert _rpc(client, tok["access_token"], "tools/call", {"name": "whoami"}).status_code == 200
    sid = _sid(client, app_engine)
    assert "agent_scheduled" not in milestones.reached(app_engine, sid), "the milestone still means a later night"
    # The handover (decision 2026-10-01): a thinking line for five seconds,
    # once, and the page itself goes on to Today. A second visit goes straight.
    r = client.get("/onboarding", follow_redirects=False)
    assert r.status_code == 200 and "<noscript><meta http-equiv=refresh content='5;url=/'></noscript>" in r.text
    assert "data-go='/'" in r.text and "<a href='/'>Open StudyBuddy</a>" in r.text
    assert "class=t-think role=status" in r.text and "Set up StudyBuddy" not in r.text
    assert r.text.count("Reading your Canvas…") == 3, "the line, its shimmer copy, and the sizer: it is the longest of the three"
    assert "Building your week…|Opening Today…" in r.text
    assert "path=/onboarding" in r.headers["set-cookie"].lower() and "httponly" in r.headers["set-cookie"].lower()
    r = client.get("/onboarding", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    today = client.get("/").text
    assert "You're set" in today and "first night" not in today
    # One line in Finn's card, under what waits, not a paragraph under the top row (Ari, 2026-11-03).
    card = today.split("tcard tfinn")[1].split("class=tact")[0]
    assert "<p class='tsub tset'>You're set: " in card and "<p class=note>You're set" not in today
    # One calm line, not a red alarm beside it (Ari, 2026-10-08): StudyBuddy's own Canvas update has not run yet.
    assert "StudyBuddy updates from Canvas every night; the first update is at 03:00 New York time." in today   # Evenings: the derived hour (G1)
    assert "No nightly run yet" not in today
    # Settings' own menu still returns to Settings.
    r = client.post("/onboarding/agent", data={"agent": "chatgpt", "csrf": _csrf(client), "back": "settings"})
    assert r.headers["location"] == "/?tab=settings&s=connectors"
    # A day on, the line is gone and the wizard hands over to Settings again.
    with owner_engine.begin() as c:
        c.execute(text("UPDATE milestones SET at = at - interval '2 days' WHERE student_id = :s"), {"s": sid})
    later = client.get("/").text
    assert "You're set" not in later and "No nightly run yet" in later, "still no run a day on: then it is an alarm"
    assert client.get("/onboarding", follow_redirects=False).headers["location"] == "/?tab=settings"


def test_a_one_shot_feed_url_is_shown_before_the_wizard_hands_over(client, owner_engine):
    """The gate must not swallow the moment it exists for: a feed URL is
    displayed once and only its hash is kept, so a rotate that redirects to
    the wizard still renders there rather than bouncing to Settings."""
    _settled(client, owner_engine)
    client.post("/feed/rotate", data={"csrf": _csrf(client)})
    shown = client.get("/onboarding", follow_redirects=False)
    assert shown.status_code == 200 and "/feed/" in shown.text
    # Shown once: the next visit has nothing left to say and hands over.
    assert client.get("/onboarding", follow_redirects=False).status_code == 303


def test_the_wizard_still_belongs_to_a_student_mid_setup(client):
    """The other half of the gate: nothing here may strand a new student."""
    _sign_in(client)
    assert client.get("/onboarding", follow_redirects=False).status_code == 200
    _link(client)                                   # Canvas done, no feed and no agent yet
    r = client.get("/onboarding", follow_redirects=False)
    assert r.status_code == 200 and "Connect your agent" in r.text


def test_settings_does_not_offer_refresh_from_canvas_twice(client, owner_engine):
    """Seen on production, 2026-09-19: the Canvas row brought the wizard's
    run line with it, so Settings had two Refresh from Canvas buttons and a
    link inviting the student to open the dashboard they were standing on."""
    _settled(client, owner_engine)
    page = client.get("/?tab=settings").text
    assert page.count(">Refresh from Canvas<") == 1
    assert "Open your dashboard" not in page
    # The wizard keeps it: there, linking the account is what just happened.
    from studybuddy_server.onboarding import Setup, canvas_block
    v = Setup(email="a@y.edu", state="active", base_url="https://x", hidden="",
              canvas_user_id=1, canvas_origin=None,
              run={"status": "ok", "kind": "now", "attempts": 0, "finished_at": None})
    assert "Refresh from Canvas" in canvas_block(v)[2]
    assert "Refresh from Canvas" not in canvas_block(v, run=False)[2]


def test_agents_connected_before_today_are_backfilled_as_scheduled(owner_engine, two_students):
    """0048: an agent whose first call was on an earlier day had a green step
    under the old rule; it keeps it, dated then, so Today does not greet the
    student as new. One connected today still has its first night to earn."""
    import importlib
    old, new = two_students
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO milestones (student_id, name, at) VALUES "
                       "(:o, 'agent_connected', now() - interval '5 days'), (:n, 'agent_connected', now())"),
                  {"o": old, "n": new})
    mig = importlib.import_module("studybuddy_server.migrations.versions.0048_agent_scheduled_backfill")
    with owner_engine.begin() as c:
        c.execute(text(mig.SQL))
        c.execute(text(mig.SQL))        # idempotent
        rows = dict(c.execute(text("SELECT student_id, at < now() - interval '4 days' FROM milestones "
                                   "WHERE name = 'agent_scheduled' AND student_id IN (:o, :n)"),
                              {"o": old, "n": new}).all())
    assert rows == {old: True}


def test_a_cancel_route_is_offered_even_with_no_stripe_portal():
    """The terms promise cancelling any time from Settings, so the promise
    cannot depend on STUDYBUDDY_BILLING_PORTAL being set: with no portal the block
    names the support address instead of rendering nothing."""
    from studybuddy_server import onboarding

    def _v(**kw):
        # One who paid: with referrals off a $0 comp has nothing to cancel (decision 2026-11-21).
        return onboarding.Setup(email="s@y.edu", state="active", base_url="http://testserver", hidden="",
                                canvas_user_id=1, canvas_origin="https://yu.instructure.com", subscribed=True, **kw)

    block = onboarding.plan_block(_v(plan="active until 2026-10-20", portal="", support="help@studybuddy.example"))
    assert "cancel" in block.lower(), "an active student is always told how to cancel"
    assert "help@studybuddy.example" in block

    withportal = onboarding.plan_block(_v(plan="active", support="help@studybuddy.example",
                                          portal="https://billing.stripe.com/p/login/test"))
    assert "billing.stripe.com" in withportal and "Manage or cancel" in withportal

    # Billing off: the block is empty and promises nothing.
    assert onboarding.plan_block(_v(plan=None)) == ""

    # No portal and no support address configured: still a sentence, never a
    # silent gap where the promised route should be.
    assert "cancel" in onboarding.plan_block(_v(plan="active", portal="")).lower()


def test_the_calendar_clips_wait_for_after_the_first_run(client):
    """G1 (2026-10-22): no calendar step before the first artifact, so the wizard shows no calendar clip;
    the calendar block keeps one silent clip per press (plan 2026-09-29) where it is still drawn (Replay setup)."""
    from studybuddy_server import assets, onboarding
    _sign_in(client)
    _link(client)
    page = client.get("/onboarding").text
    assert "Subscribe your calendar" not in page and "cal-iphone" not in page
    v = onboarding.Setup(email="a@y.edu", state="active", base_url="https://x", hidden="", canvas_user_id=1,
                         canvas_origin=None)
    body = onboarding.feed_block(v)[2]
    assert body.count("<video") == 2
    for name, caption in (("cal-iphone", "iPhone"), ("cal-google", "Google Calendar")):
        assert f"src='{assets.url(name + '.mp4')}'" in body and f"<figcaption>{caption}</figcaption>" in body
    assert "<video" not in client.get("/?tab=settings").text


def test_the_agent_step_shows_the_claude_clip_inside_the_claude_steps(client):
    """The clip sits in the Claude block, so the picker's show and hide swap it. The
    steps follow Claude's page as it was on 2026-09-29: Customize, then Continue."""
    from studybuddy_server import assets
    _sign_in(client)
    _link(client)
    _add_feed(client)
    page = client.get("/onboarding").text
    claude = page[page.index("data-agent=claude"):]
    claude = claude[:claude.index("data-agent=chatgpt")]
    # The computer clip for a computer and the phone clip, filmed in Safari 2026-10-14, for a touch screen.
    assert f"<div class='clipbox oncomputer'><video src='{assets.url('agent-claude.mp4')}'" in claude
    assert f"<div class='clipbox ontouch'><video src='{assets.url('agent-claude-phone.mp4')}'" in claude
    assert claude.count("<video") == 2 and page.count("<video") == 3
    # G1 (2026-10-22): Claude's install link fills the name and address; no empty-form fold since 2026-11-24 (Ari).
    assert "href='https://claude.ai/customize/connectors?modal=add-custom-connector&amp;connectorName=studybuddy&amp;connectorUrl=" in claude
    assert "Press the button, then <b>Add</b>, then <b>Connect</b>." in claude and "The form opened empty?" not in claude


def test_the_chatgpt_steps_show_the_clip_of_the_live_menu(client):
    """Re-recorded 2026-10-14 on Ari's Plus account: Add, Add custom MCP server, the name,
    StudyBuddy's address, the checkbox, stopping before Create as a plugin (the 2026-09-30 clip
    showed Create MCP App, a menu ChatGPT no longer has)."""
    from studybuddy_server import assets
    _sign_in(client)
    _link(client)
    _add_feed(client)
    page = client.get("/onboarding").text
    gpt = page[page.index("data-agent=chatgpt"):]
    gpt = gpt[:gpt.index("</div><details") if "</div><details" in gpt else len(gpt)]
    assert f"<div class=clipbox><video src='{assets.url('agent-chatgpt.mp4')}'" in gpt and gpt.count("<video") == 1

def test_the_calendar_is_not_a_setup_step_and_its_skip_is_still_kept(client, app_engine):
    """G1 (2026-10-22): the calendar waits until after the first artifact (Today's two buttons, hosted-behavior
    §3), so the wizard goes from the questions to the agent. The old Skip still stores, for a page already open.
    Create the feed is a fold in Settings, as before."""
    _sign_in(client)
    _link(client)
    page = client.get("/onboarding").text
    assert "Step 2 of 2" in page and "Connect your agent" in page and "action='/onboarding/calendar'" not in page
    assert "<li class='step now' id=step4>" in page, "the agent step is the one to do, not one to come"
    assert client.post("/onboarding/calendar", data={"csrf": "wrong"}).status_code == 403
    r = client.post("/onboarding/calendar", data={"csrf": _csrf(client)})
    assert r.status_code == 303 and r.headers["location"] == "/onboarding"
    from studybuddy_server import feed
    assert not feed.has_feed(app_engine, _sid(client, app_engine)), "a skip makes no feed"
    _pass_setup(client, app_engine)
    settings = client.get("/?tab=settings").text
    assert settings.index("<summary>Another calendar app?</summary>") < settings.index("Create the feed")


def test_the_dashboard_waits_until_setup_is_done_and_the_agent_has_called(client, app_engine):
    """Ari, 2026-10-01: no dashboard before setup is finished and the agent
    connected. No page of the wizard offers Open your dashboard, ?go=1 does
    nothing, and the home address leads back to setup, with the agent
    authorised and silent too: connected is not done (2026-09-17). The
    agent's first call opens it."""
    from tests.server.test_connector import _connect, _rpc
    _sign_in(client)
    _link(client, answer=False)

    def held(step: str) -> None:
        page = client.get("/onboarding")
        assert step in page.text and "Open your dashboard" not in page.text and "?go=1" not in page.text
        go = client.get("/onboarding?go=1", follow_redirects=False)
        assert go.status_code == 200 and step in go.text, "the address is no way round"
        for tab in ("/", "/?tab=settings"):
            home = client.get(tab, follow_redirects=False)
            assert home.status_code == 303 and home.headers["location"] == "/onboarding"

    held("Step 2 of 2")      # no questions step (decision 2026-11-26)
    _, tok = _connect(client)
    assert _rpc(client, tok["access_token"], "initialize", {}).status_code == 200
    held("Do your first run")
    assert _rpc(client, tok["access_token"], "tools/call", {"name": "whoami"}).status_code == 200
    assert client.get("/", follow_redirects=False).status_code == 200


def test_an_ended_account_still_opens_its_read_only_dashboard(client, app_engine, owner_engine):
    """The gate is not for an expired account: its dashboard is read-only
    and still theirs, agent or no agent."""
    _sign_in(client)
    _link(client)
    assert client.get("/", follow_redirects=False).status_code == 303
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": _sid(client, app_engine)})
    assert client.get("/", follow_redirects=False).status_code == 200


def test_a_student_whose_agent_has_called_is_never_sent_back_to_setup(client, app_engine):
    """An account from before the two questions has no goal and may have no
    feed; its agent has run, so home is the dashboard, as it always was."""
    from studybuddy_server import milestones
    _sign_in(client)
    _link(client, answer=False)
    assert client.get("/", follow_redirects=False).status_code == 303
    milestones.record(app_engine, _sid(client, app_engine), "agent_connected")
    assert client.get("/", follow_redirects=False).status_code == 200


def test_the_first_run_asks_the_agent_to_schedule_the_night_and_later_runs_do_not(client, app_engine):
    """Ari, 2026-10-01: Do my work on the last step also sets up the night,
    where the agent can. StudyBuddy cannot create a Claude routine, so the first
    run's prompt asks the agent to schedule itself, once, and Claude's routine
    steps sit open under the button. Once the agent has called, the button is
    the plain run again."""
    from urllib.parse import unquote
    from studybuddy_server.mcp import RUN_NOW_PROMPT
    from tests.server.test_connector import _connect, _rpc
    _sign_in(client)
    _link(client)
    client.post("/onboarding/calendar", data={"csrf": _csrf(client)})
    _, tok = _connect(client)
    step = client.get("/onboarding").text.split("id=step4")[1]
    href = unquote(step.split("href='https://claude.ai/new?q=")[1].split("'")[0])
    assert href.startswith(RUN_NOW_PROMPT)
    # The times are whoami's, so ChatGPT's hourly night and Claude's one run are asked alike (Codex P2, 2026-10-05).
    assert "if whoami gives `nightly`, schedule it" in href
    # The routine is on the page, not in a fold, for the agent that cannot schedule itself.
    assert "Want it done while you sleep" not in step
    assert step.index("Do my work with Claude") < step.index("New routine") and "<summary>" not in step.split("New routine")[0]
    assert _rpc(client, tok["access_token"], "tools/call", {"name": "whoami"}).status_code == 200
    page = client.get("/?tab=settings&s=ai").text
    plain = [unquote(h.split("'")[0]) for h in page.split("href='https://claude.ai/new?q=")[1:]]
    assert plain and all("every day at" not in h for h in plain)


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")


def test_the_follow_waits_until_after_the_first_run(client, app_engine, monkeypatch):
    """G1 (2026-10-22): Meet Finn no longer asks for the Instagram handle, nor for the agent's name. Continue
    passes with no handle, keeps Skip, and the first-run page offers the follow, the calendar and the name,
    folded, once the run is on its way. The gate itself is unchanged: it runs at Ari's upload (decision
    2026-10-03), and the handle is a Settings field."""
    from studybuddy_server import follow
    from tests.server.test_connector import _connect
    monkeypatch.setattr(follow, "STUDYBUDDY", "app.studybuddy.example")
    _sign_in(client)
    _link(client, answer=False)
    page = client.get("/onboarding").text
    assert "name=instagram" not in page and "name=agent_name" not in page
    # No questions step on the page (decision 2026-11-26); the route still saves for a page already open.
    assert "I usually study" not in page
    r = client.post("/onboarding/questions", data={"window": "morning", "csrf": _csrf(client)})
    assert r.status_code == 303 and r.headers["location"] == "/onboarding"
    with student_scope(app_engine, _sid(client, app_engine)) as c:
        row = c.execute(text("SELECT instagram, agent_name, run_hour, goal FROM preferences")).one()
    assert row.instagram is None and row.agent_name is None and row.goal == "improve"
    assert row.run_hour == 1, "Mornings: the night's hour from the study time"
    _connect(client)
    step = client.get("/onboarding").text
    later = step[step.index("<summary>After your first run</summary>"):]
    assert "href='https://www.instagram.com/app.studybuddy.example/'" in later and "calendar" in later and "Call your agent" in later
    assert step.index("Do my work with") < step.index("After your first run")


def test_the_nights_hour_is_set_once_from_the_study_time(client, app_engine):
    """G1 (2026-10-22): the first answer to Meet Finn sets the night's hour; a later answer (Replay setup)
    or Settings is never overwritten by it."""
    _sign_in(client)
    _link(client, answer=False)
    client.post("/onboarding/questions", data={"window": "afternoon", "csrf": _csrf(client)})
    sid = _sid(client, app_engine)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT run_hour FROM preferences")).scalar() == 2
        c.execute(text("UPDATE preferences SET run_hour = 5"))
    client.post("/onboarding/questions", data={"window": "morning", "csrf": _csrf(client)})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT run_hour, study_window FROM preferences")).one() == (5, "morning")


def test_the_funnel_keeps_each_step_once_with_a_count(client, app_engine):
    """G1 (2026-10-22, migration 0135): a row per (step, action), its first and latest time and a count, so
    the clicks and the time to the first artifact can be measured; a reload bumps the count, not the rows."""
    from studybuddy_server import funnel
    _sign_in(client)
    client.get("/onboarding")
    client.get("/onboarding")
    _link(client)
    client.get("/onboarding")
    ev = funnel.events(app_engine, _sid(client, app_engine))
    assert ev[("canvas", "view")][2] == 2 and ev[("canvas", "done")][2] == 1
    assert ev[("questions", "skip")][2] == 1 and ev[("agent", "view")][2] == 1
    assert ev[("canvas", "view")][0] <= ev[("canvas", "done")][0]
    with pytest.raises(ValueError):
        funnel.record(app_engine, _sid(client, app_engine), "nope", "view")


def test_the_agent_step_is_done_at_the_agents_first_call(client, app_engine):
    """The agent step has no form (G1): its `done` is the connector's first
    call, emitted once from the one first-call hook (app.on_agent_connected),
    off the path so it is `agent` and not `claude`."""
    import time
    from studybuddy_server import funnel
    from tests.server.test_connector import _connect, _tool
    _sign_in(client)
    _link(client)                                   # canvas done, questions skipped
    sid = _sid(client, app_engine)
    assert ("agent", "done") not in funnel.events(app_engine, sid)
    _, tok = _connect(client)
    _tool(client, tok["access_token"], "whoami")    # the agent's first call
    for _ in range(100):                             # the done is recorded on the kickoff's daemon thread
        ev = funnel.events(app_engine, sid)
        if ("agent", "done") in ev:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("the agent step's done was not emitted at the first call")
    assert ev[("agent", "done")][2] == 1 and ("claude", "done") not in ev
    # A second call does not re-count: the hook fires once, for the first call only.
    _tool(client, tok["access_token"], "whoami")
    time.sleep(0.2)
    assert funnel.events(app_engine, sid)[("agent", "done")][2] == 1


def test_the_claude_step_is_done_at_the_first_call_on_the_agent_path(client, app_engine):
    """On the agent path the agent step is `claude` (Add StudyBuddy to your chat
    app); the same first call records it, under that step's name."""
    import time
    from studybuddy_server import funnel
    from tests.server.test_connector import _connect, _tool
    _sign_in(client)
    _link(client)
    sid = _sid(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE preferences SET agent_path = true WHERE student_id = :s"), {"s": sid})
    _, tok = _connect(client)
    _tool(client, tok["access_token"], "whoami")
    for _ in range(100):
        ev = funnel.events(app_engine, sid)
        if ("claude", "done") in ev:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("the claude step's done was not emitted at the first call on the agent path")
    assert ev[("claude", "done")][2] == 1 and ("agent", "done") not in ev


def test_a_phone_or_tablet_is_told_a_computer_is_easier_and_what_it_can_do_there():
    """Walked on Ari's iPhone 2026-10-14: Claude adds StudyBuddy in Safari at claude.ai, the same form as on a
    computer; ChatGPT's mobile site has no Add custom MCP server, and OpenAI says custom MCP servers are
    web only (help.openai.com, read 2026-10-14). On a touch screen the signup page and the Add StudyBuddy step
    recommend a computer, Claude's steps say where on a phone, and ChatGPT's say it needs a computer."""
    from pathlib import Path
    from studybuddy_server import onboarding
    from studybuddy_server.onboarding import Setup, claude_block
    v = Setup(email="a@y.edu", state="active", base_url="https://x", hidden="", canvas_user_id=1, canvas_origin=None)
    step = claude_block(v)[2]
    # The signup page is the sign-in alone (Ari, 2026-11-24); the phone note is on the chat step.
    assert onboarding.ON_A_PHONE not in onboarding.signup("https://x")
    assert f"<p class='note ontouch'>{onboarding.ON_A_PHONE}</p>" in step
    assert step.index(onboarding.ON_A_PHONE) < step.index("<a class='btn")
    assert "We recommend" in onboarding.ON_A_PHONE and "Claude or ChatGPT in your browser" in onboarding.ON_A_PHONE
    claude = step[step.index("data-agent=claude"):]                     # the menu's order: Muse, ChatGPT, Claude
    gpt = step[step.index("data-agent=chatgpt"):step.index("data-agent=claude")]
    # One phone note for both, above the menu (Ari, 2026-11-24: no per-chat phone lines): in the browser, not the app.
    assert "<p class=ontouch>" not in claude and "<p class=ontouch>" not in gpt
    assert "still in beta" not in claude and "Once it is added" not in claude and "Once it is added" not in gpt
    assert "turn on <b>Developer mode</b>" in gpt   # one line, for an account that lacks the item (Ari, 2026-11-27)
    # The detection is a guess (Codex, 2026-10-14), so a touch screen still has the steps that work.
    assert "<b>Add custom MCP server</b>" in gpt and "then <b>Add</b>, then <b>Connect</b>." in claude
    css = (Path(onboarding.__file__).parent / "static" / "studybuddy.css").read_text()
    assert ".setup .ontouch{display:none}" in css
    assert ("@media (hover:none) and (pointer:coarse){.setup .ontouch{display:block}"
            ".setup .oncomputer{display:none}}") in css
    assert "onphone" not in css and "ontablet" not in css and "onphone" not in step and "ontablet" not in step


def test_a_finished_step_keeps_no_form(client, app_engine):
    """Train 12 review: a done step's Skip and Continue still posted, so a finished step could be posted again."""
    _sign_in(client)
    _link(client, answer=False)                     # canvas done; no questions step (decision 2026-11-26)
    page = client.get("/onboarding").text
    assert "<li class='step now' id=step4>" in page and "/onboarding/questions" not in page


def test_the_agent_step_is_done_even_when_the_first_run_cannot_be_asked_for(client, app_engine, monkeypatch):
    """Train 12 review: the funnel's write came after the kickoff, so the activations that broke went uncounted."""
    import time
    from studybuddy_server import funnel, jobs
    from tests.server.test_connector import _connect, _tool

    def boom(engine, sid):
        raise RuntimeError("the queue blinked")
    _sign_in(client)
    _link(client)
    sid = _sid(client, app_engine)
    _, tok = _connect(client)
    monkeypatch.setattr(jobs, "request_now", boom)
    _tool(client, tok["access_token"], "whoami")
    for _ in range(100):
        if ("agent", "done") in funnel.events(app_engine, sid):
            return
        time.sleep(0.05)
    raise AssertionError("the agent step's done was lost with the kickoff")


def test_the_add_studybuddy_buttons_come_after_their_clip_and_steps():
    """Ari, 2026-11-24: the clip on top, then one short line per step with its button under it."""
    from studybuddy_server.onboarding import Setup, claude_block
    v = Setup(email="a@y.edu", state="active", base_url="https://x", hidden="", canvas_user_id=1, canvas_origin=None)
    step = claude_block(v)[2]
    claude = step[step.index("data-agent=claude"):]
    gpt = step[step.index("data-agent=chatgpt"):step.index("data-agent=claude")]
    assert claude.index("<video") < claude.index("then <b>Connect</b>.") < claude.index("Add StudyBuddy to Claude</a>")
    assert claude.index("Add StudyBuddy to Claude</a>") < claude.index("Press the button, then Enter.") < claude.index(">Open Claude</a>")
    assert gpt.index("<video") < gpt.index("then <b>Connect</b>.") < gpt.index("Copy StudyBuddy's address and open ChatGPT</a>")
    assert gpt.index("open ChatGPT</a>") < gpt.index("Press the button, then Enter.") < gpt.index(">Open ChatGPT</a>")
    for block in (claude, gpt):
        assert block.count("<li>") == 2 and "<code>" not in block and "<details" not in block

def test_the_chatgpt_step_answers_each_field_of_chatgpts_form():
    """Ari, 2026-11-27: a student who picks ChatGPT sees ChatGPT's Add custom MCP server form field by field, each with
    its answer, and a copy button for what is typed. Labels as read on Ari's account that day: Name, Description
    (optional), Connection (Server URL), Authentication (OAuth), I understand and want to continue, Create as a
    plugin. Developer mode is named for an account that lacks the item (a friend's needed it, 2026-10-14)."""
    from studybuddy_server.onboarding import Setup, claude_block
    v = Setup(email="a@y.edu", state="active", base_url="https://x", hidden="", canvas_user_id=1, canvas_origin=None)
    step = claude_block(v)[2]
    gpt = step[step.index("data-agent=chatgpt"):step.index("data-agent=claude")]
    rows = gpt[gpt.index("<dl class=gptform>"):gpt.index("</dl>")]
    for label, answer in (("Name", "<b>StudyBuddy</b>"), ("Description", "Leave it empty"),
                          ("Connection", "<b>https://x/mcp</b>"), ("Authentication", "Leave it on <b>OAuth</b>"),
                          ("I understand and want to continue", "Tick it")):
        assert f"<dt>{label}</dt><dd>" in rows and answer in rows[rows.index(f"<dt>{label}</dt>"):], label
    assert "<button type=button class=ask data-copies='StudyBuddy' aria-label='Copy the name'>Copy</button>" in rows
    assert "<button type=button class=ask data-copies='https://x/mcp' aria-label='Copy the address'>Copy</button>" in rows
    assert "Keep <b>Server URL</b>" in rows
    assert gpt.index("</dl>") < gpt.index("press <b>Create as a plugin</b>, then <b>Connect</b>")
    assert "turn on <b>Developer mode</b>" in gpt
