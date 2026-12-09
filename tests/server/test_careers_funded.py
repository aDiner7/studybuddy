"""Companies that just raised (decision 2026-11-19): the agent sends a pre-seed or seed round from the last 14 days
with submit_funded, five a week, once a company; for 90 days the week asks for the people there, founders first; a
founder ranks first among the people written to there; a guessed address is allowed there and labelled."""
from datetime import date, timedelta

from sqlalchemy import text

from studybuddy_server import careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call
from tests.server.test_careers_warm import _people, _student, _week
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)


def _round(company, days_ago=3, url=None, **kw):
    return {"company": company, "site": f"https://{company.lower()}.com", "round": "seed", "amount_usd": 5_000_000,
            "announced_on": (date.today() - timedelta(days=days_ago)).isoformat(),
            "source_url": url or f"https://news.example.com/{company.lower()}-raises",
            "why": "Builds tools for AI agents, which the student has shipped", **kw}


def _fund(client, token, *companies):
    return _call(client, token, "submit_funded", {"companies": list(companies)})


def _raw_fund(client, token, *companies):
    """As an agent's JSON reaches StudyBuddy: escaped, so a lone surrogate arrives as \\ud800 and parses into the string."""
    import json
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "submit_funded", "arguments": {"companies": list(companies)}}})
    r = client.post("/careers/mcp", content=body, headers={"Authorization": f"Bearer {token}",
                                                         "content-type": "application/json"})
    res = r.json()["result"]
    return (res["content"][0]["text"] if res["isError"] else json.loads(res["content"][0]["text"])), res["isError"]


def _finds(client, token):
    return {f["company"]: f for f in _week(client, token).get("find_people", [])}


def test_a_recent_round_is_kept_once_and_asks_for_the_founders(client, app_engine):
    token, sid = _student(client, app_engine)
    got, err = _fund(client, token, _round("Cowboy"))
    assert not err and got["kept"] == ["Cowboy"] and got["refused"] == []
    again, err = _fund(client, token, _round("Cowboy"))
    assert not err and again["kept"] == [] and again["refused"] == [{"company": "Cowboy", "why": "already sent"}]
    f = _finds(client, token)["Cowboy"]
    assert f["do"] == "find_people" and f["minutes"] == 0
    assert f["funded"]["round"] == "seed" and f["funded"]["source_url"].endswith("cowboy-raises")
    assert "founders" in f["how"] and "submit_people" in f["how"] and "careers_searched" in f["how"]


def test_an_old_round_a_social_source_and_a_sixth_company_are_refused(client, app_engine):
    token, _ = _student(client, app_engine)
    got, err = _fund(client, token, _round("Old", days_ago=15),
                     _round("Tweet", url="https://x.com/tweet/status/1"),
                     _round("Post", url="https://www.linkedin.com/posts/abc"))
    assert not err and got["kept"] == []
    assert {r["company"] for r in got["refused"]} == {"Old", "Tweet", "Post"}
    got, err = _fund(client, token, *[_round(f"Co{i}") for i in range(5)])
    assert not err and len(got["kept"]) == 5
    got, err = _fund(client, token, _round("Sixth"))
    assert not err and got["kept"] == [] and "5" in got["note"]
    _, err = _fund(client, token, *[_round(f"Many{i}") for i in range(6)])
    assert err


def test_a_bad_round_is_refused(client, app_engine):
    token, _ = _student(client, app_engine)
    assert _fund(client, token, _round("Big", round="series_a"))[1]
    assert _fund(client, token, _round("Soon", days_ago=-2))[1]
    assert _fund(client, token, {"company": "Bare"})[1]


def test_someone_found_ends_the_ask_and_the_founder_is_written_to_first(client, app_engine):
    token, sid = _student(client, app_engine)
    _fund(client, token, _round("Cowboy"))
    _people(client, token, "Cowboy",
            {"name": "Ryan Chan", "title": "Head of Product", "source_url": "https://news.example.com/cowboy-raises",
             "email": "ryan@cowboylabs.inc", "email_basis": "guessed"},
            {"name": "Cal Dupont", "title": "Founder and CEO", "source_url": "https://cowboy.inc/blog/meet-cowboy",
             "email": "cal@cowboylabs.inc", "email_basis": "guessed"})
    week = _week(client, token)
    assert "Cowboy" not in {f["company"] for f in week.get("find_people", [])}
    to = [m for m in week["messages"] if m["company"] == "Cowboy"]
    assert to[0]["name"] == "Cal Dupont" and to[0]["email_basis"] == "guessed"
    assert to[0]["funded"]["round"] == "seed"


