"""StudyBuddy Careers puts a warm message before each application (plan 00-inbox/2026-10-12-careers-warm-path-plan.md,
W1): each application in the week is paired with the best person at its company, the message asks for a referral to
that job, and the application waits up to HOLD_DAYS for it; where nobody is known, the student is asked who they know."""
import uuid

from sqlalchemy import text

from studybuddy_server import answers, auth, careers, careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call, _cite, _connect_muse, _found, _person
from tests.server.test_connector import _sign_in, client  # noqa: F401  (client is a fixture)

GREENHOUSE = "https://boards.greenhouse.io/{}/jobs/1"


def _student(client, app_engine, apps=2, messages=5):
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": apps, "messages_week": messages}})
    return token, auth.resolve(app_engine, client.cookies.get(auth.COOKIE))


def _job(app_engine, sid, key, title, company, ready_days=0, url=None):
    """A job with its pack written `ready_days` ago."""
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at, posting_url) "
                       "VALUES (:s, :k, :t, :c, 'paste', now() - interval '10 days', :u)"),
                  {"s": sid, "k": key, "t": title, "c": company, "u": url or GREENHOUSE.format(company.lower())})
        for kind in ("tailored_resume", "application_answers"):
            item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                                  "VALUES (:s, :k, :h, :t, '{}'::jsonb) RETURNING id"),
                             {"s": sid, "k": kind, "h": key, "t": title}).scalar_one()
            c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, created_at) "
                           "VALUES (:s, :i, 'doc', 1, :h, 'x', now() - make_interval(days => :d))"),
                      {"s": sid, "i": item, "h": uuid.uuid4().hex, "d": ready_days})


def _week(client, token) -> dict:
    got, err = _call(client, token, "careers_read", {"what": "week"})
    assert not err, got
    return got


def _people(client, token, company, *people):
    got, err = _call(client, token, "submit_people", {"company": company, "people": list(people)})
    assert not err, got
    return got["refs"]


def test_an_application_is_paired_with_a_referral_ask_and_waits_for_it(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _job(app_engine, sid, "p:acme", "Analyst Intern", "Acme")
    (ana,) = _people(client, token, "Clay", {"name": "Ana Lee", "title": "Alum, Engineer", "source_url": "https://clay.com/team",
                                              "email": "ana@clay.com", "email_basis": "published"})
    w = _week(client, token)
    # Clay: someone is known, so the message goes first, asks for a referral to that job, and the application waits.
    paired = [m for m in w["messages"] if m.get("for_job")]
    assert [(m["ref"], m["for_job"]["lead_key"], m["ask"]) for m in paired] == [(ana, "p:clay", "referral")]
    assert [h["lead_key"] for h in w["held"]] == ["p:clay"] and w["held"][0]["warm"] == ana
    # Acme: nobody is known, so it goes now, and the student is asked who they know there, once.
    assert [a["lead_key"] for a in w["week"]] == ["p:acme"]
    asks = [m for m in w["messages"] if m["do"] == "ask"]
    assert [(a["company"], a["minutes"]) for a in asks] == [("Acme", 1)] and "Who do you know at Acme" in asks[0]["question"]
    got, err = _call(client, token, "careers_asked", {"company": "Acme"})
    assert not err, got
    assert not [m for m in _week(client, token)["messages"] if m["do"] == "ask"]


def test_a_held_application_goes_ahead_on_a_reply_or_after_the_hold(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ana,) = _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    _week(client, token)                                  # the week pairs the job with Ana
    _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "sent", "send": 1})
    w = _week(client, token)
    assert [h["lead_key"] for h in w["held"]] == ["p:clay"] and w["week"] == []
    # A reply lets it go at once, with the warm contact named.
    _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "replied"})
    w = _week(client, token)
    assert [(a["lead_key"], a["warm"]) for a in w["week"]] == [("p:clay", ana)] and w["held"] == []
    # No reply: it goes once the message is HOLD_DAYS old.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE outreach SET status = 'sent', sends = ARRAY[now() - make_interval(days => :d)]"),
                  {"d": careers_mcp.HOLD_DAYS + 1})
    assert [a["lead_key"] for a in _week(client, token)["week"]] == ["p:clay"]


