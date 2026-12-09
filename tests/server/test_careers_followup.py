"""StudyBuddy Careers follows up an application that has heard nothing (plan
00-inbox/2026-10-12-careers-follows-up-an-application-plan.md, step 6): one note, FOLLOW_UP_AFTER days after
sending, to the job's referral contact or the best person known there, never a guessed address; offered once."""
import uuid

from sqlalchemy import text

from studybuddy_server import careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call, _found, _person
from tests.server.test_careers_warm import _job, _people, _student, _week
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)


def _sent(app_engine, sid, key, days):
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET sent_at = now() - make_interval(days => :d) WHERE lead_key = :k"),
                  {"d": days, "k": key})


def _nudges(w) -> list:
    return [m for m in w["messages"] if m["do"] == "follow_up_application"]


def test_a_quiet_application_gets_one_note_to_someone_known(client, app_engine):
    token, sid = _student(client, app_engine, apps=0, messages=5)
    for key, company, days in (("p:old", "Acme", 8), ("p:new", "Beta", 3), ("p:none", "Gamma", 9)):
        _job(app_engine, sid, key, key, company)
        _sent(app_engine, sid, key, days)
    (ana,) = _people(client, token, "Acme", _person("Ana Lee", "Engineer", email="ana@acme.com", basis="published"))
    _people(client, token, "Beta", _person("Bo Kim", "Engineer", email="bo@beta.com", basis="published"))
    w = _week(client, token)
    (n,) = _nudges(w)                                  # Beta is too recent; nobody is known at Gamma
    assert (n["ref"], n["for_job"]["lead_key"], n["minutes"]) == (ana, "p:old", careers_mcp.MESSAGE_MINUTES)
    # The student sends it: never offered again for that application.
    out, err = _call(client, token, "careers_followed_up", {"lead_key": "p:old"})
    assert not err, out
    assert _nudges(_week(client, token)) == []


def test_an_answer_or_a_guessed_address_means_no_note(client, app_engine):
    token, sid = _student(client, app_engine, apps=0, messages=5)
    _job(app_engine, sid, "p:answered", "answered", "Acme")
    _sent(app_engine, sid, "p:answered", 10)
    _people(client, token, "Acme", _person("Ana Lee", "Engineer", email="ana@acme.com", basis="published"))
    _call(client, token, "careers_mark", {"lead_key": "p:answered", "mark": "rejected", "sender": "r@acme.example",
                                          "subject": "Update"})
    _job(app_engine, sid, "p:guess", "guess", "Clay")
    _sent(app_engine, sid, "p:guess", 10)
    _found(client, token, _person("Gil Guess", "Engineer"), examples=[{"name": "Kim Park", "email": "kim.park@clay.com"}])
    assert _nudges(_week(client, token)) == []


def test_the_referral_contact_is_written_to_first(client, app_engine):
    token, sid = _student(client, app_engine, apps=1, messages=5)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ana,) = _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    _week(client, token)                                   # paired with Ana (W1)
    _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "sent", "send": 1})
    _people(client, token, "Clay", _person("Bea Moss", "Recruiter", email="bea@clay.com", basis="published"))
    _sent(app_engine, sid, "p:clay", 8)
    (n,) = _nudges(_week(client, token))
    assert n["ref"] == ana


def test_the_notes_use_the_weeks_room_and_results_split_by_them(client, app_engine):
    token, sid = _student(client, app_engine, apps=0, messages=1)
    for key, company in (("p:a", "Acme"), ("p:b", "Beta")):
        _job(app_engine, sid, key, key, company)
        _sent(app_engine, sid, key, 8)
        _people(client, token, company, _person(f"{company} Person", "Engineer", email=f"x@{company.lower()}.com",
                                                basis="published"))
    w = _week(client, token)
    assert len(_nudges(w)) == 1 and len(w["messages"]) == 1
    sent = _nudges(w)[0]["for_job"]["lead_key"]
    _call(client, token, "careers_followed_up", {"lead_key": sent})
    assert _week(client, token)["messages"] == []                         # the week's one message went on it
    s, _ = _call(client, token, "careers_read", {"what": "results"})
    s = s["season"]
    assert s["followed_up"] == {"yes": {"applications": 1, "interviews": 0}, "no": {"applications": 1, "interviews": 0}}