def test_a_guess_and_a_founder_are_allowed_only_at_a_funded_company(client, app_engine):
    token, sid = _student(client, app_engine)
    _, err = _call(client, token, "submit_people", {"company": "Plain", "people": [
        {"name": "Ana Lee", "title": "CEO", "source_url": "https://plain.com/team",
         "email": "ana@plain.com", "email_basis": "guessed"}]})
    assert err
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO funded_companies (student_id, company_key, company, round, announced_on, "
                       "source_url, why, created_at) VALUES (:s, 'stale', 'Stale', 'seed', current_date - 100, "
                       "'https://news.example.com/stale', 'x', now() - interval '100 days')"), {"s": sid})
    _, err = _call(client, token, "submit_people", {"company": "Stale", "people": [
        {"name": "Bo Kim", "title": "Founder", "source_url": "https://stale.com/team",
         "email": "bo@stale.com", "email_basis": "guessed"}]})
    assert err
    assert "Stale" not in _finds(client, token)


def test_a_funded_company_the_student_avoids_is_not_asked(client, app_engine):
    token, _ = _student(client, app_engine)
    _call(client, token, "careers_setup", {"plan": {"avoid": "Cowboy"}})
    _fund(client, token, _round("Cowboy"))
    assert "Cowboy" not in _finds(client, token)


def test_a_search_that_found_nobody_waits(client, app_engine):
    token, _ = _student(client, app_engine)
    _fund(client, token, _round("Cowboy"))
    _call(client, token, "careers_searched", {"company": "Cowboy"})
    assert "Cowboy" not in _finds(client, token)


def _described(client, token, name):
    from tests.server.test_careers_mcp import _careers
    tools = _careers(client, token, "tools/list").json()["result"]["tools"]
    return next(t["description"] for t in tools if t["name"] == name)


def test_submit_people_says_the_founder_and_guess_exception_is_dated(client, app_engine):
    token, _ = _student(client, app_engine)
    said = _described(client, token, "submit_people")
    assert "sent with submit_funded" in said
    assert "email_basis guessed" in said


def test_a_social_host_spelled_another_way_is_still_refused(client, app_engine):
    token, _ = _student(client, app_engine)
    got, err = _fund(client, token, _round("Dot", url="https://x.com./a/status/1"),
                     _round("Upper", url="https://WWW.LinkedIn.COM/posts/abc"))
    assert not err and got["kept"] == []


def test_an_amount_too_big_to_store_or_a_name_that_is_not_text_is_refused(client, app_engine):
    token, _ = _student(client, app_engine)
    _, err = _fund(client, token, _round("Huge", amount_usd=2 ** 63), _round("Fine"))
    assert err
    assert _fund(client, token, _round("Bad", why=None))[1]
    assert _fund(client, token, {**_round("Bad"), "company": None})[1]


def test_a_funded_company_with_an_open_job_is_asked_for_once_founders_first(client, app_engine):
    from tests.server.test_careers_find_people import _job
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:cowboy", "SWE Intern", "Cowboy")
    _fund(client, token, _round("Cowboy"))
    finds = [f for f in _week(client, token).get("find_people", []) if f["company"] == "Cowboy"]
    assert len(finds) == 1 and finds[0]["funded"] and "founders" in finds[0]["how"]
    assert finds[0]["for_jobs"] == [{"lead_key": "p:cowboy", "title": "SWE Intern"}]


def test_the_weekly_count_and_its_inserts_run_under_the_students_lock():
    import inspect
    from studybuddy_server import careers_mcp
    src = inspect.getsource(careers_mcp._funded)
    assert src.index("pg_advisory_xact_lock") < src.index("SELECT count(*) FROM funded_companies")


def test_the_exception_is_dated_from_the_announcement(client, app_engine):
    token, _ = _student(client, app_engine)
    said = _described(client, token, "submit_people")
    assert said.count("announced in the last 90 days") == 2


