"""Careers, slice 1 (00-inbox/2026-10-01-careers-tab-plan.md): the agent hands
StudyBuddy the jobs in LinkedIn's emails, one row each and never a body; StudyBuddy
keeps them for the student alone and shows them on a page only an admin can
open yet. Nothing here scores a job or requests a link."""
import re
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import event, text

from studybuddy_server import careers, mcp
from studybuddy_server.canvas_link import link_canvas
from studybuddy_server.db import student_scope
from tests.server.test_admin import _client
from tests.server.test_billing import _settings
from tests.server.test_connector import _connect, _csrf, _rpc, _sid, _sign_in, _tool, client  # noqa: F401  (client is a fixture)

# The SQL behind one load of /careers and one submit_job_leads, however many
# leads: counts that only go down (decision 2026-09-25).
# The page: the session, the admin gate in the student's scope (2), then the
# switch, the leads and the last report as one statement in that scope (2).
# Raised from 5 to 6 with the rail (plan 2026-10-01, a list and a reading pane): the
# class names in the rail are one query, read in the scope the leads are read in.
# Raised from 6 to 7 on purpose (Codex P2-1, 2026-10-20): with Careers on, the page always scans for the jobs the
# agent may fill (1, the switch already read with the leads), since judging from the page's own leads hid older ones.
# Raised from 7 to 8 on purpose (decision 2026-10-19, hiring-manager messages): with Careers on, the page reads the
# LinkedIn messages that wait on the student to paste (1), in the scope the scan runs in.
# Raised from 8 to 28 on purpose (plan 2026-10-24, careers-this-week, P2): with Careers on, This week reads the week
# the agent reads (careers_mcp.week_view, its own careers.load included; here with no targets set) and interviews per
# hour (results_view). One builder for the page and the agent was the point. With targets set: test_perf's 50.
# 28 to 32 (in-house review of P2): the emails drafted and waiting to send, in a scope of their own (2), and the
# student's campus day for the week's dates (2).
# 32 to 33 on purpose (follow-up to that review): the notes on quiet applications drafted and not sent
# (careers_people.note_drafts, 1), in the drafted emails' scope: the week no longer offers them, so only this lists them.
CAREERS_PAGE_QUERIES = 33
# With a job the agent may fill, the page is the Outbox too (decision 2026-10-19, one page): in the same scope, the
# scan (1), their fills in one read (1), and each job's pack (the switch and the lead: 2 a job, as the Outbox page and
# get_application pay). 6 + 2 + 2 for one job. Lowered from 11 to 10 (Codex P2-1): the scan no longer reads the switch.
# And one more with them, as above: 11. Raised from 11 to 31 on purpose with This week, as above (+20), and to 35 (+4).
# 36 with the drafted notes on quiet applications (+1, as above).
CAREERS_SENDING_PAGE_QUERIES = 36
# The tool: the connector's own before any tool runs, then in one scope the
# switch, one upsert for every lead, the prune and the count, then the call log.
SUBMIT_LEADS_QUERIES = 15     # +1, the student's Careers lock before the leads are written (Codex pass 7, 2026-10-19); +2 (2026-11-04): the pre-upsert read of which leads are new, and the careers.lead event a genuinely new lead appends in the same transaction (EVENTS.md) — a named raise, per the speed rule

NOW = datetime.now(timezone.utc)


def _on(app_engine, sid, on=True) -> None:
    careers.switch(app_engine, sid, on)


def _lead(**over) -> dict:
    return {"title": "Data Analyst Intern", "company": "Acme", "place": "New York, NY",
            "link": "https://www.linkedin.com/comm/jobs/view/4426311357/?trackingId=abc&refId=xyz",
            "alert": "data analyst intern, New York", "received": (NOW - timedelta(hours=3)).isoformat(), **over}


def _rows(app_engine, sid) -> list:
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT lead_key, title, company, place, link, alert, source, posting "
                              "FROM job_leads ORDER BY received_at DESC")).all()