def test_followed_up_needs_a_note_offered(client, app_engine):
    token, sid = _student(client, app_engine, apps=0, messages=5)
    _job(app_engine, sid, "p:a", "a", "Acme")
    out, err = _call(client, token, "careers_followed_up", {"lead_key": "p:a"})
    assert err and "offered" in out


def test_the_follow_up_migration_goes_down_and_back_up(pg_cluster):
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
    table = "SELECT to_regclass('app_followups') IS NOT NULL"
    command.downgrade(cfg, "0112")
    with owner.connect() as c:
        assert not c.execute(text(table)).scalar()
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(table)).scalar()
    owner.dispose()


def test_no_note_to_a_guessed_referral_and_none_at_an_avoided_company(client, app_engine):
    """Codex, PR 212: a referral sent to a guessed address got a second guessed note; avoided companies were written to."""
    token, sid = _student(client, app_engine, apps=1, messages=5)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (gil,) = _found(client, token, _person("Gil Guess", "Engineer"), examples=[{"name": "Kim Park", "email": "kim.park@clay.com"}])
    _week(client, token)
    _call(client, token, "submit_outreach", {"ref": gil, "channel": "email", "status": "sent", "send": 1})
    _sent(app_engine, sid, "p:clay", 8)
    assert _nudges(_week(client, token)) == []
    _job(app_engine, sid, "p:acme", "Analyst", "Acme")
    _sent(app_engine, sid, "p:acme", 8)
    _people(client, token, "Acme", _person("Ana Lee", "Engineer", email="ana@acme.com", basis="published"))
    _call(client, token, "careers_setup", {"plan": {"avoid": "Acme"}})
    assert _nudges(_week(client, token)) == []


def test_nothing_came_is_when_to_write(client, app_engine):
    """Codex, PR 212: the student's 'none' (nothing came back) stopped the note for good."""
    token, sid = _student(client, app_engine, apps=0, messages=5)
    _job(app_engine, sid, "p:a", "a", "Acme")
    _sent(app_engine, sid, "p:a", 8)
    _people(client, token, "Acme", _person("Ana Lee", "Engineer", email="ana@acme.com", basis="published"))
    _call(client, token, "careers_mark", {"lead_key": "p:a", "mark": "none", "by": "student"})
    assert [n["for_job"]["lead_key"] for n in _nudges(_week(client, token))] == ["p:a"]


def test_many_quiet_applications_with_nobody_never_hide_one_with_someone(client, app_engine):
    """Codex, PR 212: a LIMIT of fifty before eligibility let older applications with no contact starve a newer one."""
    token, sid = _student(client, app_engine, apps=0, messages=5)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at, sent_at) "
                       "VALUES (:s, :k, :t, :c, 'paste', now() - interval '40 days', now() - interval '30 days')"),
                  [{"s": sid, "k": f"p:q{i}", "t": f"q{i}", "c": f"Nobody{i}"} for i in range(60)])
    _job(app_engine, sid, "p:a", "a", "Acme")
    _sent(app_engine, sid, "p:a", 8)
    _people(client, token, "Acme", _person("Ana Lee", "Engineer", email="ana@acme.com", basis="published"))
    assert [n["for_job"]["lead_key"] for n in _nudges(_week(client, token))] == ["p:a"]


def test_a_drafted_note_is_not_asked_for_again_and_holds_its_place(client, app_engine):
    """Codex P2, 2026-10-13: the note carried no way to record its draft, so it was asked for again on every read.
    It is recorded with careers_followed_up (drafted, then sent), never submit_outreach, and a draft holds its place."""
    token, sid = _student(client, app_engine, apps=0, messages=1)
    for key, company in (("p:a", "Acme"), ("p:b", "Beta")):
        _job(app_engine, sid, key, key, company)
        _sent(app_engine, sid, key, 8)
        _people(client, token, company, _person(f"{company} Person", "Engineer", email=f"x@{company.lower()}.com",
                                                basis="published"))
    (n,) = _nudges(_week(client, token))
    assert "careers_followed_up" in n["record"] and "Not with submit_outreach" in n["record"]
    out, err = _call(client, token, "careers_followed_up", {"lead_key": n["for_job"]["lead_key"], "status": "drafted"})
    assert not err, out
    assert _week(client, token)["messages"] == [], "drafted: not asked for again, and it holds the week's one message"
    before, _ = _call(client, token, "careers_read", {"what": "results"})
    _call(client, token, "careers_followed_up", {"lead_key": n["for_job"]["lead_key"], "status": "sent"})
    _call(client, token, "careers_followed_up", {"lead_key": n["for_job"]["lead_key"], "status": "sent"})   # retried
    assert _week(client, token)["messages"] == []
    after, _ = _call(client, token, "careers_read", {"what": "results"})
    assert after["season"]["minutes"] - before["season"]["minutes"] == careers_mcp.MESSAGE_MINUTES, \
        "one note, its minute counted once"