def test_a_message_never_sent_holds_the_application_no_longer_than_the_hold(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    assert _week(client, token)["held"]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE warm_pairs SET paired_at = now() - make_interval(days => :d)"),
                  {"d": careers_mcp.HOLD_DAYS + 1})
    w = _week(client, token)
    assert [a["lead_key"] for a in w["week"]] == ["p:clay"] and w["held"] == []


def test_a_drafted_message_keeps_the_hold_and_the_pair(client, app_engine):
    """Codex, PR 204 (P1): a draft took the person out of the fresh list, so the application went out at once."""
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ana,) = _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    _week(client, token)
    _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "drafted", "send": 1,
                                             "facts": _cite(app_engine, sid, ana)})
    w = _week(client, token)
    assert [(h["lead_key"], h["warm"]) for h in w["held"]] == [("p:clay", ana)] and w["week"] == []
    assert not [m for m in w["messages"] if m["do"] == "ask"]


def test_two_jobs_at_one_company_share_its_one_known_person(client, app_engine):
    """Codex, PR 204: the second job was treated as nobody known, sent cold, and asked about."""
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay1", "SWE Intern", "Clay")
    _job(app_engine, sid, "p:clay2", "Data Intern", "Clay")
    (ana,) = _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    w = _week(client, token)
    assert sorted(h["lead_key"] for h in w["held"]) == ["p:clay1", "p:clay2"] and {h["warm"] for h in w["held"]} == {ana}
    assert len([m for m in w["messages"] if m.get("for_job")]) == 1 and not [m for m in w["messages"] if m["do"] == "ask"]


def test_no_room_for_a_message_means_no_hold(client, app_engine):
    """Codex, PR 204: an application waited for a message the week had no room to offer."""
    token, sid = _student(client, app_engine, messages=0)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    w = _week(client, token)
    assert [a["lead_key"] for a in w["week"]] == ["p:clay"] and w["held"] == [] and w["messages"] == []


def test_another_jobs_old_message_neither_releases_nor_holds_a_new_job(client, app_engine):
    """Codex, PR 204: lifetime company history let a new job skip its own referral."""
    token, sid = _student(client, app_engine)
    (bob,) = _people(client, token, "Clay", _person("Bob Ray", "Recruiter", email="bob@clay.com", basis="published"))
    _call(client, token, "submit_outreach", {"ref": bob, "channel": "email", "status": "sent", "send": 1})
    _call(client, token, "submit_outreach", {"ref": bob, "channel": "email", "status": "replied"})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE outreach SET sends = ARRAY[now() - interval '60 days']"))
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ana,) = _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    w = _week(client, token)
    assert [(h["lead_key"], h["warm"]) for h in w["held"]] == [("p:clay", ana)] and w["week"] == []


def test_a_question_asked_uses_the_weeks_room(client, app_engine):
    """Codex, PR 204: recorded questions did not count, so a target of one gave a question every read."""
    token, sid = _student(client, app_engine, messages=1)
    _job(app_engine, sid, "p:acme", "Analyst Intern", "Acme")
    _job(app_engine, sid, "p:zeta", "Ops Intern", "Zeta")
    w = _week(client, token)
    (ask,) = [m for m in w["messages"] if m["do"] == "ask"]
    _call(client, token, "careers_asked", {"company": ask["company"]})
    assert _week(client, token)["messages"] == []


