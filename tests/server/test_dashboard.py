"""The dashboard behind sign-in: every tab renders from the database, the
Due tab links drafts, settings persist on the account, downloads are
scoped, and the weekend review points at the week's quizzes by course."""
import base64
import json
import re
import os
import uuid
from datetime import date, datetime, timedelta, timezone

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from studybuddy_server import auth, crypto, dashboard
from studybuddy_server.app import Deps, create_app
from studybuddy_server.canvas_link import link_canvas
from studybuddy_server.db import student_scope
from studybuddy_server.settings import ServerSettings

EXTRACT = {
    "course_name": "Physics I (PHY 1021)", "components": [{"name": "Final", "weight_pct": 70}],
    "key_dates": [{"title": "Final", "kind": "final", "date": "2026-12-15", "confidence": 0.9}],
    "meeting_times": [{"days": ["MO", "WE"], "start": "10:00", "end": "11:15", "room": "Furst 401"}],
    "term_start": "2026-08-26", "term_end": "2026-12-18",
}
NOW = datetime(2026, 9, 14, 8, 30)     # a Monday


def _only(page: str, tab: str) -> str:
    """The sections of one tab out of the whole document."""
    return "".join(re.findall(r"<section[^>]*data-page=%s[^>]*>.*?</section>" % tab, page, re.S))


def _settings(url):
    raw = "k1:" + base64.b64encode(os.urandom(32)).decode()
    return ServerSettings(database_url=url, base_url="http://testserver", google_client_id="c",
                          google_client_secret="s", master_keys=crypto.MasterKeys.from_env(raw),
                          csrf_secret="csrf-secret", secure_cookies=False)


@pytest.fixture
def client(app_engine, migrated_db):
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "d@y.edu", "Dee"),
                prove=lambda o, t: "4242")
    return TestClient(create_app(deps), follow_redirects=False)


def _sign_in(client):
    client.get("/auth/google")
    client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}")
    return auth.resolve(client.app.state._deps_engine, client.cookies.get(auth.COOKIE)) if False else None


def _csrf(client):
    return auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))


def _past_setup(app_engine, sid) -> None:
    """Setup done: the goal answered, the calendar page skipped, and the
    agent's first call recorded, so home is the dashboard, not the wizard
    (decision 2026-10-01). No feed and no grant, so Today is as it was."""
    from studybuddy_server import milestones
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO preferences (student_id, goal, calendar_skipped) VALUES (:s, 'maintain', true) "
                       "ON CONFLICT (student_id) DO UPDATE SET goal = 'maintain', calendar_skipped = true"), {"s": sid})
    milestones.record(app_engine, sid, "agent_connected")


def _seed(owner_engine, app_engine, client) -> uuid.UUID:
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    settings = _settings("x")
    link_canvas(app_engine, settings.master_keys, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    _past_setup(app_engine, sid)
    cid = 950000 + uuid.uuid4().int % 900_000_000     # wide: many seeds share one cluster
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'PHY-1021-261', 'Physics I (PHY 1021)') RETURNING id"),
                           {"u": uni, "c": cid}).scalar_one()
        xid = c.execute(text("INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by, flags) "
                             "VALUES (:c, :h, :p, 't', '[\"meeting time MO/WE has no room\"]') RETURNING id"),
                        {"c": course, "h": uuid.uuid4().hex, "p": json.dumps(EXTRACT)}).scalar_one()
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"), {"x": xid, "c": course})
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'courses', :c, :c, :p)"),
                  {"s": sid, "c": cid, "p": json.dumps({"id": cid, "enrollments": [{"computed_current_score": 91.5}]})})
        a = {"id": 5, "name": "Problem set 2", "due_at": "2026-09-16T03:59:00Z",
             "html_url": "https://yu.instructure.com/courses/1/assignments/5"}
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'assignments', 5, :c, :p)"), {"s": sid, "c": cid, "p": json.dumps(a)})
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'homework', :c, 'h', 'PHY-1021: Problem set 2', :b, 'done') RETURNING id"),
                         {"s": sid, "c": course, "b": json.dumps({"canvas_url": a["html_url"]})}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'doc', 1, 'x', '# Draft', '{}')"), {"s": sid, "i": item})
        note = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'notes', :c, 'n', 'PHY-1021: Chapter 2', '{}', 'done') RETURNING id"),
                         {"s": sid, "c": course}).scalar_one()
        # Written 03:00 Wednesday in New York. The offset is spelled out: a bare
        # timestamp is read in the test cluster's zone, which initdb takes from TZ,
        # so under UTC the chapter was dated Tuesday.
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'y', '# Ch 2\n\n## NOTES\n\nForce equals **mass** times acceleration.\n\nMore.\n\n## QUIZ\n', :m, '2026-09-16 03:00-04')"),
                  {"s": sid, "i": note, "m": json.dumps({"chapter": "Chapter 2",
                                                         "quiz": [{"question": "What is F?", "answer": "ma"}]})})
        c.execute(text("INSERT INTO runs (student_id, kind, finished_at, status) VALUES (:s, 'nightly', now(), 'ok')"),
                  {"s": sid})
    return sid


def test_now_due_classes_status_render(owner_engine, app_engine, client, monkeypatch):
    sid = _seed(owner_engine, app_engine, client)
    view = dashboard.load(app_engine, sid, NOW)
    now = dashboard.render(view, NOW, "now", "c")
    assert "Next" in now and "10:00–11:15" in now and "Physics I" in now and "401" in now
    # No agent has ever connected on the seed and nothing is staged for one: no banner asks
    # (2026-09-16); the ask comes with the count once work is waiting, and never says a task broke.
    assert "No nightly run yet" not in now and "waiting for your agent" not in now and "No run from Finn" not in now
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                       "VALUES (:s, 'homework', 'h-ask', 'Problem set 1', '{}')"), {"s": sid})
    now = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    assert "1 item waiting for your agent" in now and "No run from Finn" not in now
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO oauth_clients (client_id, redirect_uris) VALUES ('cli-t', '[]') ON CONFLICT DO NOTHING"))
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at) "
                       "VALUES ('tok-t', :s, 'cli-t', 'refresh', gen_random_uuid(), now() + interval '30 days')"), {"s": sid})
    view = dashboard.load(app_engine, sid, NOW)
    now = dashboard.render(view, NOW, "now", "c")
    # 2026-09-17: two trial students sat here for days. The old line said "No
    # run from your agent in three nights" and nothing else; it now says what
    # is waiting, that the agent has never run, and what to do, by agent; since
    # 2026-10-03 in the agent's own card, beside the button (Ari).
    assert "<h2>1 item waiting</h2>" in now and "<p class=twarn>Finn has not finished a run yet." in now and "No agent connected" not in now
    assert "class='note alarm'>1 item waiting" not in now, "the card says it, not a banner pointing at it"
    # The fix is for the agent that is connected, not the one the preference
    # names: both trial students connected Claude and never touched the
    # preference, which defaults to Claude since Muse's retirement (2026-10-03).
    assert "href='https://claude.ai/new?q=" in now and ">Run Finn now</a>" in now, "this client registered with no name: the preference's agent"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE oauth_clients SET client_name = 'Claude' WHERE client_id = 'cli-t'"))
    now = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    assert "href='https://claude.ai/new?q=" in now and ">Run Finn now</a>" in now and ">Run Finn now</button>" not in now
    assert "Opens Claude with the ask filled in. You press Send." in now and "Do my work" not in _on_today(now)
    assert "href='/onboarding#step4'>Schedule it nightly</a>" in now
    with owner_engine.begin() as c:
        c.execute(text("UPDATE oauth_clients SET client_name = 'ChatGPT' WHERE client_id = 'cli-t'"))
    now = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    assert "href='https://chatgpt.com/?q=" in now and "Opens ChatGPT with the ask filled in. You press Send." in now
    # A client still named Muse (retired 2026-10-03) is no agent of StudyBuddy's: the preference decides.
    with owner_engine.begin() as c:
        c.execute(text("UPDATE oauth_clients SET client_name = 'Muse' WHERE client_id = 'cli-t'"))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO preferences (student_id, agent) VALUES (:s, 'claude') "
                       "ON CONFLICT (student_id) DO UPDATE SET agent = 'claude'"), {"s": sid})
    now = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    assert "href='https://claude.ai/new?q=" in now and "<form class=chat data-agent=claude>" in now
    assert "Muse" not in _on_today(now)
    # The agent's own run, named for the client that made it (decision
    # 2026-09-16, step 1): the heading note says who ran and when, campus time.
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status, changes) VALUES "
                       "(:s, 'connector', '2026-09-14 05:58+00', '2026-09-14 06:04+00', 'ok', :ch)"),
                  {"s": sid, "ch": json.dumps({"summary": "wrote 2", "completed": ["a", "b"], "skipped": {},
                                               "client": {"id": "cli-t", "name": "Claude"}})})
    now = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    # Ari, 2026-09-29: Agent work left Today; what the agent ran is not the student's to act on.
    assert "Agent work" not in now and "Claude ran at" not in now and "'>edit</a>" not in _only(now, "now")
    # The panel under Today: the next class is Physics, whose newest notes open with the takeaway.
    # Decision 2026-09-29: the band is the next thing on the day. Problem set 2 (Tuesday 23:59)
    # comes before Wednesday's class, so it leads, and a deadline carries no summary.
    band = now[now.index("<section class='wide tlead"):now.index("</section>", now.index("<section class='wide tlead"))]
    assert "<div class='tcard tnext next-due'><p class=tk>Due" in band and "</p><h2>Problem set 2</h2><p class=tsub>" in band
    assert "Last time" not in band and "tlast" not in band
    # No Week tab (2026-09-14): Today's schedule links to Google Calendar instead.
    assert "for=pg-week" not in now and "data-page=week" not in now
    assert "<h2>Your day</h2><span>" in now and "<a href='https://calendar.google.com/calendar/r/week'" in now
    due = dashboard.render(view, NOW, "due", "c")
    # due 2026-09-16T03:59Z is 23:59 on the 15th in New York: tomorrow, from Monday the 14th
    assert "tomorrow" in due and "soon due-near" in due
    # Three links, no more: the Doc when one exists, the Canvas page, and the student's agent (Claude here).
    only_due = _only(due, "classes").split("<div class='list f-lectures'>")[0]
    assert "draft ready (doc)" not in only_due and ".docx'>DOCX" not in only_due and "/edit'>edit" not in only_due
    assert "https://claude.ai/new?q=Using%20the%20StudyBuddy" in only_due and "aria-label='Start with Claude'>Claude</a>" in only_due
    assert "class=ask" not in only_due
    assert "id=clf-assignments class=foldin checked" in due and "id=cl-1 class=railin" in due and "Draft ready" in due
    # The head is the tabs alone (Ari, 2026-09-30): no title or count in sight, the heading kept for a
    # screen reader; the week's count is the rail's. No line of where things stand, here or on a class's page.
    assert "<div class=ahead><h2>Assignments</h2></div><div class='grp soon'>" in due and "asf-" not in due   # no filter either
    assert "class='hi fl" not in due and "1 open." not in due
    rail = due[due.index("<nav class=rail"):due.index("</nav>")]
    assert "<span class=cfull>Assignments</span><b class=badge aria-label='1 due this week'>1</b></label>" in rail
    # Then the list in two groups; the class filter reaches into them and hides an empty one.
    assert "<div class='grp soon'><h2 class=grph>Next 7 days<span>1</span></h2>" in due and "grp later" not in due
    css = __import__("pathlib").Path("src/studybuddy_server/static/studybuddy.css").read_text()
    assert "#cl-1:checked~.cols #cl .row:not(.k1),#cl-1:checked~.cols #cl .wk:not(.k1),#cl-1:checked~.cols #cl .grp:not(:has(.k1)){display:none}" in css
    # The section is named for its tab, or the radio that shows the tab hides it (live, 2026-09-13).
    assert "<section data-page=classes>" in due and "data-page=due" not in due and "data-page=work" not in due
    assert "on Canvas" in due and "Problem set 2" in due
    # The preference picks the agent: a Claude chat or a ChatGPT chat.
    for agent, mark in (("claude", "https://claude.ai/new?q=Using%20the%20StudyBuddy"), ("chatgpt", "https://chatgpt.com/?q=Using%20the%20StudyBuddy")):
        dashboard.save_settings(app_engine, sid, {"theme": "system", "study_window": "morning", "agent": agent})
        page = _only(dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "due", "c"), "classes")
        assert mark in page and f"aria-label='Start with {dashboard.AGENTS[agent]}'>{dashboard.AGENTS[agent]}</a>" in page and "class=ask" not in page
    # The ask box (decision 2026-09-16, ask the agent from every page): a button
    # in the nav named for the chosen agent opens a popover after the nav with
    # the form the script hands to that agent; Today no longer carries a box,
    # and nothing is sent from StudyBuddy. ChatGPT was the last preference saved above.
    for tab in ("now", "due"):
        page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, tab, "c")
        assert "<button type=button class='pgbtn askbtn' aria-controls=askbox aria-expanded=false>" in page
        assert "aria-expanded=false><svg class='finn' viewBox=" in page, "Finn on its own Ask button (2026-10-14)"
        # Named for the student's agent, Finn until they name it (Ari, 2026-10-03), wherever it runs.
        assert "<span>Ask Finn</span></button><input type=checkbox id=menu" in page      # after .tabs, before the menu
        assert ("</nav><div class=askbox id=askbox hidden><form class=chat data-agent=chatgpt>"
                "<input type=text name=q autocomplete=off placeholder='Ask Finn about your week") in page
        assert "<button type=submit>Ask Finn</button></form><template id=finnsvg>" in page and "Ask ChatGPT" not in page
        assert "class=chat" not in _only(page, tab)
    # Before any agent holds a grant the box is a line to the setup step, not a form.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE connector_tokens SET revoked = true WHERE student_id = :s"), {"s": sid})
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    assert "class=chat" not in page and "<a href='/onboarding#step4'>Connect ChatGPT</a>." in page
    assert "<div class=askbox id=askbox hidden><p class=note>" in page and "askbtn" in page
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE connector_tokens SET revoked = false WHERE student_id = :s"), {"s": sid})
    dashboard.save_settings(app_engine, sid, {"theme": "system", "study_window": "morning", "agent": "muse"})
    settings_page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "settings", "c")
    # Muse, ChatGPT and Claude, as setup offers them, and a Muse save stays Muse (decision 2026-11-22; it had
    # saved as Claude since Muse's 2026-10-03 retirement).
    assert ("<select name=agent form=prefs><option value='claude'>Claude</option><option value='chatgpt'>"
            "ChatGPT</option><option value='muse' selected>Muse</option>") in settings_page
    assert "</select></label><p class='dim agentnote'>Claude and ChatGPT open with your question typed in.</p>" in settings_page
    review = dashboard.render(view, NOW, "review", "c")
    # This week's chapter with its quiz behind a control in the Quizzes folder, and the rail.
    # The questions come when it opens (audit 2026-10-04), so they are not in the page.
    assert "This week" in review and "Show quiz · 1" in review and "What is F?" not in review
    assert re.search(r"<div class=qs data-src='/chapter/[0-9a-f-]{36}/quiz'>", review)
    # Decision 2026-09-29: an old ?tab=review opens the class page on Flashcards. Across every
    # class there is only Assignments (Ari, 2026-09-29), so the first class opens, marked.
    assert "id=clf-cards class=foldin checked" in review and "Weekend review" not in review
    assert "id=pg-classes class=pgin checked" in review and "id=cl-1 class=railin checked" in review
    assert "data-rail='clf-assignments cl-1' aria-current=page" in review and "id=cl-all class=railin>" in review
    due = dashboard.render(view, NOW, "due", "c")
    assert "id=cl-all class=railin checked" in due and "data-rail='clf-assignments cl-all' aria-current=page" in due
    assert "<label class='pgbtn rcl kall' for=pg-classes data-rail='clf-assignments cl-all' aria-current=page>" + dashboard.DUE_ICON in due
    # The nav is a rail: the brand, the five sections in their .tabs box (the phone's bottom bar), and
    # Settings last in the menu behind the three-line button, pinned to the rail's foot on a desktop
    # and dropped from the top right on a phone (2026-09-16; the gear alone read as a sun).
    assert review.index("class=pgin") < review.index("<nav class=rail")   # `~` only sees later siblings
    rail = re.search(r"<nav class=rail aria-label=Sections>(.*?)</nav>", review, re.S).group(1)
    assert rail.startswith("<a class=brand href='/'>StudyBuddy</a><div class=tabs>")
    nav = re.search(r"<div class=tabs>(.*?)</div>", rail, re.S).group(1)
    # Status is shelved (Ari, 2026-09-29): not on the rail until it works.
    assert "for=pg-classes" in nav and "for=pg-status" not in nav and "for=pg-settings" not in nav and "for=pg-week" not in nav
    assert "for=pg-due" not in nav and "for=pg-review" not in nav      # decision 2026-09-29: the classes hold them
    assert "askbtn" not in nav       # the ask button is off the phone's bottom bar (2026-09-16): beside the menu button
    assert re.search(r"</div><button type=button class='pgbtn askbtn' aria-controls=askbox aria-expanded=false>.*?</button>"
                     r"<input type=checkbox id=menu class='menuin openin'><label class=menubtn for=menu aria-label=Menu></label>"
                     r"<div class=menu><label class='pgbtn saybtn' for=say><svg class=tico.*?</svg><span>Feedback</span></label>"
                     # Connections is in the phone's menu: the bottom bar holds five (decision 2026-11-03).
                     r"<label class=pgbtn for=pg-connections><svg class=tico.*?</svg><span>Connections</span>(<b class=badge[^>]*>\d+</b>)?</label>"
                     r"<label class=pgbtn for=pg-tips><svg class=tico.*?</svg><span>Tips</span></label>"
                     r"<label class=pgbtn for=pg-settings><svg class=tico.*?</svg><span>Settings</span></label></div>$", rail, re.S)
    classes = dashboard.render(view, NOW, "classes", "c")
    # Classes is the notes library, not the syllabus: the chapter, its week, the excerpt and the links.
    assert "Chapter 2" in classes and "Force equals mass times acceleration" in classes
    # Redesign 2026-09-25: the chapters under their week's heading, the row dated by the day it was written.
    assert "<h2 class=grph>This week<span>" in classes and "Read notes" in classes
    assert ".docx'>DOCX" not in _only(classes, "classes") and ".pdf'>PDF" not in _only(classes, "classes")   # three links only
    assert "id=clf-lectures class=foldin checked" in classes and "<span class='ph k1'>Physics I</span>" in classes
    # The notes read in place (fetched when opened), the order control and the course's own document.
    only = _only(classes, "classes")
    assert "<details class=rdr>" in only and "data-src='/chapter/" in only
    assert "Force equals <strong>mass</strong>" not in only     # the page carries the library, not every chapter
    with student_scope(app_engine, sid) as c:
        note_id = c.execute(text("SELECT id FROM submissions WHERE kind = 'notes'")).scalar_one()
    body = client.get(f"/chapter/{note_id}").text
    assert "Force equals <strong>mass</strong> times acceleration." in body and "<h1" not in body
    assert "Self-test · 1 question(s)" in body and "What is F?" in body and "<div class=qa><span class=qal>Answer</span>ma</div>" in body
    assert "id=cl-sort class=sortin" in classes and "class=sortbtn" in only
    assert "coursedoc" not in only      # the course row waits for its Doc
    assert "No AI on graded work." not in _only(classes, "classes") and "has no room" not in classes
    # A mirrored note or draft links its Google Doc first (the artifact's "Doc").
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET meta = meta || '{\"doc_url\": \"https://docs.google.com/document/d/abc/edit\"}'"))
    view = dashboard.load(app_engine, sid, NOW)
    assert "docs.google.com/document/d/abc/edit' target=_blank rel='noopener noreferrer'>Doc</a><details class=rdr>" in dashboard.render(view, NOW, "classes", "c")
    # Links are buttons, side by side with no dots between (Ari, 2026-09-29).
    due_page = dashboard.render(view, NOW, "due", "c")
    assert "Doc</a><a href='https://yu.instructure.com/courses/1/assignments/5' target=_blank rel='noopener noreferrer'>on Canvas</a><a href='https://claude.ai/new?q=" in due_page
    # One line per deadline (decision 2026-09-30, Assignments as a dated list): the title, its class,
    # due time and points under it, then the draft's state in its own column.
    assert re.search(r"<span class='cname title'>[^<]+</span><span class=meta><span class=who>[^<]+</span><span class=tag>23:59</span>", due_page)
    assert re.search(r"<span class='state st-ready' title='Finn wrote a draft[^']*'><svg[^>]*>.*?</svg>Draft ready</span>", due_page)
    # No filter over the list (Ari, 2026-09-30): each row says its own state. The class's tabs are a pill bar.
    assert "asf-" not in due_page and "class=abar" not in due_page
    assert "<div class=ftabs><label class=folder for='clf-assignments'>" in due_page
    # On a phone the bar is a dropdown that names the open tab (Ari, 2026-09-30): a checkbox the stylesheet reads.
    assert "<div class=folders><input type=checkbox id=fmenu class=openin><label class=fcur for=fmenu><span class='fn fn-assignments'>Assignments" in due_page
    css = Path("src/studybuddy_server/static/studybuddy.css").read_text()
    assert "#fmenu:checked~.ftabs{display:flex}" in css and "#clf-exams:checked~.cols .fcur .fn-exams{display:inline}" in css
    # Status is shelved (2026-09-29): the page is kept and tested, just not rendered.
    status = dashboard._tab_status(view)
    assert "91.5%" in status
    # Redesign 2026-09-25: the letter large with the score under it, and a bar from 50%
    # to 100% marking only the thresholds the scale already has; nothing forecast.
    assert "<span>91.5%</span></div><div class='gbar none' aria-hidden=true><span class='fill e43'></span>" in status
    assert "<span class='tk at t41'></span><span class='tk t44'>A</span>" in status     # A- from 90, A from 93
    # School mail on Today: empty says how to get it; a report shows the agent's lines and hands the action back.
    # The mail card left Today (Ari, 2026-09-29); _mail is checked on its own until the Inbox takes its place.
    card = dashboard._mail(dashboard.load(app_engine, sid, NOW), "c", NOW)
    assert "Connect Gmail" in card and "with your school account" in card and "Connect Gmail" not in _only(now, "now")
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO mail_reports (student_id, message_key, sender, subject, received_at, category, summary, action, link) "
                       "VALUES (:s, 'm1', 'Wilf Registrar <r@yu.edu>', 'Room change for PHY 1021', now() - interval '3 hours', 'schedule', "
                       "'Physics moves to Belfer B430.', 'Update my calendar for the Physics room change.', 'https://mail.google.com/x'), "
                       "(:s, 'm2', 'Careers <c@yu.edu>', 'Meet and greet', now() - interval '1 day', 'other', 'An event.', NULL, NULL)"), {"s": sid})
    mail = dashboard._mail(dashboard.load(app_engine, sid, NOW), "c", NOW)
    assert "<h2>Inbox</h2><span>Finn's report · 1 to read</span>" in mail
    # The section is a fold, closed until opened: the header is the summary line (Ari, 2026-09-17: it cluttered Today).
    assert "<section data-page=now id=mail><details class=mfold><summary><div class=shead><h2>Inbox</h2>" in mail
    assert "</summary><div class=rows>" in mail and "<details class=mfold open>" not in mail
    assert "<span class=who title='Wilf Registrar &lt;r@yu.edu&gt;'>Wilf Registrar" in mail and "<b>Room change for PHY 1021</b>" in mail
    assert "href='https://mail.google.com/x' target=_blank rel='noopener noreferrer'>Open</a>" in mail
    assert "<button type=button class=ask data-task='Update my calendar for the Physics room change.'>Ask Finn</button>" in mail
    # A name of the student's own is the name on every Ask (Ari, 2026-10-03).
    dashboard.save_settings(app_engine, sid, {"theme": "system", "study_window": "morning", "agent": "claude", "agent_name": "max"})
    view = dashboard.load(app_engine, sid, NOW)
    assert "room change.'>Ask Max</button>" in dashboard._mail(view, "c", NOW)
    assert "<span>Ask Max</span>" in dashboard._ask_button(view) and "<button type=submit>Ask Max</button>" in dashboard._ask(view)
    dashboard.save_settings(app_engine, sid, {"theme": "system", "study_window": "morning", "agent": "claude", "agent_name": ""})
    # The routine rest is folded in the Inbox, not on Today (decision 2026-09-29).
    inbox = _only(dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "inbox", "c"), "inbox")
    assert "<summary>1 other email(s) <span>not about a class</span></summary>" in inbox and "Meet and greet" in inbox and "Meet and greet" not in mail
    # The theme is chosen on Settings alone; the header carries no switch (2026-09-14).
    whole = dashboard.render(view, NOW, "settings", "c")
    assert "class=theme" not in whole and "data-theme-set=" not in whole
    # The theme is a segmented control of three radios, as Claude's settings draw it (2026-09-29).
    assert "<span class=seg role=radiogroup aria-label=Theme>" in whole and "<select name=theme" not in whole
    assert "<input type=radio name=theme value=system form=prefs checked aria-label=System>" in whole
    assert "<input type=radio name=theme value=dark form=prefs aria-label=Dark>" in whole
    assert "<html lang=en data-type=0>" in now


