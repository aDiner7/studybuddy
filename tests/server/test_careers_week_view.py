"""The week has one builder (plan 2026-10-24, careers-this-week, P1): careers_mcp.week_view is what careers_read week
hands the agent, so the This week panel on the Careers page and the agent can never disagree about the week."""
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, text

from studybuddy_server import careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call
from tests.server.test_careers_warm import _job, _people, _student, _week
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)


def _a_day_before_new_yorks_clock_change() -> datetime:
    zone, at = ZoneInfo("America/New_York"), datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    while at.astimezone(zone).utcoffset() == (at + timedelta(hours=1)).astimezone(zone).utcoffset():
        at += timedelta(hours=1)
    return at - timedelta(days=1)


def _new_york(app_engine):
    return create_engine(app_engine.url.render_as_string(hide_password=False),
                         connect_args={"options": "-c TimeZone=America/New_York"})


def test_the_week_view_is_the_week_the_agent_reads(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _job(app_engine, sid, "p:acme", "Analyst Intern", "Acme")
    _people(client, token, "Clay", {"name": "Ana Lee", "title": "Alum, Engineer", "source_url": "https://clay.com/team",
                                     "email": "ana@clay.com", "email_basis": "published"})
    # The first read pairs Clay's application with Ana and stores when; every later read counts the hold from that
    # stored time. Both reads compared are later ones, so they read one stored value, exactly (Codex, pass 1: a first
    # read's own clock against a reread could differ by an hour across a clock change).
    _week(client, token)
    agent = _week(client, token)
    assert agent["week"] and agent["messages"] and agent["held"]     # a week with something in each, not empty ones
    assert json.loads(json.dumps(careers_mcp.week_view(app_engine, sid))) == agent


def test_a_hold_ends_at_one_utc_instant_whatever_the_sessions_time_zone(client, app_engine):
    # Codex (PR for refactor/careers-week-view): a session in America/New_York read paired_at back on local time, so
    # three days after it crossed a clock change an hour off, and the first read's own UTC clock gave other text.
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _people(client, token, "Clay", {"name": "Ana Lee", "title": "Alum, Engineer", "source_url": "https://clay.com/team",
                                     "email": "ana@clay.com", "email_basis": "published"})
    ny = _new_york(app_engine)
    try:
        first = careers_mcp.week_view(ny, sid)["held"][0]["hold_until"]     # this read pairs the job with Ana
        assert careers_mcp.week_view(ny, sid)["held"][0]["hold_until"] == first and first.endswith("+00:00")
        # Paired a day before New York's next clock change: the hold ends HOLD_DAYS of real time later, in UTC.
        paired = _a_day_before_new_yorks_clock_change()
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE warm_pairs SET paired_at = :p WHERE student_id = :s"), {"p": paired, "s": sid})
        held = careers_mcp.week_view(ny, sid)["held"][0]["hold_until"]
        assert held == (paired + timedelta(days=careers_mcp.HOLD_DAYS)).isoformat()
    finally:
        ny.dispose()


def test_the_weeks_messages_are_counted_from_monday_on_the_students_campus(client, app_engine, owner_engine):
    """In-house review of This week: the sends, the drafts holding their place and the questions asked were counted
    from Monday 00:00 in the session's zone (UTC on Fly), so from Sunday evening on campus the messages meter and the
    agent's room rolled into next week early. A campus in Los Angeles, a session in UTC: last Sunday 23:00 on campus is
    already Monday in UTC, and it is last week's."""
    import uuid
    from studybuddy_server import careers_people
    token, sid = _student(client, app_engine, apps=0, messages=5)
    with owner_engine.begin() as c:
        uni = c.execute(text("INSERT INTO universities (slug, name, canvas_origin, timezone) VALUES (:g, :g, :o, "
                             "'America/Los_Angeles') RETURNING id"),
                        {"g": "la-" + uuid.uuid4().hex[:6], "o": f"https://la-{uuid.uuid4().hex[:6]}.example.edu"}).scalar_one()
        c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": uni, "s": sid})
    local = datetime.now(ZoneInfo("America/Los_Angeles"))
    monday = (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    utc = create_engine(app_engine.url.render_as_string(hide_password=False), connect_args={"options": "-c TimeZone=UTC"})

    def used(at):
        with student_scope(app_engine, sid) as c:
            c.execute(text("DELETE FROM outreach WHERE student_id = :s"), {"s": sid})
            c.execute(text("DELETE FROM broker_asks WHERE student_id = :s"), {"s": sid})
            c.execute(text("INSERT INTO outreach (student_id, ref, channel, status, sends, drafted, updated_at) VALUES "
                           "(:s, 'p:sent', 'email', 'sent', ARRAY[CAST(:t AS timestamptz)], 1, :t), "
                           "(:s, 'p:draft', 'email', 'drafted', '{}', 1, :t)"), {"s": sid, "t": at})
            c.execute(text("INSERT INTO broker_asks (student_id, company_key, asked_at) VALUES (:s, 'acme', :t)"),
                      {"s": sid, "t": at})
        with student_scope(utc, sid) as c:
            mine = careers_people.due(c, sid)[1]
        return mine, careers_mcp.week_view(utc, sid, store=False)["messages_used"]
    try:
        assert used(monday - timedelta(hours=1)) == (0, 0), "last Sunday evening on campus is last week's"
        assert used(monday + timedelta(minutes=1)) == (2, 3), "this Monday on campus is this week's"
    finally:
        utc.dispose()


def test_a_sent_messages_hold_ends_at_one_utc_instant_whatever_the_sessions_time_zone(client, app_engine):
    # Once the warm message is sent, the hold counts from its first send (outreach.sends[1]), not the pairing: that
    # time too is read back on the session's zone, and must end the hold HOLD_DAYS of real time later, in UTC.
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ana,) = _people(client, token, "Clay", {"name": "Ana Lee", "title": "Alum, Engineer",
                                             "source_url": "https://clay.com/team", "email": "ana@clay.com",
                                             "email_basis": "published"})
    ny = _new_york(app_engine)
    try:
        careers_mcp.week_view(ny, sid)                                      # this read pairs the job with Ana
        got, err = _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "sent", "send": 1})
        assert not err, got
        sent = _a_day_before_new_yorks_clock_change()
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE outreach SET sends = ARRAY[CAST(:t AS timestamptz)] WHERE student_id = :s AND ref = :r"),
                      {"t": sent, "s": sid, "r": ana})
        (held,) = careers_mcp.week_view(ny, sid)["held"]
        # Counted from the send, days from the pairing, so a hold from paired_at could not pass for it.
        assert held["why"] == "waiting for a reply to the warm message"
        assert held["hold_until"] == (sent + timedelta(days=careers_mcp.HOLD_DAYS)).isoformat()
    finally:
        ny.dispose()
