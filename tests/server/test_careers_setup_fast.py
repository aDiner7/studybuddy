"""StudyBuddy Careers sets a student up in three replies (plan 00-inbox/2026-10-12-careers-set-up-in-three-replies-plan.md,
step 9): only the resume, the search and the confirmation are asked before the first week; targets default to five
and five; the form answers wait for the first fill; and the funnel shows how long set-up takes."""
from sqlalchemy import text

from studybuddy_server import auth, careers_mcp, careers_results
from studybuddy_server.db import student_scope
from tests.server.test_careers import PROFILE
from tests.server.test_careers_mcp import _call, _connect_muse
from tests.server.test_careers_resume import RESUME
from tests.server.test_connector import _sign_in, client  # noqa: F401  (client is a fixture)


def _fresh(client, app_engine):
    _sign_in(client)
    token = _connect_muse(client)
    return token, auth.resolve(app_engine, client.cookies.get(auth.COOKIE))


def test_three_calls_take_a_student_from_nothing_to_set_up_with_defaults(client, app_engine):
    token, sid = _fresh(client, app_engine)
    me, _ = _call(client, token, "careers_whoami")
    assert me["missing"] == ["resume", "search"]                        # no targets, no form answers asked yet
    assert "one sentence" in me["next"] and "resume" in me["next"]
    got, err = _call(client, token, "careers_setup", {"resume_text": RESUME, "search": PROFILE})
    assert not err and got["missing"] == ["confirm"], got
    lines, _ = _call(client, token, "careers_read", {"what": "resume"})
    got, err = _call(client, token, "careers_setup", {"confirm": {"digest": lines["digest"], "lines": lines["claims"]}})
    assert not err and got["missing"] == [], got
    me, _ = _call(client, token, "careers_whoami")
    assert me["missing"] == [] and me["targets"] == {"applications_week": careers_mcp.DEFAULT_APPLICATIONS,
                                                      "messages_week": careers_mcp.DEFAULT_MESSAGES} == {
        "applications_week": 5, "messages_week": 5}
    with student_scope(app_engine, sid) as c:
        plan = c.execute(text("SELECT careers_plan FROM preferences WHERE student_id = :s"), {"s": sid}).scalar()
    assert plan["started_at"] and plan["set_up_at"] and plan["set_up_at"] >= plan["started_at"]


def test_targets_the_student_set_are_kept_and_the_times_cannot_be_sent(client, app_engine):
    token, sid = _fresh(client, app_engine)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 2}})
    _call(client, token, "careers_setup", {"resume_text": RESUME, "search": PROFILE})
    lines, _ = _call(client, token, "careers_read", {"what": "resume"})
    _call(client, token, "careers_setup", {"confirm": {"digest": lines["digest"], "lines": lines["claims"]}})
    me, _ = _call(client, token, "careers_whoami")
    assert me["targets"] == {"applications_week": 2, "messages_week": 5}
    out, err = _call(client, token, "careers_setup", {"plan": {"set_up_at": "2020-01-01T00:00:00+00:00"}})
    assert err


def test_the_playbook_sets_up_in_three_replies_and_asks_the_rest_when_needed():
    p = careers_mcp.PLAYBOOK.read_text()
    setting_up = p[p.index("## Setting up"):p.index("## The student's minutes")]
    for words in ("one sentence", "all true", "5 applications and 5 messages", "first time", "after the first week"):
        assert words in setting_up.lower(), words


def test_the_funnel_shows_how_long_set_up_takes(client, app_engine, owner_engine, capsys):
    token, sid = _fresh(client, app_engine)
    _call(client, token, "careers_setup", {"resume_text": RESUME, "search": PROFILE})
    lines, _ = _call(client, token, "careers_read", {"what": "resume"})
    _call(client, token, "careers_setup", {"confirm": {"digest": lines["digest"], "lines": lines["claims"]}})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE preferences SET careers_plan = careers_plan || jsonb_build_object('started_at', "
                       "(now() - interval '12 minutes')::text, 'set_up_at', now()::text) WHERE student_id = :s"),
                  {"s": sid})
    careers_results.show_funnel(owner_engine, only=[sid])
    out = capsys.readouterr().out
    assert "median minutes, Careers on to set up: 12" in out