def test_closed_days_and_swaps_shape_the_week(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    # 2026-09-14 is the Fast of Gedaliah in the YU file: no Monday class that day.
    view = dashboard.load(app_engine, sid, NOW)
    assert not [e for e in view.events if not e.all_day and e.start.date() == date(2026, 9, 14)]
    assert [e for e in view.events if not e.all_day and e.start.date() == date(2026, 9, 16)]
    wed = datetime(2026, 9, 16, 8, 0)
    page = dashboard.render(dashboard.load(app_engine, sid, wed), wed, "now", "c")
    assert "Next" in page and "10:00–11:15" in page


def test_the_page_is_served_behind_sign_in(owner_engine, app_engine, client):
    assert "/auth/google" in client.get("/").text     # the marketing page, with its sign-in link
    sid = _seed(owner_engine, app_engine, client)
    # The route reads the real clock, and the seed's deadline is a fixed date
    # the other tests pin with NOW: it passed at midnight on 2026-09-16 and
    # the row left the Due tab. Here it is always three days out.
    from datetime import timedelta, timezone
    due = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = jsonb_set(payload, '{due_at}', to_jsonb(CAST(:d AS text))) "
                       "WHERE student_id = :s AND endpoint = 'assignments' AND canvas_id = 5"), {"d": due, "s": sid})
    r = client.get("/?tab=due")
    assert r.status_code == 200 and "aria-current=page" in r.text and "Problem set 2" in r.text
    assert "id=pg-classes class=pgin checked" in r.text and "id=clf-assignments class=foldin checked" in r.text
    gone = client.get("/?tab=week")          # the tab removed 2026-09-14, and any unknown name: Today, checked
    assert gone.status_code == 200 and "id=pg-now class=pgin checked" in gone.text and gone.text.count("class=pgin checked") == 1
    assert client.get("/?tab=nope").status_code == 200
    # Every tab's footer signs out. /about is not a second marketing page.
    foot = r.text[r.text.index("<footer"):]
    assert "About StudyBuddy" not in foot and "href='/about'" not in foot and "action='/auth/signout'" in foot
    about = client.get("/about")
    assert about.status_code == 301 and about.headers["location"] == "/"


def test_settings_persist_and_change_the_root(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    r = client.post("/settings", data={"csrf": _csrf(client), "theme": "dark", "text_size": "2",
                                       "study_on_shabbat": "1", "study_window": "morning"})
    assert r.status_code == 303
    page = client.get("/?tab=settings").text
    assert "data-theme=dark" in page and "data-type=2" in page and "value='morning' selected" in page
    with student_scope(app_engine, sid) as c:
        p = c.execute(text("SELECT theme, text_size, study_on_shabbat, study_window FROM preferences")).one()
    assert tuple(p) == ("dark", 2, True, "morning")
    # The night's hour, zone and days are the student's (Ari, 2026-09-17); defaults first.
    assert "value='' selected>University" in page and "<option value='2' selected>02:00</option>" in page
    assert "name=day6 value=1 form=prefs checked" in page and "next run 02:00" in page
    r = client.post("/settings", data={"csrf": _csrf(client), "theme": "dark", "run_tz": "America/Chicago", "nights": "1",
                                       "run_hour": "23", "day0": "1", "day1": "1", "day2": "1", "day3": "1", "day4": "1"})
    page = client.get("/?tab=settings").text
    with student_scope(app_engine, sid) as c:
        p = c.execute(text("SELECT run_tz, run_hour, run_days FROM preferences")).one()
    assert tuple(p) == ("America/Chicago", 23, "1111100")
    assert "value='America/Chicago' selected" in page and "<option value='23' selected>23:00</option>" in page
    assert "name=day4 value=1 form=prefs checked" in page and "name=day5 value=1 form=prefs>" in page and "next run 23:00" in page
    r = client.post("/settings", data={"csrf": _csrf(client), "run_tz": "Mars/Olympus", "run_hour": "99", "nights": "1", "day2": "1"})
    with student_scope(app_engine, sid) as c:
        p = c.execute(text("SELECT run_tz, run_hour, run_days FROM preferences")).one()
    assert tuple(p) == (None, 2, "0010000")
    r = client.post("/settings", data={"csrf": _csrf(client), "nights": "1"})        # every box unticked
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT run_days FROM preferences")).scalar_one() == "0000000"
    assert "no night is chosen" in client.get("/?tab=settings").text
    r = client.post("/settings", data={"csrf": _csrf(client), "nights": "1", **{f"day{i}": "1" for i in range(7)}})
    assert client.post("/settings", data={"theme": "dark"}).status_code == 403
    r = client.post("/settings", data={"csrf": _csrf(client), "theme": "neon", "text_size": "99"})
    assert "<html lang=en data-type=" in client.get("/?tab=settings").text    # unknown theme falls to system


def test_downloads_are_scoped_and_carry_the_quiz(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        notes_id, draft_id = c.execute(text(
            "SELECT (SELECT id FROM submissions WHERE kind='notes'), (SELECT id FROM submissions WHERE kind='doc')")).one()
    r = client.get(f"/work/{notes_id}.md")
    assert r.status_code == 200 and "What is F?" in r.text and "## Answers\n\n1. ma" in r.text
    assert "PHY-1021-Chapter-2.md" in r.headers["content-disposition"]
    assert client.get(f"/work/{draft_id}.md").text == "# Draft"
    pdf = client.get(f"/work/{draft_id}.pdf")
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
    assert client.get(f"/work/{draft_id}.docx").content[:2] == b"PK"
    with owner_engine.begin() as c:
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'o@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                              "VALUES (:s, 'homework', 'z', 'theirs', '{}') RETURNING id"), {"s": other}).scalar_one()
        theirs = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                                "VALUES (:s, :i, 'doc', 1, 'q', 'secret') RETURNING id"), {"s": other, "i": item}).scalar_one()
    assert client.get(f"/work/{theirs}.md").status_code == 404


def test_the_weekend_review_lists_the_weeks_quizzes(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    saturday = datetime(2026, 9, 19, 10, 0)
    view = dashboard.load(app_engine, sid, saturday)
    page = dashboard.render(view, saturday, "now", "c")
    # A pointer, not the questions: one row per course, the chapters and a count, a link into Review filtered to it.
    # Ari, 2026-10-03: on a weekend it is the first card on Today, in Next's place.
    weekend = _only(page, "now")
    lead = weekend[weekend.index("<section class='wide tlead'"):].split("</section>")[0]
    assert "<div class='tcard tweek'><p class=tk>Weekend review</p><h2>1 question from this week</h2>" in lead
    assert "tnext" not in lead and "What is F?" not in weekend and weekend.count("Weekend review") == 1
    # The link opens Review on its Quizzes folder and that class (decision 2026-09-17).
    assert "Chapter 2 · 1 question" in lead and "<label class=golab for=pg-classes data-rail='clf-quizzes cl-1'>Review</label>" in lead
    weekday = _only(dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c"), "now")
    assert "Weekend review" not in weekday and "tnext" in weekday
    # A chapter written from the student's recording is named as one, and listed first (Ari, 2026-09-17).
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM work_items WHERE kind='notes'")).scalar_one()
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'notes', :c, 'h-rec', 'PHY-1021: Lecture of 17 September', '{}', 'done') RETURNING id"),
                         {"s": sid, "c": course}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'c-rec', '# x', :m, '2026-09-18 03:00+00')"),
                  {"s": sid, "i": item, "m": json.dumps({"from_lecture": True, "quiz": [{"question": "Q?", "answer": "A"}]})})
    weekend = _only(dashboard.render(dashboard.load(app_engine, sid, saturday), saturday, "now", "c"), "now")
    assert "Lecture of 17 September (from your recording), Chapter 2 · 2 questions" in weekend