def test_an_older_funded_company_with_a_job_keeps_its_search_behind_five_newer(client, app_engine):
    from tests.server.test_careers_find_people import _job
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:cowboy", "SWE Intern", "Cowboy")
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO funded_companies (student_id, company_key, company, round, announced_on, source_url, "
                       "why, created_at) VALUES (:s, 'cowboy', 'Cowboy', 'seed', current_date - 30, "
                       "'https://news.example.com/c', 'x', now() - interval '20 days')"), {"s": sid})
    _fund(client, token, *[_round(f"New{i}") for i in range(5)])
    assert "Cowboy" in _finds(client, token)


def test_a_nul_in_a_link_is_refused_before_anything_is_stored(client, app_engine):
    token, _ = _student(client, app_engine)
    for bad in (_round("Nul", url="https://news.example.com/round\u0000"), _round("Nul", site="https://nul.com/\u0000"),
                _round("Sur", url="https://news.example.com/round\ud800"), _round("Sur\ud800"),
                _round("Sur", why="fits \ud800")):
        said, err = _raw_fund(client, token, _round("Fine"), bad)
        assert err and "NUL" in said and "UTF-8" in said
    assert _fund(client, token, _round("Fine"))[0]["kept"] == ["Fine"]


def test_a_connection_at_a_funded_company_with_no_job_is_written_to(client, app_engine):
    token, sid = _student(client, app_engine)
    with student_scope(app_engine, sid) as c:
        up = c.execute(text("INSERT INTO connection_imports (student_id, upload, batches, finished_at) "
                            "VALUES (:s, gen_random_uuid(), 1, now()) RETURNING upload"), {"s": sid}).scalar_one()
        c.execute(text("INSERT INTO connections (student_id, contact_key, first, last, company, company_key, archetype, "
                       "upload, live, email) VALUES (:s, 'k1', 'Pat', 'Lo', 'Cowboy', 'cowboy', 'peer_engineer', :u, "
                       "true, 'pat@cowboy.inc')"), {"s": sid, "u": up})
    _fund(client, token, _round("Cowboy"))
    assert "Pat Lo" in [m["name"] for m in _week(client, token)["messages"]]


def test_a_round_rides_on_a_message_paired_with_an_application(client, app_engine):
    from tests.server.test_careers_warm import _job as _ready
    token, sid = _student(client, app_engine)
    _ready(app_engine, sid, "p:cowboy", "SWE Intern", "Cowboy")
    _fund(client, token, _round("Cowboy"))
    _people(client, token, "Cowboy", {"name": "Cal Dupont", "title": "Founder and CEO",
                                      "source_url": "https://cowboy.inc/blog/meet-cowboy",
                                      "email": "cal@cowboylabs.inc", "email_basis": "guessed"})
    week = _week(client, token)
    (to,) = [m for m in week["messages"] if m.get("name") == "Cal Dupont"]
    assert to["for_job"]["lead_key"] == "p:cowboy" and to["funded"]["round"] == "seed"


def test_a_gone_person_or_a_search_before_the_round_does_not_hide_it(client, app_engine):
    token, sid = _student(client, app_engine)
    _people(client, token, "Cowboy", {"name": "Old Hand", "title": "Engineer", "source_url": "https://cowboy.inc/team"})
    _call(client, token, "submit_people", {"company": "Cowboy", "people": [{"name": "Old Hand", "gone": True}]})
    _call(client, token, "careers_searched", {"company": "Cowboy"})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE people_searches SET searched_at = now() - interval '1 day'"))
    _fund(client, token, _round("Cowboy"))
    assert "Cowboy" in _finds(client, token)


def test_a_funded_company_past_the_five_keeps_its_funded_instructions(client, app_engine):
    from tests.server.test_careers_find_people import _job
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:cowboy", "SWE Intern", "Cowboy")
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO funded_companies (student_id, company_key, company, round, announced_on, source_url, "
                       "why, created_at) VALUES (:s, 'cowboy', 'Cowboy', 'seed', current_date - 30, "
                       "'https://news.example.com/c', 'x', now() - interval '20 days')"), {"s": sid})
    _fund(client, token, *[_round(f"New{i}") for i in range(5)])
    f = _finds(client, token)["Cowboy"]
    assert f["funded"]["round"] == "seed" and f["how"] == careers_mcp.FUNDED_RULE and f["for_jobs"]