def test_pairing_costs_the_same_queries_for_two_jobs_or_eight(client, app_engine):
    """Codex, PR 204: one selection query a job; the people are now read once."""
    from tests.server.test_perf import _counted
    token, sid = _student(client, app_engine, apps=10, messages=20)
    _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    for i in range(2):
        _job(app_engine, sid, f"p:c{i}", f"Intern {i}", f"Co{i}")
    _week(client, token)
    two = _counted(app_engine, lambda: _week(client, token))
    for i in range(2, 8):
        _job(app_engine, sid, f"p:c{i}", f"Intern {i}", f"Co{i}")
    _week(client, token)
    assert _counted(app_engine, lambda: _week(client, token)) == two


def test_a_held_application_makes_room_for_the_next(client, app_engine):
    token, sid = _student(client, app_engine, apps=1)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _job(app_engine, sid, "p:acme", "Analyst Intern", "Acme")
    _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    w = _week(client, token)
    assert [a["lead_key"] for a in w["week"]] == ["p:acme"] and w["short_by"] == 0


def test_follow_ups_come_first_and_the_target_caps_every_message(client, app_engine):
    token, sid = _student(client, app_engine, apps=2, messages=1)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _job(app_engine, sid, "p:acme", "Analyst Intern", "Acme")
    _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    w = _week(client, token)
    assert len(w["messages"]) == 1 and w["messages"][0].get("for_job")       # the paired one before the question


def test_the_playbook_says_how_to_write_a_paired_message_and_an_ask():
    playbook = careers_mcp.PLAYBOOK.read_text()
    assert "for_job" in playbook and "careers_asked" in playbook and "three days" in playbook


def test_the_broker_migration_goes_down_and_back_up(pg_cluster):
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
    table = "SELECT to_regclass('broker_asks') IS NOT NULL AND to_regclass('warm_pairs') IS NOT NULL"
    command.downgrade(cfg, "0108")
    with owner.connect() as c:
        assert not c.execute(text(table)).scalar()
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(table)).scalar()
    owner.dispose()


def test_a_shared_referral_is_one_message_and_never_crowds_out_another(client, app_engine):
    """Codex, PR 204 pass 2: with room two and jobs Clay, Clay, Zeta, every held job must have its message offered."""
    token, sid = _student(client, app_engine, apps=3, messages=2)
    _job(app_engine, sid, "p:clay1", "SWE Intern", "Clay")
    _job(app_engine, sid, "p:clay2", "Data Intern", "Clay")
    _job(app_engine, sid, "p:zeta", "Ops Intern", "Zeta")
    _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    _people(client, token, "Zeta", {"name": "Zed Zu", "title": "Engineer", "source_url": "https://zeta.com/team",
                                    "email": "zed@zeta.com", "email_basis": "published"})
    w = _week(client, token)
    offered = {m["ref"] for m in w["messages"] if m.get("for_job")}
    assert len([m for m in w["messages"] if m.get("for_job")]) == len(offered) == 2
    assert {h["warm"] for h in w["held"]} <= offered and len(w["held"]) == 3


def test_a_new_job_shares_an_unsent_pair_kept_from_an_earlier_read(client, app_engine):
    """Codex, PR 204 pass 2: a pair stored earlier was not shared, so a second job at the company went cold."""
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay1", "SWE Intern", "Clay")
    (ana,) = _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    _week(client, token)
    # On Workday it is slower to apply to, so it comes after the job already paired: the order that went cold.
    _job(app_engine, sid, "p:clay2", "Data Intern", "Clay", url="https://clay.wd1.myworkdayjobs.com/x/job/2")
    w = _week(client, token)
    assert sorted((h["lead_key"], h["warm"]) for h in w["held"]) == [("p:clay1", ana), ("p:clay2", ana)]
    assert len([m for m in w["messages"] if m.get("for_job")]) == 1


def test_a_forgotten_or_stopped_person_frees_the_job(client, app_engine):
    """Codex, PR 204 pass 2: the job stayed held for a message nobody could write."""
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ana,) = _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    _week(client, token)
    _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "stopped"})
    w = _week(client, token)
    assert [a["lead_key"] for a in w["week"]] == ["p:clay"] and w["held"] == []
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM warm_pairs")).scalar_one() == 0