def test_banners_for_token_and_expired_account(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE student_secrets SET canvas_expires_on = '2026-09-18' WHERE student_id = :s"), {"s": sid})
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    assert "expires in 4 day(s)" in page
    # The ended prompt (decision 2026-09-30): above the tabs, so every tab shows it, with a button.
    assert page.count("<aside class=ended>") == 1 and page.index("<aside class=ended>") < page.index("<main class=cols>")
    ended = page.split("<aside class=ended>")[1].split("</aside>")[0]
    assert "Your StudyBuddy has ended" in ended and "/earn" not in ended    # no friends to bring (decision 2026-11-21)
    assert "dashboard and downloads stay for 30 days" in ended
    assert "prepared" not in ended                       # the one thing due this week has its draft
    view = dashboard.load(app_engine, sid, NOW)
    view.checkout = "https://buy.stripe.com/test_abc?client_reference_id=x"
    assert ("<a class='btn primary' href='https://buy.stripe.com/test_abc?client_reference_id=x'>Subscribe, $4.99 a month</a>"
            in dashboard.render(view, NOW, "now", "c"))


def test_the_ended_prompt_counts_what_is_due_this_week_with_no_draft(owner_engine, app_engine, client):
    """Decision 2026-09-30: an ended account sees what StudyBuddy is no longer
    doing for it, counted from the deadlines the page already holds."""
    sid = _seed(owner_engine, app_engine, client)
    assert "<aside class=ended>" not in dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
        c.execute(text("DELETE FROM submissions WHERE student_id = :s AND kind = 'doc'"), {"s": sid})
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    assert "1 thing due this week that StudyBuddy has not prepared." in page.split("<aside class=ended>")[1].split("</aside>")[0]


def test_there_is_no_earn_tab_with_billing_off(owner_engine, app_engine, client):
    """Decision 2026-09-30: Earn is the referral link, and with no payment
    link there is no code to share. ?tab=earn lands on Today."""
    _seed(owner_engine, app_engine, client)
    page = client.get("/?tab=earn").text
    assert "pg-earn" not in page and "data-page=earn" not in page and "id=pg-now class=pgin checked" in page


def test_on_a_phone_the_nav_is_a_bottom_bar_of_icons_and_names():
    """Ari, 2026-09-15: the nav belongs at the bottom of a phone screen where
    a thumb is, icons over names. Every tab owns an icon, the bar is fixed to
    the bottom under 700px, and the footer clears its height -- a fixed bar
    over an unpadded page hides the page's last rows."""
    import pathlib
    assert tuple(t for t in dashboard.ICONS if t not in dashboard.SHELVED) == dashboard.TABS   # Status keeps its icon, shelved
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    # The bar is the upright phone's; held sideways (480px tall or less) the rail serves instead.
    phone = "".join(re.findall(r"@media\(max-width:699px\) and \(min-height:481px\)\{(.*?)\n\}", css, re.S))
    assert "@media(max-width:699px) and (min-height:481px){" in css
    bar = re.search(r"\.tabs\{([^}]+)\}", phone).group(1)
    assert "position:fixed" in bar and "bottom:calc(10px + env(safe-area-inset-bottom))" in bar   # floats above the edge
    assert ".menubtn{display:grid}" in phone and ".menuin:checked~.menu{display:flex}" in phone   # Settings behind the three-line button
    # On the dashboard's own footer: the setup pages share .foot and have no
    # bar, and a bare rule left 84px of dead white under "Start StudyBuddy".
    assert ".wrap>.foot{padding-bottom:calc(84px + env(safe-area-inset-bottom))}" in phone
    assert ".tico{display:block" in css                  # the icon is the button's face on every width


def test_a_chat_apps_side_panel_gets_the_rail_not_the_phones_bar():
    """Ari, 2026-10-04, StudyBuddy in ChatGPT: the page beside the chat is about 850px wide, and under 900px
    it wore the phone's floating bar, three-line menu and lone Today heading. The phone's nav is now
    under 700px only; the content keeps its single-column rules up to 900px, and a third card spans its row."""
    import pathlib
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    assert "(max-width:899px) and (min-height:481px)" not in css and "@media(min-width:900px),(max-width:899px)" not in css
    assert ".tlead>.tcard:nth-child(odd of .tcard):last-child{grid-column:1/-1}" in css


def test_on_a_desktop_the_nav_is_a_rail_down_the_left():
    """Ari, 2026-09-16, after Canvas: on a desktop the nav is a rail fixed to
    the left edge of the screen, the brand at its top and Settings pinned at
    its bottom, and the page keeps clear of it with its left padding. The
    rail must stay a sibling of the radios: every highlight rule reaches it
    with `~`, which only sees later siblings, and silently stops otherwise."""
    import pathlib
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    desk = re.search(r"@media\(min-width:700px\),\(max-width:699px\) and \(max-height:480px\)\{(.*?)\n\}", css, re.S).group(1)
    rail = re.search(r"\.rail\{([^}]+)\}", desk).group(1)
    assert "position:fixed" in rail and "left:0" in rail and "top:0" in rail and "bottom:0" in rail
    assert ".rail>.menu{margin-top:auto" in desk
    # Centred in the space right of the rail: the left margin is the rail or half the slack past 1440px.
    assert ".wrap{max-width:1440px;margin-left:max(calc(var(--railw) + env(safe-area-inset-left)),calc((100vw + var(--railw) + env(safe-area-inset-left) - 1440px) / 2));margin-right:0" in desk
    assert "overflow-y:auto" in rail                     # a short screen scrolls the rail, never loses Settings
    assert "#pg-now:checked~.rail [for=pg-now]" in css and "~.top [for=" not in css
    # The setup pages share .top and the stylesheet: their header keeps its own layout.
    assert ".top .lhs{display:contents}" in css and ".wrap>.top{display:none}" in css and "{.top{display:none}" not in css


def test_the_hosted_viewport_opts_into_the_safe_area(owner_engine, app_engine, client):
    """env(safe-area-inset-*) is ZERO without viewport-fit=cover, so the bar's
    inset padding did nothing on an iPhone -- the local build learned this in
    tests/test_dashboard.py::test_the_viewport_opts_into_the_safe_area."""
    sid = _seed(owner_engine, app_engine, client)
    assert "viewport-fit=cover" in dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")


def test_the_lectures_of_the_week_are_one_document_per_course(owner_engine, app_engine, client):
    """The week's notes for a class, gathered into one document that stays
    after the weekend: listed on Now and on the review page, downloadable
    like any draft."""
    sid = _seed(owner_engine, app_engine, client)
    with owner_engine.begin() as c:
        note = c.execute(text("SELECT id, course_id FROM work_items WHERE student_id = :s AND kind = 'notes'"),
                         {"s": sid}).one()
        other = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                               "VALUES (:s, 'notes', :c, 'n3', 'PHY-1021: Chapter 3', '{}', 'done') RETURNING id"),
                          {"s": sid, "c": note.course_id}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'z', '# Ch 3\n\nMomentum.', :m, '2026-09-18 03:00-04')"),
                  {"s": sid, "i": other, "m": json.dumps({"chapter": "Chapter 3", "quiz": []})})
        # One week already behind the real clock, for the review page, which
        # reads today's date rather than a test's.
        early = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                               "VALUES (:s, 'notes', :c, 'n1', 'PHY-1021: Chapter 1', '{}', 'done') RETURNING id"),
                          {"s": sid, "c": note.course_id}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'w', '# Ch 1', :m, '2026-09-02 03:00-04')"),
                  {"s": sid, "i": early, "m": json.dumps({"chapter": "Chapter 1", "quiz": []})})
    sat = datetime(2026, 9, 19, 10, 0)
    # The week's document is reached from Classes (Ari, 2026-09-13: Today
    # no longer lists the lectures of the week). Term start 2026-08-26 (a
    # Wednesday) makes 24 Aug week 1 and 14 Sep week 4.
    page = dashboard.render(dashboard.load(app_engine, sid, sat), sat, "classes", "c")
    assert "Week 4" in page and "Chapter 2" in _only(page, "classes")
    assert "Lectures of the week" not in _only(dashboard.render(dashboard.load(app_engine, sid, sat), sat, "now", "c"), "now")
    # Still there once the weekend is over.
    later = datetime(2026, 9, 23, 10, 0)
    assert "Chapter 2" in _only(dashboard.render(dashboard.load(app_engine, sid, later), later, "classes", "c"), "classes")
    md = client.get("/week/PHY-1021/2026-09-14.md")
    assert md.status_code == 200
    assert md.text.index("# Ch 2") < md.text.index("# Ch 3") and "Momentum." in md.text
    week_pdf = client.get("/week/PHY-1021/2026-09-14.pdf")
    assert week_pdf.status_code == 200
    import pymupdf                                           # a week's lectures carry StudyBuddy's mark (Ari, 2026-11-14)
    assert len(pymupdf.open(stream=week_pdf.content, filetype="pdf")[0].get_images()) == 1
    assert client.get("/week/PHY-1021/2026-09-14.docx").status_code == 200
    assert client.get("/week/PHY-1021/2026-09-07.md").status_code == 404
    assert "<h2 class=grph>Week of 31 Aug<span>" in _only(page, "classes")
    # A week's summary stands in the date column as the school week it covers (decision 2026-10-03, flush layout).
    assert dashboard._week_span(date(2026, 9, 14)) == "14–18 Sep" and dashboard._week_span(date(2026, 8, 31)) == "31 Aug–4 Sep"   # the earlier week's chapter is under its own week
    # Editing a chapter later makes a new version with a new timestamp; the
    # week it was taught does not move, and the edit is what the week shows.
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "VALUES (:s, :i, 'notes', 2, 'w2', '# Ch 1\n\nRevised.', :m, '2026-09-17 03:00-04')"),
                  {"s": sid, "i": early, "m": json.dumps({"chapter": "Chapter 1",
                                                          "quiz": [{"question": "What is v?", "answer": "dx/dt"}]})})
    edited = client.get("/week/PHY-1021/2026-08-31.md")
    assert edited.status_code == 200 and "Revised." in edited.text
    # The weekend review keys on the same week as the document: the edited
    # chapter's quiz comes up on ITS weekend, not the weekend of the edit.
    its_weekend = datetime(2026, 9, 5, 10, 0)
    assert "Chapter 1 · 1 question</span>" in _only(dashboard.render(dashboard.load(app_engine, sid, its_weekend), its_weekend, "now", "c"), "now")
    edit_weekend = _only(dashboard.render(dashboard.load(app_engine, sid, sat), sat, "now", "c"), "now")
    assert "Chapter 1" not in edit_weekend.split("<p class=tk>Weekend review</p>")[1] and "Chapter 2 · 1 question</span>" in edit_weekend
    # The week is read in place, as a chapter is (Ari, 2026-10-01): the route is the reader's body, each
    # chapter under its own heading, not a page of its own in the machine's palette.
    week = client.get("/week/PHY-1021/2026-09-14")
    assert week.status_code == 200 and "<html" not in week.text and "Back</a>" not in week.text
    assert week.text.index("<h2>Chapter 2</h2>") < week.text.index("<h2>Chapter 3</h2>") and "Momentum." in week.text
    assert "Revised." in client.get("/week/PHY-1021/2026-08-31").text and "Self-test · 1 question(s)" in client.get("/week/PHY-1021/2026-08-31").text
    assert client.get("/week/PHY-1021/2026-09-07").status_code == 404
    assert client.get("/week/PHY-1021/not-a-date").status_code == 404
    assert TestClient(client.app, follow_redirects=False).get("/week/PHY-1021/2026-09-14").status_code == 401   # signed out
    # The week documents are Notes' second folder, Week summaries (decision
    # 2026-09-17); they left the Review tab and the flashcard page.
    page = dashboard.render(dashboard.load(app_engine, sid, sat), sat, "classes", "c")
    weeks = _only(page, "classes").split("<div class='list f-weeks'>")[1]
    assert "Lectures of week 4" in weeks and "<details class=rdr>" in weeks and "data-src='/week/PHY-1021/2026-09-14'" in weeks
    assert "<a href='/week/" not in weeks                   # no link away to a page of its own
    assert "Lectures of week 2" in weeks                    # an earlier week keeps its own row
    assert "Chapter 2; Chapter 3" in weeks                  # what that week taught
    assert "Lectures of week" not in _only(page, "classes").split("<div id=rv>")[1] and "Lectures of week" not in client.get("/review").text


def test_a_week_labelled_note_belongs_to_that_week_and_plain_notes_still_excerpt():
    """Live 2026-09-13: material with no chapter is staged as "Week of
    2026-08-31" and written a week later; the tab showed every one as this
    week. And notes written as plain Markdown, no `## NOTES`, showed no
    excerpt at all."""
    from studybuddy_server import weekly
    from datetime import datetime as dt
    row = {"meta": {"chapter": "Week of 2026-09-02"}, "title": "POL-1101: Week of 2026-09-02",
           "first_at": dt(2026, 9, 10, 3, 0)}
    assert weekly._monday_of(row) == date(2026, 8, 31) and weekly._shown("Week of 2026-09-02") == "Week of 2 Sep"
    assert weekly._monday_of({"meta": {}, "title": "PHY-1021: Chapter 2", "first_at": dt(2026, 9, 16, 3, 0)}) == date(2026, 9, 14)
    plain = ("# War Powers\n\nWar Powers Week of 7 September 2026 · from the lecture recording (x.m4a)\n\n"
             "THE FRAME: TWO CONSTITUTIONS AT ONCE\n\nThe lecture's organizing idea is that the United States runs "
             "under two constitutions at the same time, and the second one matters more.\n\n## Quiz\n\n1. Which?\n")
    assert dashboard._excerpt(plain).startswith("The lecture's organizing idea") and "Which?" not in dashboard._excerpt(plain)
    assert dashboard._excerpt("# Title\n\n## Quiz\n\n1. A long enough question to pass the length floor, surely?\n") == ""


def test_the_page_carries_a_stamp_that_moves_with_the_data(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    first = dashboard.stamp(app_engine, sid)
    assert first and f"<body data-stamp='{first}'>" in dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status) "
                       "VALUES (:s, 'connector', now(), now(), 'ok')"), {"s": sid})
    second = dashboard.stamp(app_engine, sid)
    assert second > first
    # A row dated in the future never pins the stamp: the live data had a
    # submission dated in December and the tab would never have reloaded.
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status) "
                       "VALUES (:s, 'connector', now() + interval '99 days', now() + interval '99 days', 'ok')"), {"s": sid})
    assert dashboard.stamp(app_engine, sid) == second
    # The route the open tab polls: the same value, uncached, and only when signed in.
    r = client.get("/stamp")
    assert r.status_code == 200 and r.text == second and r.headers["cache-control"] == "no-store"
    client.cookies.clear()
    assert client.get("/stamp").status_code == 401


def _png(w: int, h: int) -> bytes:
    import struct
    import zlib
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * w for _ in range(h))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def test_the_reader_carries_the_drawn_diagram_and_the_course_document_builds(owner_engine, app_engine, client):
    from studybuddy_server import documents
    sid = _seed(owner_engine, app_engine, client)
    source = "graph TD; F --> ma"
    h = documents.source_hash(source)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET meta = meta || CAST(:m AS jsonb) WHERE kind = 'notes'"),
                  {"m": json.dumps({"mermaid": [source, "graph TD; not --> drawn"],
                                    "quiz_doc_url": "https://docs.google.com/document/d/quiz/edit"})})
    with student_scope(app_engine, sid) as c:
        note_id = c.execute(text("SELECT id FROM submissions WHERE kind = 'notes'")).scalar_one()
    # Not drawn yet: the reader says so and serves nothing.
    body = client.get(f"/chapter/{note_id}").text
    assert "Diagram not drawn yet" in body and "/diagram/" not in body
    assert client.get(f"/diagram/{h}.png").status_code == 404
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO diagram_cache (student_id, source_hash, png) VALUES (:s, :h, :p)"),
                  {"s": sid, "h": h, "p": _png(200, 100)})
    body = client.get(f"/chapter/{note_id}").text
    assert f'<img loading="lazy" src="/diagram/{h}.png" alt="diagram" width="200" height="100">' in body
    assert body.count("Diagram not drawn yet") == 1     # the second source still is not
    # The week's reader shows the chapter as its own reader does, diagram and all (2026-10-01).
    from studybuddy_server import weekly
    g = weekly.groups(app_engine, sid, NOW.date())[0]
    assert body in client.get(f"/week/{g.code}/{g.monday.isoformat()}").text
    page = _only(dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "classes", "c"), "classes")
    assert "document/d/quiz/edit' target=_blank rel='noopener noreferrer'>Quiz</a>" in page
    r = client.get(f"/diagram/{h}.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content[:4] == b"\x89PNG"
    import hashlib
    etag = '"' + hashlib.sha256(_png(200, 100)).hexdigest() + '"'
    assert r.headers["cache-control"] == "private, no-cache" and r.headers["etag"] == etag
    assert client.get(f"/diagram/{h}.png", headers={"If-None-Match": etag}).status_code == 304
    # Redrawn under the same source: the old validator no longer matches, so the browser gets the new bytes.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE diagram_cache SET png = :p WHERE source_hash = :h"), {"h": h, "p": _png(200, 101)})
    assert client.get(f"/diagram/{h}.png", headers={"If-None-Match": etag}).status_code == 200
    assert client.get("/diagram/" + "z" * 64 + ".png").status_code == 404
    # Another student sees nothing of it; nobody signed in sees nothing at all.
    other = TestClient(client.app, follow_redirects=False)
    _sign_in(other)
    assert other.get(f"/diagram/{h}.png").status_code == 404
    other.cookies.clear()
    assert other.get(f"/diagram/{h}.png").status_code == 401
    # A multiple-choice question shows its choices before the answer.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET meta = meta || CAST(:m AS jsonb) WHERE kind = 'notes'"),
                  {"m": json.dumps({"quiz": [{"question": "Which?", "choices": ["A", "B"], "answer": "B"}]})})
    body = client.get(f"/chapter/{note_id}").text
    # Redesign 2026-09-30: the question numbered, its options a lettered list under it, and the
    # answer behind a button that says so, never behind the question itself.
    shown = ("<div class=q><span class=qn>1</span><div class=qq>Which?</div>"
             "<ol class=qcs><li><b>A</b><span>A</span></li><li><b>B</b><span>B</span></li></ol>"
             "<details class=qr><summary><span class=sa>Show answer</span><span class=ha>Hide answer</span>")
    assert shown in body and "<div class=qa><span class=qal>Answer</span>B</div></details></div>" in body
    # The Quizzes tab shows them too (Ari, 2026-09-30: "multiple choice, but no choices"), fetched when it opens.
    assert shown in client.get(f"/chapter/{note_id}/quiz").text
    # The reader is the student's own: another account, or a draft, is a 404.
    assert other.get(f"/chapter/{note_id}").status_code == 401     # signed out above
    with student_scope(app_engine, sid) as c:
        draft = c.execute(text("SELECT id FROM submissions WHERE kind = 'doc'")).scalar_one()
    assert client.get(f"/chapter/{draft}").status_code == 404
    md = client.get("/course/PHY-1021.md")
    assert md.status_code == 200 and "Force equals **mass**" in md.text and "Which?" in md.text
    assert client.get("/course/NOPE-1.md").status_code == 404
    docx = client.get("/course/PHY-1021.docx")
    assert docx.status_code == 200 and docx.content[:2] == b"PK"


def test_the_professor_comes_from_the_syllabus_and_the_course_doc_leads_its_row(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()
    with owner_engine.begin() as c:
        mid = c.execute(text("INSERT INTO course_materials (course_id, canvas_file_id, filename, kind, content_hash, text) "
                             "VALUES (:c, 77, 'Syllabus.pdf', 'syllabus', 'sh', :t) RETURNING id"),
                        {"c": course, "t": "Physics I. Instructor: Karen Novak, knovak1@yu.edu. Disability office: ods@yu.edu."}).scalar_one()
        c.execute(text("UPDATE course_extracts SET material_id = :m WHERE course_id = :c"), {"m": mid, "c": course})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || CAST(:p AS jsonb) WHERE endpoint = 'courses'"),
                  {"p": json.dumps({"teachers": [{"id": 0, "display_name": "Dean Office"}, {"id": 1, "display_name": "Karen Novak"}]})})
        c.execute(text("INSERT INTO course_docs (student_id, course_code, doc_id, doc_url, mirrored_hash) "
                       "VALUES (:s, 'PHY-1021', 'all1', 'https://docs.google.com/document/d/all1/edit', 'x')"), {"s": sid})
    page = dashboard._tab_status(dashboard.load(app_engine, sid, NOW))     # shelved, still tested
    # Every Canvas teacher, in Canvas's order, the one with a campus address linked.
    assert "<span class=prof>Dean Office · <a href='mailto:knovak1@yu.edu' title='knovak1@yu.edu'>Karen Novak</a></span>" in _only(page, "status")
    assert "ods@yu.edu" not in page       # the office is not the professor
    # An address off campus never reaches the page: the name stands alone (the connector's gate).
    with owner_engine.begin() as c:
        c.execute(text("UPDATE course_materials SET text = 'Instructor: Karen Novak, knovak1@evil.example' WHERE id = :m"), {"m": mid})
    page = dashboard._tab_status(dashboard.load(app_engine, sid, NOW))
    assert "<span class=prof>Dean Office · Karen Novak</span>" in _only(page, "status") and "evil.example" not in page
    row = _only(dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "classes", "c"), "classes")
    assert "coursedoc k1" in row and "every chapter in one document" in row
    assert "document/d/all1/edit' target=_blank rel='noopener noreferrer'>Doc</a></div>" in row and "/course/" not in row


