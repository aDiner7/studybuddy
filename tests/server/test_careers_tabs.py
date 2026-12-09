"""Careers' Tracker (decision 2026-10-26, which folds in the Applications, People and Companies tabs of 2026-10-20):
every application and message that has gone out, grouped by where it stands, each row opening on what came back. The
student sets an application's status on the page; their word wins over what the agent read."""
import re
import uuid

from sqlalchemy import text

from studybuddy_server import careers
from studybuddy_server.db import student_scope
from tests.server.test_careers import _admin, _sid
from tests.server.test_connector import _csrf

CLAY = "https://clay.example/team"


def _seeded(owner_engine, app_engine, billing_engine, migrated_db):
    """An admin with Careers on: Clay applied to and interviewing, Ramp applied to with no answer, Figma not applied
    to; a hiring manager at Clay with a LinkedIn message drafted, a recruiter at Ramp written to; Clay's note."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET careers_on = true WHERE student_id = :s"), {"s": sid})
        for key, title, company, sent in (("li:1", "Software Engineer Intern", "Clay", "3 days"),
                                          ("li:2", "Frontend Intern", "Ramp", "9 days"),
                                          ("li:3", "Product Intern", "Figma", None)):
            c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, link, source, received_at, "
                           "sent_at) VALUES (:s, :k, :t, :c, 'New York, NY', 'https://www.linkedin.com/jobs/view/1', 'alert', "
                           "now(), CASE WHEN CAST(:d AS text) IS NULL THEN NULL ELSE now() - CAST(:d AS interval) END)"),
                      {"s": sid, "k": key, "t": title, "c": company, "d": sent})
        c.execute(text("INSERT INTO job_outcomes (student_id, lead_key, outcome, by_whom, sender, subject, at, last_at, "
                       "interview_at, interviewers) VALUES (:s, 'li:1', 'interview', 'agent', 'jobs@clay.com', "
                       "'Clay <b>interview</b> invite', now() - interval '1 day', now() - interval '1 day', "
                       "'2026-10-28T15:00:00+00', ARRAY['Ana Lee'])"), {"s": sid})
        c.execute(text("INSERT INTO people (student_id, person_key, name, title, company, company_key, archetype, "
                       "source_url, linkedin_url, email, email_basis) VALUES (:s, 'p:ana', 'Ana Lee', 'Engineering Manager', "
                       "'Clay', 'clay', 'hiring_manager', :u, 'https://www.linkedin.com/in/ana', NULL, NULL), "
                       "(:s, 'p:sam', 'Sam Okafor', 'Recruiter', 'Ramp', 'ramp', 'recruiter', :u, NULL, "
                       "'sam@ramp.com', 'guessed')"), {"s": sid, "u": CLAY})
        c.execute(text("INSERT INTO outreach (student_id, ref, channel, status, drafted, message) VALUES "
                       "(:s, 'p:ana', 'linkedin', 'drafted', 1, 'Hi Ana, a question about your team.')"), {"s": sid})
        c.execute(text("INSERT INTO outreach (student_id, ref, channel, status, sends, drafted) VALUES "
                       "(:s, 'p:sam', 'email', 'sent', ARRAY[now() - interval '2 days'], 1)"), {"s": sid})
        c.execute(text("INSERT INTO company_notes (student_id, company_key, company, note, sources) VALUES "
                       "(:s, 'clay', 'Clay', 'Clay builds data tools for growth teams.', ARRAY['https://clay.com/about'])"),
                  {"s": sid})
    return boss, sid


def _row(page: str, key: str) -> str:
    return page.split(f"id={careers.anchor(key)}>")[1].split("</details></div>")[0]


def _heads(page: str) -> dict[str, int]:
    """Tracker's board columns and message groups with anything in them, by name."""
    return {m[0]: int(m[1]) for m in re.findall(r"<h2 id=(?:t-\d-h|c-\d)>([^<]+) <span>(\d+)</span></h2>", page) if int(m[1])}