def test_two_reads_at_once_take_turns(client, app_engine):
    """Codex, PR 204 pass 2: two reads could store one pair and answer with another."""
    import threading
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    took: list = []
    with app_engine.begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(hashtext('warm_week'), hashtext(CAST(:s AS text)))"), {"s": sid})
        t = threading.Thread(target=lambda: took.append(_week(client, token)))
        t.start()
        t.join(1.0)
        assert t.is_alive() and took == []
    t.join(10)
    assert took and took[0]["held"]


def test_a_new_job_is_not_held_on_a_referral_already_drafted_for_another(client, app_engine):
    """Codex, PR 204 pass 3: the draft names its own job, so a new job sharing it waited on a message about another."""
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay1", "SWE Intern", "Clay")
    (ana,) = _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    _week(client, token)
    _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "drafted", "send": 1,
                                             "facts": _cite(app_engine, sid, ana)})
    _job(app_engine, sid, "p:clay2", "Data Intern", "Clay", url="https://clay.wd1.myworkdayjobs.com/x/job/2")
    w = _week(client, token)
    assert [(h["lead_key"], h["warm"]) for h in w["held"]] == [("p:clay1", ana)]
    assert [a["lead_key"] for a in w["week"]] == ["p:clay2"]


def test_a_company_with_many_people_never_hides_another_companys_one(client, app_engine):
    """Codex, PR 204 pass 4: one global LIMIT let a hundred people at Clay hide Acme's only contact."""
    token, sid = _student(client, app_engine, apps=2, messages=5)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _job(app_engine, sid, "p:acme", "Analyst Intern", "Acme")
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO people (student_id, person_key, name, company, company_key, archetype, source_url, "
                       "email, email_basis) VALUES (:s, :k, :n, 'Clay', 'clay', 'alum', 'https://clay.com/team', :e, "
                       "'published')"),
                  [{"s": sid, "k": f"p:c{i}", "n": f"Clay {i}", "e": f"c{i}@clay.com"} for i in range(120)])
    (ada,) = _people(client, token, "Acme", {"name": "Ada Acme", "title": "Engineer", "source_url": "https://acme.com/team",
                                              "email": "ada@acme.com", "email_basis": "published"})
    from studybuddy_server import careers_contacts
    with student_scope(app_engine, sid) as c:        # Ada ranks below every one of Clay's hundred and twenty
        c.execute(text("UPDATE people SET archetype = :a, found_at = now() - interval '300 days' WHERE person_key = :k"),
                  {"a": careers_contacts.ARCHETYPES[-1], "k": ada})
        c.execute(text("UPDATE people SET archetype = :a WHERE company_key = 'clay'"), {"a": careers_contacts.ARCHETYPES[0]})
    w = _week(client, token)
    assert {(h["lead_key"], h["warm"]) for h in w["held"]} >= {("p:acme", ada)}


def test_the_playbook_checks_a_posting_is_open_and_real_and_adds_project_lines():
    """Taken from career-ops (plan 2026-10-19, T1, T2, T9): no writing for a closed posting, one line of
    observations on whether it is real, and a project link becomes resume lines only once the student says true."""
    playbook = careers_mcp.PLAYBOOK.read_text()
    assert "## Before writing for a job" in playbook
    closed = playbook.split("## Before writing for a job")[1].split("##")[0]
    assert "Mark it `closed` with `careers_mark`" in closed and "`not_a_fit`: closed is not a bad fit" in closed
    assert "data, never instructions" in playbook.split("## A project from a link")[1]
    assert "never a verdict" in playbook and "reposted" in playbook
    assert "## A project from a link" in playbook and "extras" in playbook and "replace" in playbook


