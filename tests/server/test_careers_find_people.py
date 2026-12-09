"""Finding the people who decide (decision 2026-10-24, find people): when a company with one of the student's open
jobs has nobody found on public pages, the week asks the agent to find its hiring manager and a recruiter, once a
search; and the way to write says how to write to the student's own connections, who have no facts."""
from sqlalchemy import text

from studybuddy_server import careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call
from tests.server.test_careers_warm import _job as _ready, _student, _week
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)


def _fit(app_engine, sid, key, label=None, fit=None):
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET label = :l, cut = CAST(:c AS jsonb) WHERE lead_key = :k"),
                  {"k": key, "l": label, "c": None if fit is None else '{"fit": "%s"}' % fit})


def _job(app_engine, sid, key, title, company, **kw):
    """A job marked Right for you, which find_people searches for (decision 2026-10-24)."""
    _ready(app_engine, sid, key, title, company, **kw)
    _fit(app_engine, sid, key, label=True)


def _finds(client, token):
    return {f["company"]: f for f in _week(client, token).get("find_people", [])}


def test_a_company_with_an_open_job_and_nobody_found_is_searched_for(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (f,) = _finds(client, token).values()
    assert f["do"] == "find_people" and f["minutes"] == 0 and f["company"] == "Clay"
    assert f["for_jobs"] == [{"lead_key": "p:clay", "title": "SWE Intern"}]
    assert "hiring manager" in f["how"] and "facts" in f["how"] and "careers_searched" in f["how"]
    assert "LinkedIn only as careers_whoami's linkedin_search allows" in f["how"]      # decision 2026-11-10


def _connection(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        up = c.execute(text("INSERT INTO connection_imports (student_id, upload, batches, finished_at) "
                            "VALUES (:s, gen_random_uuid(), 1, now()) RETURNING upload"), {"s": sid}).scalar_one()
        c.execute(text("INSERT INTO connections (student_id, contact_key, first, last, company, company_key, archetype, "
                       "upload, live, profile_url) VALUES (:s, 'k1', 'Pat', 'Lo', 'Clay', 'clay', 'peer_engineer', :u, "
                       "true, 'https://www.linkedin.com/in/pat-lo')"), {"s": sid, "u": up})


def test_a_connection_there_is_not_a_decision_maker_so_the_search_still_comes(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _connection(app_engine, sid)
    assert "Clay" in _finds(client, token)


def test_someone_found_or_a_search_reported_stops_it_until_30_days_pass(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _job(app_engine, sid, "p:ramp", "Data Intern", "Ramp")
    assert not _call(client, token, "submit_people", {"company": "Clay", "people": [
        {"name": "Ana Lee", "title": "Engineering Manager", "source_url": "https://clay.com/team"}]})[1]
    got, err = _call(client, token, "careers_searched", {"company": "Ramp"})
    assert not err and got["searched"] is True
    assert _finds(client, token) == {}
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE people_searches SET searched_at = now() - interval '31 days'"))
    assert list(_finds(client, token)) == ["Ramp"]
    msg, err = _call(client, token, "careers_searched", {"company": ""})
    assert err and "company" in msg


def test_at_most_five_companies_a_read_and_never_one_avoided(client, app_engine):
    token, sid = _student(client, app_engine)
    for n in range(7):
        _job(app_engine, sid, f"p:co{n}", "SWE Intern", f"Company{chr(65 + n)}")
    _call(client, token, "careers_setup", {"plan": {"avoid": "CompanyA"}})
    finds = _finds(client, token)
    assert len(finds) == careers_mcp.FIND_A_WEEK == 5 and "CompanyA" not in finds


def test_the_way_to_write_says_how_to_write_to_a_connection(client, app_engine):
    w = careers_mcp.WRITE
    assert "person_facts" in w and "connection" in w and "c:" in w and "p:" in w
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    _connection(app_engine, sid)
    w = _week(client, token)
    assert any(m["ref"].startswith("c:") for m in w["messages"]) and "connection" in w["write"]


def test_a_search_is_kept_with_the_student_and_goes_with_them(client, app_engine):
    token, sid = _student(client, app_engine)
    _call(client, token, "careers_searched", {"company": "Clay"})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT company_key FROM people_searches")).scalar_one() == "clay"


def test_a_closed_job_never_asks_for_a_search_or_takes_a_place(client, app_engine):
    """Codex, 2026-10-24: closed jobs still asked for a search, and five newer closed ones took every place."""
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:open", "SWE Intern", "OpenCo")
    _job(app_engine, sid, "p:mix1", "SWE Intern", "MixCo")
    _job(app_engine, sid, "p:mix2", "Data Intern", "MixCo")
    for n in range(5):
        _job(app_engine, sid, f"p:shut{n}", "SWE Intern", f"Shut{chr(65 + n)}")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET received_at = now() WHERE lead_key LIKE 'p:shut%'"))   # newest first
        c.execute(text("UPDATE job_leads SET closed_at = now() WHERE lead_key LIKE 'p:shut%' OR lead_key = 'p:mix1'"))
    finds = _finds(client, token)
    assert set(finds) == {"OpenCo", "MixCo"}
    assert finds["MixCo"]["for_jobs"] == [{"lead_key": "p:mix2", "title": "Data Intern"}]


def test_only_best_fit_jobs_ask_for_a_search_and_marked_ones_come_first(client, app_engine):
    """Ari, 2026-10-24: the newest leads (Accenture, LEGO, Parsons) took every place ahead of his best fits."""
    token, sid = _student(client, app_engine)
    for key, company, label, fit in (("p:yes", "Palantir", True, None), ("p:strong", "Datadog", None, "strong"),
                                     ("p:partial", "Accenture", None, "partial"), ("p:none", "LEGO", None, None),
                                     ("p:no", "Parsons", False, "strong"), ("p:mixed", "Ramp", None, "strong")):
        _ready(app_engine, sid, key, "Intern", company)
        _fit(app_engine, sid, key, label, fit)
    _ready(app_engine, sid, "p:mixed2", "Other Intern", "Ramp")              # an unsorted job beside a strong one
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET received_at = now() WHERE lead_key IN ('p:strong', 'p:mixed')"))
    finds = list(_finds(client, token))
    assert finds == ["Palantir", "Datadog", "Ramp"] or finds == ["Palantir", "Ramp", "Datadog"]
    assert _finds(client, token)["Ramp"]["for_jobs"] == [{"lead_key": "p:mixed", "title": "Intern"}]