def test_a_student_set_up_before_the_defaults_gets_them_at_whoami(client, app_engine):
    """Codex, PR 217: a student already confirmed, with no targets, went straight to an empty week."""
    token, sid = _fresh(client, app_engine)
    _call(client, token, "careers_setup", {"resume_text": RESUME, "search": PROFILE})
    lines, _ = _call(client, token, "careers_read", {"what": "resume"})
    _call(client, token, "careers_setup", {"confirm": {"digest": lines["digest"], "lines": lines["claims"]}})
    with student_scope(app_engine, sid) as c:                 # as an account set up before this change looks
        c.execute(text("UPDATE preferences SET careers_plan = '{}'::jsonb WHERE student_id = :s"), {"s": sid})
    me, _ = _call(client, token, "careers_whoami")
    assert me["missing"] == [] and me["targets"] == {"applications_week": 5, "messages_week": 5}


def test_turning_careers_on_anywhere_keeps_the_first_time(client, app_engine):
    """Codex, PR 217: the page's switch turned Careers on without the time, so set-up looked shorter than it was."""
    from studybuddy_server import careers
    token, sid = _fresh(client, app_engine)
    careers.switch(app_engine, sid, True)
    with student_scope(app_engine, sid) as c:
        first = c.execute(text("SELECT careers_plan->>'started_at' FROM preferences WHERE student_id = :s"),
                          {"s": sid}).scalar()
    assert first
    careers.switch(app_engine, sid, False)
    careers.switch(app_engine, sid, True)
    _call(client, token, "careers_setup", {"resume_text": RESUME, "search": PROFILE})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT careers_plan->>'started_at' FROM preferences WHERE student_id = :s"),
                         {"s": sid}).scalar() == first



def test_a_set_up_student_is_offered_the_weekday_careers_check_until_it_is_seen_running(client, app_engine, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    at = {"now": datetime(2026, 11, 13, 12, tzinfo=ZoneInfo("America/New_York"))}     # a Friday noon
    monkeypatch.setattr(careers_mcp, "_now", lambda: at["now"])

    def whoami_at(*when):
        at["now"] = datetime(*when, tzinfo=ZoneInfo("America/New_York"))
        me, err = _call(client, token, "careers_whoami")
        assert not err, me
        return me

    token, sid = _fresh(client, app_engine)
    assert "schedule" not in whoami_at(2026, 11, 13, 12)                  # not before set-up is done
    _call(client, token, "careers_setup", {"resume_text": RESUME, "search": PROFILE})
    lines, _ = _call(client, token, "careers_read", {"what": "resume"})
    _call(client, token, "careers_setup", {"confirm": {"digest": lines["digest"], "lines": lines["claims"]}})

    sched = whoami_at(2026, 11, 13, 12)["schedule"]
    assert sched["at"] == "08:00 New York time (America/New_York)" and sched["days"] == "Monday to Friday"
    assert sched["text"] == careers_mcp.CAREERS_TASK and "careers_whoami" in sched["text"]
    assert sched["text"] in sched["ask"] and "Monday to Friday" in sched["ask"] and "08:00" in sched["ask"]
    assert "once" in sched["offer"]                                      # the rule rides in whoami: Muse skips initialize

    assert "schedule" in whoami_at(2026, 11, 14, 8, 30)                  # a Saturday morning is no sign
    assert "schedule" in whoami_at(2026, 11, 16, 14, 0)                  # nor a Monday afternoon chat
    assert "schedule" in whoami_at(2026, 11, 16, 8, 30)                  # one weekday morning is not yet a schedule
    assert "schedule" not in whoami_at(2026, 11, 17, 9, 15)              # two weekday mornings in a week: it runs
    assert "schedule" not in whoami_at(2026, 11, 17, 20, 0)
    assert "schedule" in whoami_at(2026, 11, 25, 8, 30)                  # the two fell out of the week: offered again
    with student_scope(app_engine, sid) as c:
        days = c.execute(text("SELECT careers_plan->'check_days' FROM preferences WHERE student_id = :s"), {"s": sid}).scalar()
    assert days == ["2026-11-25"]                                        # only the last seven days are kept