def test_the_tabs_are_under_the_heading_on_every_careers_page(owner_engine, app_engine, billing_engine, migrated_db):
    boss, _ = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    for path, name in (("/careers", "Up next"), ("/careers/tracker", "Tracker"), ("/careers/info", "Info"),
                       ("/careers/connectors", "Connectors")):
        page = boss.get(path).text
        tabs = page.split("<nav class=ctabs aria-label=Careers>")[1].split("</nav>")[0]
        assert f"<a href='{path}' aria-current=page>{name}</a>" in tabs, path
        assert tabs.count("<a ") == 4 and " style=" not in page
    # The old tabs' addresses are Tracker now; a link's fragment is the browser's to keep.
    for old, to in (("/careers/applications", "/careers/tracker"), ("/careers/people", "/careers/tracker"),
                    ("/careers/companies", "/careers/tracker")):
        r = boss.get(old, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == to, old


def test_tracker_groups_what_went_out_with_what_came_back(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    page = boss.get("/careers/tracker").text
    # Clay's interview, and Ramp's application and Sam's email both waiting. Ana's message is written, not sent: it is
    # Up next's. Figma was never applied to.
    # The board (decision 2026-10-26): Clay in Interview, Ramp in Applied; Sam's email waits under Messages.
    assert _heads(page) == {"Applied": 1, "Interview": 1, "Waiting": 1}
    assert "<div class=cxboard>" in page and page.index("<div class=cxboard>") < page.index("<h2 class=cxsub>Messages</h2>")
    assert "Figma" not in page and f"id={careers.anchor('p:ana')}>" not in page
    clay = _row(page, "li:1")
    assert "<b>Clay</b>" in clay and "Interview" in clay
    assert "Clay &lt;b&gt;interview&lt;/b&gt; invite" in clay and "<b>interview</b>" not in clay   # the subject, escaped
    assert "Ana Lee" in clay and "From your mail" in clay
    assert "<select name=mark" in clay and "<option value=interview selected>" in clay
    # What the agent read about the company, which the Companies tab held, is in its application.
    assert "Clay builds data tools for growth teams." in clay and "href='https://clay.com/about'" in clay
    ramp = _row(page, "li:2")
    assert "no answer yet" in ramp and "<option value=none selected>" in ramp
    sam = _row(page, "p:sam")
    assert "Email · no reply yet" in sam and "sam@ramp.com" in sam and "guessed" in sam and "outreach-sent" not in sam
    # One kind at a time.
    assert "<p><b>2</b><span>applied</span></p>" in page and "<p><b>1</b><span>interview</span></p>" in page


def test_the_student_sets_a_status_and_their_word_wins(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    r = boss.post("/careers/outcome", data={"csrf": _csrf(boss), "key": "li:2", "mark": "rejected"})
    assert r.status_code == 303 and r.headers["location"] == f"/careers/tracker#{careers.anchor('li:2')}"
    page = boss.get("/careers/tracker").text
    ramp = _row(page, "li:2")
    assert "<option value=rejected selected>" in ramp and "You set this" in ramp and _heads(page)["Closed"] == 1
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT outcome FROM job_outcomes WHERE lead_key = 'li:2' AND by_whom = 'student'")).scalar() \
            == "rejected"
    # Back to waiting takes the student's word back; the agent's interview at Clay is untouched by it.
    boss.post("/careers/outcome", data={"csrf": _csrf(boss), "key": "li:2", "mark": "none"})
    assert "<option value=none selected>" in _row(boss.get("/careers/tracker").text, "li:2")
    # Nothing else is taken: another mark, another student's job, no csrf.
    assert boss.post("/careers/outcome", data={"csrf": _csrf(boss), "key": "li:2", "mark": "applied"}).status_code == 400
    assert boss.post("/careers/outcome", data={"csrf": _csrf(boss), "key": "li:9", "mark": "offer"}).status_code == 404
    assert boss.post("/careers/outcome", data={"key": "li:2", "mark": "offer"}).status_code in (400, 403)


def test_a_message_sent_from_up_next_moves_to_tracker(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    ana = boss.get("/careers?s=messages").text.split("<div id=jobs>")[1]
    assert "Message Ana Lee" in ana and "action=/careers/outreach-sent" in ana
    r = boss.post("/careers/outreach-sent", data={"csrf": _csrf(boss), "sent": "p:ana|1"})
    assert r.headers["location"] == "/careers?s=messages"
    assert "Message Ana Lee" not in boss.get("/careers?s=messages").text
    page = boss.get("/careers/tracker").text
    assert "<span class='state st-new'>LinkedIn · " in _row(page, "p:ana")


def test_tracker_is_an_admins_and_shows_one_student_only(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_careers import _client
    boss, _ = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    other = _admin(migrated_db, app_engine, billing_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET careers_on = true WHERE student_id = :s"), {"s": _sid(other, app_engine)})
    for path in ("/careers/tracker", "/careers/info", "/careers/connectors"):
        page = other.get(path).text
        assert "Clay" not in page and "Sam Okafor" not in page, path
    student = _client(migrated_db, app_engine, billing_engine, f"s{uuid.uuid4().hex[:6]}@y.edu",
                      admin_email=f"admin{uuid.uuid4().hex[:6]}@y.edu")
    for path in ("/careers/tracker", "/careers/info", "/careers/connectors"):
        assert student.get(path).status_code == 403
    assert student.post("/careers/outcome", data={"csrf": _csrf(student), "key": "li:1", "mark": "offer"}).status_code == 403


# Each tab's reads, pinned (decision 2026-09-25, a count that only goes down): the frame's (careers.load and its
# scope), then the tab's own reads in one scope of its own, the same however many rows there are. Tracker reads the
# answers, the jobs, their outcomes, the interview emails, the people, the company notes and the messages sent (7);
# Info nothing more than the frame's load; Connections one statement (what the agent said, the LinkedIn export).
TAB_QUERIES = {"/careers/tracker": 14, "/careers/info": 6, "/careers/connectors": 8}


def test_each_tab_reads_a_fixed_number_of_times(owner_engine, app_engine, billing_engine, migrated_db):
    from sqlalchemy import event
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)

    def count(path: str) -> int:
        queries: list[str] = []
        listen = lambda *a: queries.append(a[2])     # noqa: E731
        event.listen(app_engine, "before_cursor_execute", listen)
        try:
            assert boss.get(path).status_code == 200
        finally:
            event.remove(app_engine, "before_cursor_execute", listen)
        return len(queries)
    first = {path: count(path) for path in TAB_QUERIES}
    with owner_engine.begin() as c:                     # more of everything: the counts stay
        c.execute(text("UPDATE job_leads SET sent_at = now() WHERE student_id = :s"), {"s": sid})
        c.execute(text("INSERT INTO people (student_id, person_key, name, company, company_key, archetype, source_url) "
                       "VALUES (:s, 'p:li', 'Li Wu', 'Figma', 'figma', 'recruiter', :u)"), {"s": sid, "u": CLAY})
    assert {path: count(path) for path in TAB_QUERIES} == first == TAB_QUERIES


def test_a_submit_never_confirmed_waits_on_the_student_and_it_went_dates_it_at_the_press(owner_engine, app_engine,
                                                                                         billing_engine, migrated_db):
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE job_leads SET fill = CAST(:f AS jsonb) WHERE student_id = :s AND lead_key = 'li:3'"),
                  {"s": sid, "f": '{"pressed_submit": true, "at": "2026-10-17T21:34:05+00:00"}'})
    page = boss.get("/careers/tracker").text
    assert _heads(page)["Did it go?"] == 1
    figma = _row(page, "li:3")
    assert "pressed Submit on 17 Oct" in figma and "<button name=sent value=1>It went</button>" in figma
    assert "name=back value=applications" in figma and f"href='/careers?s=apply#{careers.anchor('li:3')}'" in figma
    r = boss.post("/careers/sent", data={"csrf": _csrf(boss), "key": "li:3", "sent": "1", "back": "applications"})
    assert r.headers["location"] == f"/careers/tracker#{careers.anchor('li:3')}"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT sent_at = '2026-10-17T21:34:05Z' FROM job_leads WHERE lead_key = 'li:3'")
                         ).scalar_one()                     # the press's time, not now
    page = boss.get("/careers/tracker").text
    assert "Did it go?" not in page and _heads(page)["Applied"] == 2           # Ramp, and Figma now it went


HAPPENSTANCE_ADD = ("https://claude.ai/customize/connectors?modal=add-custom-connector&amp;connectorName=Happenstance"
                    "&amp;connectorUrl=https%3A%2F%2Fhappenstance.ai%2Fmcp")  # escaped in the href


def test_connectors_says_nothing_until_the_agent_says_and_offers_each_account(owner_engine, app_engine, billing_engine,
                                                                               migrated_db):
    boss, _ = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    page = boss.get("/careers/connectors").text
    assert "<p class=hi>Your agent says which it can use at its next run</p>" in page
    for key in ("gmail", "happenstance", "apollo", "cosign"):
        row = _row(page, f"acct:{key}")
        assert "<span class='state st-new'>Not checked yet</span>" in row and "Connected" not in row, key
    # Each row says what its decision says it must, and its one button opens Claude.
    assert "A personal Gmail works once your school mail forwards to it." in _row(page, "acct:gmail")
    assert "href='https://claude.ai/customize/connectors' target=_blank" in _row(page, "acct:gmail")
    assert "spends your own Happenstance credits" in _row(page, "acct:happenstance")
    assert f"href='{HAPPENSTANCE_ADD}'" in _row(page, "acct:happenstance")
    assert "business use, not a personal job search, so Apollo could close the account" in _row(page, "acct:apollo")
    cosign = _row(page, "acct:cosign")
    assert "In Claude only" in cosign and "may have to apply first" in cosign and "connectorUrl=https%3A%2F%2Fapi.cosign.co%2Fmcp" in cosign
    # LinkedIn has no connector: its row is the student's own export, and no button.
    linkedin = _row(page, "acct:linkedin")
    assert "StudyBuddy never opens LinkedIn" in linkedin and "No export uploaded yet." in linkedin and "claude.ai" not in linkedin


def test_connectors_shows_what_the_agent_said_and_the_export(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    upload = uuid.uuid4()
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET careers_accounts = ARRAY['gmail', 'happenstance'], careers_accounts_app = "
                       "'claude', careers_accounts_at = '2026-10-26T15:00:00+00' WHERE student_id = :s"), {"s": sid})
        c.execute(text("INSERT INTO connection_imports (student_id, upload, batches, finished_at) VALUES "
                       "(:s, :u, 1, '2026-10-20T15:00:00+00')"), {"s": sid, "u": upload})
        c.execute(text("INSERT INTO connections (student_id, contact_key, first, company, company_key, archetype, upload, "
                       "live) VALUES (:s, 'c:1', 'Ana', 'Clay', 'clay', 'peer', :u, true), "
                       "(:s, 'c:2', 'Bo', 'Ramp', 'ramp', 'peer', :u, true)"), {"s": sid, "u": upload})
    page = boss.get("/careers/connectors").text
    assert "<p class=hi>2 of 4 connected · your agent said on 26 Oct</p>" in page
    gmail = _row(page, "acct:gmail")
    assert "<span class='state st-ready'>Connected</span>" in gmail and "said on 26 Oct, in Claude, that it can use it" in gmail
    assert "class=cgo" not in gmail                                  # connected: nothing to press
    apollo = _row(page, "acct:apollo")
    assert "<span class='state st-check'>Not connected</span>" in apollo and "that it cannot use it" in apollo
    assert "Connect Apollo in Claude" in apollo
    assert "2 connections, uploaded 20 Oct." in _row(page, "acct:linkedin")