def test_the_trial_fixes_of_2026_09_15(owner_engine, app_engine, client):
    """Ari's list from the roommate trial: the page greets by first name,
    the footer no longer counts the token's days (the seven-day banner
    stays), a handed-in assignment leaves Today's list, and a chapter
    written from a recording says so, on its row and as the summary the
    next class prefers."""
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()
        cid = c.execute(text("SELECT canvas_course_id FROM courses WHERE id = :c"), {"c": course}).scalar_one()
        # Handed in this morning, due tonight: Canvas says so on the assignment.
        a = {"id": 6, "name": "Reading response", "due_at": "2026-09-15T03:59:00Z",
             "html_url": "https://yu.instructure.com/courses/1/assignments/6",
             "submission": {"workflow_state": "submitted", "submitted_at": "2026-09-14T10:00:00Z"}}
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'assignments', 6, :c, :p)"), {"s": sid, "c": cid, "p": json.dumps(a)})
        # An older chapter from slides, then a newer one from a recording of the last class.
        rec = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                             "VALUES (:s, 'notes', :c, 'r', 'PHY-1021: Lecture of 11 September 2026', :b, 'done') RETURNING id"),
                        {"s": sid, "c": course, "b": json.dumps({"from_lecture": True})}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'r1', '# Lecture\n\n## NOTES\n\nThe lecturer stressed friction.\n', :m, '2026-09-12 03:00-04')"),
                  {"s": sid, "i": rec, "m": json.dumps({"chapter": "Lecture of 11 September 2026", "from_lecture": True})})
        slides = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                                "VALUES (:s, 'notes', :c, 'c3', 'PHY-1021: Chapter 3', '{}', 'done') RETURNING id"),
                           {"s": sid, "c": course}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'c31', '# Ch 3\n\n## NOTES\n\nSlides say momentum.\n', :m, '2026-09-13 03:00-04')"),
                  {"s": sid, "i": slides, "m": json.dumps({"chapter": "Chapter 3", "from_lecture": False})})
    view = dashboard.load(app_engine, sid, NOW)
    page = dashboard.render(view, NOW, "now", "c")
    now = _only(page, "now")
    assert "Welcome back" not in now and "<p class=tk>Do next</p>" in now       # no greeting: Today leads with what to do (2026-09-30)
    assert "Canvas token good for" not in page and "token expires" not in page.lower()
    assert "Reading response" not in now                      # handed in: off Today and off the week
    assert "The lecturer stressed friction" in view.next_note["excerpt"]   # the recording's summary wins over newer slides
    with student_scope(app_engine, sid) as c:                  # a recording from weeks back does not
        c.execute(text("UPDATE submissions SET created_at = '2026-08-20 03:00-04', meta = :m WHERE item_id = :i"),
                  {"i": rec, "m": json.dumps({"chapter": "Lecture of 20 August 2026", "from_lecture": True})})
    again = dashboard.load(app_engine, sid, NOW).next_note["excerpt"]
    assert "Force equals" in again and "stressed friction" not in again   # the seed's Chapter 2 is the newest
    classes = _only(page, "classes")
    row = next(a for a in re.findall(r"<article.*?</article>", classes, re.S) if "Lecture of 11 September" in a)
    # A recorded lecture carries the Transcribed tag beside its title, and no other row does (Ari, 2026-10-01).
    assert ("<h3 class=ntitle><span class=ttx>Lecture of 11 September 2026</span> <span class=rec>" + dashboard.MIC_ICON + "Transcribed</span></h3>" in row
            and classes.count("<span class=rec>") == 1 and "from your recording" not in classes)


def test_the_summary_is_the_last_class_not_the_last_note_written(owner_engine, app_engine, client):
    """Ari's dashboard, 2026-09-16: the POL-1101 panel quoted "Week of 21
    December" notes on the federal debt, because the newest note written
    was taken for the last class. The local build ranks by the lecture's
    own date and never quotes a week that has not happened (last_covered);
    the hosted panel now does the same. And the excerpt was the bold
    title block, not the takeaway."""
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()
        future = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                                "VALUES (:s, 'notes', :c, 'dec', 'PHY-1021: Week of 2026-12-21', :b, 'done') RETURNING id"),
                           {"s": sid, "c": course,
                            "b": json.dumps({"chapter": "Week of 2026-12-21",
                                             "materials": [{"name": "debt.pdf", "posted_on": "2026-12-21"}]})}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'dec1', :t, :m, '2026-09-16 04:00-04')"),
                  {"s": sid, "i": future, "m": json.dumps({"chapter": "Week of 2026-12-21", "from_lecture": False}),
                   "t": "**PHY-1021 Physics I (Prof. Reyes)**\n**Week of 21 December 2026 - Lecture Notes on the Federal Debt**\n\n"
                        "## Takeaway\n\nThe federal debt is what the government owes after years of spending more than it taxes.\n\n"
                        "## Key terms\n\n- Deficit: one year's gap.\n"})
    view = dashboard.load(app_engine, sid, NOW)
    assert view.next_note["excerpt"] == "Force equals mass times acceleration."     # December has not happened
    # The lecture's own date ranks, not the night the note was written: the
    # week just taught outranks Chapter 2's older slides written two nights later.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET title = 'PHY-1021: Week of 2026-09-07', brief = :b WHERE id = :i"),
                  {"i": future, "b": json.dumps({"chapter": "Week of 2026-09-07",
                                                 "materials": [{"name": "debt.pdf", "posted_on": "2026-09-09"}]})})
        c.execute(text("UPDATE submissions SET meta = :m, created_at = '2026-09-10 04:00-04' WHERE item_id = :i"),
                  {"i": future, "m": json.dumps({"chapter": "Week of 2026-09-07", "from_lecture": False})})
        c.execute(text("UPDATE work_items SET brief = :b WHERE title = 'PHY-1021: Chapter 2' AND student_id = :s"),
                  {"s": sid, "b": json.dumps({"materials": [{"name": "ch2.pdf", "posted_on": "2026-09-02"}]})})
    view = dashboard.load(app_engine, sid, NOW)
    assert view.next_note["excerpt"].startswith("The federal debt is what the government owes")   # the takeaway, not the bold title


def test_an_imported_note_is_dated_by_its_week_and_quoted_by_its_summary(owner_engine, app_engine, client):
    """Ari's dashboard, 2026-09-16, second look: the POL-1101 notes came in
    through import_local, which stamps the week's Monday as created_at,
    keeps the local build's summary in meta, and labels nothing "Week of".
    The panel quoted the "Week of 21 December" note's title block. The
    week is read from meta (new imports) or the stamp (old ones), the
    summary is the excerpt, and the class two days back is named: the
    page's events start yesterday, so a Monday class was never found on
    Wednesday."""
    sid = _seed(owner_engine, app_engine, client)
    head = ("# {t}\n\nPHY-1021 Physics I (Prof. Reyes)\nWeek of {w} - {t}\n\nCOURSE AI POLICY - READ THIS FIRST\n"
            "This course prohibits generative AI outright. These notes are a private study aid built from the reading.\n\n"
            "WHAT THIS READING IS\n{body}\n")
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()
        c.execute(text("DELETE FROM submissions WHERE student_id = :s AND kind = 'notes'"), {"s": sid})
        c.execute(text("DELETE FROM work_items WHERE student_id = :s AND kind = 'notes'"), {"s": sid})
        for title, monday, body, summary, week_in_meta in [
                ("The Federal Debt", "21 December 2026", "Prof. Reyes's own lecture notes on the federal debt, assigned for 21 December.",
                 "Default is unconstitutional under Amendment XIV section 4.", False),
                ("The Constitution", "7 September 2026", "The full text of the Constitution, all seven articles and 27 amendments, assigned whole for 9 September.",
                 "The full text, assigned whole for 9 September and then by article on six later dates.", True),
                ("Sovereignty", "31 August 2026", "The four definitions of sovereignty, none of them the correct one.",
                 "Four definitions of sovereignty; the point is not to choose.", False)]:
            iso = datetime.strptime(monday, "%d %B %Y").date().isoformat()
            item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                                  "VALUES (:s, 'notes', :c, :h, :t, :b, 'done') RETURNING id"),
                             {"s": sid, "c": course, "h": title, "t": f"PHY-1021: {title}",
                              "b": json.dumps({"chapter": title, "imported_from": f"notes/PHY-1021/{iso}.md", "from_lecture": False})}).scalar_one()
            meta = {"chapter": title, "quiz": [], "from_lecture": False, "summary": summary}
            if week_in_meta:
                meta["week"] = iso
            c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                           "VALUES (:s, :i, 'notes', 1, :h, :t, :m, :d)"),
                      {"s": sid, "i": item, "h": title + "1", "m": json.dumps(meta), "d": f"{iso} 00:00",
                       "t": head.format(t=title, w=monday, body=body)})
    view = dashboard.load(app_engine, sid, NOW)
    assert view.next_note["excerpt"] == "The full text, assigned whole for 9 September and then by article on six later dates."
    # Monday 08:30: the last Physics class was Wednesday the 9th, five days back, and the panel says so.
    assert view.next_note["when"].startswith("Wednesday 09 Sep")
    # Without a summary in meta the text is read, and the title block, the policy and the section title are skipped.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET meta = meta - 'summary' WHERE student_id = :s AND kind = 'notes'"), {"s": sid})
    view = dashboard.load(app_engine, sid, NOW)
    assert view.next_note["excerpt"] == "The full text of the Constitution, all seven articles and 27 amendments, assigned whole for 9 September."


def test_the_excerpt_is_the_takeaway_the_format_asks_for():
    """NOTES_FORMAT asks for `## Takeaway` first. A note written that way
    showed nothing, because the section heading ended the search; and a
    bold title block with no `#` was quoted as if it were prose."""
    ex = dashboard._excerpt
    assert ex("# The Federal Debt\n\n## Takeaway\n\nThe debt is the sum of every past deficit, and it matters "
              "because interest on it crowds out everything else.\n\n## Key terms\n\n- Deficit: one year.\n"
              ).startswith("The debt is the sum of every past deficit")
    assert ex("**POL-1101 Introduction to American Politics (Prof. Aaron Reyes)**\n"
              "**Week of 21 December 2026 - Prof. Reyes's Lecture Notes on the Federal Debt**\n\n"
              "Congress borrows because it spends more than it taxes, and the lecture asked why that is legal at all.\n"
              ).startswith("Congress borrows because")
    # A takeaway that carries a heading and nothing else is still nothing.
    assert ex("# T\n\n## Takeaway\n\n## Key terms\n\n- Deficit: a long enough definition to pass the floor, surely.\n") == ""


def test_the_next_class_card_reads_the_whole_takeaway(owner_engine, app_engine, client):
    """Ari, 2026-10-19: the next class's card cut what the last class
    covered off after two lines (a 360-character cut and a two-line clamp).
    The card now carries the note's whole Takeaway, every paragraph, uncut,
    and stops at the next heading."""
    sid = _seed(owner_engine, app_engine, client)
    first = ("Newton's second law ties force to the change in motion: a net force on a body accelerates it in the "
             "direction of the force, and the heavier the body the less it moves for the same push. The lecture "
             "kept returning to the point that mass is a resistance to change, not a weight, and that the two only "
             "line up near the surface of the Earth, which is why an astronaut can still be hard to push.")
    second = "Every worked example began by drawing each force on the body before writing a single equation."
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content = :t WHERE student_id = :s AND content LIKE '%Force equals%'"),
                  {"s": sid, "t": f"# Chapter 2\n\n## Takeaway\n\n{first}\n\n{second}\n\n## Key terms\n\n- Mass: inertia.\n"})
    note = dashboard.load(app_engine, sid, NOW).next_note
    assert note["excerpt"] == f"{first}\n\n{second}"
    card = dashboard._last_class(note, {})
    esc = dashboard.esc
    assert f"<p class=tlast><b>Last time</b>{esc(first)}</p><p class=tlast>{esc(second)}</p>" in card
    assert "…" not in card and "Mass: inertia" not in card
    css = Path("src/studybuddy_server/static/studybuddy.css").read_text()
    assert "line-clamp" not in css[css.index(".tlast{"):].split("}")[0]
    # An underlined (setext) heading ends the Takeaway too.
    assert dashboard._takeaway("## Takeaway\n\nThe point.\n\nKey terms\n---------\n\n- Mass: inertia.\n") == "The point."
    assert dashboard._takeaway("## Takeaway\n\nThe point.\n\n---\n\nStill the takeaway.") == "The point.\n\nStill the takeaway."
    assert dashboard._takeaway("## Takeaway\n\nThe point.\n\n> Quoted\n> ======\n\nAfter.") == "The point."
    # Linear in the note's size: a long line never backtracks (security review, 2026-10-19).
    import time
    started = time.monotonic()
    dashboard._takeaway("## Takeaway\n\n" + "x " * 100_000)
    dashboard._takeaway("## Takeaway\n\n" + ("y" * 1000 + "\n") * 2000)
    assert time.monotonic() - started < 1


def test_the_takeaway_card_drops_a_closing_dating_remark():
    """Ari's Principles of Economics card, 2026-10-20 (v565): the agent ended
    the Takeaway with how it dated the note, and since the card shows the
    Takeaway uncut the student read it. The brief now sends such a remark to
    its own closing section; a note already stored loses it on the card."""
    remark = "Week inferred from syllabus order; the schedule is marked tentative and gives no per-week dates."
    point = "Scarcity forces a choice. Every choice has an opportunity cost: the next best thing given up."
    note = f"# Ch 1\n\n## Takeaway\n\n{point} {remark}\n\n## Key terms\n\n- Scarcity: wants exceed means.\n"
    assert dashboard._takeaway(note) == point
    assert dashboard._takeaway(f"## Takeaway\n\n{point}\n\n{remark}\n") == point
    assert dashboard._takeaway(f"## Takeaway\n\n{point}\n\n_{remark}_\n") == point
    assert dashboard._takeaway(f"## Takeaway\n\n{remark}\n") == ""
    # Only a closing remark goes: the same words earlier, or the subject's own "tentative", stay.
    assert dashboard._takeaway(f"## Takeaway\n\n{remark} {point}\n") == f"{remark} {point}"
    kept = "The schedule of a firm's costs is tentative until output is chosen, so marginal cost decides."
    assert dashboard._takeaway(f"## Takeaway\n\n{point} {kept}\n") == f"{point} {kept}"


def test_the_brief_keeps_dating_and_sources_out_of_the_takeaway():
    """Where a note came from and how its week was worked out has its own
    closing section, never the Takeaway the next class's card shows."""
    from studybuddy_server.staging import NOTES_FORMAT
    takeaway = next(s for s in NOTES_FORMAT["sections"] if s.startswith("## Takeaway"))
    assert "never" in takeaway and "## About this note" in takeaway
    assert NOTES_FORMAT["sections"][-1].startswith("## About this note")
    assert "## About this note" in NOTES_FORMAT["voice"]


def _next_note_of(owner_engine, app_engine, client, content: str) -> dict:
    """The next class's card read from the seed's Chapter 2 note, rewritten
    to `content`. Its quiz's stored answer is `ma`."""
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content = :t WHERE student_id = :s AND content LIKE '%Force equals%'"),
                  {"s": sid, "t": content})
    return dashboard.load(app_engine, sid, NOW).next_note


def test_a_huge_takeaway_is_bounded_before_the_quiz_answer_check(owner_engine, app_engine, client):
    """Codex on PR 298 (P1): the uncut Takeaway went into NFKC unbounded, and
    a run of mixed combining marks is quadratic there (~8.5 s for 200k
    characters per load). The card and the quiz-answer check now read the
    same bounded text, and a takeaway of any real length is still whole."""
    import time
    marks = "a" + "̖́" * 50_000
    started = time.monotonic()
    note = _next_note_of(owner_engine, app_engine, client, f"# Ch 2\n\n## Takeaway\n\n{marks}\n")
    assert time.monotonic() - started < 1
    assert 0 < len(note["excerpt"]) <= dashboard.EXCERPT_CAP + 1 and note["excerpt"].endswith("…")
    # The guard still reads what the card would show: an answer inside it hides the card.
    started = time.monotonic()
    note = _next_note_of(owner_engine, app_engine, client, f"# Ch 2\n\n## Takeaway\n\nThe answer is ma. {marks}\n")
    assert time.monotonic() - started < 1
    assert note["excerpt"] == ""
    real = " ".join(["Every worked example began with a drawing of the forces."] * 50)
    assert len(real) > 2500
    assert _next_note_of(owner_engine, app_engine, client, f"## Takeaway\n\n{real}\n")["excerpt"] == real


def test_a_fenced_heading_neither_ends_nor_starts_the_takeaway(owner_engine, app_engine, client):
    """Codex on PR 298 (P2): a `#` line inside a fenced code block ended the
    Takeaway, and a `## Takeaway` inside a fence could be picked as the
    section."""
    note = _next_note_of(owner_engine, app_engine, client,
                         "## Takeaway\n\nBefore.\n\n```\n# a comment\n```\n\nMore.\n\n## Quiz\n\n1. What is F? ma\n")
    assert note["excerpt"] == "Before.\n\n# a comment\n\nMore."
    note = _next_note_of(owner_engine, app_engine, client,
                         "# Ch 2\n\n```md\n## Takeaway\nfake\n```\n\n## Takeaway\n\nReal point.\n\n## Quiz\n\n1. What is F? ma\n")
    assert note["excerpt"] == "Real point."
    t = dashboard._takeaway
    assert t("## Takeaway\n\nA.\n\n~~~~\n## not a heading\n```\n~~~~\n\nB.\n\n## Next\n\nC.") == "A.\n\n## not a heading\n\nB."
    assert t("~~~\n## Takeaway\n~~~\n") == ""
    # An unclosed fence runs to the end of the note (CommonMark): the quiz is swallowed and the guard hides the card.
    assert _next_note_of(owner_engine, app_engine, client,
                         "## Takeaway\n\nA.\n\n```\nx\n\n## Quiz\n\n1. What is F? ma\n")["excerpt"] == ""


def test_a_heading_in_a_list_item_ends_the_takeaway(owner_engine, app_engine, client):
    """Codex on PR 298 (P2): `- ## Quiz` was read as a paragraph, so the
    quiz leaked in and the answer check blanked the card."""
    note = _next_note_of(owner_engine, app_engine, client,
                         "## Takeaway\n\nThe point.\n\n- ## Quiz\n\n- What is F? ma\n")
    assert note["excerpt"] == "The point."
    assert dashboard._takeaway("## Takeaway\n\n- One.\n- Two.\n> 1. ## Key terms\n\nMass.") == "One.\n\nTwo."
    assert dashboard._takeaway("- ## Takeaway\n\nThe point.\n\n## Key terms\n") == "The point."