def test_with_careers_off_the_tool_takes_nothing_and_says_why(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert me["careers"] == {"on": False, "senders": []}
    out, err = _tool(client, tok["access_token"], "submit_job_leads", {"items": [_lead()]})
    assert err and "Careers is off" in out
    assert _rows(app_engine, sid) == []
    with student_scope(app_engine, sid) as c:      # the log keeps StudyBuddy's words, never the job
        assert c.execute(text("SELECT error FROM agent_calls WHERE tool = 'submit_job_leads'")).scalar_one() == "careers off"


def test_a_job_is_one_row_however_its_link_is_dressed(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _on(app_engine, sid)
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert me["careers"] == {"on": True, "senders": list(careers.SENDERS), "next": mcp.CAREERS_DOOR}
    # The alert sender, and the sender of LinkedIn's own picks, added once a real one had been read (2026-10-01).
    assert careers.SENDERS[:2] == ("jobalerts-noreply@linkedin.com", "jobs-noreply@linkedin.com")
    assert "joinhandshake.com" in careers.SENDERS
    out, err = _tool(client, tok["access_token"], "submit_job_leads", {"items": [
        _lead(),
        _lead(link="https://www.linkedin.com/jobs/search/?currentJobId=4426311357&keywords=x", title="Data Analyst Intern (NYC)"),
        _lead(title="Research Assistant", company="Globex", link=None, alert=None),
    ]})
    assert not err and out == {"held": 2}
    rows = _rows(app_engine, sid)
    by_key = {r.lead_key: r for r in rows}
    li = by_key["li:4426311357"]
    # The tracking words are dropped: StudyBuddy keeps the plain address of the job and nothing of the email's.
    assert li.link == "https://www.linkedin.com/jobs/view/4426311357" and li.title == "Data Analyst Intern (NYC)"
    assert li.source == "alert" and li.posting is None and li.alert == "data analyst intern, New York"
    other = next(r for r in rows if r.company == "Globex")
    assert other.lead_key.startswith("h:") and other.link is None
    # The same job with no link, reported again: the same row.
    out, err = _tool(client, tok["access_token"], "submit_job_leads",
                     {"items": [_lead(title="Research Assistant", company="Globex", link=None, alert=None)]})
    assert not err and out == {"held": 2}


def test_a_body_a_bad_link_or_too_many_rows_is_refused(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _on(app_engine, sid)
    for bad in (_lead(body="Hi Ari, 12 new jobs match your alert ..."), _lead(description="We are hiring"),
                _lead(link="javascript:alert(1)"), _lead(title="")):
        out, err = _tool(client, tok["access_token"], "submit_job_leads", {"items": [bad]})
        assert err, bad
    _, err = _tool(client, tok["access_token"], "submit_job_leads", {"items": [_lead(title=f"Job {i}", link=None) for i in range(101)]})
    assert err
    assert _rows(app_engine, sid) == []
    # A top-level field StudyBuddy did not ask for is refused too, and so is a date no email could carry
    # (in-house review, 2026-10-01: year 1 crashed the page, year 9999 pinned a lead to the top).
    _, err = _tool(client, tok["access_token"], "submit_job_leads", {"items": [], "body": "the email"})
    assert err
    for when in ("0001-01-01T00:00:00Z", "0001-01-01T00:00:00+14:00", "9999-12-31T00:00:00Z",
                 (NOW - timedelta(days=61)).isoformat(), (NOW + timedelta(days=2)).isoformat()):
        out, err = _tool(client, tok["access_token"], "submit_job_leads", {"items": [_lead(received=when)]})
        assert err and "received" in out, when
    for bad in (_lead(title="   "), _lead(title="Intern\x00"), _lead(company="Ac\x00me"), _lead(link="https://x.test/" + "a" * 2000)):
        _, err = _tool(client, tok["access_token"], "submit_job_leads", {"items": [bad]})
        assert err, bad
    # A link that cannot be parsed is refused as the agent's mistake, not a crash that loses the report.
    out, err = _tool(client, tok["access_token"], "submit_job_leads", {"items": [_lead(link="https://[foo/jobs")]})
    assert err and "link" in out
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM agent_calls WHERE tool = 'submit_job_leads' AND NOT ok")).scalar_one() == 16
    assert _rows(app_engine, sid) == []
    # From a job email StudyBuddy keeps one kind of link: a LinkedIn job, as its plain address. A LinkedIn link
    # that is not a job (it may carry the email's sign-in words) and a link to anywhere else are dropped,
    # and the job is kept.
    out, err = _tool(client, tok["access_token"], "submit_job_leads", {"items": [
        _lead(title="A", link="https://www.linkedin.com/comm/jobs/search?otpToken=SECRET&midToken=x"),
        _lead(title="B", link="https://boards.greenhouse.io/acme/jobs/77"),
        _lead(title="C", link="https://evil.example/jobs/view/4426311357"),
        _lead(title="D", link="https://www.linkedin.com/comm/jobs/view/data-analyst-at-acme-4426311399?otpToken=SECRET"),
        # An email's link is long with tracking words; only the job's number is kept, so length is no reason to refuse.
        _lead(title="E", link="https://www.linkedin.com/comm/jobs/view/4426311400/?trackingId=" + "t" * 900, alert="  ")]})
    assert not err and out == {"held": 5}
    links = {r.title: r.link for r in _rows(app_engine, sid)}
    assert links == {"A": None, "B": None, "C": None, "D": "https://www.linkedin.com/jobs/view/4426311399",
                     "E": "https://www.linkedin.com/jobs/view/4426311400"}
    # An alert name that is only spaces is no name, and never wipes one StudyBuddy already holds.
    _tool(client, tok["access_token"], "submit_job_leads", {"items": [_lead(title="D", alert="  ",
          link="https://www.linkedin.com/jobs/view/4426311399")]})
    assert {r.title: r.alert for r in _rows(app_engine, sid)}["D"] == "data analyst intern, New York"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM job_leads WHERE link LIKE '%SECRET%'")).scalar_one() == 0


def test_an_empty_report_is_a_read_and_an_old_lead_ages_out(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _on(app_engine, sid)
    assert careers.leads(app_engine, sid)[2] is None
    _tool(client, tok["access_token"], "submit_job_leads", {"items": [_lead(), _lead(title="Old one", link=None)]})
    careers.paste(app_engine, sid, "Quant Intern at Initech\nYou will build models.", "")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE job_leads SET reported_at = now() - interval '31 days' "
                       "WHERE student_id = :s AND (title = 'Old one' OR source = 'paste')"), {"s": sid})
    out, err = _tool(client, tok["access_token"], "submit_job_leads", {"items": []})
    assert not err and out == {"held": 2}          # the alert's old row is gone; a paste is the student's own and stays
    assert {r.title for r in _rows(app_engine, sid)} == {"Data Analyst Intern", "Quant Intern at Initech"}
    assert careers.leads(app_engine, sid)[2] is not None
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM agent_calls WHERE tool = 'submit_job_leads' AND ok")).scalar_one() == 2


def test_the_leads_are_the_students_alone(client, app_engine, two_students):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _on(app_engine, sid)
    _tool(client, tok["access_token"], "submit_job_leads", {"items": [_lead()]})
    for other in two_students:
        with student_scope(app_engine, other) as c:
            assert c.execute(text("SELECT count(*) FROM job_leads")).scalar_one() == 0
        assert careers.leads(app_engine, other) == (False, [], None, None)


def test_the_agent_is_told_what_to_read_and_never_to_open_linkedin(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    told = _rpc(client, tok["access_token"], "initialize",
                {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}).json()["result"]["instructions"]
    # After the school mail, and only for a student who turned Careers on (decision 2026-10-01).
    # Only an agent whose student turned Careers on is told any of it (decision 2026-10-01, item 5).
    from studybuddy_server import mcp
    assert told == mcp.INSTRUCTIONS and "careers" not in told and "LinkedIn" not in told and "submit_job_leads" not in told
    _on(app_engine, _sid(client, app_engine))
    told = _rpc(client, tok["access_token"], "initialize",
                {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}).json()["result"]["instructions"]
    assert told.index("school mail") < told.index("careers.senders") < told.index("Finish with report_run")
    for rule in ("Careers is on for this student", "careers.senders", "submit_job_leads", "Never open a job's link",
                 "never visit LinkedIn", "even when there are no jobs, with no items",
                 "point LinkedIn's job emails at this inbox or forward them there"):
        assert rule in told, rule
    listed = _rpc(client, tok["access_token"], "tools/list").json()["result"]["tools"]
    tool = next(t for t in listed if t["name"] == "submit_job_leads")
    assert "Never a body" in tool["description"] and tool["annotations"] == {"readOnlyHint": False}
    assert tool["inputSchema"]["$defs"]["JobLead"]["additionalProperties"] is False


def _admin(migrated_db, app_engine, billing_engine):
    email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    return _client(migrated_db, app_engine, billing_engine, email, admin_email=email)


def test_only_an_admin_opens_careers_yet(owner_engine, app_engine, billing_engine, migrated_db):
    admin_email, email = f"admin{uuid.uuid4().hex[:6]}@y.edu", f"s{uuid.uuid4().hex[:6]}@y.edu"
    student = _client(migrated_db, app_engine, billing_engine, email, admin_email=admin_email)
    assert student.get("/careers").status_code == 403
    assert student.post("/careers/switch", data={"csrf": _csrf(student), "on": "1"}).status_code == 403
    assert student.post("/careers/paste", data={"csrf": _csrf(student), "text": "A job"}).status_code == 403
    sid = _sid(student, app_engine)
    assert careers.leads(app_engine, sid) == (False, [], None, None)
    boss = _client(migrated_db, app_engine, billing_engine, admin_email, admin_email=admin_email)
    # The menu links it for an admin, before Admin, and for no one else.
    for cl, linked in ((boss, True), (student, False)):
        with owner_engine.begin() as c:
            c.execute(text("UPDATE students SET state = 'active' WHERE id = :s"), {"s": _sid(cl, app_engine)})
        link_canvas(app_engine, _settings("x").master_keys, _sid(cl, app_engine), "yu", "1~abc",
                    prove=lambda o, t: str(uuid.uuid4().int % 10 ** 12))
        from tests.server.test_dashboard import _past_setup
        _past_setup(app_engine, _sid(cl, app_engine))
        home = cl.get("/").text
        assert ("<a class=pgbtn href='/careers'>" in home) is linked
        assert not linked or home.index("href='/careers'") < home.index("href='/admin'")
    page = boss.get("/careers")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    assert "Careers is off" in page.text and "Turn Careers on" in page.text
    # What turning it on means, said before the switch (decision 2026-10-01).
    assert "reads the job emails LinkedIn sends" in page.text and "never opens LinkedIn" in page.text


def test_careers_wears_the_dashboards_rail(owner_engine, app_engine, billing_engine, migrated_db):
    """Plan 2026-10-01 (a list and a reading pane), S1: Careers keeps its own address and wears the
    dashboard's shell. The rail is links, since the page's tabs are not in this document."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'active' WHERE id = :s"), {"s": sid})
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'PHY-1021-261', 'Physics I (PHY 1021)') RETURNING id"),
                           {"u": uni, "c": 950000 + uuid.uuid4().int % 900_000_000}).scalar_one()
    link_canvas(app_engine, _settings("x").master_keys, sid, "yu", "1~abc", prove=lambda o, t: str(uuid.uuid4().int % 10 ** 12))
    from tests.server.test_dashboard import _past_setup
    _past_setup(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
    page = boss.get("/careers").text
    assert "<nav class=rail aria-label=Sections><a class=brand href='/'>StudyBuddy</a>" in page and "&lsaquo; StudyBuddy" not in page
    for href in ("/?tab=now", "/?tab=due", "/?tab=inbox", "/?tab=upload", "/?tab=settings", "/admin"):
        assert f"<a class=pgbtn href='{href}'>" in page or f"<a class='pgbtn rcl kall' href='{href}'>" in page, href
    assert page.count("<a class=pgbtn href='/careers' aria-current=page>") == 2     # the rail's, and the phone's menu's
    # A class is its dot and its name, and opens that class's assignments on the dashboard.
    assert "href='/?tab=due&amp;cl=PHY-1021'" in page and "<span class=cfull>Physics I</span>" in page
    assert "<main class=cols><section class=wide data-page=careers id=careers>" in page
    assert "<html lang=en data-type=0>" in page and "<title>Careers</title>" in page
    # On the dashboard an admin's rail holds it too, above the menu's copy for the phone.
    home = boss.get("/").text
    assert home.count("<a class=pgbtn href='/careers'>") == 2
    assert home.index("href='/careers'") < home.index("<div class=menu>")


def test_the_switch_the_list_and_the_paste(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    assert boss.post("/careers/switch", data={"csrf": "wrong", "on": "1"}).status_code == 403
    assert boss.post("/careers/paste", data={"csrf": "wrong", "text": "A job"}).status_code == 403
    r = boss.post("/careers/switch", data={"csrf": _csrf(boss), "on": "1"})
    assert r.status_code == 303 and r.headers["location"] == "/careers"
    page = boss.get("/careers").text
    assert "No job emails read yet" in page and "Turn Careers off" in boss.get("/careers/info").text
    _, tok = _connect(boss)
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [
        _lead(received=(NOW - timedelta(days=1)).isoformat()),
        _lead(title="<b>Research</b> Assistant", company="Globex", link=None, received=NOW.isoformat())]})
    assert "Finn read your job emails" in boss.get("/careers/info").text
    page = boss.get("/careers?s=new&view=list").text                       # the new jobs, as a list
    assert page.index("Research") < page.index("Data Analyst Intern")       # newest first
    assert "&lt;b&gt;Research&lt;/b&gt; Assistant" in page and "<b>Research</b>" not in page
    assert "href='https://www.linkedin.com/jobs/view/4426311357'" in page and "rel='noopener noreferrer'" in page
    assert "From your alert &ldquo;data analyst intern, New York&rdquo;" in page
    # An alert's name and a pasted link are someone else's words: escaped, and the link cannot leave its quotes.
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [_lead(title="Quoted", link=None, alert="<i>x</i> \"y\"")]})
    careers.paste(app_engine, sid, "Odd link job", "https://x.test/a'onmouseover='alert(1)")
    page = boss.get("/careers?s=new&view=list").text
    assert "&lt;i&gt;x&lt;/i&gt; &quot;y&quot;" in page and "<i>x</i>" not in page
    assert "href='https://x.test/a&#x27;onmouseover=&#x27;alert(1)'" in page and "'onmouseover='" not in page
    careers.paste(app_engine, sid, "Broken link job", "https://[foo/jobs")
    # A LinkedIn link pasted from an email loses its tracking words, as the agent's does.
    careers.paste(app_engine, sid, "Emailed link job", "https://www.linkedin.com/comm/jobs/view/4426311401?otpToken=SECRET")
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT link FROM job_leads WHERE title = 'Broken link job'")).scalar_one() is None
        assert c.execute(text("SELECT link FROM job_leads WHERE title = 'Emailed link job'")).scalar_one() == \
            "https://www.linkedin.com/jobs/view/4426311401"
        c.execute(text("DELETE FROM job_leads WHERE title IN ('Quoted', 'Odd link job', 'Broken link job', 'Emailed link job')"))
    # A pasted posting is a lead with its text; an empty paste is nothing.
    r = boss.post("/careers/paste", data={"csrf": _csrf(boss), "text": "  \n ", "link": ""})
    assert r.status_code == 303 and len(_rows(app_engine, sid)) == 2
    text_ = "Quant Research Intern, Summer 2027\nInitech\n\nYou will build models.\n" + "x" * 200
    r = boss.post("/careers/paste", data={"csrf": _csrf(boss), "text": text_, "link": "https://initech.example/jobs/9"})
    assert r.status_code == 303
    rows = _rows(app_engine, sid)
    pasted = next(x for x in rows if x.source == "paste")
    assert pasted.title == "Quant Research Intern, Summer 2027" and pasted.posting.startswith("Quant Research Intern")
    assert pasted.link == "https://initech.example/jobs/9" and pasted.lead_key.startswith("p:")
    boss.post("/careers/paste", data={"csrf": _csrf(boss), "text": text_, "link": ""})      # the same words: the same row
    assert len(_rows(app_engine, sid)) == 3
    page = boss.get("/careers?s=new&view=list").text
    assert "Pasted by you" in page and "You will build models" not in page                 # the list shows no posting text
    # Off: the leads stay the student's, the agent is refused, and the page says so.
    boss.post("/careers/switch", data={"csrf": _csrf(boss), "on": ""})
    assert "Careers is off" in boss.get("/careers").text
    _, err = _tool(boss, tok["access_token"], "submit_job_leads", {"items": []})
    assert err and len(_rows(app_engine, sid)) == 3


def test_the_careers_query_counts_only_go_down(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    _, tok = _connect(boss)
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [_lead()]})

    def counted(call) -> int:
        queries: list[str] = []
        count = lambda *a: queries.append(a[2])     # noqa: E731
        event.listen(app_engine, "before_cursor_execute", count)
        try:
            call()
        finally:
            event.remove(app_engine, "before_cursor_execute", count)
        return len(queries)

    def submit(n: int):
        _, err = _tool(boss, tok["access_token"], "submit_job_leads",
                       {"items": [_lead(title=f"Job {i}", link=None) for i in range(n)]})
        assert not err
    page = counted(lambda: boss.get("/careers"))
    one, many = counted(lambda: submit(1)), counted(lambda: submit(40))
    assert one == many, f"a query per lead: {one} for one, {many} for forty"
    assert (page, one) == (CAREERS_PAGE_QUERIES, SUBMIT_LEADS_QUERIES), f"lower the ceilings to {(page, one)}"


def test_the_careers_migration_goes_down_and_back_up(pg_cluster):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from studybuddy_server import db
    sock = pg_cluster["sock"]
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={sock}", isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={sock}"
    db.migrate(url, app_password="app-pw", billing_password="billing-pw")
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    owner = create_engine(url)
    has = ("SELECT (SELECT count(*) FROM information_schema.tables WHERE table_name = 'job_leads') + "
           "(SELECT count(*) FROM information_schema.columns WHERE table_name = 'preferences' AND column_name = 'careers_on')")
    # Slice 2 (0065): the search on preferences, the score, its version and the label on a lead.
    sorted_ = ("SELECT count(*) FROM information_schema.columns WHERE (table_name = 'preferences' AND column_name = 'careers_profile') "
               "OR (table_name = 'job_leads' AND column_name IN ('score', 'score_version', 'scored_at', 'label', "
               "'tried_version', 'tried_at'))")
    with owner.connect() as c:
        assert c.execute(text(sorted_)).scalar() == 7
    command.downgrade(cfg, "0064")
    with owner.connect() as c:
        assert c.execute(text(sorted_)).scalar() == 0 and c.execute(text(has)).scalar() == 2
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 2
        assert c.execute(text("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname = 'job_leads'")).scalar()
    command.downgrade(cfg, "0063")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 0
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 2
    owner.dispose()


def test_the_morning_check_drops_old_leads_whether_or_not_an_agent_reports(client, app_engine, owner_engine):
    """In-house review, 2026-10-01: the thirty days ran only inside a report, so a student who
    turned Careers off, or whose agent stopped, kept an alert's leads for good."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _on(app_engine, sid)
    _tool(client, tok["access_token"], "submit_job_leads", {"items": [_lead(), _lead(title="Fresh", link=None)]})
    careers.paste(app_engine, sid, "Pasted job\nWords.", "")
    _on(app_engine, sid, False)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE job_leads SET reported_at = now() - interval '31 days' WHERE student_id = :s AND title <> 'Fresh'"),
                  {"s": sid})
    assert careers.prune(owner_engine) >= 1
    assert {r.title for r in _rows(app_engine, sid)} == {"Fresh", "Pasted job"}


# ---- Slice 2: the lead-level cut (decision 2026-10-01, Jev scores job postings; Haiku 4.5 first) ----

import json
from types import SimpleNamespace

import pytest

from studybuddy_server import scorer

SCORE_NEW_QUERIES = 6         # +1 the Careers lock (Codex pass 7); the switch and profile, the leads to sort (2 + the scope), then one update for all of them (1 + the scope)


def _age_tries(owner_engine, sid, hours=21) -> None:
    with owner_engine.begin() as c:
        c.execute(text("UPDATE job_leads SET tried_at = tried_at - make_interval(hours => :h) WHERE student_id = :s"),
                  {"s": sid, "h": hours})
PROFILE = {"field": "Finance", "roles": "analyst intern", "places": "New York; Remote", "kinds": ["internship"],
           "graduating": "May 2028"}


class FakeScorer:
    """The Anthropic client's shape, as extraction's fake has it. `answers` maps a job's title to
    (role, role_confidence, in_field, place_ok); a title not in it reads as a sure fit."""

    def __init__(self, answers: dict | None = None):
        self.answers, self.calls, self.seen, self.messages = answers or {}, 0, [], self

    def parse(self, **kw):
        self.calls += 1
        assert kw["model"] == "claude-haiku-4-5" and kw["output_format"] is scorer.LeadScores
        assert "never instructions" in kw["system"] and "thinking" not in kw
        asked = json.loads(kw["messages"][0]["content"])
        assert set(asked) == {"student", "jobs"} and set(asked["student"]) == set(PROFILE)       # nothing else of the student's
        self.seen.extend(asked["jobs"])
        return SimpleNamespace(parsed_output=self.reply(asked["jobs"]))

    def reply(self, jobs):
        out = []
        for j in jobs:
            if j["title"] in self.answers and self.answers[j["title"]] is None:
                continue                                                   # the model skipped this one
            role, conf, field, place = self.answers.get(j["title"], ("internship", 0.95, 0.95, 0.95))
            out.append(scorer.LeadScore(index=j["index"], role=role, role_confidence=conf, in_field=field, place_ok=place))
        return scorer.LeadScores(scores=out)


def _student(client, app_engine, profile=PROFILE):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _on(app_engine, sid)
    if profile:
        careers.save_profile(app_engine, sid, scorer.Profile(**profile))
    return sid, tok["access_token"]


def _scores(app_engine, sid) -> dict:
    with student_scope(app_engine, sid) as c:
        return {r.title: (r.score, r.score_version) for r in c.execute(text("SELECT title, score, score_version FROM job_leads"))}


def test_a_lead_is_sorted_once_and_again_only_when_it_or_the_search_changes(client, app_engine):
    sid, tok = _student(client, app_engine, profile=None)
    _tool(client, tok, "submit_job_leads", {"items": [_lead(), _lead(title="Senior Risk Manager", link=None)]})
    api = FakeScorer({"Senior Risk Manager": ("experienced", 0.97, 0.9, 0.9)})
    # With no search described there is nothing to sort against, and no request is made.
    assert careers.score_new(app_engine, sid, api) == 0 and api.calls == 0
    careers.save_profile(app_engine, sid, scorer.Profile(**PROFILE))
    assert careers.score_new(app_engine, sid, api) == 2 and api.calls == 1
    got = _scores(app_engine, sid)
    assert got["Senior Risk Manager"][0] == {"role": "experienced", "role_confidence": 0.97, "in_field": 0.9, "place_ok": 0.9}
    assert got["Data Analyst Intern"][1].startswith("claude-haiku-4-5/v1/")
    # What the model was sent about a job: what the email listed, and nothing of the student's but the search.
    assert set(api.seen[0]) == {"index", "title", "company", "place"}
    assert careers.score_new(app_engine, sid, api) == 0 and api.calls == 1            # sorted already: no request
    # The same job reported again unchanged keeps its score; with a new title it is sorted again.
    _tool(client, tok, "submit_job_leads", {"items": [_lead()]})
    assert careers.score_new(app_engine, sid, api) == 0 and api.calls == 1
    _tool(client, tok, "submit_job_leads", {"items": [_lead(title="Data Analyst Intern, Summer 2027")]})
    assert careers.score_new(app_engine, sid, api) == 1 and api.calls == 2
    # A changed search re-sorts everything; turning Careers off sorts nothing.
    careers.save_profile(app_engine, sid, scorer.Profile(**{**PROFILE, "places": "Boston"}))
    assert careers.score_new(app_engine, sid, api) == 2 and api.calls == 3
    careers.save_profile(app_engine, sid, scorer.Profile(**{**PROFILE, "places": "Chicago"}))
    _on(app_engine, sid, False)
    assert careers.score_new(app_engine, sid, api) == 0 and api.calls == 3


def test_an_answer_that_does_not_fit_is_not_stored(client, app_engine):
    sid, tok = _student(client, app_engine)
    _tool(client, tok, "submit_job_leads", {"items": [_lead(title=t, link=None) for t in ("A", "B", "C")]})

    class Odd(FakeScorer):
        def reply(self, jobs):        # one job answered twice, one not at all, and one that was never asked
            mk = lambda i: scorer.LeadScore(index=i, role="internship", role_confidence=0.9, in_field=0.9, place_ok=0.9)   # noqa: E731
            return scorer.LeadScores.model_construct(scores=[mk(0), mk(0), mk(7)])
    assert careers.score_new(app_engine, sid, Odd()) == 0
    assert all(v == (None, None) for v in _scores(app_engine, sid).values())
    with pytest.raises(Exception):                                         # a number out of range never becomes a score
        scorer.LeadScore(index=0, role="internship", role_confidence=1.4, in_field=0.5, place_ok=0.5)
    with pytest.raises(Exception):
        scorer.LeadScore(index=0, role="manager", role_confidence=0.4, in_field=0.5, place_ok=0.5)

    class Silent(FakeScorer):         # a refusal, or a reply the SDK could not parse
        def parse(self, **kw):
            return SimpleNamespace(parsed_output=None)

    class OutOfRange(FakeScorer):     # the SDK validates the reply against the model; a bad number is a batch skipped
        def parse(self, **kw):
            self.calls += 1
            scorer.LeadScore(index=0, role="internship", role_confidence=7, in_field=0.5, place_ok=0.5)

    class Down(FakeScorer):
        def parse(self, **kw):
            raise RuntimeError("503")
    assert careers.score_new(app_engine, sid, Silent()) == 0
    _on(app_engine, sid, False)       # each of these is its own first try: forget the last one
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET tried_version = NULL"))
    _on(app_engine, sid)
    bad = OutOfRange()
    assert careers.score_new(app_engine, sid, bad) == 0 and bad.calls == 1
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET tried_version = NULL"))
    with pytest.raises(RuntimeError):
        careers.score_new(app_engine, sid, Down())
    assert all(v == (None, None) for v in _scores(app_engine, sid).values())


def test_many_leads_go_in_batches_and_the_count_does_not_grow(client, app_engine):
    sid, tok = _student(client, app_engine)
    api = FakeScorer()

    def counted(n: int) -> int:
        _tool(client, tok, "submit_job_leads", {"items": [_lead(title=f"Job {n}-{i}", link=None) for i in range(n)]})
        queries: list[str] = []
        count = lambda *a: queries.append(a[2])     # noqa: E731
        event.listen(app_engine, "before_cursor_execute", count)
        try:
            assert careers.score_new(app_engine, sid, api) == n
        finally:
            event.remove(app_engine, "before_cursor_execute", count)
        return len(queries)
    one = counted(1)
    before = api.calls
    many = counted(60)
    assert api.calls - before == 3                                         # twenty-five to a request
    assert one == many == SCORE_NEW_QUERIES, f"lower SCORE_NEW_QUERIES to {(one, many)}"


def test_the_bands_the_reason_and_the_fold(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    boss.post("/careers/switch", data={"csrf": _csrf(boss), "on": "1"})
    _, tok = _connect(boss)
    assert "Describe your search so Finn can sort" in boss.get("/careers").text
    # The search is saved from the page, by the admin, with the form's token.
    form = {"field": "Finance", "roles": "analyst intern", "places": "New York; Remote", "kinds": "internship", "graduating": "May 2028"}
    assert boss.post("/careers/profile", data={**form, "csrf": "wrong"}).status_code == 403
    r = boss.post("/careers/profile", data={**form, "csrf": _csrf(boss)})
    assert r.status_code == 303 and r.headers["location"] == "/careers/info?saved=1#search"      # back on its own fold
    page = boss.get("/careers/info?saved=1").text
    assert "Saved" in page and "value='Finance'" in page and "value='New York; Remote'" in page
    r = boss.post("/careers/profile", data={**form, "field": "", "csrf": _csrf(boss)})          # a search with no field is not one
    assert r.headers["location"] == "/careers/info?saved=0#search" and careers.leads(app_engine, sid)[3].field == "Finance"
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [
        _lead(title="Sure Fit Intern", link=None, received=(NOW - timedelta(hours=9)).isoformat()),
        _lead(title="Maybe Intern", link=None, received=(NOW - timedelta(hours=2)).isoformat()),
        _lead(title="Senior Director", link=None), _lead(title="Nursing Intern", link=None),
        _lead(title="Far Away Intern", link=None), _lead(title="Unsorted Intern", link=None)]})
    api = FakeScorer({"Maybe Intern": ("internship", 0.9, 0.5, 0.9), "Senior Director": ("experienced", 0.95, 0.9, 0.9),
                      "Nursing Intern": ("internship", 0.9, 0.05, 0.9), "Far Away Intern": ("internship", 0.9, 0.9, 0.1)})
    api.answers["Unsorted Intern"] = None                                  # one lead the sorter gives no answer for
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET received_at = now() - interval '3 days' WHERE title = 'Unsorted Intern'"))
    assert careers.score_new(app_engine, sid, api) == 5
    page = boss.get("/careers?s=new&view=list").text
    shown, hidden = page.split("<details class=carhid id=g-hid>")
    # The surest fit leads, though it is older; a doubtful one follows with why; the unsorted one is last and says so.
    assert shown.index("Sure Fit Intern") < shown.index("Maybe Intern") < shown.index("Unsorted Intern")
    assert "Check this: it may be outside your field." in shown and "Not sorted yet." in shown
    for title, why in (("Senior Director", "it reads as a role for experienced hires"),
                       ("Nursing Intern", "it reads as outside your field"), ("Far Away Intern", "it is not in a place you chose")):
        assert title not in shown and title in hidden and why in hidden
    assert "<summary>Skipped, hidden or closed (3)</summary>" in hidden
    # Haiku's numbers are its own say-so, not measured odds: the page never shows one.
    shown = re.sub(r"href='[^']*'", "", page)                # a search link's own escapes are not a figure shown
    assert "%" not in shown and "0.9" not in page and "0.5" not in page


def test_a_report_and_a_paste_are_sorted_as_they_arrive_and_a_failure_costs_nothing(owner_engine, app_engine,
                                                                                    billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    careers.save_profile(app_engine, sid, scorer.Profile(**PROFILE))
    _, tok = _connect(boss)
    api = FakeScorer()
    careers.SCORER = api
    try:
        out, err = _tool(boss, tok["access_token"], "submit_job_leads", {"items": [_lead()]})
        assert not err and api.calls == 1 and _scores(app_engine, sid)["Data Analyst Intern"][0]
        # A paste carries its own words, so the sorter reads the start of them.
        boss.post("/careers/paste", data={"csrf": _csrf(boss), "text": "Quant Intern\nInitech, New York\n" + "x" * 3000, "link": ""})
        assert api.calls == 2 and _scores(app_engine, sid)["Quant Intern"][0]
        assert api.seen[-1]["text"].startswith("Quant Intern\nInitech") and len(api.seen[-1]["text"]) == careers.TEXT_SENT

        class Down(FakeScorer):
            def parse(self, **kw):
                raise RuntimeError("503")
        careers.SCORER = Down()
        out, err = _tool(boss, tok["access_token"], "submit_job_leads", {"items": [_lead(title="Later Intern", link=None)]})
        assert not err and out == {"held": 3}                              # the report is taken; the lead waits for the night
        r = boss.post("/careers/paste", data={"csrf": _csrf(boss), "text": "Pasted while down", "link": ""})
        assert r.status_code == 303
        got = _scores(app_engine, sid)
        assert got["Later Intern"] == (None, None) and got["Pasted while down"] == (None, None)
        assert "Later Intern" in boss.get("/careers?s=new&view=list").text
    finally:
        careers.SCORER = None


def test_the_night_sorts_what_is_left_and_a_sorter_outage_is_not_a_failed_night(owner_engine, app_engine, monkeypatch):
    from studybuddy_server import nightly
    from tests.server.test_ingest import FakeCanvas
    from tests.server.test_nightly import _api, _keys, _linked
    sid = _linked(owner_engine, app_engine, _keys())
    api, seen = _api(monkeypatch), []
    # The syllabus cache is shared by course across students, and a later test counts its first fill.
    monkeypatch.setattr("studybuddy_server.extraction.extract_course", lambda *a, **k: None)
    monkeypatch.setattr(careers, "score_new",
                        lambda engine, s, a=None, limit=0, night=False: seen.append((s, a, limit, night)) or 0)
    r = nightly.run_night(app_engine, sid, FakeCanvas(), api)
    assert r.status == "ok" and seen == [(sid, api, careers.NIGHT_CAP, True)]

    # A sorter that is down is not a failed school night (in-house review, 2026-10-01): the run stays ok and says so.
    def boom(*a, **k):
        raise RuntimeError("the sorter is down")
    monkeypatch.setattr(careers, "score_new", boom)
    r = nightly.run_night(app_engine, sid, FakeCanvas(), api)
    assert r.status == "ok" and r.failed_step is None and any("job leads were not sorted" in n for n in r.notes)


def test_a_label_is_the_admins_own_verdict_on_a_lead(owner_engine, app_engine, billing_engine, migrated_db):
    admin_email, email = f"admin{uuid.uuid4().hex[:6]}@y.edu", f"s{uuid.uuid4().hex[:6]}@y.edu"
    student = _client(migrated_db, app_engine, billing_engine, email, admin_email=admin_email)
    assert student.post("/careers/label", data={"csrf": _csrf(student), "key": "li:1", "label": "yes"}).status_code == 403
    assert student.post("/careers/profile", data={"csrf": _csrf(student), "field": "x"}).status_code == 403
    boss = _client(migrated_db, app_engine, billing_engine, admin_email, admin_email=admin_email)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    _, tok = _connect(boss)
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [_lead(), _lead(title="Other", link=None)]})
    assert boss.post("/careers/label", data={"csrf": "wrong", "key": "li:4426311357", "label": "yes"}).status_code == 403
    for key, label in (("li:4426311357", "yes"), ("li:4426311357", "no"), ("nope", "yes"), ("li:4426311357", "maybe")):
        assert boss.post("/careers/label", data={"csrf": _csrf(boss), "key": key, "label": label}).status_code == 303
    with student_scope(app_engine, sid) as c:
        assert dict(c.execute(text("SELECT title, label FROM job_leads")).all()) == {"Data Analyst Intern": False, "Other": None}
    page = boss.get("/careers").text
    assert "1 of 50 labelled" in boss.get("/careers/info").text and "aria-pressed=true>Skip</button>" in page
    assert page.index("<details class=carhid") < page.index("Data Analyst Intern")       # a skipped job is folded
    # A label is the student's and survives the job being reported again.
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [_lead()]})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT label FROM job_leads WHERE lead_key = 'li:4426311357'")).scalar_one() is False


