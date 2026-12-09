"""StudyBuddy Careers sends fewer, better applications (plan 00-inbox/2026-10-12-careers-fewer-better-applications-plan.md,
step 3): strong fits first, fresher first within a fit, nothing older than STALE_DAYS, and at most COMPANY_CAP
applications to one company in COMPANY_DAYS; each measured in results."""
import json

from sqlalchemy import text

from studybuddy_server import careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call
from tests.server.test_careers_warm import _job, _student, _week
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)

WORKDAY = "https://{}.wd1.myworkdayjobs.com/x/job/1"


def _set(app_engine, sid, key, fit=None, days=None, sent_days=None):
    with student_scope(app_engine, sid) as c:
        if fit is not None:
            c.execute(text("UPDATE job_leads SET cut = CAST(:c AS jsonb) WHERE lead_key = :k"),
                      {"c": json.dumps({"fit": fit}), "k": key})
        if days is not None:
            c.execute(text("UPDATE job_leads SET received_at = now() - make_interval(days => :d) WHERE lead_key = :k"),
                      {"d": days, "k": key})
        if sent_days is not None:
            c.execute(text("UPDATE job_leads SET sent_at = now() - make_interval(days => :d) WHERE lead_key = :k"),
                      {"d": sent_days, "k": key})


def test_a_strong_fit_comes_before_a_quicker_partial_one(client, app_engine):
    token, sid = _student(client, app_engine, apps=1, messages=0)
    _job(app_engine, sid, "p:strong", "Strong on Workday", "Acme", url=WORKDAY.format("acme"))
    _job(app_engine, sid, "p:partial", "Partial on Greenhouse", "Zeta")
    _set(app_engine, sid, "p:strong", fit="strong")
    _set(app_engine, sid, "p:partial", fit="partial")
    assert [a["lead_key"] for a in _week(client, token)["week"]] == ["p:strong"]


def test_a_fresher_job_comes_first_and_a_stale_one_not_at_all(client, app_engine):
    token, sid = _student(client, app_engine, apps=3, messages=0)
    for key, company, days in (("p:old", "Acme", 10), ("p:new", "Beta", 1), ("p:stale", "Gamma", careers_mcp.STALE_DAYS + 1)):
        _job(app_engine, sid, key, key, company)
        _set(app_engine, sid, key, fit="strong", days=days)
    assert [a["lead_key"] for a in _week(client, token)["week"]] == ["p:new", "p:old"]


def test_at_most_two_applications_to_one_company_in_thirty_days(client, app_engine):
    token, sid = _student(client, app_engine, apps=3, messages=0)
    for key, company in (("p:a1", "Acme"), ("p:a2", "Acme"), ("p:a3", "Acme"), ("p:z", "Zeta")):
        _job(app_engine, sid, key, key, company)
        _set(app_engine, sid, key, fit="strong")
    _job(app_engine, sid, "p:a0", "Sent already", "Acme")
    _set(app_engine, sid, "p:a0", fit="strong", sent_days=5)
    week = [a["lead_key"] for a in _week(client, token)["week"]]
    assert len([k for k in week if k.startswith("p:a")]) == careers_mcp.COMPANY_CAP - 1 and "p:z" in week
    # Sent more than COMPANY_DAYS ago, it no longer counts.
    _set(app_engine, sid, "p:a0", sent_days=careers_mcp.COMPANY_DAYS + 1)
    week = [a["lead_key"] for a in _week(client, token)["week"]]
    assert len([k for k in week if k.startswith("p:a")]) == careers_mcp.COMPANY_CAP


def test_results_are_split_by_fit_by_age_and_by_the_nth_application_to_a_company(client, app_engine):
    token, sid = _student(client, app_engine, apps=3, messages=0)
    for key, company, fit, days, sent in (("p:a1", "Acme", "strong", 2, 1), ("p:a2", "Acme", "partial", 20, 0),
                                          ("p:z", "Zeta", "strong", 6, 2)):
        _job(app_engine, sid, key, key, company)
        _set(app_engine, sid, key, fit=fit, days=days, sent_days=sent)
    _call(client, token, "careers_mark", {"lead_key": "p:a1", "mark": "interview", "sender": "r@acme.example",
                                          "subject": "Interview"})
    s, _ = _call(client, token, "careers_read", {"what": "results"})
    s = s["season"]
    assert s["fit"] == {"strong": {"applications": 2, "interviews": 1}, "partial": {"applications": 1, "interviews": 0}}
    # Age when sent: a1 sent 1 day after a 2-day-old lead arrived (1 day), a2 20 days, z 4 days.
    assert s["age_when_sent"] == {"0-3 days": {"applications": 1, "interviews": 1},
                                  "4-14 days": {"applications": 1, "interviews": 0},
                                  "over 14 days": {"applications": 1, "interviews": 0}}
    assert s["nth_at_company"] == {"first": {"applications": 2, "interviews": 1}, "second": {"applications": 1, "interviews": 0}}