def test_a_fence_belongs_to_its_container_and_keeps_its_code(owner_engine, app_engine, client):
    """Codex pass 2 on PR 307. A fence opened in a blockquote ends with the
    quote; list-like code never closes a fence; code keeps its `>`; and the
    no-Takeaway fallback never picks a fenced `## Takeaway` either."""
    note = _next_note_of(owner_engine, app_engine, client,
                         "## Takeaway\n\nBefore.\n\n> ```\n> example\n\nAfter the quote.\n\n## Quiz\n\n1. What is F? ma\n")
    assert note["excerpt"] == "Before.\n\nexample\n\nAfter the quote."
    t = dashboard._takeaway
    assert t("## Takeaway\n\nBefore.\n\n```\n- ```\n# a comment\n```\n\nAfter.\n") == "Before.\n\n# a comment\n\nAfter."
    assert t("## Takeaway\n\n```\nx\n  > > 5\ny\n```\n") == "x > > 5 y"
    assert t("## Takeaway\n\n```\na\n> b\n```\n") == "a > b"
    assert t("## Takeaway\n\n> ```\n> # code\n> ```\n>\n> After.\n\n## Quiz\n") == "# code\n\nAfter."
    fake = "An example of the format: this paragraph sits inside a fenced block and is not the note's own text."
    real = "Scarcity forces a choice, and every choice gives up the next best thing: that is its opportunity cost."
    note = _next_note_of(owner_engine, app_engine, client, f"# Ch 2\n\n```md\n## Takeaway\n{fake}\n```\n\n{real}\n")
    assert note["excerpt"] == real


def test_a_fence_in_a_list_item_ends_with_the_item(owner_engine, app_engine, client):
    """Codex pass 3 on PR 307: a fence opened in a list item outlived the item,
    swallowed the quiz, and the answer check blanked the card. And the old
    `## NOTES` fallback found that heading inside a fence."""
    note = _next_note_of(owner_engine, app_engine, client,
                         "## Takeaway\n\nBefore.\n\n- ```\n  example\n\nAfter the list.\n\n## Quiz\n\n1. What is F? ma\n")
    assert note["excerpt"] == "Before.\n\nexample\n\nAfter the list."
    t = dashboard._takeaway
    assert t("## Takeaway\n\n- ```\n  # code\n  ```\n\nAfter.\n\n## Quiz\n") == "# code\n\nAfter."
    assert t("## Takeaway\n\n1. ```\n   # code\n\n   more\n   ```\n2. Next.\n") == "# code\n\nmore\n\nNext."
    assert t("## Takeaway\n\n- ```\n  code\n```\n\nAfter.\n\n## Quiz\n") == "code\n\nAfter."   # a closer at column 0 still closes
    assert t("## Takeaway\n\n> - ```\n>   x\n>\n> After.\n\n## Quiz\n") == "x\n\nAfter."
    # Pass 4: a fence on an item's continuation line ends with the item too, and a tab counts from the line's start.
    assert t("## Takeaway\n\n- An example:\n\n  ```\n  example\n\nAfter the list.\n\n## Quiz\n\n1. What is F? ma\n"
             ) == "An example:\n\nexample\n\nAfter the list."
    assert t("## Takeaway\n\n> -\t```\n>   # code\n>   ```\n>\n> After.\n\n## Quiz\nma\n") == "# code\n\nAfter."
    assert t("## Takeaway\n\n```\nflush\n  indented\n```\n\nAfter.\n") == "flush indented\n\nAfter."
    # Pass 5: a fence's own indent is not a container; a list's fence ends at the item's text column.
    assert t("## Takeaway\n\nBefore.\n\n  ```python\n# a code comment\n  ```\n\nAfter.\n\n## Quiz\nma\n"
             ) == "Before.\n\n# a code comment\n\nAfter."
    assert t("## Takeaway\n\n- Item:\n\n    ```\n  # code inside\n    ```\n\nAfter.\n\n## Quiz\n") == "Item:\n\n# code inside\n\nAfter."
    real = "This is the actual note paragraph, long enough to be the note's own prose and not a stray line."
    note = _next_note_of(owner_engine, app_engine, client,
                         f"# Chapter\n\n```md\n## NOTES\n\nThis is example prose inside code.\n```\n\n{real}\n")
    assert note["excerpt"] == real


def test_container_stripping_is_linear_in_a_line():
    """Security review of PR 307: stripping one nested container a pass was
    quadratic on a line of 200k list markers. Nested containers still go."""
    import time
    started = time.monotonic()
    dashboard._takeaway("## Takeaway\n\n" + "- " * 200_000 + "x\n")
    dashboard._excerpt("## NOTES\n\n" + "> 1. " * 100_000 + "x\n")
    assert time.monotonic() - started < 1
    assert dashboard._core("> - > 2) * ## QUIZ") == "## QUIZ" and dashboard._core("1.5 apples") == "1.5 apples"
    # A fence 40 quotes deep, then a line one quote short: no backtracking (security review of a9ea131).
    started = time.monotonic()
    dashboard._takeaway("## Takeaway\n\n" + "> " * 40 + "```\n" + " >" * 39 + "  x\n")
    assert time.monotonic() - started < 1
    # A deep list then one long line pops every item: one indent reading, not one copy an item (Codex pass 6).
    depth = 4000
    started = time.monotonic()
    dashboard._fenced(["  " * i + "- x" for i in range(depth)] + [" " + "x" * depth * depth])
    assert time.monotonic() - started < 1
    t = dashboard._takeaway
    assert t("## Takeaway\n\n> > ```\n> >\tcode\n>>  more\n> > ```\n") == "code more"
    assert t("## Takeaway\n\n> > ```\n> code\n\nAfter.\n") == "code\n\nAfter."


def test_blockquoted_takeaway_paragraphs_stay_apart(owner_engine, app_engine, client):
    """Codex on PR 298 (P3): `> a`, `>`, `> b` is two paragraphs, not one."""
    note = _next_note_of(owner_engine, app_engine, client,
                         "## Takeaway\n\n> First thought.\n>\n> Second thought.\n\n## Quiz\n\n1. What is F? ma\n")
    assert note["excerpt"] == "First thought.\n\nSecond thought."
    assert dashboard._takeaway("## Takeaway\n\n> > a\n> > still a\n> >\n> > b\n") == "a still a\n\nb"
    assert dashboard._takeaway("## Takeaway\n\n> - one\n> - two\n") == "one\n\ntwo"




def test_today_asks_for_the_agent_once_work_is_staged_and_never_for_the_calendar(owner_engine, app_engine, client):
    """Decision 2026-09-16: everything after the paste is a tap from the dashboard. Decision 2026-10-03:
    the calendar feed is set up in setup and Settings, not on Today, feed or no feed."""
    sid = _seed(owner_engine, app_engine, client)
    page = client.get("/").text
    now = _only(page, "now")
    assert "Add to iPhone calendar" not in now and "action='/feed/add'" not in now and "in the calendar on your phone" not in now
    assert "Add to iPhone calendar" in page and "action='/feed/add'" in page, "Settings still has the feed"
    now = _only(dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c"), "now")
    assert "No agent connected yet" not in now                # the seed's only item is done: nothing to ask for
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                       "VALUES (:s, 'homework', 'h1', 'Problem set 1', '{}'), (:s, 'notes', 'h2', 'Chapter 3', '{}')"),
                  {"s": sid})
    now = _only(dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c"), "now")
    assert "2 items waiting for your agent" in now and "href='/onboarding#step4'" in now


def test_today_says_when_the_free_week_ends(owner_engine, app_engine, client):
    """Decision 2026-09-29: the week opens with no card (at the agent's first call since 2026-10-02), so the
    rail offers the subscription beside its end date; Stripe's card-first week
    (2026-09-25) already has one, and says it can be cancelled."""
    from datetime import date
    from studybuddy_server.onboarding import Setup
    sid = _seed(owner_engine, app_engine, client)
    view = dashboard.load(app_engine, sid, NOW)
    view.setup = Setup(email="a@y.edu", state="active", base_url="http://t", hidden="", canvas_user_id=1,
                       canvas_origin=None, trial_ends=date(2026, 9, 18), no_card=True,
                       checkout="https://buy.stripe.com/test_abc?client_reference_id=x")
    # In the rail just above Settings on every tab, not under Today's top row (Ari, 2026-11-03).
    for tab in ("now", "inbox"):
        page = dashboard.render(view, NOW, tab, "c")
        rail = re.search(r"<nav class=rail.*?</nav>", page, re.S).group(0)
        line = ("<p class=roffer>Free until Fri 18 Sep · "
                "<a href='https://buy.stripe.com/test_abc?client_reference_id=x'>Subscribe</a></p>")
        assert line in rail and rail.index(line) < rail.index("for=pg-settings") and "Cancel" not in rail
        assert "Free until" not in _only(page, "now") and "note offer" not in page
    view.setup.no_card = False
    page = dashboard.render(view, NOW, "now", "c")
    rail = re.search(r"<nav class=rail.*?</nav>", page, re.S).group(0)
    assert "Free until Fri 18 Sep, then $4.99 a month. Cancel any time from Settings." in rail
    assert "client_reference_id=x" not in page and "Free until" not in _only(page, "now")


def test_the_rail_offer_and_youre_set_stay_quiet_outside_their_window():
    """Codex, 2026-11-03: no setup, no trial end, and a setup not just finished show neither line."""
    from types import SimpleNamespace
    from studybuddy_server import onboarding
    assert dashboard._offer(SimpleNamespace(setup=None)) == ""
    assert dashboard._offer(SimpleNamespace(setup=SimpleNamespace(trial_ends=None))) == ""
    assert dashboard._just_set(SimpleNamespace(setup=None), "Finn") == ""
    v = onboarding.Setup(email="a@y.edu", state="active", base_url="http://t", hidden="", canvas_user_id=1,
                         canvas_origin=None, trial_ends=date(2026, 9, 18), connections=1,
                         first_call=datetime.now(timezone.utc) - onboarding.JUST_SET - timedelta(minutes=1))
    assert not onboarding.just_set(v) and dashboard._just_set(SimpleNamespace(setup=v), "Finn") == ""
    v.connections = 0
    assert dashboard._just_set(SimpleNamespace(setup=v), "Finn") == "", "no live grant: not set"


def test_the_students_own_calendar_shows_on_today_but_is_never_the_next_class(owner_engine, app_engine, client):
    """student U's Zoom meeting (2026-09-16): an event the student put on Google
    Calendar sits in Today's rows with a Join link, in time order with the
    classes, and the headline stays the next class."""
    from studybuddy.calendar_sync import CalendarEvent
    from studybuddy.dashboard import next_up
    sid = _seed(owner_engine, app_engine, client)
    # A morning on which Physics meets, whatever the campus calendar closes.
    day = next_up(dashboard.load(app_engine, sid, NOW).events, NOW).start.date()
    now = datetime.combine(day, NOW.time())
    own = [CalendarEvent(uid="own-z", summary="Advising on Zoom", start=datetime.combine(day, NOW.time().replace(hour=9, minute=0)),
                         end=datetime.combine(day, NOW.time().replace(hour=9, minute=30)), location="https://yu.zoom.us/j/1"),
           CalendarEvent(uid="own-l", summary="Lab shift", start=datetime.combine(day, NOW.time().replace(hour=13, minute=0)),
                         end=datetime.combine(day, NOW.time().replace(hour=15, minute=0)), location="Belfer Hall 1201"),
           CalendarEvent(uid="own-t", summary="Tomorrow's thing", start=datetime.combine(day, NOW.time()) + timedelta(days=1),
                         end=datetime.combine(day, NOW.time()) + timedelta(days=1, minutes=30))]
    page = _only(dashboard.render(dashboard.load(app_engine, sid, now, own), now, "now", "c"), "now")
    today = re.search(r"<div class=rows id=today>(.*?)</div></section>", page, re.S).group(1)
    assert ("<div class='crow own'><span class=when>09:00–09:30</span><span class=what>Advising on Zoom</span>"
            "<span class=where><a href='https://yu.zoom.us/j/1' target=_blank rel='noopener noreferrer'>Join</a></span></div>") in today
    assert "<span class=what>Lab shift</span><span class=where>Belfer Hall 1201</span>" in today
    assert today.index("09:00–09:30") < today.index("10:00–11:15") < today.index("13:00–15:00")
    assert "Tomorrow's thing" not in page
    # Decision 2026-09-29: the band is the next thing on the day, the student's own events included:
    # the 09:00 advising leads at 08:30, and an event carries no summary.
    assert "<div class='tcard tnext next-own'><p class=tk>Your calendar<span>in 30 min</span></p><h2>Advising on Zoom</h2>" in page
    # Redesign 2026-09-25: on a desktop the same day is a timeline of quarter
    # hours from 08:00, placed by class (.s<start>, .d<span>) under the CSP.
    lane = re.search(r"<ol class=lane>(.*?)</ol>", page, re.S).group(1)
    # Under an hour it keeps its own rows, no fewer than two, name and time on one line (2026-09-29, vertical).
    assert ("<li class='blk own pin s5 d2' title='Advising on Zoom 09:00–09:30'><b>Advising on Zoom</b>"
            "<span>9 – 9:30am, <a href='https://yu.zoom.us/j/1' target=_blank rel='noopener noreferrer'>Join</a></span></li>"
            ) in lane    # Google Calendar's times; a Zoom link is no place (2026-09-29) but is the block's Join, since
    # the rows that carried it are hidden on every width (review 2026-09-30)
    assert "<b>Lab shift</b><span>1 – 3pm, Belfer Hall 1201</span></li>" in lane
    assert "<li class='blk own s21 d8' title='Lab shift 13:00–15:00'><b>Lab shift</b>" in lane and "Tomorrow's thing" not in lane
    # In time order: every item sits in the one lane column since 2026-09-29.
    assert lane.index("Advising") < lane.index("Physics I") < lane.index("Lab shift")
    assert page.index("<div class='day h13'>") < page.index("<div class=rows id=today>")


def test_the_day_timeline_stretches_to_hold_every_event_and_deadline():
    """Codex, 2026-09-25: the window was always 13 hours and clamped what fell
    outside it, so a 22:00 class drew as a quarter hour at 20:45 and a 19:00
    deadline's reversed label ended at 19:15. The window now runs from 08:00
    (earlier if the day is) to 21:00 or the hour after the day's last thing,
    at most midnight, and a reversed label ends on its own mark."""
    from studybuddy.calendar_sync import CalendarEvent
    day = NOW.date()

    def at(h: int, m: int = 0, days: int = 0) -> datetime:
        return datetime.combine(day, datetime.min.time()) + timedelta(days=days, hours=h, minutes=m)

    def ev(uid: str, start: datetime, end: datetime) -> CalendarEvent:
        return CalendarEvent(uid=f"own-{uid}", summary=uid, start=start, end=end)

    def blocks(html: str) -> dict[str, str]:
        return dict((t, c) for c, t in re.findall(r"<li class='blk own ([^']*)' title='(\w+) ", html))

    clock = at(12)
    late = dashboard._timeline([ev("seminar", at(22), at(23))], [], clock, {}, {})
    assert "<div class='day h15'>" in late and "<span>10 PM</span>" in late
    # Google Calendar's day (Ari, 2026-09-29): "9 AM" in the gutter, the day's name over its date.
    assert late.startswith("<div class=dayhead aria-hidden=true><span>Mon</span><b>14</b></div><div class='day h15'>")
    assert "<span>12 PM</span>" in late and "<span>8 AM</span>" in late and "<span>11 PM</span>" not in late
    assert blocks(late) == {"seminar": "s57 d4"}

    early = dashboard._timeline([ev("gym", at(7), at(8)), ev("lab", at(20), at(21))], [], clock, {}, {})
    assert "<div class='day h14'>" in early and "<span>7 AM</span>" in early
    assert blocks(early) == {"gym": "past s1 d4", "lab": "s53 d4"}     # 07:00-08:00 has ended by noon: dimmed (2026-09-29)
    # An early start alone still runs to 21:00, so the now-line shows at 20:30.
    alone = dashboard._timeline([ev("gym", at(7), at(8))], [], at(20, 30), {}, {})
    assert "<div class='day h14'>" in alone and "<span class=s55>Now 20:30</span>" in alone
    # The day runs down the page since 2026-09-29, so the now tag sits in the hours at its quarter, no edge variants.
    assert "<span class=s1>Now 07:00</span>" in dashboard._timeline([ev("gym", at(7), at(8))], [], at(7), {}, {})

    overnight = dashboard._timeline([ev("shift", at(23), at(1, days=1))], [], clock, {}, {})
    assert "<div class='day h16'>" in overnight and blocks(overnight) == {"shift": "s61 d4"}

    # A deadline's quarter must fit: 21:00 and 23:59 both stretch the window.
    due = lambda h, m=0: ev("due", at(h, m), at(h, m))
    assert "<div class='day h14'>" in dashboard._timeline([], [due(21)], clock, {}, {})
    assert "<div class='day h16'>" in dashboard._timeline([], [due(23, 59)], clock, {}, {})

    # A 19:00 deadline in 08:00-21:00 is quarter 45: a rule across the lane at its row (vertical, 2026-09-29).
    marks = dashboard._timeline([], [due(19)], clock, {}, {})
    assert "<li class='dl s45' title='due'>Due 19:00 · due</li>" in marks
    assert "<li class='dl past s1' title='due'>Due 08:00 · due</li>" in dashboard._timeline([], [due(8)], clock, {}, {})   # passed by noon
    # In-house review, 2026-09-29: three things due at 23:59 share one tag, all three named in its tooltip.
    ev_due = lambda t: CalendarEvent(uid=f"d-{t}", summary=f"PHY — {t}", start=at(23, 59), end=at(23, 59))
    marks = dashboard._timeline([], [ev_due("Essay"), ev_due("Lab"), ev_due("Quiz <3>")], clock, {}, {})
    assert marks.count("<li class='dl ") == 1
    assert "<li class='dl s64' title='Essay · Lab · Quiz &lt;3&gt;'>Due 23:59 · Essay + 2 more</li>" in marks


def test_a_deadline_sits_at_its_due_time_not_midnight(owner_engine, app_engine, client):
    """Ari, 2026-09-25: Your day cut off the class. A deadline is an all-day
    event starting at midnight, and Today placed it there: the window ran
    from 00:00, the class was squeezed to half its width, and the mark read
    "Due 00:00" for work due at 23:59. It now sits at its due time."""
    sid = _seed(owner_engine, app_engine, client)
    now = NOW + timedelta(days=1)       # Problem set 2 is due Tuesday 23:59
    page = _only(dashboard.render(dashboard.load(app_engine, sid, now), now, "now", "c"), "now")
    day = re.search(r"<div class='day h(\d+)'><div class=hrs[^>]*>(.*?)</div>(.*?)<div class=rows id=today>", page, re.S)
    assert day.group(1) == "16" and day.group(2).startswith("<span>8 AM</span>")
    assert "Due 23:59 · Problem set 2" in day.group(3) and "00:00" not in day.group(3)
    assert "<span class=when>due 23:59</span>" in page
    # A block's name wraps between words to two lines rather than ending in
    # an ellipsis on one; it never breaks inside a word, which stacked a
    # half-hour meeting's name a letter a line (in-house review, 2026-09-25).
    css = (Path(dashboard.__file__).parent / "static" / "studybuddy.css").read_text()
    name = re.search(r"\.day \.blk b\{[^}]*\}", css).group(0)
    assert "nowrap" not in name and "line-clamp:2" in name and "anywhere" not in name


def test_a_short_event_is_a_mark_with_its_label_beside_it():
    """Ari, 2026-09-25: the fifteen-minute review block was a sliver a
    quarter hour wide with no readable name. An event under an hour is a
    mark at its start with its label running twelve quarters beside it, like
    a deadline's, reversed late in the window so it ends at the event's end."""
    from studybuddy.calendar_sync import CalendarEvent
    day = datetime.combine(NOW.date(), datetime.min.time())
    at = lambda h, m=0: day + timedelta(hours=h, minutes=m)
    review = CalendarEvent(uid="canvas-agent-review-x", summary="Review: POL-1301 Levels of Analysis",
                           start=at(13), end=at(13, 15))
    late = CalendarEvent(uid="canvas-agent-review-y", summary="Review: late", start=at(20, 45), end=at(21))
    hour = CalendarEvent(uid="canvas-agent-study-x", summary="Study: Physics I", start=at(14), end=at(15))
    html = dashboard._timeline([review, hour, late], [], at(12), {}, {})
    assert "<li class='blk pin s21 d2' title='Review: POL-1301 Levels of Analysis 13:00–13:15'>" in html
    assert "<li class='blk pin s52 d1' title='Review: late 20:45–21:00'>" in html        # the last quarter: no row past the window
    assert "<li class='blk s25 d4' title='Study: Physics I 14:00–15:00'>" in html
    # In-house review, 2026-09-29: a quarter-hour review just before a class
    # keeps one row, so the two never overlap, and neither is narrowed.
    snug = CalendarEvent(uid="canvas-agent-review-z", summary="Review: snug", start=at(13, 45), end=at(14))
    lane = dashboard._timeline([snug, hour], [], at(12), {}, {})
    assert "<li class='blk pin s24 d1' title='Review: snug 13:45–14:00'>" in lane and " lw" not in lane
    # Items that do overlap share the width side by side; the rest of the day keeps it whole.
    clash = CalendarEvent(uid="own-c", summary="Clash", start=at(14, 30), end=at(15, 30))
    lane = dashboard._timeline([review, hour, clash], [], at(12), {}, {})
    assert "<li class='blk s25 d4 lw2 lx0' title='Study: Physics I 14:00–15:00'>" in lane
    assert "<li class='blk own s27 d4 lw2 lx1' title='Clash 14:30–15:30'>" in lane
    assert "<li class='blk pin s21 d2' title='Review: POL-1301 Levels of Analysis 13:00–13:15'>" in lane


def test_a_deadline_before_eight_does_not_pull_the_day_back_to_midnight():
    """In-house review, 2026-09-25: work due at 00:00 opened the window at
    00:00 again. Only the day's events set where it starts; an early
    deadline marks the first quarter and still names its time."""
    from studybuddy.calendar_sync import CalendarEvent
    day = datetime.combine(NOW.date(), datetime.min.time())
    due = CalendarEvent(uid="d", summary="PHY — Set", start=day, end=day + timedelta(days=1), all_day=True)
    html = dashboard._timeline([], [due], day.replace(hour=12), {}, {})
    assert "<div class='day h13'>" in html and "<li class='dl past s1' title='Set'>Due 00:00 · Set</li>" in html


def test_a_deadlines_time_comes_from_its_description_without_an_assignment():
    """The fallback: no assignment for the link, so the "due HH:MM" the
    description opens with; and a due_at on another day is not trusted."""
    from types import SimpleNamespace
    from studybuddy.calendar_sync import CalendarEvent
    day = datetime.combine(NOW.date(), datetime.min.time())
    url = "https://yu.instructure.com/courses/1/assignments/2"
    e = CalendarEvent(uid="d", summary="PHY — Set", start=day, end=day + timedelta(days=1), all_day=True,
                      description=f"due 22:45; 10 points\n{url}")
    assert dashboard._due_time(e, SimpleNamespace(assignments={}, tz=dashboard.CAMPUS)) == day.replace(hour=22, minute=45)
    moved = SimpleNamespace(assignments={url: {"due_at": "2026-09-15T14:00:00Z"}}, tz=dashboard.CAMPUS)
    assert dashboard._due_time(e, moved) == day.replace(hour=22, minute=45)


def test_a_class_page_holds_six_tabs(owner_engine, app_engine, client):
    """Decision 2026-09-29, classes hold everything: Assignments, Lecture
    notes, Week summaries, Flashcards, Quizzes and Mock exams on one page,
    each tab its own list, filtered by the class picked in the nav; the
    counts and the title follow the class. Folders of 2026-09-17 before."""
    from studybuddy_server import srs
    sid = _seed(owner_engine, app_engine, client)
    sat = datetime(2026, 9, 19, 10, 0)
    page = dashboard.render(dashboard.load(app_engine, sid, sat), sat, "now", "c")
    only = _only(page, "classes")
    # The radios sit with the page radios, before the nav; Assignments is the tab a click opens.
    assert page.index("id=clf-assignments") < page.index("<nav class=rail") and page.index("id=cl-1 ") < page.index("<nav class=rail")
    assert ("<input type=radio name=clf id=clf-assignments class=foldin checked><input type=radio name=clf id=clf-lectures class=foldin>"
            "<input type=radio name=clf id=clf-weeks class=foldin><input type=radio name=clf id=clf-cards class=foldin>"
            "<input type=radio name=clf id=clf-quizzes class=foldin><input type=radio name=clf id=clf-exams class=foldin>") in page
    names = re.findall(r"<span class=fname>([^<]+)</span>", only)
    assert names == ["Assignments", "Lecture notes", "Week summaries", "Flashcards", "Quizzes", "Mock exams"]
    # A count per class, the stylesheet shows the picked one's.
    assert ("<label class=folder for='clf-lectures'><span class=fname>Lecture notes</span>"
            "<span class='fcount kall'>1</span><span class='fcount k1'>1</span></label>") in only
    assert "<div class=pagehead><h1><span class='ph k1'>Physics I</span></h1></div>" in only     # a class's title, nothing under it
    # The nav: Today, All classes and each class opening Assignments; Status is shelved (2026-09-29).
    nav = re.search(r"<div class=tabs>(.*?)</div>", page, re.S).group(1)
    assert nav.index("for=pg-now") < nav.index("cl-all") < nav.index("cl-1") and "for=pg-status" not in nav
    assert ("<label class='pgbtn rcl k1' for=pg-classes data-rail='clf-assignments cl-1'>"
            "<span class='cdot ci-") in nav and "<span class=cn aria-hidden=true>PHY</span><span class=cfull>Physics I</span></label>" in nav
    lectures = only.split("<div class='list f-lectures'>")[1].split("<div class='list f-weeks'>")[0]
    weeks = only.split("<div class='list f-weeks'>")[1]
    assert "Chapter 2" in lectures and "Read notes" in lectures and "Lectures of week 4" not in lectures
    assert "Lectures of week 4" in weeks and "Read the week" in weeks
    cards, quizzes, exams = only.split("<div class='list f-cards'>")[1].split("<div class='list f-")
    assert "No mock papers yet" in exams and "<article" not in exams
    assert "<h2 class=grph>This week<span>Week 4 · 1 quiz</span></h2>" in quizzes and "Show quiz · 1" in quizzes
    assert "No cards yet." in cards and "Anki export" not in cards and "<article" not in cards
    # A past week's quiz stays listed (Ari: nothing disappears on Monday).
    later = datetime(2026, 9, 23, 10, 0)
    quizzes = _only(dashboard.render(dashboard.load(app_engine, sid, later), later, "now", "c"), "classes").split(
        "<div class='list f-quizzes'>")[1].split("<div class='list f-")[0]
    assert "<h2 class=grph>Week of 14 Sep<span>" in quizzes
    # Cards due go in Flashcards by lecture, named with its class.
    srs.build_cards(app_engine, sid, sat.date())
    page = dashboard.render(dashboard.load(app_engine, sid, sat), sat, "review", "c")
    cards = _only(page, "classes").split("<div class='list f-cards'>")[1]
    assert "<h3 class=ntitle>Chapter 2</h3><span class='cname ncourse'>Physics I</span>" in cards and "ankinote" in cards
    assert "<span class=fname>Flashcards</span><span class='fcount kall'>1</span>" in page and "<h2>Review 1 flashcard</h2>" in page       # on Today too, as Do next (2026-10-01)
    # A mock paper for an exam six days out: under Mock exams, dated, the next one with its countdown.
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM work_items WHERE kind='notes'")).scalar_one()
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'mock_exam', :c, 'e1', 'PHY-1021: Midterm', :b, 'done') RETURNING id"),
                         {"s": sid, "c": course, "b": json.dumps({"exam": {"date": "2026-09-25", "title": "Midterm"}})}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'mock_exam', 1, 'e', '1. What is F?', '{}')"), {"s": sid, "i": item})
    page = dashboard.render(dashboard.load(app_engine, sid, sat), sat, "exams", "c")
    assert "id=clf-exams class=foldin checked" in page
    exams = _only(page, "classes").split("<div class='list f-exams'>")[1]
    assert "Fri 25 Sep" in exams and "<h3 class=ntitle>Midterm</h3>" in exams and "paper</a>" in exams
    assert "<article class='wk next due-week k1" in exams and "</svg>in 6 days</span></div>" in exams
    assert "class='hi fl" not in page                    # the line under a title is gone (Ari, 2026-09-30)
    # The stylesheet: a tab hides the other lists; a class hides other classes' rows in every tab.
    import pathlib
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    for f in ("assignments", "lectures", "weeks", "cards", "quizzes", "exams"):
        assert f"#clf-{f}:checked~.cols #cl .list:not(.f-{f})" in css
    assert "#pg-classes:checked~#cl-1:checked~.rail .rcl.k1" in css       # the nav marks the class picked
    assert "#due:not(:has(.row))>.emptynote,#rv .list:not(:has(.wk))>.emptynote,#nt .list:not(:has(.wk))>.emptynote{display:block}" in css
    js = pathlib.Path("src/studybuddy_server/static/studybuddy.js").read_text()
    assert 'getAttribute("data-rail").split(/\\s+/)' in js       # a nav class checks the tab and the class