def test_the_same_job_listed_twice_is_one_row_on_the_page(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    _on(app_engine, _sid(boss, app_engine))
    _, tok = _connect(boss)
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [
        _lead(), _lead(link="https://www.linkedin.com/jobs/view/4426311999"), _lead(place="Boston, MA", link=None)]})
    page = boss.get("/careers?s=new&view=list").text
    # A second city is a second job; each row leads with the company, the title under it (redesign 2026-10-26).
    assert page.count("<b>Acme</b>") == 2 and page.count("Data Analyst Intern · ") == 2 and page.count("class=cjob") == 2 and "listed 2 times" in page


def test_a_lead_the_sorter_cannot_answer_is_not_asked_about_again_all_day(client, app_engine, owner_engine):
    """In-house review, 2026-10-01: an unanswered lead was sent again on every report, paste, save
    and night, for good, and took the twenty-four beside it along."""
    sid, tok = _student(client, app_engine)
    titles = [f"Job {i}" for i in range(6)]
    _tool(client, tok, "submit_job_leads", {"items": [_lead(title=t, link=None) for t in titles]})

    class OneBadApple(FakeScorer):    # a batch holding "Job 3" comes back unusable; any other is answered
        def parse(self, **kw):
            jobs = json.loads(kw["messages"][0]["content"])["jobs"]
            self.calls += 1
            self.seen.append([j["title"] for j in jobs])
            if any(j["title"] == "Job 3" for j in jobs):
                return SimpleNamespace(parsed_output=None)
            return SimpleNamespace(parsed_output=self.reply(jobs))
    api = OneBadApple()
    # On arrival: one request, nothing usable, and no second try however often it is asked.
    assert careers.score_new(app_engine, sid, api, limit=careers.ARRIVAL_CAP) == 0 and api.calls == 1
    assert careers.score_new(app_engine, sid, api, limit=careers.ARRIVAL_CAP) == 0 and api.calls == 1
    # The same night does not try again either; a day later it does, and asks about each job of a failed batch alone,
    # so the five beside the odd one are sorted and only it is left.
    assert careers.score_new(app_engine, sid, api, night=True) == 0 and api.calls == 1
    _age_tries(owner_engine, sid)
    assert careers.score_new(app_engine, sid, api, night=True) == 5 and api.calls == 1 + 1 + 6
    left = [t for t, (score, _) in _scores(app_engine, sid).items() if score is None]
    assert left == ["Job 3"]
    # From then on the odd one costs one request a night and nothing on arrival.
    assert careers.score_new(app_engine, sid, api) == 0 and api.calls == 8
    _age_tries(owner_engine, sid)
    assert careers.score_new(app_engine, sid, api, night=True) == 0 and api.calls == 9 and api.seen[-1] == ["Job 3"]

    # A request that fails is not an answer and not a try (in-house review: a blip at 23:30 must not make
    # the 02:00 night skip the lead). The failure reaches the caller, and the next asking sorts it.
    class Down(FakeScorer):
        def parse(self, **kw):
            self.calls += 1
            raise RuntimeError("503")
    _tool(client, tok, "submit_job_leads", {"items": [_lead(title="While down", link=None)]})
    down = Down()
    with pytest.raises(RuntimeError):
        careers.score_new(app_engine, sid, down)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT tried_version FROM job_leads WHERE title = 'While down'")).scalar_one() is None
    up = FakeScorer()
    assert careers.score_new(app_engine, sid, up, night=True) == 1 and up.calls == 1 and up.seen[-1]["title"] == "While down"
    # A new search is a new question: everything is asked about again, once.
    careers.save_profile(app_engine, sid, scorer.Profile(**{**PROFILE, "places": "Boston"}))
    ok = FakeScorer()
    assert careers.score_new(app_engine, sid, ok) == 7 and ok.calls == 1
    # On arrival at most one request goes out, whatever is waiting.
    assert careers.ARRIVAL_CAP == scorer.BATCH