def test_the_company_cap_counts_every_send_not_only_the_newest_leads(client, app_engine, monkeypatch):
    """Codex, PR 206: the count read the page's newest 200 leads, so older recent sends fell out of it."""
    from studybuddy_server import careers
    token, sid = _student(client, app_engine, apps=3, messages=0)
    _job(app_engine, sid, "p:a1", "a1", "Acme")
    _set(app_engine, sid, "p:a1", fit="strong")
    for i in range(2):
        _job(app_engine, sid, f"p:s{i}", f"sent {i}", "Acme")
        _set(app_engine, sid, f"p:s{i}", fit="strong", days=20, sent_days=5)
    real = careers.load

    def newest_only(engine, s):                       # the page shows only the newest leads: the sent ones fall off
        got = list(real(engine, s))
        got[1] = [r for r in got[1] if r.sent_at is None]
        return tuple(got)
    monkeypatch.setattr(careers, "load", newest_only)
    assert _week(client, token)["week"] == []


def test_a_job_already_held_keeps_its_companys_place(client, app_engine):
    """Codex, PR 206: new strong fits took both slots before the jobs already held were reached."""
    token, sid = _student(client, app_engine, apps=4, messages=5)
    from tests.server.test_careers_mcp import _person
    from tests.server.test_careers_warm import _people
    for key in ("p:h1", "p:h2"):
        _job(app_engine, sid, key, key, "Acme")
        _set(app_engine, sid, key, fit="partial")
    _people(client, token, "Acme", _person("Ana Lee", "Engineer", email="ana@acme.com", basis="published"))
    assert sorted(h["lead_key"] for h in _week(client, token)["held"]) == ["p:h1", "p:h2"]
    for key in ("p:n1", "p:n2"):
        _job(app_engine, sid, key, key, "Acme")
        _set(app_engine, sid, key, fit="strong")
    w = _week(client, token)
    assert sorted(h["lead_key"] for h in w["held"]) == ["p:h1", "p:h2"]
    assert not [a for a in w["week"] if a["lead_key"] in ("p:n1", "p:n2")]


def test_results_say_unknown_rather_than_guess(client, app_engine):
    """Codex, PR 206: a lead seen again after it was sent looked fresh, and jobs with no company were one employer."""
    token, sid = _student(client, app_engine, apps=3, messages=0)
    _job(app_engine, sid, "p:x", "x", "Acme")
    _set(app_engine, sid, "p:x", fit="strong", sent_days=10)
    _set(app_engine, sid, "p:x", days=1)                                   # seen again after it was sent
    for key in ("p:n1", "p:n2"):
        _job(app_engine, sid, key, key, "")
        _set(app_engine, sid, key, fit="strong", sent_days=3)
    s, _ = _call(client, token, "careers_read", {"what": "results"})
    s = s["season"]
    assert s["age_when_sent"]["unknown"]["applications"] == 1
    assert s["nth_at_company"]["unknown company"]["applications"] == 2 and "second" not in s["nth_at_company"]


def test_two_sends_at_one_moment_are_ordered_the_same_every_read(client, app_engine):
    """Codex, PR 206 (P3): a tie on sent_at let first and second swap between reads."""
    token, sid = _student(client, app_engine, apps=3, messages=0)
    for key in ("p:b", "p:a"):
        _job(app_engine, sid, key, key, "Acme")
        _set(app_engine, sid, key, fit="strong")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET sent_at = date_trunc('second', now())"))
    _call(client, token, "careers_mark", {"lead_key": "p:a", "mark": "interview", "sender": "r@acme.example",
                                          "subject": "Interview"})
    for _ in range(3):
        s, _ = _call(client, token, "careers_read", {"what": "results"})
        assert s["season"]["nth_at_company"]["first"] == {"applications": 1, "interviews": 1}