def test_a_stopped_conversation_is_never_followed_up(client, app_engine):
    """Codex P2, 2026-10-13: a referral contact the student stopped writing to was offered the follow-up note."""
    token, sid = _student(client, app_engine, apps=1, messages=5)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ana,) = _people(client, token, "Clay", _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    _week(client, token)                                   # paired with Ana
    _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "sent", "send": 1})
    _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "stopped"})
    _sent(app_engine, sid, "p:clay", 8)
    assert all(n["ref"] != ana for n in _nudges(_week(client, token)))


def test_the_weeks_notes_are_counted_from_monday_on_the_students_campus(client, app_engine, owner_engine):
    """Codex P2, 2026-10-13: a note sent on Sunday evening on campus counted in the next week, by the database's clock.
    A campus in Los Angeles: its Sunday 23:00 is already Monday in New York and in UTC."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    token, sid = _student(client, app_engine, apps=0, messages=1)
    with owner_engine.begin() as c:
        uni = c.execute(text("INSERT INTO universities (slug, name, canvas_origin, timezone) VALUES (:g, :g, :o, "
                             "'America/Los_Angeles') RETURNING id"),
                        {"g": "la-" + uuid.uuid4().hex[:6], "o": "https://la.example.edu"}).scalar_one()
        c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": uni, "s": sid})
    local = datetime.now(ZoneInfo("America/Los_Angeles"))
    monday = (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    _job(app_engine, sid, "p:last", "last", "Acme")
    _job(app_engine, sid, "p:now", "now", "Beta")
    _sent(app_engine, sid, "p:now", 8)
    _people(client, token, "Beta", _person("Bo Kim", "Engineer", email="bo@beta.com", basis="published"))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO app_followups (student_id, lead_key, ref, offered_at, sent_at) "
                       "VALUES (:s, 'p:last', 'p:x', :t, :t)"), {"s": sid, "t": monday - timedelta(hours=1)})
    assert len(_nudges(_week(client, token))) == 1, "last Sunday's note is last week's"


def test_a_quiet_application_comes_before_a_new_referral_message(client, app_engine):
    """Codex P2, 2026-10-13: with one message left, a new referral pairing took it and the follow-up starved."""
    token, sid = _student(client, app_engine, apps=1, messages=1)
    _job(app_engine, sid, "p:old", "old", "Acme")
    _sent(app_engine, sid, "p:old", 8)
    _people(client, token, "Acme", _person("Ana Lee", "Engineer", email="ana@acme.com", basis="published"))
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _people(client, token, "Clay", _person("Bo Kim", "Engineer", email="bo@clay.com", basis="published"))
    (m,) = _week(client, token)["messages"]
    assert m["do"] == "follow_up_application" and m["for_job"]["lead_key"] == "p:old"


def test_the_note_s_recipient_is_not_written_to_afresh(client, app_engine):
    """Codex, PR 212 pass 2: the note lives in app_followups only, so its recipient, never in outreach, came back as
    an ordinary first message: a second draft while the note waited, or an extra introduction after it went."""
    token, sid = _student(client, app_engine, apps=0, messages=5)
    _job(app_engine, sid, "p:old", "old", "Acme")
    _sent(app_engine, sid, "p:old", 8)
    (ana,) = _people(client, token, "Acme", _person("Ana Lee", "Engineer", email="ana@acme.com", basis="published"))
    (n,) = _nudges(_week(client, token))
    assert n["ref"] == ana
    for status in ("drafted", "sent"):
        _call(client, token, "careers_followed_up", {"lead_key": "p:old", "status": status})
        assert [m for m in _week(client, token)["messages"] if m["ref"] == ana] == [], status
