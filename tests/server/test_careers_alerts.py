"""Careers, slice 5 (00-inbox/2026-10-01-careers-tab-plan.md, T14 and T15;
decision 2026-10-01, StudyBuddy advises the student on their LinkedIn alerts):
the alerts to create, from the search, and each week what every alert sent,
how much of it fit, and the one change to make. Fixed wording and counting:
no model and no agent. The student changes LinkedIn by hand."""
import pytest
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import event

from studybuddy_server import alerts, careers, scorer
from tests.server.test_careers import CAREERS_PAGE_QUERIES, PROFILE, FakeScorer, _admin, _lead, _on
from tests.server.test_connector import _connect, _csrf, _sid, _tool, client  # noqa: F401  (client is a fixture)

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
SURE = {"role": "internship", "role_confidence": 0.95, "in_field": 0.95, "place_ok": 0.95}


def _row(alert, days=1, score=SURE, version="v", source="alert", title="Job"):
    return SimpleNamespace(alert=alert, source=source, title=title, received_at=NOW - timedelta(days=days),
                           score=score, score_version=version)


def _p(**over):
    return scorer.Profile(**{**PROFILE, **over})


def test_the_starter_list_comes_from_the_search_for_three_majors():
    finance = alerts.starter(_p(field="Finance", roles="investment banking analyst intern, research analyst",
                                places="New York; Remote", kinds=["internship"], companies="Bloomberg, Two Sigma"))
    assert [a["words"] for a in finance] == ['"investment banking analyst intern"', '"investment banking analyst intern"',
                                             '"research analyst"', '"research analyst"', "Bloomberg", "Two Sigma"]
    first, remote = finance[0], finance[1]
    assert first["place"] == "New York" and first["filters"] == ["Experience level: Internship", "Job type: Internship"]
    assert remote["place"] == "" and "Remote" in " ".join(remote["filters"])
    assert finance[4]["company"] and finance[4]["filters"] == ["Company: Bloomberg"]
    # With no role named, the field and the kind of role stand in; a graduate's search asks for entry level.
    cs = alerts.starter(_p(field="Computer Science", roles="", places="Boston", kinds=["new_grad"]))
    assert cs == [{"words": '"Computer Science"', "place": "Boston", "company": False,
                   "filters": ["Experience level: Entry level", "Job type: Full-time"],
                   "url": "https://www.linkedin.com/jobs/search/?keywords=%22Computer+Science%22&location=Boston"}]
    both = alerts.starter(_p(field="Nursing", roles="nurse intern", places="Chicago; Evanston; Remote; Oak Park", kinds=["internship", "new_grad"]))
    assert both[0]["filters"] == ["Experience level: Internship or Entry level"]
    assert len(alerts.starter(_p(roles=", ".join(f"role {i}" for i in range(9)), places="A; B; C; D",
                                 companies=", ".join(f"Co {i}" for i in range(9))))) <= alerts.MAX_ALERTS == 12
    assert alerts.starter(None) == []