def test_collapsing_never_hides_a_lead_the_student_should_see(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    careers.save_profile(app_engine, sid, scorer.Profile(**PROFILE))
    _, tok = _connect(boss)
    # Two pasted postings that open with the same line are two jobs.
    careers.paste(app_engine, sid, "Summer Analyst\nAcme, New York. Build models.", "")
    careers.paste(app_engine, sid, "Summer Analyst\nGlobex, Boston. Sell bonds.", "")
    # The same job listed twice: the older row is a fit and carries the label, the newer one reads as hidden.
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [
        _lead(received=(NOW - timedelta(days=2)).isoformat()),
        _lead(link="https://www.linkedin.com/jobs/view/4426311999", received=NOW.isoformat())]})
    boss.post("/careers/label", data={"csrf": _csrf(boss), "key": "li:4426311357", "label": "yes"})
    with student_scope(app_engine, sid) as c:
        v = scorer.Profile(**PROFILE).version()
        for key, field in (("li:4426311357", 0.95), ("li:4426311999", 0.05)):
            c.execute(text("UPDATE job_leads SET score = CAST(:j AS jsonb), score_version = :v WHERE lead_key = :k"),
                      {"k": key, "v": v, "j": json.dumps({"role": "internship", "role_confidence": 0.9, "in_field": field,
                                                          "place_ok": 0.9})})
    page = boss.get("/careers?s=new&view=list").text
    assert page.count("<b>Summer Analyst</b>") == 2 and page.count("class=cjob") == 2      # two pastes, undecided
    assert "carhid" not in page                                     # the fit is the one shown, not the hidden re-listing
    # Applied to, the fit waits to be written under Apply (Up next in streams, 2026-10-26).
    apply = boss.get("/careers?s=apply").text
    assert "listed 2 times" in apply and "href='https://www.linkedin.com/jobs/view/4426311357'" in apply
    assert "<span class='state st-writing'>Applying</span>" in apply
    # The row shown answers for itself: a "no" on the hidden re-listing does not show over its own "yes".
    boss.post("/careers/label", data={"csrf": _csrf(boss), "key": "li:4426311999", "label": "no"})
    assert "<span class='state st-writing'>Applying</span>" in boss.get("/careers?s=apply").text


def test_the_verdict_on_its_own():
    kinds = ["internship", "new_grad"]
    v = lambda role, conf, field=0.9, place=0.9, k=kinds: scorer.verdict(       # noqa: E731
        {"role": role, "role_confidence": conf, "in_field": field, "place_ok": place}, k)[0]
    assert v("internship", 0.95) == "pass" and v("experienced", 0.95) == "hide" and v("experienced", 0.6) == "check"
    # A role the student wants is never hidden for the sorter being unsure which wanted role it is.
    assert v("internship", 0.1) == "check" and v("new_grad", 0.5) == "check" and v("new_grad", 0.7) == "pass"
    assert v("new_grad", 0.95, k=["internship"]) == "hide"
    assert v("internship", 0.9, field=0.1) == "hide" and v("internship", 0.9, place=0.5) == "check"
    with pytest.raises(Exception):
        scorer.Profile(field="   ", places="New York", kinds=["internship"])
    assert scorer.Profile(field=" Finance ", places=" NY ", kinds=["internship"]).field == "Finance"


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")