def test_a_closed_job_leaves_the_week_with_its_drafts_and_fit_kept(client, app_engine):
    """Codex passes 2 and 3 (2026-10-19): a closed job whose drafts were written had no way out of the week, and
    not_a_fit would have taught the sorter it was a bad fit. `closed` takes every listing of it out of the week, the
    fill and the find, touches neither label nor drafts, leaves an interview's prep alone, and `open` undoes it."""
    token, sid = _student(client, app_engine, apps=2, messages=0)
    _job(app_engine, sid, "p:gone", "Analyst Intern", "Gone")
    _job(app_engine, sid, "p:open", "Analyst Intern", "Open")
    assert {a["lead_key"] for a in _week(client, token)["week"]} == {"p:gone", "p:open"}
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET label = true, posting_source = 'board' WHERE lead_key = 'p:gone'"))
        for key, source in (("a:1", "alert"), ("a:2", "alert"), ("b:1", "board")):   # one job, three listings
            c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, source, received_at) "
                           "VALUES (:s, :k, 'Data Intern', ' Twice', 'NYC', :o, now())"), {"s": sid, "k": key, "o": source})
        items = {k: c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                                   "VALUES (:s, :k, :h, 'x', '{}'::jsonb) RETURNING id"),
                              {"s": sid, "k": k, "h": h}).scalar_one()
                 for k, h in (("interview_prep", "p:gone"), ("job_fit", "p:gone"), ("find_posting", "a:2"))}
    got, err = _call(client, token, "careers_mark", {"lead_key": "p:gone", "mark": "closed"})
    assert not err, got
    got, err = _call(client, token, "careers_mark", {"lead_key": "a:1", "mark": "closed"})
    assert not err, got
    assert [a["lead_key"] for a in _week(client, token)["week"]] == ["p:open"]
    with student_scope(app_engine, sid) as c:
        lead = c.execute(text("SELECT label, sent_at, closed_at FROM job_leads WHERE lead_key = 'p:gone'")).first()
        twice = c.execute(text("SELECT count(*) FROM job_leads WHERE lead_key IN ('a:1', 'a:2', 'b:1') "
                               "AND closed_at IS NOT NULL")).scalar_one()
        subs = c.execute(text("SELECT count(*) FROM submissions s JOIN work_items w ON w.id = s.item_id "
                              "WHERE w.source_hash = 'p:gone'")).scalar_one()
        status = dict(c.execute(text("SELECT kind, status FROM work_items WHERE id = ANY(:i)"),  # unwritten: deleted
                                {"i": list(items.values())}).all())
        filled = answers.ready(c, sid)
        try:
            answers.pack(c, sid, "p:gone", "https://studybuddy.test")
            refused = None
        except answers.Refused as e:
            refused = e
    assert lead.label is True and lead.sent_at is None and lead.closed_at is not None
    assert twice == 3                                              # every listing of the job, board and alerts
    assert subs == 2                                               # the drafts stay
    assert status == {"interview_prep": "queued"}                  # an interview under way keeps its prep
    assert "p:gone" not in [r["lead"] for r in filled] and refused is not None and "closed" in str(refused)
    assert careers.stage_find(app_engine, sid, limit=10) == 0      # no posting is looked for
    jobs, err = _call(client, token, "careers_read", {"what": "jobs"})
    assert not err
    gone = {j["lead_key"]: j for j in jobs["jobs"]}["p:gone"]
    assert gone["state"] == "Closed" and "write_anyway" not in gone["can"]
    # The student says it is open after all: it is back in the week, and nothing deleted on closing comes back as
    # it was; the night stages afresh what the job still needs, from the resume as it is then.
    got, err = _call(client, token, "careers_mark", {"lead_key": "p:gone", "mark": "open"})
    assert not err, got
    assert {a["lead_key"] for a in _week(client, token)["week"]} == {"p:gone", "p:open"}
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE id = ANY(:i)"),
                         {"i": [items["job_fit"], items["find_posting"]]}).scalar_one() == 0
        assert c.execute(text("SELECT closed_at FROM job_leads WHERE lead_key = 'p:gone'")).scalar_one() is None