def test_each_alert_is_counted_and_gets_the_one_change_to_make():
    p = _p()
    v = p.version()
    exp = {**SURE, "role": "experienced", "role_confidence": 0.95}
    far = {**SURE, "place_ok": 0.05}
    off = {**SURE, "in_field": 0.05}
    rows = ([_row("good alert", score=SURE, version=v)] * 6
            + [_row("senior heavy", score=exp, version=v)] * 5 + [_row("senior heavy", score=SURE, version=v)]
            + [_row("far away", score=far, version=v)] * 6
            + [_row("wrong field", score=off, version=v)] * 12
            + [_row("small", score=exp, version=v)] * 2
            + [_row("unsorted", score=None, version=None)] * 7
            + [_row("gone quiet", days=20, score=SURE, version=v)]
            + [_row("too old to count", days=9, score=exp, version=v)] * 8
            + [_row(None, source="paste"), _row(None)])
    got = {a["name"]: a for a in alerts.report(rows, p, NOW)}
    assert (got["good alert"]["sent"], got["good alert"]["fit"], got["good alert"]["fix"]) == (6, 6, "")
    assert got["senior heavy"]["sent"] == 6 and got["senior heavy"]["fit"] == 1
    assert "set its Experience level to Internship" in got["senior heavy"]["fix"]
    assert "set its location to New York" in got["far away"]["fix"]
    assert "put the role in quotes" in got["wrong field"]["fix"] and "or delete it" in got["wrong field"]["fix"]
    assert got["small"]["fix"] == ""                                   # two jobs are too few to judge an alert by
    assert got["unsorted"]["fit"] == 0 and got["unsorted"]["unsorted"] == 7 and got["unsorted"]["fix"] == ""
    assert got["gone quiet"]["silent"] and got["gone quiet"]["sent"] == 0
    assert "set to Email" in got["gone quiet"]["fix"]
    # A week is seven days: nine days ago is not this week, and not yet silence.
    assert got["too old to count"]["sent"] == 0 and not got["too old to count"]["silent"] and got["too old to count"]["fix"] == ""
    assert None not in got and len(got) == 8
    # A graduate's search is told the graduate's filter, and a search for both kinds is not told to drop one.
    grad = {a["name"]: a for a in alerts.report(rows, _p(kinds=["new_grad"]), NOW)}
    assert grad == {} or all(a["fit"] == 0 for a in grad.values())          # sorted against another search: nothing is current
    intern_rows = [_row("mixed", score={**SURE, "role": "new_grad"}, version=_p(kinds=["internship"]).version())] * 6
    assert "set its Job type to Internship" in alerts.report(intern_rows, _p(kinds=["internship"]), NOW)[0]["fix"]
    assert alerts.report([], p, NOW) == [] and alerts.report(rows, None, NOW) == []
    # In-house review, 2026-10-01: the fix must not send a Boston alert to New York. The place named is the one
    # in the alert's own name; with none there, the student's places; a search for remote work names that filter.
    two = _p(places="New York; Boston")
    far2 = [_row("analyst intern in Boston, MA", score=far, version=two.version())] * 6
    assert "set its location to Boston" in alerts.report(far2, two, NOW)[0]["fix"]
    plain = [_row("analyst intern", score=far, version=two.version())] * 6
    assert "one of the places you chose (New York, Boston)" in alerts.report(plain, two, NOW)[0]["fix"]
    remote = _p(places="Remote")
    assert "set its On-site or remote filter to Remote" in alerts.report(
        [_row("analyst intern", score=far, version=remote.version())] * 6, remote, NOW)[0]["fix"]