def test_phone_bar_is_a_floating_pill_whose_classes_icon_opens_a_panel(owner_engine, app_engine, client):
    """The phone's bar (Ari, 2026-09-29, after rit3zh's tab bar): a floating
    glass pill, icons only but the current tab's name, and one Classes icon
    that grows a panel of the classes above the pill. A class opens its tabs.
    The desktop rail keeps each class."""
    sid = _seed(owner_engine, app_engine, client)
    sat = datetime(2026, 9, 19, 10, 0)
    page = dashboard.render(dashboard.load(app_engine, sid, sat), sat, "now", "c")
    tabs = page.split("<div class=tabs>")[1].split("</nav>")[0]
    assert tabs.count("class='pgbtn clsbtn'") == 1
    assert tabs.index("for=pg-inbox") < tabs.index("clsbtn") < tabs.index("'pgbtn rcl k1'") < tabs.index("id=clmenu")
    assert "<label class='pgbtn clsbtn' for=clmenu>" in tabs
    assert "<label class='pgbtn rcl k1' for=pg-classes" in tabs                     # the rail still lists each class
    # The classes fold under their head (decision 2026-10-01): open on load, every class inside the one panel,
    # and Assignments, the phone's panel and what follows outside it.
    fold = tabs.split("<div class=rclpanel><div class=rclinner>")[1].split("</div></div>")[0]
    assert tabs.count("id=clfold class=rclin checked>") == 1 and fold.count("'pgbtn rcl k") == tabs.count("'pgbtn rcl k") - 1
    assert "kall" not in fold and "clpanel" not in fold
    assert "<input type=checkbox id=clmenu class='menuin openin'><div class=clpanel>" in tabs
    panel = tabs.split("<div class=clpanel>")[1].split("</div>")[0]
    assert panel.count("<label class='clrow k") == 1
    assert "<label class='clrow k1' for=pg-classes data-rail='clf-assignments cl-1'>" in panel and "Physics I" in panel
    assert "cl-pick" not in page and "cpick" not in page and "clback" not in page    # the list page is gone
    # On a class, the Classes icon is the current tab.
    cls = dashboard.render(dashboard.load(app_engine, sid, sat), sat, "lectures", "c")
    assert "<label class='pgbtn clsbtn' for=clmenu aria-current=page>" in cls
    import pathlib
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    phone = "".join(css.split("@media(max-width:699px) and (min-height:481px){")[1:])
    assert ".rail .rcl:not(.kall){display:none}" in phone and ".rail .clsbtn{display:flex}" in phone
    assert "#clmenu:checked~.clpanel{display:block" in phone
    # A floating pill, no blur (motion stripped to light), except Today in Claude's glass (decision 2026-11-04),
    # whose every rule waits for html[data-sky] (test_glass_today.py).
    site = css[:css.index("/* Today in Claude sits on glass over the studybuddy")]
    assert "border-radius:999px" in phone and "backdrop-filter" not in site
    assert ".tabs .pgbtn>span{position:absolute;width:1px" in phone                  # icons alone: no tab is named in the bar
    assert ".phh,#cl-all:checked~.cols #due .ahead h2,section[data-page=inbox] .shead h2{display:block;position:static" in phone
    assert ".phh{display:none}" in css                                               # a laptop's rail names the page
    js = pathlib.Path("src/studybuddy_server/static/studybuddy.js").read_text()
    assert ".openin,.menubtn,.menu,.saybox,.clsbtn,.clpanel" in js                  # tapping Classes again closes it


def test_the_chosen_pill_slides_and_only_where_motion_is_wanted():
    """Decision 2026-09-30: one .slide per bar, moved by the script; the 150 ms lives only under no-preference."""
    import pathlib
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    js = pathlib.Path("src/studybuddy_server/static/studybuddy.js").read_text()
    assert 'BARS = ".ibf,.seg,.ftabs,.tabs"' in js and 's.className = "slide"' in js
    assert ".slide{display:none;" in css                                             # without the script the label keeps its ground
    rule = ".slide.go{transition:transform 150ms var(--ease),width 150ms var(--ease)}"
    assert css.count(".slide.go{") == 1 and "@media(prefers-reduced-motion:no-preference){\n  " + rule in css
    phone = "".join(css.split("@media(max-width:699px) and (min-height:481px){")[1:])
    assert ".tabs.sliding>.pgbtn[aria-current]{background:none}" in phone            # the rail on a laptop is rows, not pills
    assert "@media(min-width:761px){\n  .ftabs{position:relative}" in css             # a class's tabs slide as a bar, never as the phone's dropdown


def test_run_now_on_settings_says_what_happened_and_what_it_is_for(owner_engine, app_engine, client):
    """2026-09-16, Ari on two students' phones: he pressed Run now in Settings
    and nothing seemed to happen. On one it had run, in a minute, and the page
    said nothing; on the other the day's one run was already spent and the
    press was dropped without a word. And neither writes a note: that is the
    agent's. The tab now says all three."""
    sid = _seed(owner_engine, app_engine, client)
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "settings", "c")
    assert "<button>Refresh from Canvas</button>" in page and "Refresh reads Canvas once more today" in page and "Ran today" not in page
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on, status) VALUES (:s, 'now', :d, 'queued')"),
                  {"s": sid, "d": NOW.date()})
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "settings", "c")
    assert "queued" in page.lower() and "<button disabled>Refresh from Canvas</button>" in page
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE jobs SET status = 'done', updated_at = :at WHERE student_id = :s AND kind = 'now'"),
                  {"s": sid, "at": NOW.replace(hour=16, minute=57, tzinfo=dashboard.CAMPUS)})
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "settings", "c")
    # The name, 2026-09-17: a Claude routine has a Run now of its own, which
    # writes the waiting notes; StudyBuddy's button only refreshes Canvas, and two
    # buttons with one name sent Ari to the wrong one. StudyBuddy's says what it does.
    # The page may still name the agent's Run now, to send the student to it.
    assert "Run now</button>" not in page and "Refresh reads Canvas once more today" in page
    assert "Refreshed today at 16:57" in page and "tonight at 02:00" in page and "<button disabled>Refresh from Canvas</button>" in page


def test_a_refresh_after_midnight_is_found_on_a_utc_server(owner_engine, app_engine, client, monkeypatch):
    """The app hands load() New York's wall clock with no zone; Fly's clock is
    UTC. Read as the server's time, 01:00 Tuesday became 21:00 Monday in New
    York, and Settings looked for Monday's refresh until 04:00."""
    import time
    sid = _seed(owner_engine, app_engine, client)
    after_midnight = datetime(2026, 9, 15, 1, 0)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on, status) VALUES (:s, 'now', :d, 'queued')"),
                  {"s": sid, "d": after_midnight.date()})
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    try:
        page = dashboard.render(dashboard.load(app_engine, sid, after_midnight), after_midnight, "settings", "c")
    finally:
        monkeypatch.undo()
        time.tzset()
    assert "<button disabled>Refresh from Canvas</button>" in page


