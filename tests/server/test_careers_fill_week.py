"""StudyBuddy Careers fills the week's applications in one sitting (plan
00-inbox/2026-10-12-careers-fills-the-week-in-one-sitting-plan.md, step 4): one call hands over every fillable
application in the week, the agent fills each in its own tab and stops before Submit, and a filled form counts at the
student's smaller share of the minutes."""
import json

from sqlalchemy import text

from studybuddy_server import careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call
from tests.server.test_careers_warm import _job, _student, _week
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)


def _admin(monkeypatch, app_engine, sid):
    """The week ships dark until Ari's live test (step 11): only an admin is handed it."""
    with student_scope(app_engine, sid) as c:
        email = c.execute(text("SELECT email FROM students WHERE id = :s"), {"s": sid}).scalar_one()
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", email.upper())          # the list is compared lowercased

def _fillable(app_engine, sid, *keys):
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_source = 'board', cut = '{\"fit\": \"strong\"}'::jsonb "
                       "WHERE lead_key = ANY(:k)"), {"k": list(keys)})
        c.execute(text("UPDATE preferences SET careers_answers = CAST(:a AS jsonb) WHERE student_id = :s"),
                  {"s": sid, "a": json.dumps({"phone": "+1 212 555 0142", "at": "2026-10-12T00:00:00+00:00"})})


def test_one_call_hands_over_the_weeks_fillable_applications(client, app_engine, monkeypatch):
    token, sid = _student(client, app_engine, apps=4, messages=0)
    _admin(monkeypatch, app_engine, sid)
    for key, company in (("p:a", "Acme"), ("p:b", "Beta"), ("p:c", "Gamma")):
        _job(app_engine, sid, key, key, company)
    _fillable(app_engine, sid, "p:a", "p:b")                       # p:c has no page on the employer's board
    got, err = _call(client, token, "careers_read", {"what": "week"})
    assert not err
    week = [a["lead_key"] for a in got["week"]]
    out, err = _call(client, token, "get_application", {"week": True})
    assert not err, out
    assert [p["lead"] for p in out["packs"]] == [k for k in week if k in ("p:a", "p:b")]
    assert [s["lead"] for s in out["skipped"]] == ["p:c"] and out["skipped"][0]["why"]
    for words in ("its own tab", "Stop before Submit", "report_fill", "one list", "submit_form", "ask_student", "in one message", "tell the student that tab is ready, with the work authorisation and sponsorship answers you picked first", "while you fill the next",
                  "Never press Enter or Return"):
        assert words in out["rules"], words
    assert all("rules" not in p for p in out["packs"])                     # said once, for the sitting
    out, err = _call(client, token, "get_application", {"week": True, "lead": "p:a"})
    assert err                                                             # one or the other


def test_one_sitting_is_at_most_ten(client, app_engine, monkeypatch):
    token, sid = _student(client, app_engine, apps=12, messages=0)
    _admin(monkeypatch, app_engine, sid)
    keys = [f"p:{i:02d}" for i in range(12)]
    for i, key in enumerate(keys):
        _job(app_engine, sid, key, key, f"Co{i}")
    _fillable(app_engine, sid, *keys)
    out, _ = _call(client, token, "get_application", {"week": True})
    assert len(out["packs"]) == careers_mcp.SITTING_MAX == 10


def test_a_form_the_agent_filled_counts_at_the_students_share(client, app_engine):
    token, sid = _student(client, app_engine, apps=3, messages=0)
    _job(app_engine, sid, "p:gh", "On Greenhouse", "Acme")
    _job(app_engine, sid, "p:wd", "On Lever", "Beta", url="https://jobs.lever.co/beta/1")     # fills are on the three hosts
    _job(app_engine, sid, "p:stuck", "Stopped", "Gamma")
    _fillable(app_engine, sid, "p:gh", "p:wd", "p:stuck")
    for key, stopped in (("p:gh", None), ("p:wd", None), ("p:stuck", "a CAPTCHA")):
        out = _call(client, token, "report_fill", {"lead": key, "filled": ["Name", "Email"], "left": [],
                                                    **({"stopped": stopped} if stopped else {})})
        assert not out[1], out
        _call(client, token, "careers_mark", {"lead_key": key, "mark": "applied"})
    s, _ = _call(client, token, "careers_read", {"what": "results"})
    s = s["season"]
    # Filled and not stopped: 2 (Greenhouse) + 2 (Lever); stopped: the full 4.
    assert s["minutes"] == 2 + 2 + 4
    assert s["filled"] == {"yes": {"applications": 2, "interviews": 0}, "no": {"applications": 1, "interviews": 0}}


def test_careers_off_is_refused_before_the_week_is_read(client, app_engine, monkeypatch):
    """Codex, PR 207: the week (and its referral pairs) was read before the Careers check."""
    from studybuddy_server import careers
    token, sid = _student(client, app_engine, apps=2, messages=5)
    _admin(monkeypatch, app_engine, sid)
    _job(app_engine, sid, "p:a", "a", "Acme")
    _fillable(app_engine, sid, "p:a")
    careers.switch(app_engine, sid, False)
    out, err = _call(client, token, "get_application", {"week": True})
    assert err and "Careers is off" in out
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM warm_pairs")).scalar_one() == 0


def test_an_empty_sitting_says_what_the_week_asks_first(client, app_engine, monkeypatch):
    """Codex, PR 207: a sitting emptied by referral holds said nothing of the messages that release them."""
    from tests.server.test_careers_mcp import _person
    from tests.server.test_careers_warm import _people
    token, sid = _student(client, app_engine, apps=2, messages=5)
    _admin(monkeypatch, app_engine, sid)
    _job(app_engine, sid, "p:a", "a", "Acme")
    _fillable(app_engine, sid, "p:a")
    (ana,) = _people(client, token, "Acme", _person("Ana Lee", "Engineer", email="ana@acme.com", basis="published"))
    out, err = _call(client, token, "get_application", {"week": True})
    assert not err and out["packs"] == []
    assert [h["lead"] for h in out["held"]] == ["p:a"]
    assert [(m["ref"], m["for_job"]["lead_key"]) for m in out["messages"]] == [(ana, "p:a")]


def test_a_student_who_is_not_an_admin_gets_the_one_job_list(client, app_engine, monkeypatch):
    """Step 11: the week ships dark. Anyone else asking for it gets what get_application with no lead gives, and the
    week (and its referral pairs) is never read for them."""
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", "someone-else@example.edu")
    token, sid = _student(client, app_engine, apps=2, messages=5)
    _job(app_engine, sid, "p:a", "a", "Acme")
    _fillable(app_engine, sid, "p:a")

    def never(*a, **k):
        raise AssertionError("the week was read for a student who is not an admin")
    monkeypatch.setattr(careers_mcp, "_read", never)                     # Codex, PR 207: prove it, not infer it
    out, err = _call(client, token, "get_application", {"week": True})
    plain, _ = _call(client, token, "get_application", {})
    assert not err and out == plain and "packs" not in out
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM warm_pairs")).scalar_one() == 0