def test_the_page_shows_the_list_the_report_and_what_to_add(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    boss.post("/careers/switch", data={"csrf": _csrf(boss), "on": "1"})
    assert "Your alerts" not in boss.get("/careers/info").text                    # no search yet: nothing to build a list from
    form = {"field": "Finance", "roles": "analyst intern", "places": "New York; Remote", "kinds": "internship",
            "graduating": "May 2028", "companies": "Bloomberg, <b>Evil</b>"}
    assert boss.post("/careers/profile", data={**form, "csrf": _csrf(boss)}).headers["location"] == "/careers/info?saved=1#search"
    page = boss.get("/careers/info").text
    assert "Your alerts" in page and "&quot;analyst intern&quot;" in page and "Experience level: Internship" in page
    assert "Daily, by email" in page and "&lt;b&gt;Evil&lt;/b&gt;" in page and "<b>Evil</b>" not in page
    assert "value='Bloomberg, &lt;b&gt;Evil&lt;/b&gt;'" in page
    assert "StudyBuddy cannot change your alerts" in page
    # No job email has come: the page says what to check, once the agent has looked.
    _, tok = _connect(boss)
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": []})
    assert "no LinkedIn alert email has arrived" in boss.get("/careers/info").text
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [
        _lead(title=f"Senior Thing {i}", link=None, alert="<i>analyst</i> intern") for i in range(6)]})
    # Not sorted is not unfit: until the sorter has read them the page says only that, and suggests nothing.
    page = boss.get("/careers/info").text
    assert "6 jobs this week, not sorted yet." in page and "none of them a fit" not in page and "Try adding" not in page
    careers.score_new(app_engine, sid, FakeScorer({f"Senior Thing {i}": ("experienced", 0.97, 0.9, 0.9) for i in range(6)}))
    page = boss.get("/careers/info").text
    assert "&lt;i&gt;analyst&lt;/i&gt; intern" in page and "<i>analyst</i>" not in page
    assert "6 jobs this week, none of them a fit" in page and "set its Experience level to Internship" in page
    assert "Jobs, then Preferences, then Job alerts" in page
    # Few fits in the week: the list says which alert to add, one the student does not seem to have.
    assert "Few of this week&#x27;s jobs fit. Try adding" in page
    assert "LinkedIn may name these filters differently" in page
    said = re.sub(r"href='[^']*'", "", page.split("<h2>Your alerts</h2>")[1].split("<h2>")[0])   # a link's own escapes are not a figure
    assert "%" not in said
    queries: list[str] = []
    count = lambda *a: queries.append(a[2])     # noqa: E731
    event.listen(app_engine, "before_cursor_execute", count)
    try:
        boss.get("/careers")
    finally:
        event.remove(app_engine, "before_cursor_execute", count)
    assert len(queries) == CAREERS_PAGE_QUERIES                               # counted from what the page already loads


def test_companies_are_the_students_and_stay_out_of_what_the_sorter_is_sent():
    p = _p(companies="Bloomberg, Two Sigma")
    assert "companies" not in p.search() and p.version() == _p().version()
    # Naming a company for an alert is not a new question for the second cut either: no posting is read again for it.
    assert careers._cut_version(p, "r", "x") == careers._cut_version(_p(), "r", "x")
    assert careers._cut_version(_p(authorisation="needs_sponsorship"), "r", "x") != careers._cut_version(_p(), "r", "x")
    assert careers._cut_version(_p(places="Boston"), "r", "x") != careers._cut_version(_p(), "r", "x")


# --- the page walks the student through making an alert (approved 2026-10-01) --------------------------

def test_each_alert_to_create_opens_its_search_on_linkedin_with_the_words_and_place_filled_in():
    made = alerts.starter(_p(roles="data analyst, risk & compliance", places="New York, NY; Remote", companies="AT&T"))
    by = {(s["words"], s["place"]): s["url"] for s in made}
    assert by[('"data analyst"', "New York, NY")] == \
        "https://www.linkedin.com/jobs/search/?keywords=%22data+analyst%22&location=New+York%2C+NY"
    # Remote is a filter the student sets, not a place LinkedIn can be sent to; a company is searched by its name.
    assert by[('"data analyst"', "")] == "https://www.linkedin.com/jobs/search/?keywords=%22data+analyst%22"
    assert by[("AT&T", "")] == "https://www.linkedin.com/jobs/search/?keywords=AT%26T"
    assert by[('"risk & compliance"', "New York, NY")].startswith("https://www.linkedin.com/jobs/search/?keywords=%22risk+%26+compliance%22&")
    # Only the words and the place: LinkedIn's filter codes are not documented, so the filters stay as written steps.
    assert all(set(u.split("?")[1].replace("&", "=").split("=")[::2]) <= {"keywords", "location"} for u in by.values())