def test_the_silent_agent_notice_keeps_the_alerts_clock_when_work_waits(owner_engine, app_engine, client):
    """student U, 2026-09-17: the alert told Ari at 36 hours; student U's own Today said
    nothing for three days. With work waiting the student hears when Ari does."""
    sid = _seed(owner_engine, app_engine, client)

    def today() -> str:
        return dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                       "VALUES (:s, 'notes', 'h-quiet', 'Chapter 3', '{}')"), {"s": sid})
        c.execute(text("INSERT INTO oauth_clients (client_id, client_name, redirect_uris) VALUES ('cli-q', 'Claude', '[]') "
                       "ON CONFLICT DO NOTHING"))
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at) "
                       "VALUES ('tok-q-r', :s, 'cli-q', 'refresh', gen_random_uuid(), now() + interval '30 days')"), {"s": sid})
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at, last_used) "
                       "VALUES ('tok-q-a', :s, 'cli-q', 'access', gen_random_uuid(), now() + interval '1 hour', "
                       "now() - interval '20 hours')"), {"s": sid})
        c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status, changes) VALUES "
                       "(:s, 'connector', now() - interval '20 hours', now() - interval '20 hours', 'ok', '{}')"), {"s": sid})
    page = today()
    assert "waiting, and" not in page, "it called twenty hours ago: last night is not missed yet"
    # Codex pass 3, 2026-09-28: a working agent with new work is the ordinary
    # day, not an alarm, and the button is there for it all the same, once.
    assert "<h2>1 item waiting</h2>" in page and _on_today(page).count(">Run Finn now</a>") == 1 and "class=twarn" not in page
    with owner_engine.begin() as c:
        c.execute(text("UPDATE connector_tokens SET last_used = now() - interval '40 hours' WHERE token_hash = 'tok-q-a'"))
        c.execute(text("UPDATE runs SET started_at = now() - interval '40 hours' WHERE student_id = :s AND kind = 'connector'"),
                  {"s": sid})
    page = today()
    assert "<h2>1 item waiting</h2>" in page and "<p class=twarn>No call from Finn in two nights." in page
    assert _on_today(page).count(">Run Finn now</a>") == 1
    # Ari, 2026-10-01: the button is on Today whenever an agent is connected,
    # work waiting or not, so the silence banner points to it either way.
    # (Before: Codex pass 4, no button and no pointer with nothing waiting.)
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM work_items WHERE student_id = :s"), {"s": sid})
        c.execute(text("UPDATE runs SET started_at = now() - interval '4 days' WHERE student_id = :s AND kind = 'connector'"),
                  {"s": sid})
        c.execute(text("UPDATE connector_tokens SET last_used = now() - interval '4 days' WHERE token_hash = 'tok-q-a'"))
    page = today()
    assert "no run from finn in three nights" in page.lower() or "no call from finn" in page.lower()
    assert _on_today(page).count(">Run Finn now</a>") == 1 and "<h2>Nothing waiting</h2>" in _on_today(page)
    assert "A run now still reads your school mail." in _on_today(page)
    assert "schedule it nightly" in _on_today(page).lower()


def _on_today(page: str) -> str:
    """Today's own sections: the document carries every tab, and Settings
    has a Do my work button of its own (Codex pass 4)."""
    return "".join(re.findall(r"<section[^>]*data-page=now[^>]*>.*?</section>", page, re.S))




def test_an_agent_that_came_and_wrote_nothing_is_said_so(owner_engine, app_engine, client):
    """tasks/agent-call-log-plan.md: an agent that calls and writes nothing
    (a plan limit, a crash, every submit refused) read as a working one, and
    one that wrote without report_run read as silent for three nights."""
    sid = _seed(owner_engine, app_engine, client)

    def today() -> str:
        return dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")

    def called(tool: str, hours: int, ok: bool = True) -> None:
        with student_scope(app_engine, sid) as c:
            c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok) "
                           "VALUES (:s, now() - make_interval(hours => :h), :t, :ok)"), {"s": sid, "h": hours, "t": tool, "ok": ok})
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, created_at) "
                       "VALUES (:s, 'notes', 'h-idle', 'Chapter 4', '{}', now() - interval '10 hours')"), {"s": sid})
        c.execute(text("INSERT INTO oauth_clients (client_id, client_name, redirect_uris) VALUES ('cli-i', 'Claude', '[]') "
                       "ON CONFLICT DO NOTHING"))
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at) "
                       "VALUES ('tok-i-r', :s, 'cli-i', 'refresh', gen_random_uuid(), now() + interval '30 days')"), {"s": sid})
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at, last_used) "
                       "VALUES ('tok-i-a', :s, 'cli-i', 'access', gen_random_uuid(), now() + interval '1 hour', "
                       "now() - interval '5 hours')"), {"s": sid})
    called("whoami", 20)                                   # before the work existed: setup, not a failed night
    called("whoami", 6)                                    # a check from setup is not a run, whenever it came
    called("list_work", 0)                                 # a run in its first minutes has not failed
    assert "wrote nothing" not in today()
    called("list_work", 5)
    called("submit_notes", 5, ok=False)
    page = today()
    assert re.search(r"<p class=twarn>Finn connected \w{3} at \d\d:\d\d and wrote nothing\.</p>", page)
    assert "<h2>1 item waiting</h2>" in page and ">Run Finn now</a>" in page
    assert "no call from Finn" not in page and "no run from Finn" not in page and "never run" not in page
    called("submit_notes", 4)
    page = today()
    assert "wrote nothing" not in page
    assert "no run from Finn" not in page and "no call from Finn" not in page, "it wrote; no report_run is not silence"


def test_the_students_drive_folder_is_linked_from_notes_and_settings(owner_engine, app_engine, client):
    """Where the work is (Ari, 2026-09-17): the Notes tab, where a student looks
    for it, and one line in Settings. Nothing until the mirror has filed
    something, so there is never a dead link."""
    sid = _seed(owner_engine, app_engine, client)

    def tab(name: str) -> str:
        return _only(dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, name, "c"), name)
    assert "drive.google.com/drive/folders" not in tab("classes") and "drive.google.com" not in tab("settings")
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO drive_folders (student_id, scope, folder_id) VALUES "
                       "(:s, 'root', 'f-root'), (:s, 'term', 'f-term'), (:s, 'PHY-1021', 'f-phy')"), {"s": sid})
        c.execute(text("INSERT INTO course_docs (student_id, course_code, doc_id, doc_url, mirrored_hash) "
                       "VALUES (:s, 'PHY-1021', 'd', 'https://docs.google.com/document/d/d/edit', 'h')"), {"s": sid})
    notes = tab("classes")
    # The term's folder was in the line under the title, which is gone (Ari, 2026-09-30); a class's own folder and Settings keep theirs.
    assert "Open in Drive</a>" not in notes
    assert "<a href='https://drive.google.com/drive/folders/f-phy' target=_blank rel='noopener noreferrer'>Drive</a>" in notes
    settings = tab("settings")
    assert "<a href='https://drive.google.com/drive/folders/f-root' target=_blank rel='noopener noreferrer'>your Drive's StudyBuddy folder</a>" in settings


def test_today_leads_with_what_to_do_beside_what_comes_next(owner_engine, app_engine, client):
    # Decision 2026-09-30 (Today leads with what to do; supersedes the band and the two boxes of
    # 2026-09-25 and 2026-09-29): Do next beside whatever comes next on the day, then the day down
    # the left and one sheet on the right, Needs you first, the soonest things owed with each draft's state.
    sid = _seed(owner_engine, app_engine, client)
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    now = _only(page, "now")
    lead = now[now.index("<section class='wide tlead"):now.index("</section>", now.index("<section class='wide tlead"))]
    assert "heroimg" not in lead and "<img" not in lead and "today-hero" not in now
    assert "<p class=tk>Do next</p><h2>Review your draft of Problem set 2</h2>" in lead
    assert "<div class='tcard tnext next-due'>" in lead and "<h2>Problem set 2</h2>" in lead    # due before the class
    assert "acts wide" not in now and "class=act " not in now
    # No date headline or greeting: the page's own date shows on Today as on every tab.
    css = __import__("pathlib").Path("src/studybuddy_server/static/studybuddy.css").read_text()
    assert "mastdate>" not in now and "#pg-now:checked~.top{display:none}" not in css
    # The seed's one deadline: due 23:59 in New York on the 15th, tomorrow from Monday the 14th.
    full = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")    # _only stops at a nested </section>
    side = full[full.index("<section data-page=now id=side>"):].split("</section>")[0]
    assert "<li class='tn due-near'><span class=tnt>Problem set 2</span>" in side and "tomorrow</span>" in side
    assert "All assignments</label>" in side and "on Canvas</a>" in side and "Start with" not in side   # the agent's is on Assignments
    with student_scope(app_engine, sid) as c:
        # A submitted assignment is not owed, so it leaves Needs you.
        c.execute(text("UPDATE canvas_snapshots SET payload = :p WHERE endpoint = 'assignments' AND canvas_id = 5 AND student_id = :s"),
                  {"s": sid, "p": json.dumps({"id": 5, "name": "Problem set 2", "due_at": "2026-09-16T03:59:00Z",
                                              "html_url": "https://yu.instructure.com/courses/1/assignments/5",
                                              "submission": {"workflow_state": "submitted", "submitted_at": "2026-09-13T00:00:00Z"}})})
    full = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    side = full[full.index("<section data-page=now id=side>"):].split("</section>")[0]
    assert "<p class=tnight>Nothing due this week.</p>" in side and "Problem set 2" not in side   # What Finn did, its own sheet, still says it was written
    assert "Problem set 2" in full[full.index("<section data-page=now id=lastnight>"):full.index("<section data-page=now id=side>")]
    # Handed in, the deadline leaves the card: the next class comes next, with what its last
    # lecture covered and the way to the notes.
    now = _only(full, "now")
    lead = now[now.index("<section class='wide tlead"):now.index("</section>", now.index("<section class='wide tlead"))]
    assert "<div class='tcard tnext next-class'><p class=tk>Next class" in lead and "Physics I" in lead
    assert "<p class=tlast><b>Last time</b>Force equals mass times acceleration.</p>" in lead and "Read notes</label>" in lead
    # Two columns: the day on the left, the one sheet on the right (Inbox and Agent work left Today, 2026-09-29).
    cols = full[full.index("<section class='wide todaycols' data-page=now>"):]
    assert cols.index("<div class=tleft><section data-page=now id=yourday>") < cols.index("<div class=tright><section data-page=now id=lastnight>")
    assert cols.index("id=lastnight>") < cols.index("id=side>"), "What Finn did first, then Needs you (Ari, 2026-10-03)"
    cols = cols[:cols.index("<section data-page=inbox")]                               # the Inbox tab itself heads "Inbox"
    assert "<h2>Inbox</h2>" not in cols and "<h2>Agent work</h2>" not in cols
    assert ".tright>section{border:1px solid var(--rule);border-radius:14px;padding:16px 20px}" in css
    # On a phone the cards, then the day, then the sheets (Ari, 2026-10-03: the day under Run Finn now).
    assert ".todaycols,.tleft,.tright{display:contents}" in css
    # One twelve-column grid on a laptop, cards over sheets, one 16px gap (decision 2026-10-03, flush layout).
    assert ".todaycols{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:16px;align-items:stretch}" in css
    assert ".tleft{grid-column:span 4;display:flex;min-width:0}" in css and ".tright{grid-column:span 8}" in css
    assert ".tlead>.tcard{grid-column:span 4}" in css and ".tlead>.tcard:nth-child(3):last-child{grid-column:span 8}" in css
    assert "#pg-now:checked~.cols{row-gap:16px}" in css
    assert ".cols>.tlead{order:-3}.todaycols #yourday{order:-2}.todaycols #lastnight,.todaycols #side{order:-1}" in css
    assert "#runs{" not in css


def test_status_shows_absences_as_dots_only_when_both_numbers_are_known():
    """Redesign 2026-09-25: one dot per absence the syllabus allows, the
    estimate used filled, the excess said as +n; nothing when either the
    allowance or the estimate is missing, or the allowance is too long to
    count at a glance. The words beside them carry the same facts."""
    from studybuddy_server import status
    row = lambda **kw: status.Row("PHY-1021", "Physics I", "91.5% A-", "93% for A", [], True, "1 left", "", **kw)  # noqa: E731
    assert dashboard._absence_dots(row(tone="brass", allowed=3, missed=2)) == (
        "<span class=dots aria-hidden=true><i class=u></i><i class=u></i><i></i></span>")
    assert dashboard._absence_dots(row(allowed=2, missed=3)).endswith("<i class=u></i><i class=u></i><b>+1</b></span>")
    assert dashboard._absence_dots(row(allowed=None, missed=1)) == dashboard._absence_dots(row(allowed=3, missed=None)) == ""
    assert dashboard._absence_dots(row(allowed=20, missed=1)) == ""


def test_school_mail_keeps_three_days_and_done_clears_a_message(owner_engine, app_engine, client):
    """Ari, 2026-09-28: the mail section never cleared. A message about a
    class stayed fourteen days whether or not it had been dealt with. Now
    every line keeps three days, Done takes one off at once, and the agent
    reporting the same message again does not bring it back."""
    from studybuddy_server import tools
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO mail_reports (student_id, message_key, sender, subject, received_at, category, summary) "
                       "VALUES (:s, 'fresh', 'Registrar <r@yu.edu>', 'Room change', now() - interval '3 hours', 'schedule', 'Moves.'), "
                       "(:s, 'older', 'Dean <d@yu.edu>', 'Old exam note', now() - interval '4 days', 'exam', 'Old.'), "
                       "(:s, 'stale', 'Dean <d@yu.edu>', 'Ancient note', now() - interval '15 days', 'exam', 'Gone.')"), {"s": sid})
    # The mail lives in the Inbox tab since Today dropped its card (Ari, 2026-09-29).
    home = client.get("/").text
    mail = _only(home, "inbox")
    assert "<b>Room change</b>" in mail and "Room change" not in _only(home, "now")
    assert "name=key value='fresh'" in mail

    r = client.post("/mail/done", data={"csrf": _csrf(client), "key": "fresh"})
    assert r.status_code == 303 and r.headers["location"] == "/?mail=1#mail"
    page = client.get("/?mail=1").text
    assert "<b>Room change</b>" not in _only(page, "inbox")

    again = tools.SubmitMailReport(items=[tools.MailItem(message_id="fresh", sender="Registrar <r@yu.edu>",
                                                         subject="Room change", received=datetime.now().astimezone(),
                                                         category="schedule", summary="Moves.")])
    tools.submit_mail_report(app_engine, sid, again)
    assert "<b>Room change</b>" not in _only(client.get("/").text, "now")
    assert "Old exam note" in _only(client.get("/").text, "inbox")   # four days: off Today, still in the Inbox
    with student_scope(app_engine, sid) as c:      # the fifteen-day-old line aged out when the agent reported
        assert c.execute(text("SELECT count(*) FROM mail_reports WHERE message_key = 'stale'")).scalar_one() == 0
    assert client.post("/mail/done", data={"csrf": "wrong", "key": "fresh"}).status_code == 403


def test_empty_school_mail_opens_on_how_to_connect_gmail():
    """Ari, 2026-09-28: students add Gmail to their agent from the app once
    set up, so an empty mail section says how, and is open: folded shut, the
    note never showed. The link is the connected agent's own connector page."""
    def view(agent: str) -> dashboard.View:
        return dashboard.View(student={}, prefs={"agent": agent}, courses=[], events=[], items=[],
                              last_run=None, token_expires=None)
    claude = dashboard._mail(view("claude"))
    assert "<details class=mfold open>" in claude and "Connect Gmail</a> with your school account." in claude
    assert "href='https://claude.ai/customize/connectors' target=_blank" in claude   # Claude moved the page (2026-10-01)
    chatgpt = dashboard._mail(view("chatgpt"))
    assert "<details class=mfold open>" in chatgpt and "<b>Plugins</b>" in chatgpt and "claude.ai" not in chatgpt
    assert dashboard._mail(view("muse")) == claude, "a saved Muse (retired 2026-10-03) reads as Claude"
    # Connected and still empty reads as broken (Ari, 2026-10-01): say which account, and when it fills.
    for card in (claude, chatgpt):
        assert ("A personal Gmail works once your school mail forwards to it. "
                "Email shows here after Finn's next run. <label class=golab for=pg-connections>See Connections</label></p>") in card
    # The agent connected, not the preference (alight, 2026-09-29: on another
    # agent, a preference left at Claude, and the note sent him to claude.ai).
    connected = dashboard.View(student={"agents": {"chatgpt"}}, prefs={"agent": "claude"}, courses=[], events=[],
                               items=[], last_run=None, token_expires=None)
    on_chatgpt = dashboard._mail(connected)
    assert "<b>Plugins</b>" in on_chatgpt and "claude.ai" not in on_chatgpt
    # The agent reported, with nothing to show (2026-10-01): no how-to, and the fold stays shut.
    read = dashboard.View(student={"mail_read_at": datetime(2026, 10, 1, 6, 10, tzinfo=timezone.utc)},
                          prefs={"agent": "claude"}, courses=[], events=[], items=[], last_run=None, token_expires=None)
    quiet = dashboard._mail(read)
    assert "Connect Gmail" not in quiet and "<details class=mfold>" in quiet
    assert "Finn read your school mail Thu 1 Oct at 02:10. Nothing new about a class.</p>" in quiet