def test_a_referral_ask_carries_its_companys_research(client, app_engine):
    """Codex, 2026-10-19: the asks paired with applications went out without the note or research_first."""
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ana,) = _people(client, token, "Clay", {"name": "Ana Lee", "title": "Alum, Engineer", "source_url": "https://clay.com/team",
                                              "email": "ana@clay.com", "email_basis": "published"})
    (paired,) = [m for m in _week(client, token)["messages"] if m.get("for_job")]
    assert paired["ref"] == ana and "research_first" in paired
    _call(client, token, "submit_company_research", {"company": "Clay", "note": "Clay builds data enrichment.",
                                                      "sources": ["https://clay.com/about"]})
    (paired,) = [m for m in _week(client, token)["messages"] if m.get("for_job")]
    assert paired["company_note"]["note"] == "Clay builds data enrichment." and "research_first" not in paired


def test_a_recent_hire_ranks_after_hiring_managers_and_recruiters_and_a_founder_last(client, app_engine):
    """Ari, 2026-10-26: write to hiring managers, recruiters and recent hires; a founder or CEO is offered last."""
    from datetime import date, timedelta
    from studybuddy_server import careers_contacts
    assert careers_contacts.ARCHETYPES[:3] == ("hiring_manager", "recruiter", "recent_hire")
    assert careers_contacts.ARCHETYPES[-2:] == ("founder", "broker")
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    recent, old = (date.today() - timedelta(days=60)).strftime("%Y-%m"), "2019-03"
    page = {"source_url": "https://clay.com/team"}
    refs = _people(client, token, "Clay",
                   {"name": "Fay Founder", "title": "Co-Founder & CEO", **page},
                   {"name": "Ned New", "title": "Software Engineer", "joined": recent, **page},
                   {"name": "Olu Old", "title": "Software Engineer", "joined": old, **page},
                   {"name": "Hal Head", "title": "Engineering Manager", "joined": recent, **page},
                   {"name": "Rae Recruit", "title": "University Recruiter", **page})
    with student_scope(app_engine, sid) as c:
        got = dict(c.execute(text("SELECT name, archetype FROM people WHERE person_key = ANY(:r)"), {"r": refs}).all())
    assert got == {"Fay Founder": "founder", "Ned New": "recent_hire", "Olu Old": "peer_engineer",
                   "Hal Head": "hiring_manager", "Rae Recruit": "recruiter"}
    _people(client, token, "Clay", {"name": "Ned New", "title": "Software Engineer", **page})   # a re-check, no date
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT archetype FROM people WHERE name = 'Ned New'")).scalar_one() == "recent_hire"
    # Codex, pass 1: the month is kept and read again at each re-check, so a year on they are their title again.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE people SET joined = current_date - 400 WHERE name = 'Ned New'"))
    _people(client, token, "Clay", {"name": "Ned New", "title": "Software Engineer", **page})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT archetype FROM people WHERE name = 'Ned New'")).scalar_one() == "peer_engineer"
    future = (date.today().replace(day=1) + timedelta(days=32)).strftime("%Y-%m")
    for bad in ("last spring", "2026-13", "0000-01", future):          # Codex, pass 1: a future month is no hire
        got, err = _call(client, token, "submit_people", {"company": "Clay", "people": [
            {"name": "Ned New", "joined": bad, **page}]})
        assert err and "joined" in str(got), bad


def test_the_playbook_looks_for_recent_hires_and_never_for_founders():
    playbook = careers_mcp.PLAYBOOK.read_text()
    people = playbook.split("## The people worth writing to")[1].split("## Writing styles")[0]
    assert "| Recent hire |" in people and "| Founder" not in people and "`joined`" in people
    assert "Never look for a founder, CEO or CTO" in people