def test_the_steps_are_open_until_the_first_job_email_and_folded_after():
    p = _p(companies="<script>")
    new = alerts.section([], p, None, NOW)
    assert "<details class=carhow open>" in new and "How to create an alert" in new
    for said in ("switch the job alert toggle to <b>On</b>", "<b>Manage alerts</b>", "Daily and Email", "<b>Done</b>",
                 "In the phone app", "at most 20 alerts", "your primary email address",
                 "Me, then Settings &amp; Privacy, then Sign in &amp; security, then Email addresses",
                 "the Gmail Finn reads, or one that forwards to it", "and its place where it has one"):
        assert said in new, said
    assert new.count("Open this search on LinkedIn") == len(alerts.starter(p))
    assert "rel='noopener noreferrer' target=_blank" in new and "<script>" not in new and "%3Cscript%3E" in new
    # A pasted job is not an alert email: the steps stay open. One alert email folds them, while StudyBuddy still holds it.
    assert "<details class=carhow open>" in alerts.section([_row("x", source="paste")], p, None, NOW)
    old = alerts.section([_row("analyst intern", days=40)], p, None, NOW)
    assert "<details class=carhow>" in old and "How to create an alert" in old and "open>" not in old.split("carhow")[1][:8]
    assert alerts.section([], None, None, NOW) == ""


def test_a_job_linkedin_picked_itself_is_a_lead_and_not_an_alert():
    """LinkedIn's "jobs picked for you" email names no alert (read 2026-10-01): its jobs are leads, but they
    do not fold the steps, and they do not stand in for an alert that is not emailing."""
    p, read = _p(), NOW - timedelta(hours=1)
    picked = [_row(None), _row("")]
    page = alerts.section(picked, p, read, NOW)
    assert "<details class=carhow open>" in page and "no LinkedIn alert email has arrived in two weeks" in page
    assert alerts.report(picked, p, NOW) == []
    named = alerts.section(picked + [_row("analyst intern")], p, read, NOW)
    assert "<details class=carhow>" in named and "no LinkedIn alert email has arrived" not in named


def test_a_picked_job_does_not_freshen_the_alert_that_first_sent_it(client, app_engine):
    """In-house review 2026-10-01: an alert that has gone quiet must still read as quiet when LinkedIn
    re-sends one of its old jobs on its own; and a word for "no alert" is not an alert's name."""
    from tests.server.test_careers import _student
    from studybuddy_server.db import student_scope
    from sqlalchemy import text
    sid, tok = _student(client, app_engine)
    then, now = datetime.now(timezone.utc) - timedelta(days=20), datetime.now(timezone.utc)
    _tool(client, tok, "submit_job_leads", {"items": [_lead(alert="analyst intern", received=then.isoformat())]})
    _tool(client, tok, "submit_job_leads", {"items": [_lead(alert=None, received=now.isoformat())]})
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT alert, received_at FROM job_leads")).one()
    assert row.alert == "analyst intern" and abs(row.received_at - then) < timedelta(seconds=1)
    # The alert itself sending it again is news, and does move the date.
    _tool(client, tok, "submit_job_leads", {"items": [_lead(alert="analyst intern", received=now.isoformat())]})
    with student_scope(app_engine, sid) as c:
        assert abs(c.execute(text("SELECT received_at FROM job_leads")).scalar_one() - now) < timedelta(seconds=1)
    for i, word in enumerate(("none", "None", " N/A ", "null", "-", "Jobs you might be interested in", "jobs picked for you")):
        _tool(client, tok, "submit_job_leads", {"items": [
            _lead(title=f"Picked {i}", link=f"https://www.linkedin.com/jobs/view/{4471593270 + i}/", alert=word)]})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM job_leads WHERE title LIKE 'Picked%' AND alert IS NOT NULL")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM job_leads WHERE title LIKE 'Picked%'")).scalar_one() == 7


def test_the_agent_is_told_to_leave_the_alert_out_in_both_places():
    from studybuddy_server import mcp, tools
    assert "leave `alert` out" in mcp.CAREERS_STEP and "(none for" not in mcp.CAREERS_STEP
    assert "the alert's name if the email is an alert's" in tools.REGISTRY["submit_job_leads"][2]


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")