def test_today_shows_runs_and_the_sidebar_lists_the_classes(owner_engine, app_engine, client):
    """The sky-blue blend (decision 2026-09-29): Runs replaces Written
    overnight, one row per item with its state in words, and the rail lists
    each class, opening Notes filtered to it."""
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()
        for title, status, why in (("PHY-1021: Chapter 10", "claimed", None), ("PHY-1021: Chapter 11", "queued", None),
                                   ("PHY-1021: Lab 3", "needs_you", "the syllabus allows checking only")):
            c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status, needs_you) "
                           "VALUES (:s, 'notes', :c, :h, :t, '{}', :st, :w)"),
                      {"s": sid, "c": course, "h": f"h-{title}", "t": title, "st": status, "w": why})
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'notes', :c, 'h-ch9', 'PHY-1021: Chapter 9', '{}', 'done') RETURNING id"),
                         {"s": sid, "c": course}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'c-ch9', '# Ch 9', '{}', '2026-09-14 06:14-04')"), {"s": sid, "i": item})
        # Chapter 10 has a first version and is being redrafted: it shows once, as running.
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                       "SELECT :s, id, 'notes', 1, 'c-ch10', '# Ch 10', '{}', '2026-09-14 05:00-04' FROM work_items "
                       "WHERE student_id = :s AND title = 'PHY-1021: Chapter 10'"), {"s": sid})
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    now = _only(page, "now")
    assert "Written overnight" not in page and "<h2>Agent work</h2>" not in now      # Agent work left Today (2026-09-29)
    assert "the syllabus allows checking only" in _only(page, "inbox")
    # Needs you, Runs and the mail are one column now: no aside beside Needs you.
    assert "section class='aside stack'" not in page
    # The rail's classes: one row per course, opening Notes on that course's filter.
    assert ("<label class='pgbtn rcl kall' for=pg-classes data-rail='clf-assignments cl-all'>" in page and "<input type=checkbox id=clfold class=rclin checked><label class=rclsh for=clfold>Classes" + dashboard.CHEVRON_ICON
            + "</label><div class=rclpanel><div class=rclinner><label class='pgbtn rcl k" in page
            and "<span class=cfull>Physics I</span></label>" in page)






def test_the_sidebar_opens_the_slot_notes_gives_a_repeated_code(owner_engine, app_engine, client):
    """Codex, 2026-09-29: two sections of one course share a code; the
    sidebar lists it once, on the slot Notes files its rows under."""
    sid = _seed(owner_engine, app_engine, client)
    cid = 950000 + uuid.uuid4().int % 900_000_000
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'PHY-1021-262', 'Physics I lab') RETURNING id"), {"u": uni, "c": cid}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    nav = re.search(r"<div class=tabs>(.*?)</div>", page, re.S).group(1)
    assert nav.count("'pgbtn rcl k") == 2 and "data-rail='clf-assignments cl-2'" in nav      # All classes, and the one code






def test_every_tab_has_an_address_and_two_classes_of_one_subject_read_apart(owner_engine, app_engine, client):
    """In-house review, 2026-09-29: the page wrote ?tab=classes after a class
    was picked, which reloaded on Lecture notes; feedback from ?tab=due came
    back to Lecture notes; PHY-1021 and PHY-2010 both read PHY on a phone."""
    sid = _seed(owner_engine, app_engine, client)
    cid = 950000 + uuid.uuid4().int % 900_000_000
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'PHY-2010-261', 'Modern Physics') RETURNING id"), {"u": uni, "c": cid}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
    view = dashboard.load(app_engine, sid, NOW)
    for tab in ("assignments", "lectures", "weeks", "cards", "quizzes", "exams"):
        page = dashboard.render(view, NOW, tab, "c")
        assert f"id=clf-{tab} class=foldin checked" in page and "id=pg-classes class=pgin checked" in page
        assert f"<input type=hidden name=tab value='{tab}'>" in page          # feedback comes back to the same tab
    assert "<input type=hidden name=tab value='assignments'>" in dashboard.render(view, NOW, "due", "c")
    nav = re.search(r"<div class=tabs>(.*?)</div>", dashboard.render(view, NOW, "now", "c"), re.S).group(1)
    assert "<span class=cfull>Physics I</span>" in nav and "<span class=cfull>Modern Physics</span>" in nav   # read aloud at every width
    assert "<span class=cn aria-hidden=true>1021</span>" in nav and "<span class=cn aria-hidden=true>2010</span>" in nav
    assert "<span class=cn aria-hidden=true>PHY</span>" not in nav
    import pathlib
    js = pathlib.Path("src/studybuddy_server/static/studybuddy.js").read_text()
    assert 'if (tab === "classes") {' in js and 'r.dispatchEvent(new Event("change", { bubbles: true }))' in js
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    assert ".pagehead .fl" not in css                    # the line under a title is gone (Ari, 2026-09-30)


def test_assignments_is_the_due_list_across_every_class():
    """Ari, 2026-09-29: instead of All classes, Assignments, which displays
    all the upcoming assignments and nothing else; the stylesheet hides the
    tabs and every other list while All is picked."""
    import pathlib
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    assert "#cl-all:checked~.cols section[data-page=classes] .folders,#cl-all:checked~.cols #cl .list:not(.f-assignments){display:none}" in css


def test_every_animation_waits_for_no_preference():
    """Decision 2026-09-29 (motion from transitions.dev): folds, the notes'
    skeleton, the switch, the shake and the check all move, and none of it
    for a student who asked for less motion. Every animation in the
    stylesheet sits inside the no-preference query, and
    the script asks the same query before it animates anything."""
    import pathlib
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    outside, depth, guarded, i = [], 0, [], 0
    for m in re.finditer(r"@media[^{]*\{|\{|\}|animation:[^;}]+", css):
        tok = m.group(0)
        if tok.startswith("@media"):
            guarded.append((depth, "prefers-reduced-motion:no-preference" in tok.replace(" ", "")))
            depth += 1
        elif tok == "{":
            depth += 1
        elif tok == "}":
            depth -= 1
            while guarded and guarded[-1][0] >= depth:
                guarded.pop()
        elif not any(g for _, g in guarded):
            outside.append(tok)
    assert outside == []
    js = pathlib.Path("src/studybuddy_server/static/studybuddy.js").read_text()
    assert 'matchMedia("(prefers-reduced-motion: reduce)")' in js and "M.still()" in js


def test_chip_times_read_as_google_calendar_writes_them():
    """In-house review, 2026-09-29: _span12 around noon and midnight."""
    at = lambda h, m=0: datetime(2026, 9, 16) + timedelta(hours=h, minutes=m)
    assert dashboard._span12(at(11, 30), at(12)) == "11:30am – 12pm"
    assert dashboard._span12(at(12), at(13)) == "12 – 1pm"
    assert dashboard._span12(at(0), at(1)) == "12 – 1am"
    assert dashboard._span12(at(23), at(24)) == "11pm – 12am"
    assert dashboard._span12(at(10, 5), at(11, 15)) == "10:05 – 11:15am"
    css = __import__("pathlib").Path("src/studybuddy_server/static/studybuddy.css").read_text()
    assert ".day{padding-bottom:12px}" in css      # the last row's 23:59 tag is not cut off


def test_the_status_page_is_shelved(owner_engine, app_engine, client):
    """Ari, 2026-09-29: Status is not working properly, so it is off the rail
    and out of the page; ?tab=status opens Today. Its code, and the grades
    the connector's get_grades reads from the same card, stay."""
    sid = _seed(owner_engine, app_engine, client)
    page = client.get("/?tab=status").text
    assert "id=pg-status" not in page and "for=pg-status" not in page and "data-page=status" not in page
    assert "<input type=radio name=pg id=pg-now class=pgin checked>" in page
    assert "status" not in dashboard.TABS and dashboard.load(app_engine, sid, NOW).card is not None


def test_the_self_test_inside_the_reader_is_not_styled_as_its_button():
    """Ari, 2026-09-30: the quiz inside the notes fell off the page. The
    reader opens inside the row's .nlinks, and `.nlinks .rdr summary` made
    every question a one-line nowrap pill. Only the reader's own summary is
    the button; long questions, choices and answers wrap."""
    css = Path("src/studybuddy_server/static/studybuddy.css").read_text()
    assert ".nlinks .rdr summary" not in css and ".nlinks .rdr>summary" in css
    assert re.search(r"\.qq,\.qcs li,\.qa\{[^}]*overflow-wrap:anywhere", css)
    # The answer is read, so it is ink, not the dim grey (Ari, 2026-09-30).
    assert re.search(r"\.qa\{[^}]*color:var\(--ink\)", css)


def test_today_lists_what_only_the_student_can_do(owner_engine, app_engine, client):
    """Decision 2026-10-29: a set in a publisher's tool is the student's to do there. It leaves Needs you for
    its own Only you list, and its link says where it opens, never the tool's own address."""
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = :p WHERE endpoint = 'assignments' AND canvas_id = 5 AND student_id = :s"),
                  {"s": sid, "p": json.dumps({"id": 5, "name": "Problem set 2", "due_at": "2026-09-16T03:59:00Z",
                                              "points_possible": 11, "submission_types": ["external_tool"],
                                              "external_tool_tag_attributes": {"url": "https://ng.cengage.com/x"},
                                              "html_url": "https://yu.instructure.com/courses/1/assignments/5"})})
    full = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    side = full[full.index("<section data-page=now id=side>"):].split("</section>")[0]
    needs, mine = side.split("<h2>Only you</h2>")
    assert "Problem set 2" not in needs and "Problem set 2" in mine
    # A draft with a form to send is still the student's draft to read: it stays in Needs you (train 8 review).
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = :p WHERE endpoint = 'assignments' AND canvas_id = 5 AND student_id = :s"),
                  {"s": sid, "p": json.dumps({"id": 5, "name": "Problem set 2", "due_at": "2026-09-16T03:59:00Z",
                                              "points_possible": 11, "submission_types": ["online_upload"],
                                              "description": "<a href='https://forms.gle/abc'>sign up</a>",
                                              "html_url": "https://yu.instructure.com/courses/1/assignments/5"})})
    full = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    side = full[full.index("<section data-page=now id=side>"):].split("</section>")[0]
    assert "Problem set 2" in side and "<h2>Only you</h2>" not in side
    assert ("<a href='https://yu.instructure.com/courses/1/assignments/5' target=_blank rel='noopener noreferrer'>"
            "Open in MindTap</a>") in mine
    assert "ng.cengage.com" not in side


def test_each_draft_state_has_a_short_label_and_its_tab():
    """Assignments as a dated list (Ari, 2026-09-30): the state is a short
    label in its own column, the sentence behind it on hover, and a tab."""
    it = lambda **k: {"submission_id": None, "status": "queued", "needs_you": None, **k}  # noqa: E731
    cases = [((it(submission_id=uuid.uuid4()), None), "Draft ready", "ready"),
             ((it(status="needs_you", needs_you="pick a topic"), None), "Waiting on you", "open"),
             ((it(), None), "Staged tonight", "staged"),
             ((None, {"submission_types": ["on_paper"], "points_possible": 10}), "Nothing to hand in", "open"),
             ((None, {"submission_types": ["online_upload"], "points_possible": 10,
                      "submission": {"workflow_state": "submitted"}}), "Handed in", "open"),
             ((None, None), "Not staged yet", "open")]
    # Work only the student can do (decision 2026-10-29): a prep sheet is ready, or it is theirs alone.
    mindtap = {"submission_types": ["external_tool"], "points_possible": 11,
               "external_tool_tag_attributes": {"url": "https://ng.cengage.com/launch"}}
    cases += [((it(submission_id=uuid.uuid4(), task="prep"), mindtap), "Prep ready", "ready"),
              # Staged as an ordinary draft before the set moved into a tool: still the draft it was (train 8 review).
              ((it(submission_id=uuid.uuid4()), mindtap), "Draft ready", "ready"),
              ((None, mindtap), "Only you", "open")]
    for args, label, tab in cases:
        got, why, st = dashboard._due_status(*args)
        assert got.endswith(label) and st == tab and why
    assert "pick a topic" in dashboard._due_status(it(status="needs_you", needs_you="pick a topic"), None)[1]
    assert "Do it in MindTap" in dashboard._due_status(None, mindtap)[1]


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")


def test_in_chatgpt_a_silent_agent_is_set_up_overnight_in_one_press():
    """2026-10-06: three ChatGPT students' nights were never scheduled, though whoami asked the agent to. In
    ChatGPT the card's link carries the ask for the five hourly runs; the page sends it as the student's words."""
    from types import SimpleNamespace
    from urllib.parse import quote
    from studybuddy_server import mcp
    view = SimpleNamespace(tz=dashboard.CAMPUS, last_run={"status": "ok"}, agent_run=None, in_claude=True,
                           prefs={"agent_path": True, "agent": "chatgpt", "run_hour": 2, "run_tz": None},
                           student={"staged": 9, "connector_runs_3d": 0, "wrote_3d": 0, "agent_quiet_hours": None,
                                    "timezone": "America/New_York"})
    warn = dashboard._finn_warn(view)
    ask = mcp.schedule_ask(mcp.night_times(2, "America/New_York", 5))
    assert f"href='https://chatgpt.com/?q={quote(ask, safe='')}'>Set it up to run overnight</a>" in warn
    assert "04:00" in ask and "07:00" in ask and mcp.TASK_TEMPLATE in ask
    view.prefs["agent"] = "claude"
    warn = dashboard._finn_warn(view)
    one = mcp.schedule_ask(mcp.night_times(2, "America/New_York", 1))
    assert "Schedule it nightly" not in warn
    assert f"data-copies='{dashboard.esc(one)}'>Copy the ask</button>" in warn, "Claude's page cannot open claude.ai: it copies"


def test_in_claude_an_unscheduled_night_is_asked_for_from_the_first_day():
    """Ari, 2026-10-08: a Claude student's night went unscheduled and nothing asked until two silent nights.
    The Finn card offers the ask until a run closes in the student's night; a daytime run is no schedule."""
    from types import SimpleNamespace
    from studybuddy_server import mcp
    day = datetime(2026, 10, 7, 11, 56, tzinfo=timezone.utc)          # 07:56 in New York
    view = SimpleNamespace(tz=dashboard.CAMPUS, last_run=None, agent_run={"finished_at": day}, in_claude=True, first=False, items=[], setup=None,
                           prefs={"agent_path": True, "agent": "claude", "run_hour": 2, "run_tz": None},
                           student={"connected": 1, "staged": 22, "connector_runs_3d": 1, "wrote_3d": 3,
                                    "agent_quiet_hours": 2, "timezone": "America/New_York", "reports_36h": [day]})
    card = dashboard._finn(view)
    ask = mcp.schedule_ask(mcp.night_times(2, "America/New_York", 1))
    assert "Not set to run overnight yet." in card and f"data-copies='{dashboard.esc(ask)}'" in card
    view.student["reports_36h"] = [datetime(2026, 10, 8, 6, 30, tzinfo=timezone.utc)]   # 02:30 in New York
    assert "Not set to run overnight yet." in dashboard._finn(view), "before the agent's hour: whoami's night is 03-06"
    view.student["reports_36h"] = [datetime(2026, 10, 8, 10, 30, tzinfo=timezone.utc)]  # 06:30 in New York
    assert "Not set to run overnight yet." not in dashboard._finn(view)
    view.student["reports_36h"], view.prefs["agent"] = [day], "chatgpt"
    assert "Not set to run overnight yet." not in dashboard._finn(view), "ChatGPT has its own one-press link"


def test_the_dolphin_waves_on_the_card_only_when_finn_needs_the_student():
    """Ari, 2026-10-14 (ChatGPT's five states): a warning is something to do, so the card's Finn waves."""
    from types import SimpleNamespace
    view = SimpleNamespace(tz=dashboard.CAMPUS, last_run={"status": "ok"}, agent_run=None, in_claude=True, first=False, setup=None,
                           items=[], prefs={"agent_path": True, "agent": "chatgpt", "run_hour": 2, "run_tz": None},
                           student={"connected": 1, "staged": 9, "connector_runs_3d": 0, "wrote_3d": 0,
                                    "agent_quiet_hours": None, "timezone": "America/New_York"})
    assert dashboard._finn_warn(view)
    card = dashboard._finn(view)
    assert card.startswith("<div class='tcard tfinn' data-finn=input><p class=tk><svg class='finn'")
    view.student.update(connector_runs_3d=1, wrote_3d=3, agent_quiet_hours=2)
    assert not dashboard._finn_warn(view) and "data-finn" not in dashboard._finn(view)


def test_a_new_agent_that_called_minutes_ago_has_not_finished_a_run_not_missed_two_nights(client, app_engine, owner_engine):
    """Ari, 2026-10-10: a student set up minutes ago saw "No call from Finn in two nights" on the first Today.
    The agent had called (setup's whoami) and never run; nothing was missed yet."""
    sid = _seed(owner_engine, app_engine, client)
    with owner_engine.begin() as c:      # a new student: nothing written yet
        c.execute(text("DELETE FROM submissions WHERE student_id = :s"), {"s": sid})
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                       "VALUES (:s, 'notes', 'h-new', 'Chapter 1', '{}')"), {"s": sid})
        c.execute(text("INSERT INTO oauth_clients (client_id, client_name, redirect_uris) VALUES ('cli-n', 'ChatGPT', '[]') "
                       "ON CONFLICT DO NOTHING"))
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at) "
                       "VALUES ('tok-n-r', :s, 'cli-n', 'refresh', gen_random_uuid(), now() + interval '30 days')"), {"s": sid})
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at, last_used) "
                       "VALUES ('tok-n-a', :s, 'cli-n', 'access', gen_random_uuid(), now() + interval '1 hour', "
                       "now() - interval '5 minutes')"), {"s": sid})
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c")
    assert "in two nights" not in page and "<p class=twarn>Finn has not finished a run yet." in page


def test_a_note_written_on_sunday_night_is_listed_though_its_utc_date_is_monday():
    """Train 13, shard 05: 2026-11-02 04:40 UTC is Sunday night on campus, so the note's own date is a week
    ahead of `today` and the chapter vanished until Monday. A week a label names can still be ahead."""
    from datetime import date, datetime, timezone
    from uuid import uuid4

    from studybuddy_server import weekly

    def note(title: str) -> dict:
        return {"id": uuid4(), "kind": "notes", "content": "# Notes", "meta": {}, "title": title,
                "code": "ART-2000", "name": "Art", "term_start": None,
                "first_at": datetime(2026, 11, 2, 4, 40, tzinfo=timezone.utc)}

    sunday = date(2026, 11, 1)
    rows = [note("ART-2000: Reading: Gombrich"), note("ART-2000: Week of 2026-11-02")]
    listed = weekly.chapters(None, None, sunday, rows)
    assert [(c.label, c.monday) for c in listed] == [("Reading: Gombrich", date(2026, 10, 26))]
    assert [g.titles for g in weekly.groups(None, None, sunday, rows)] == [["Reading: Gombrich"]]
