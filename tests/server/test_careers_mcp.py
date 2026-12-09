"""T0 of the StudyBuddy Careers connector (spec 2026-10-08, decision PR 169): a
throwaway `/careers/mcp` with two tools, so Muse can be tried before any of
the real connector is built. Muse's fixed client comes back for this
endpoint only; the school `/mcp` still refuses it (Muse is retired, 2026-10-03)."""
import json
import uuid

import pytest
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import text

from studybuddy_server import auth, resume
from studybuddy_server.db import student_scope
from tests.server.test_careers_resume import RESUME
from tests.server.test_connector import (_connect, _csrf, _handoff_url, _pkce, _rpc, _sign_in,  # noqa: F401
                                         client)

MUSE = "https://agent.meta.ai/api/hatch/oauth/callback"


def _careers(client, token, method, params=None):
    return client.post("/careers/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                       headers={"Authorization": f"Bearer {token}"})


def _call(client, token, name, arguments=None):
    r = _careers(client, token, "tools/call", {"name": name, "arguments": arguments or {}})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    return (res["content"][0]["text"] if res["isError"] else json.loads(res["content"][0]["text"])), res["isError"]


def _connect_muse(client) -> str:
    """Muse's form takes a Client ID and registers nothing (0044)."""
    verifier, challenge = _pkce()
    q = {"client_id": "studybuddy-muse", "redirect_uri": MUSE, "response_type": "code", "state": "s",
         "code_challenge": challenge, "code_challenge_method": "S256",
         "resource": "http://testserver/careers/mcp"}
    page = client.get("/oauth/authorize", params=q)
    assert page.status_code == 200, page.text[:300]
    ok = client.post("/oauth/authorize", data={**q, "decision": "approve", "csrf": _csrf(client),
                                               "access": "full"})
    code = parse_qs(urlsplit(_handoff_url(ok)).query)["code"][0]
    tok = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": code,
                                            "redirect_uri": MUSE, "client_id": "studybuddy-muse",
                                            "code_verifier": verifier})
    assert tok.status_code == 200, tok.text
    return tok.json()["access_token"]


def test_unauthenticated_careers_points_at_its_own_resource(client):
    r = client.post("/careers/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 401
    assert "/.well-known/oauth-protected-resource/careers/mcp" in r.headers["www-authenticate"]
    meta = client.get("/.well-known/oauth-protected-resource/careers/mcp").json()
    assert meta["resource"] == "http://testserver/careers/mcp"
    assert meta["authorization_servers"] == ["http://testserver"]
    assert client.get("/careers/mcp").status_code == 405


def test_muse_connects_to_careers_and_both_tools_answer(client):
    _sign_in(client)
    token = _connect_muse(client)
    init = _careers(client, token, "initialize",
                    {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "muse"}})
    result = init.json()["result"]
    assert result["serverInfo"]["name"] == "studybuddy-careers"
    assert "careers_whoami" in result["instructions"]
    names = [t["name"] for t in _careers(client, token, "tools/list").json()["result"]["tools"]]
    assert names == ["careers_whoami", "careers_setup", "careers_read", "careers_mark", "careers_interview_email", "careers_asked", "careers_searched", "submit_funded", "careers_form_answer", "careers_knockout_override", "careers_form_code", "careers_followed_up", "careers_expedited", "careers_skip", "careers_sort",
                     "submit_connections", "submit_people", "submit_company_research", "submit_voice", "careers_remember", "submit_outreach", "careers_forget_people",
                     "careers_forget_connections",
                     "careers_check_file", "careers_accounts",
                     "list_work", "get_item", "submit_draft", "submit_job_leads", "submit_job_fit", "submit_posting",
                     "get_application", "submit_form", "report_fill",
                     "show_test_page"]

    who, err = _call(client, token, "careers_whoami")
    assert not err and who["connector"] == "studybuddy-careers" and who["client"] == "Muse"
    assert who["name"] == "Cy"


def test_check_file_counts_rows_and_keeps_nothing(client):
    _sign_in(client)
    token = _connect_muse(client)
    rows = "\n".join(f"First{i},Last{i},,Co{i},Analyst,01 Oct 2026" for i in range(200))
    got, err = _call(client, token, "careers_check_file",
                     {"name": "Connections.csv", "text": "First Name,Last Name,URL,Company,Position,Connected On\n"
                                                         + rows, "batch": 1, "of": 3})
    assert not err
    assert got == {"name": "Connections.csv", "lines": 201, "header": "First Name,Last Name,URL,Company,Position,"
                   "Connected On", "batch": 1, "of": 3, "kept": False}
    assert "First7" not in json.dumps(got)          # nothing of the rows comes back but the counts and the header


def test_check_file_refuses_what_is_not_a_file(client):
    _sign_in(client)
    token = _connect_muse(client)
    msg, err = _call(client, token, "careers_check_file", {"name": "x.csv", "text": "", "batch": 1, "of": 1})
    assert err and "text" in msg
    msg, err = _call(client, token, "careers_check_file", {"name": "x.csv", "text": "a", "batch": 2, "of": 1})
    assert err and "batch" in msg
    msg, err = _call(client, token, "nope")
    assert err and "unknown tool" in msg


def test_a_school_token_reaches_careers_t0_and_a_school_client_is_unchanged(client):
    _sign_in(client)
    _, tok = _connect(client)
    assert _rpc(client, tok["access_token"], "tools/list").status_code == 200
    who, err = _call(client, tok["access_token"], "careers_whoami")
    assert not err and who["client"] == "Claude"


def test_malformed_params_are_refused_not_a_crash(client):
    """Codex, 2026-10-08: params that is not an object reached params.get and raised a 500."""
    _sign_in(client)
    token = _connect_muse(client)
    for bad in ([1], "x", True, 1):
        r = client.post("/careers/mcp", json={"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": bad},
                        headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200, (bad, r.status_code)
        assert r.json()["error"]["code"] == -32602
    r = _careers(client, token, "tools/call", {"name": 5})
    assert r.json()["result"]["isError"] and "unknown tool" in r.json()["result"]["content"][0]["text"]


def test_a_batch_answers_every_member_and_refuses_an_empty_one(client):
    """Codex, 2026-10-08: a member that is not an object vanished, and [] came back 202."""
    _sign_in(client)
    token = _connect_muse(client)
    h = {"Authorization": f"Bearer {token}"}
    r = client.post("/careers/mcp", json=[], headers=h)
    assert r.status_code == 400 and r.json()["error"]["code"] == -32600
    r = client.post("/careers/mcp", json=[1, {"jsonrpc": "2.0", "id": 2, "method": "ping"}], headers=h)
    assert r.status_code == 200
    out = r.json()
    assert out[0]["error"]["code"] == -32600 and out[0]["id"] is None
    assert out[1] == {"jsonrpc": "2.0", "id": 2, "result": {}}



# ------------------------------------------------------------------ S2

SEARCH = {"field": "Finance", "places": "New York", "kinds": ["internship"], "roles": "investment banking analyst",
          "companies": "Goldman Sachs, Lazard"}


def test_a_fresh_account_is_told_the_rules_and_to_start_with_the_resume(client):
    """T0 (2026-10-08): Muse read no server instructions, so the rules ride in whoami's answer."""
    _sign_in(client)
    token = _connect_muse(client)
    who, _ = _call(client, token, "careers_whoami")
    assert who["missing"] == ["resume", "search"]                     # three replies (step 9): no targets or answers
    assert "never open linkedin.com" in who["rules"] and "playbook" in who["rules"]
    assert "resume" in who["next"] and who["targets"] == {"applications_week": None, "messages_week": None}
    assert who["job_emails_read"] is False


def test_setup_keeps_each_part_and_says_what_is_left(client, app_engine):
    _sign_in(client)
    token = _connect_muse(client)
    got, err = _call(client, token, "careers_setup", {"resume_text": RESUME})
    assert not err and got == {"kept": ["resume"], "missing": ["search", "confirm"]}
    got, err = _call(client, token, "careers_setup", {"search": SEARCH, "plan": {"applications_week": 3, "season": "Summer 2027"}})
    assert not err and got == {"kept": ["search", "plan"], "missing": ["confirm"]}
    got, _ = _call(client, token, "careers_setup", {"plan": {"messages_week": 100}})
    assert got["missing"] == ["confirm"]
    got, err = _call(client, token, "careers_setup", {"answers": {"phone": "(212) 555-0142", "authorised": "yes"}})
    assert not err and got["kept"] == ["answers"] and got["missing"] == ["confirm"]
    got, _ = _call(client, token, "careers_setup", {"answers": {"sponsorship": "no"}})       # merged, not replaced
    msg, err = _call(client, token, "careers_setup", {"answers": {"linkedin": "linkedin.com/in/x"}})
    assert err and "https" in msg
    res, _ = _call(client, token, "careers_read", {"what": "resume"})
    pick = [line for line in res["claims"] if "June 2026" in line or "May 2028" in line]
    assert pick
    got, err = _call(client, token, "careers_setup", {"confirm": {"digest": res["digest"], "lines": pick,
                                                                  "extras": "Fluent in Hebrew"}})
    assert not err and got["kept"] == ["confirm"] and got["missing"] == []
    assert got["queue"]["left"] == 0 and "week" in got["queue"]["then"]           # set up: says what to do next
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        p = c.execute(text("SELECT careers_on, careers_profile, careers_plan FROM preferences WHERE student_id = :s"),
                      {"s": sid}).one()
        assert c.execute(text("SELECT count(*) FROM resumes WHERE student_id = :s"), {"s": sid}).scalar_one() == 1
    assert p.careers_on is True and p.careers_profile["field"] == "Finance"
    with student_scope(app_engine, sid) as c:
        said = c.execute(text("SELECT careers_answers FROM preferences WHERE student_id = :s"), {"s": sid}).scalar()
    assert said["phone"] == "(212) 555-0142" and said["authorised"] == "yes" and said["sponsorship"] == "no" and said["at"]
    # A plan sent in parts keeps the earlier parts.
    assert p.careers_plan["applications_week"] == 3 and p.careers_plan["season"] == "Summer 2027" and p.careers_plan["messages_week"] == 100
    who, _ = _call(client, token, "careers_whoami")
    assert who["missing"] == [] and "week" in who["next"] and who["targets"] == {"applications_week": 3, "messages_week": 100}


def test_a_bad_part_keeps_nothing(client, app_engine):
    _sign_in(client)
    token = _connect_muse(client)
    for args in ({"search": {"field": "Finance"}}, {"plan": {"applications_week": -1}}, {"plan": {"salary": 1}},
                 {"search": SEARCH, "plan": {"messages_week": 101}}, {"plan": {"hours_week": 3}}, {}, {"nope": 1},
                 {"plan": "lots"}):
        msg, err = _call(client, token, "careers_setup", args)
        assert err, args
    msg, err = _call(client, token, "careers_setup", {"resume_text": "too short"})
    assert err and "too short" in msg
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT careers_profile FROM preferences WHERE student_id = :s"), {"s": sid}).scalar() is None


def test_the_playbook_is_handed_out(client):
    _sign_in(client)
    token = _connect_muse(client)
    got, err = _call(client, token, "careers_read", {"what": "playbook"})
    assert not err and "## Hard rules" in got["playbook"] and "Warm-intro broker" in got["playbook"]
    msg, err = _call(client, token, "careers_read", {"what": "everything"})
    assert err and "playbook, driver, resume, leads, jobs, contacts, outreach, week, applied or results" in msg


def _pack(app_engine, sid, key: str, title: str, age: int, both=True, sent=False, url=None):
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at, sent_at, "
                       "posting_url) VALUES (:s, :k, :t, 'Acme', 'paste', now() - make_interval(mins => :a), "
                       "CASE WHEN :sent THEN now() END, :u)"),
                  {"s": sid, "k": key, "t": title, "a": age, "sent": sent, "u": url})
        for kind in ("tailored_resume", "application_answers")[: 2 if both else 1]:
            item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                                  "VALUES (:s, :k, :h, :t, '{}'::jsonb) RETURNING id"),
                             {"s": sid, "k": kind, "h": key, "t": title}).scalar_one()
            c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                           "VALUES (:s, :i, 'doc', 1, :h, 'x')"), {"s": sid, "i": item, "h": uuid.uuid4().hex})


def test_the_week_is_the_quickest_ready_packs_up_to_the_target(client, app_engine):
    """Decision 2026-10-09: targets, not hours; the student's minutes decide the order among ready packs."""
    _sign_in(client)
    token = _connect_muse(client)
    got, _ = _call(client, token, "careers_read", {"what": "week"})
    assert got["week"] == [] and "Never ask how many hours" in got["note"]
    _call(client, token, "careers_setup", {"plan": {"applications_week": 2}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    _pack(app_engine, sid, "p:a", "On Workday", 10, url="https://acme.wd5.myworkdayjobs.com/x/job/1")
    _pack(app_engine, sid, "p:b", "On Greenhouse", 30, url="https://boards.greenhouse.io/acme/jobs/1")
    _pack(app_engine, sid, "p:c", "On its own site", 20, url="https://acme.com/careers/1")
    _pack(app_engine, sid, "p:d", "Half a pack", 1, both=False)
    _pack(app_engine, sid, "p:e", "Already sent", 2, sent=True)
    with student_scope(app_engine, sid) as c:      # each its own company: the company cap (step 3) is not this test's
        c.execute(text("UPDATE job_leads SET company = lead_key"))
    got, err = _call(client, token, "careers_read", {"what": "week"})
    assert not err
    assert [(w["title"], w["minutes"]) for w in got["week"]] == [("On Greenhouse", 4), ("On its own site", 12)]
    assert got["minutes"] == 16 and got["target"] == 2 and got["short_by"] == 0
    _call(client, token, "careers_setup", {"plan": {"applications_week": 5}})
    got, _ = _call(client, token, "careers_read", {"what": "week"})
    assert len(got["week"]) == 3 and got["short_by"] == 2          # a short week is told as short, not filled


def test_a_plan_kept_with_hours_keeps_its_other_answers(client, app_engine):
    """Plans written before 2026-10-09 carry hours_week; the rest of them still counts."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"messages_week": 40}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE preferences SET careers_plan = careers_plan || '{\"hours_week\": 10}'::jsonb "
                       "WHERE student_id = :s"), {"s": sid})
    who, _ = _call(client, token, "careers_whoami")
    assert who["targets"] == {"applications_week": None, "messages_week": 40}


def test_a_budget_is_a_number_not_a_yes(client, app_engine):
    """Codex, S2 pass 1: true and false were taken as 1 and 0."""
    _sign_in(client)
    token = _connect_muse(client)
    for plan in ({"applications_week": True}, {"messages_week": False}, {"applications_week": "3"}):
        msg, err = _call(client, token, "careers_setup", {"plan": plan})
        assert err, plan
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT careers_plan FROM preferences WHERE student_id = :s"), {"s": sid}).scalar() is None


def test_plan_parts_merge_in_the_database(client, app_engine):
    """Codex, S2 pass 1: a read, then a whole write, let two calls overwrite each other. The merge is one
    UPDATE now; this checks the merge keeps the other fields, not the race itself."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 2, "avoid": "Big Tobacco"}})
    _call(client, token, "careers_setup", {"plan": {"messages_week": 5}})
    _call(client, token, "careers_setup", {"plan": {"applications_week": 4}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        plan = c.execute(text("SELECT careers_plan FROM preferences WHERE student_id = :s"), {"s": sid}).scalar()
    assert plan.pop("started_at")                                      # StudyBuddy's own (step 9), kept by it
    assert plan == {"applications_week": 4, "avoid": "Big Tobacco", "messages_week": 5}


def test_waiting_counts_only_what_the_agent_has_not_written(client, app_engine):
    """Codex, S2 pass 1: a queued item that already has a submission was counted as waiting."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    _pack(app_engine, sid, "p:a", "Written, then requeued", 5)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'queued' WHERE student_id = :s"), {"s": sid})
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, source, received_at) "
                       "VALUES (:s, 'p:b', 'Not written', 'paste', now())"), {"s": sid})
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                       "VALUES (:s, 'tailored_resume', 'p:b', 'Not written', '{}'::jsonb, 'queued')"), {"s": sid})
    got, _ = _call(client, token, "careers_read", {"what": "week"})
    assert got["waiting_on_agent"] == 1


def test_minutes_by_page_ignore_lookalikes_and_bad_addresses():
    """Codex, targets pass 1: only the site or its subdomains cost the site's minutes; nothing raises."""
    from types import SimpleNamespace
    from studybuddy_server.careers_mcp import _minutes
    cost = lambda url: _minutes(SimpleNamespace(posting_url=url, link=None))       # noqa: E731
    assert cost("https://boards.greenhouse.io/acme/jobs/1") == 4 and cost("https://jobs.lever.co/acme/1") == 4
    assert cost("https://evilgreenhouse.io/x") == 12 and cost("https://greenhouse.io.evil.com/x") == 12
    assert cost("https://[bad") == 12 and cost(None) == 12 and cost("https://www.linkedin.com/jobs/view/1") == 12


def test_equal_costs_keep_the_pages_order_and_a_zero_target_is_an_empty_week(client, app_engine):
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 3}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    _pack(app_engine, sid, "p:a", "Older", 30, url="https://boards.greenhouse.io/a/jobs/1")
    _pack(app_engine, sid, "p:b", "Newer", 10, url="https://jobs.lever.co/b/1")
    got, _ = _call(client, token, "careers_read", {"what": "week"})
    assert [w["title"] for w in got["week"]] == ["Newer", "Older"]       # with no search, the page is newest first
    _call(client, token, "careers_setup", {"plan": {"applications_week": 0}})
    got, _ = _call(client, token, "careers_read", {"what": "week"})
    assert got["week"] == [] and got["minutes"] == 0 and got["short_by"] == 0


def test_a_job_marked_not_a_fit_or_applied_leaves_the_week_and_so_does_an_avoided_company(client, app_engine):
    """2026-10-09: Muse found an MS-only posting in a B.S. student's week and had no way to drop it."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 5}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    for key, title in (("p:a", "MS only"), ("p:b", "Sent today"), ("p:c", "Good one"), ("p:d", "At Big Tobacco")):
        _pack(app_engine, sid, key, title, 5)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET company = 'Big Tobacco, Inc.' WHERE lead_key = 'p:d'"))
    assert _call(client, token, "careers_mark", {"lead_key": "p:a", "mark": "not_a_fit"}) == (
        {"lead_key": "p:a", "mark": "not_a_fit"}, False)
    _call(client, token, "careers_mark", {"lead_key": "p:b", "mark": "applied"})
    _call(client, token, "careers_setup", {"plan": {"avoid": "big tobacco, Lazard"}})
    got, _ = _call(client, token, "careers_read", {"what": "week"})
    assert [w["title"] for w in got["week"]] == ["Good one"]
    with student_scope(app_engine, sid) as c:
        rows = dict(c.execute(text("SELECT lead_key, coalesce(label::text, '') || '/' || (sent_at IS NOT NULL)::text "
                                   "FROM job_leads WHERE student_id = :s"), {"s": sid}).all())
    assert rows["p:a"] == "false/false" and rows["p:b"] == "/true"      # the page's own label and sent marks
    msg, err = _call(client, token, "careers_mark", {"lead_key": "p:zz", "mark": "fit"})
    assert err and "no such job" in msg
    msg, err = _call(client, token, "careers_mark", {"lead_key": "p:c", "mark": "maybe"})
    assert err


@pytest.mark.parametrize("mark", ["not_a_fit", "applied"])
def test_a_repeat_listing_of_a_job_marked_or_sent_stays_out(client, app_engine, mark):
    """Codex: the page merges the same alert job into one row carrying the group's label; the week must too."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 5}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        for key, age in (("h:old", 60), ("h:new", 5)):
            c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, source, received_at) "
                           "VALUES (:s, :k, 'SWE Intern', 'Dandy', 'NYC', 'alert', now() - make_interval(mins => :a))"),
                      {"s": sid, "k": key, "a": age})
            for kind in ("tailored_resume", "application_answers"):
                item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                                      "VALUES (:s, :k, :h, 'SWE Intern', '{}'::jsonb) RETURNING id"),
                                 {"s": sid, "k": kind, "h": key}).scalar_one()
                c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                               "VALUES (:s, :i, 'doc', 1, :h, 'x')"), {"s": sid, "i": item, "h": uuid.uuid4().hex})
    got, _ = _call(client, token, "careers_read", {"what": "week"})
    assert len(got["week"]) == 1                                  # the two listings are one job
    _call(client, token, "careers_mark", {"lead_key": "h:old", "mark": mark})
    got, _ = _call(client, token, "careers_read", {"what": "week"})
    assert got["week"] == []


def test_an_answer_without_degree_ok_is_still_taken():
    """Briefs staged before 2026-10-09 do not ask it (Codex)."""
    from studybuddy_server import scorer
    s = scorer.PostingScore(grad_ok=0.9, sponsorship_ok=1, gpa_ok=1, fit="strong", fit_confidence=0.9)
    assert s.degree_ok == 1.0 and scorer.verdict_posting(s.model_dump())[0] == "pass"
    assert scorer.verdict_posting({**s.model_dump(), "degree_ok": 0.05})[0] == "hide"


@pytest.mark.parametrize("old", ["sent_at = now()", "label = false"])
def test_an_application_sent_or_a_no_given_long_ago_still_counts(client, app_engine, old):
    """Codex, pass 3: the page reads the newest 200 leads; an older sent listing must still count for its repeats."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 5}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, source, received_at) "
                       "VALUES (:s, 'h:sent', 'SWE Intern', 'Dandy', 'NYC', 'alert', now() - interval '30 days')"),
                  {"s": sid})
        c.execute(text(f"UPDATE job_leads SET {old} WHERE lead_key = 'h:sent'"))
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, source, received_at) "
                       "SELECT :s, 'h:n' || g, 'Other ' || g, 'alert', now() - make_interval(days => 20) "
                       "+ make_interval(mins => g) FROM generate_series(1, 210) g"), {"s": sid})
    _pack(app_engine, sid, "h:repeat", "SWE Intern", 1)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET source = 'alert', company = 'Dandy', place = 'NYC' WHERE lead_key = 'h:repeat'"))
    got, _ = _call(client, token, "careers_read", {"what": "week"})
    assert got["week"] == []



def test_confirm_takes_only_the_resumes_own_lines_from_the_resume_it_read(client):
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"resume_text": RESUME})
    res, _ = _call(client, token, "careers_read", {"what": "resume"})
    msg, err = _call(client, token, "careers_setup", {"confirm": {"digest": res["digest"], "lines": ["Won a Nobel, 2025"]}})
    assert err and "copied exactly" in msg
    msg, err = _call(client, token, "careers_setup", {"confirm": {"digest": "0" * 64, "lines": []}})
    assert err and "changed" in msg
    msg, err = _call(client, token, "careers_setup", {"resume_text": RESUME, "confirm": {"digest": res["digest"]}})
    assert err and "of its own" in msg
    msg, err = _call(client, token, "careers_setup", {"search": SEARCH, "confirm": {"digest": "0" * 64}})
    assert err and "of its own" in msg
    who, _ = _call(client, token, "careers_whoami")
    assert "search" in who["missing"]                                    # the search sent with it was not kept


def test_confirm_refuses_extras_it_could_not_keep_whole(client):
    """A project's lines added to twenty extras, or a line over the cap, were cut silently (Codex, 2026-10-19)."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"resume_text": RESUME})
    res, _ = _call(client, token, "careers_read", {"what": "resume"})
    many = "\n".join(f"Built thing {i}" for i in range(resume.MAX_EXTRAS + 1))
    msg, err = _call(client, token, "careers_setup", {"confirm": {"digest": res["digest"], "extras": many}})
    assert err and f"at most {resume.MAX_EXTRAS}" in msg
    long = "x" * (resume.EXTRA_CHARS + 1)
    msg, err = _call(client, token, "careers_setup", {"confirm": {"digest": res["digest"], "extras": long}})
    assert err and f"{resume.EXTRA_CHARS} characters" in msg
    got, _ = _call(client, token, "careers_read", {"what": "resume"})
    assert got["extras"] == []                                           # nothing kept from a refused confirm
    # Counted as resume.confirm keeps them: NULs out first, so what storage keeps whole is never refused (Codex pass 2).
    nuls = "\n".join("\x00" for _ in range(resume.MAX_EXTRAS + 1)) + "\n" + "y" * resume.EXTRA_CHARS + "\x00"
    msg, err = _call(client, token, "careers_setup", {"confirm": {"digest": res["digest"], "extras": nuls}})
    assert not err, msg
    got, _ = _call(client, token, "careers_read", {"what": "resume"})
    assert got["extras"] == ["y" * resume.EXTRA_CHARS]


def test_the_careers_queue_is_careers_kinds_only(client, app_engine):
    """The drafting slice: the school tools mounted on /careers/mcp hand out Careers items and nothing else."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})          # turns Careers on
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        ids = {k: str(c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                                     "VALUES (:s, :k, :h, :t, CAST(:b AS jsonb)) RETURNING id"),
                                {"s": sid, "k": k, "h": uuid.uuid4().hex, "t": t,
                                 "b": json.dumps({"careers": True, "format": "Write it."})}).scalar_one())
               for k, t in (("homework", "PHY: HW 1"), ("tailored_resume", "Resume for Acme"),
                            ("resume_critique", "Critique of your resume"))}
    work, err = _call(client, token, "list_work")
    assert not err and [w["kind"] for w in work] == ["tailored_resume"]
    work, err = _call(client, token, "list_work", {"kind": "interview_prep"})     # Codex gate pass 3 P2
    assert not err and work == []
    msg, err = _call(client, token, "list_work", {"kind": "homework"})
    assert err
    for k in ("homework", "resume_critique"):
        msg, err = _call(client, token, "get_item", {"id": ids[k]})
        assert err and "no such item on StudyBuddy Careers" in msg
        msg, err = _call(client, token, "submit_draft", {"id": ids[k], "kind": "doc", "content": "x"})
        assert err and "no such item on StudyBuddy Careers" in msg
    got, err = _call(client, token, "get_item", {"id": ids["tailored_resume"]})
    assert not err and got["kind"] == "tailored_resume"


def test_whoami_queues_the_work_and_a_failing_step_does_not_break_it(client, monkeypatch):
    from studybuddy_server import careers
    ran = []
    monkeypatch.setattr(careers, "stage_find", lambda e, s: ran.append("find"))
    monkeypatch.setattr(careers, "stage_fit", lambda e, s: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(careers, "stage", lambda e, s: ran.append("stage"))
    _sign_in(client)
    token = _connect_muse(client)
    who, err = _call(client, token, "careers_whoami")
    assert not err and ran == ["find", "stage"] and who["work_waiting"] == 0


def test_a_careers_only_student_goes_from_set_up_to_a_ready_application_through_the_connector(client, app_engine):
    """The drafting slice end to end, with no Canvas and no night: set-up, a posting, whoami queues the fit question,
    the agent answers it, writes the two pieces, and the week offers the application."""
    from studybuddy_server import careers
    from tests.server.test_careers import PROFILE
    from tests.server.test_careers_pack import FIT, POSTING
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"resume_text": RESUME, "search": PROFILE,
                                           "plan": {"applications_week": 2, "messages_week": 0},
                                           "answers": {"phone": "(212) 555-0142", "authorised": "yes",
                                                       "sponsorship": "no"}})
    res, _ = _call(client, token, "careers_read", {"what": "resume"})
    pick = [line for line in res["claims"] if "14 portfolio" in line or "June 2026" in line or "May 2028" in line]
    _call(client, token, "careers_setup", {"confirm": {"digest": res["digest"], "lines": pick}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    careers.paste(app_engine, sid, POSTING, "https://boards.greenhouse.io/acme/jobs/1")
    # On the agent path (every account since 0078) the agent sorts the leads itself: the first cut, through Careers.
    leads, _ = _call(client, token, "careers_read", {"what": "leads"})
    (lead,) = leads["leads"]
    got, err = _call(client, token, "careers_sort", {"answers": [{"key": lead["key"], "role": "internship",
                     "role_confidence": 0.95, "in_field": 0.95, "place_ok": 0.95}]})
    assert not err and got["sorted"] == 1, got
    # Keep going (2026-10-09): the sort's own reply queues the next work and names it, with no whoami in between.
    assert got["queue"]["left"] == 1 and got["queue"]["next"]["kind"] == "job_fit"
    who, _ = _call(client, token, "careers_whoami")
    assert who["missing"] == [] and who["work_waiting"] == 1 and "list_work" in who["next"]
    fit = got["queue"]["next"]
    got, err = _call(client, token, "submit_job_fit", {"id": fit["id"], **FIT})
    assert not err and got["staged"] == 2, got
    assert got["queue"]["left"] == 2 and "keep going" in got["queue"]["then"]
    work, _ = _call(client, token, "list_work")
    assert sorted(w["kind"] for w in work) == ["application_answers", "tailored_resume"]
    lefts = []
    for w in work:
        item, _ = _call(client, token, "get_item", {"id": w["id"]})
        body = ("Dana Levi\nEDUCATION\nB.S. Finance, May 2028" if w["kind"] == "tailored_resume"
                else "Why Acme: I build models.")
        out, err = _call(client, token, "submit_draft", {"id": w["id"], "kind": "doc", "content": body})
        assert not err, out
        assert "report_run" not in json.dumps(out["queue"])          # Careers' own queue, not the school's
        lefts.append(out["queue"]["left"])
    assert lefts == [1, 0]
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert [(x["title"], x["minutes"]) for x in week["week"]] == [("Summer Analyst, Investment Banking", 4)]
    # The fill slice: one pack for the employer's form, filled in the student's browser, stopped before Submit.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_url = 'https://boards.greenhouse.io/acme/jobs/1', "
                       "posting_source = 'board' WHERE student_id = :s"), {"s": sid})
    pack, err = _call(client, token, "get_application", {"lead": week["week"][0]["lead_key"]})
    assert not err, pack
    assert pack["apply_url"].startswith("https://boards.greenhouse.io/") and "Stop before Submit" in pack["rules"]
    assert pack["standard"]["authorised_to_work_in_the_us"] == "yes" and pack["resume"]["text"]
    got, err = _call(client, token, "report_fill", {"lead": pack["lead"], "filled": ["First name", "Email", "Phone"],
                                                    "left": ["Resume"], "stopped": "Ready for the student to submit."})
    assert not err and got["stored"] is True



def test_the_same_confirm_again_leaves_the_work_alone(client, app_engine, monkeypatch):
    """Codex, 2026-10-09: a retried confirm went through resume.confirm, which unstages unwritten items."""
    from studybuddy_server import resume as resume_
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"resume_text": RESUME})
    res, _ = _call(client, token, "careers_read", {"what": "resume"})
    pick = [line for line in res["claims"] if "May 2028" in line]
    calls = []
    real = resume_.confirm
    monkeypatch.setattr(resume_, "confirm", lambda *a: calls.append(a) or real(*a))
    for _ in range(2):
        got, err = _call(client, token, "careers_setup", {"confirm": {"digest": res["digest"], "lines": pick,
                                                                      "extras": "Fluent in Hebrew\n"}})
        assert not err and got["kept"] == ["confirm"]
    assert len(calls) == 2


def test_resume_confirm_leaves_an_unchanged_answer_alone_under_its_lock(client, app_engine, monkeypatch):
    """Codex, pass 2: the comparison is inside resume.confirm's locked transaction, so overlapping identical
    calls cannot both unstage; checked here by calling it as the second of two would, after the first saved."""
    from studybuddy_server import careers, resume as resume_
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"resume_text": RESUME})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    res, _ = _call(client, token, "careers_read", {"what": "resume"})
    picked = [str(i) for i, line in enumerate(res["claims"]) if "May 2028" in line]
    unstaged = []
    real = careers.unstage
    monkeypatch.setattr(careers, "unstage", lambda *a, **k: unstaged.append(1) or real(*a, **k))
    assert resume_.confirm(app_engine, sid, res["digest"], picked, "Fluent in Hebrew")
    assert resume_.confirm(app_engine, sid, res["digest"], picked, " Fluent in Hebrew \n")
    assert len(unstaged) == 1
    assert resume_.confirm(app_engine, sid, res["digest"], picked, "Chess")          # a changed answer is saved
    assert len(unstaged) == 2


@pytest.mark.parametrize("other", [{}, {"plan": {"applications_week": 3}}, {"search": SEARCH}, {"resume_text": RESUME}])
def test_a_null_confirm_is_refused_and_keeps_nothing(client, app_engine, other):
    _sign_in(client)
    token = _connect_muse(client)
    msg, err = _call(client, token, "careers_setup", {"confirm": None, **other})
    assert err
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT careers_plan, careers_profile FROM preferences WHERE student_id = :s"),
                         {"s": sid}).first() in (None, (None, None))
        assert c.execute(text("SELECT count(*) FROM resumes WHERE student_id = :s"), {"s": sid}).scalar_one() == 0


def test_an_unexpected_failure_is_a_tool_error_and_logs_no_student_words(client, monkeypatch, caplog):
    from studybuddy_server import careers_mcp

    def boom(*a):
        raise RuntimeError("UPDATE resumes SET confirmed = 'Led 14 portfolio reviews'")
    monkeypatch.setattr(careers_mcp, "_read", boom)
    _sign_in(client)
    token = _connect_muse(client)
    msg, err = _call(client, token, "careers_read", {"what": "week"})
    assert err and "could not do that" in msg
    assert "RuntimeError" in caplog.text and "portfolio" not in caplog.text


def test_staging_again_keeps_a_claim_on_the_same_question(client, app_engine):
    """Codex, 2026-10-09: a second staging of the same job_fit question reset the agent's claim."""
    from studybuddy_server import careers
    _sign_in(client)
    token = _connect_muse(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status, claimed_until) "
                       "VALUES (:s, 'job_fit', 'p:x', 'Fit for X', '{\"version\": \"v\"}'::jsonb, 'claimed', "
                       "now() + interval '1 hour')"), {"s": sid})
        c.execute(text(
            "INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
            "VALUES (:s, 'job_fit', 'p:x', 'Fit for X', '{\"version\": \"v\"}'::jsonb) "
            "ON CONFLICT (student_id, kind, source_hash) DO UPDATE SET status = 'queued', claimed_until = NULL "
            "WHERE work_items.brief->>'version' IS DISTINCT FROM EXCLUDED.brief->>'version'"), {"s": sid})
        assert c.execute(text("SELECT status FROM work_items WHERE source_hash = 'p:x'")).scalar() == "claimed"
    assert "IS DISTINCT FROM EXCLUDED.brief->>'version'" in open(careers.__file__).read()



def test_the_queue_never_offers_a_live_claim_and_a_failed_staging_is_not_done(client, app_engine, monkeypatch):
    """Codex, keep-going pass 1: next named an item another run held; a staging failure read as nothing left."""
    from studybuddy_server import careers, careers_mcp
    _sign_in(client)
    token = _connect_muse(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO preferences (student_id, careers_on) VALUES (:s, true) "
                       "ON CONFLICT (student_id) DO UPDATE SET careers_on = true"), {"s": sid})
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status, claimed_until) "
                       "VALUES (:s, 'tailored_resume', 'p:held', 'Held', '{}'::jsonb, 'claimed', now() + interval '1 hour')"),
                  {"s": sid})
    q = careers_mcp._queue(app_engine, sid)
    assert q["left"] == 0 and q["held"] == 1 and "next" not in q and "claimed" in q["then"]
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                       "VALUES (:s, 'application_answers', 'p:free', 'Free', '{}'::jsonb)"), {"s": sid})
    q = careers_mcp._queue(app_engine, sid)
    assert q["left"] == 1 and q["next"]["title"] == "Free"
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM work_items WHERE student_id = :s"), {"s": sid})
    for step in ("stage_find", "stage_fit", "stage"):
        monkeypatch.setattr(careers, step, lambda e, s: 1 / 0)
    q = careers_mcp._queue(app_engine, sid)
    assert q["left"] is None and "Nothing left" not in q["then"]



def test_an_item_the_agent_cannot_do_is_set_aside_with_its_reason(client, app_engine):
    """2026-10-09: five find_posting items stayed claimed for good, since Careers had no skip."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        item, school = (str(c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                                           "VALUES (:s, :k, :h, 'X', '{}'::jsonb, 'claimed') RETURNING id"),
                                      {"s": sid, "k": k, "h": uuid.uuid4().hex}).scalar_one())
                        for k in ("find_posting", "homework"))
    got, err = _call(client, token, "careers_skip", {"id": item, "why": "Only on LinkedIn; not on the company's site."})
    assert not err and got["skipped"] == item and got["queue"]["left"] == 0
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT status, needs_you FROM work_items WHERE id = :i"), {"i": item}).one()
    assert row.status == "needs_you" and "LinkedIn" in row.needs_you
    for bad in ({"id": item, "why": "again"}, {"id": school, "why": "not mine"}, {"id": "x", "why": "y"},
                {"id": item, "why": " "}):
        msg, err = _call(client, token, "careers_skip", bad)
        assert err, bad


def test_jobs_say_why_and_a_doubted_job_is_written_only_when_the_student_says(client, app_engine):
    """A fit check that doubted a job (here: graduation year) made no application, and nobody could see why."""
    from studybuddy_server import careers
    from tests.server.test_careers import PROFILE
    from tests.server.test_careers_pack import FIT, POSTING
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"resume_text": RESUME, "search": PROFILE,
                                           "plan": {"applications_week": 2, "messages_week": 0}})
    res, _ = _call(client, token, "careers_read", {"what": "resume"})
    pick = [line for line in res["claims"] if "May 2028" in line]
    _call(client, token, "careers_setup", {"confirm": {"digest": res["digest"], "lines": pick}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    careers.paste(app_engine, sid, POSTING, "https://boards.greenhouse.io/acme/jobs/1")
    leads, _ = _call(client, token, "careers_read", {"what": "leads"})
    got, _ = _call(client, token, "careers_sort", {"answers": [{"key": leads["leads"][0]["key"], "role": "internship",
                   "role_confidence": 0.95, "in_field": 0.95, "place_ok": 0.95}]})
    fit = got["queue"]["next"]
    got, err = _call(client, token, "submit_job_fit", {"id": fit["id"], **{**FIT, "grad_ok": 0.4}})
    assert not err and got["band"] == "check" and got["staged"] == 0
    jobs, _ = _call(client, token, "careers_read", {"what": "jobs"})
    (job,) = jobs["jobs"]
    assert job["state"] == "Check this" and "graduation year" in job["why"] and job["can"] == ["write_anyway"]
    for stop in ("not_a_fit", "applied"):                  # Codex: a No or a sent job is never written for
        with student_scope(app_engine, sid) as c:          # each from a clean state (Codex, pass 2)
            c.execute(text("UPDATE job_leads SET label = NULL, sent_at = NULL WHERE student_id = :s"), {"s": sid})
        _call(client, token, "careers_mark", {"lead_key": job["lead_key"], "mark": stop})
        jobs, _ = _call(client, token, "careers_read", {"what": "jobs"})
        assert jobs["jobs"][0]["can"] == []
        msg, err = _call(client, token, "careers_mark", {"lead_key": job["lead_key"], "mark": "write_anyway"})
        assert err and "writes nothing more" in msg
        assert careers.stage(app_engine, sid, anyway=job["lead_key"]) == 0     # nor through staging itself
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET label = NULL, sent_at = NULL WHERE student_id = :s"), {"s": sid})
    got, err = _call(client, token, "careers_mark", {"lead_key": job["lead_key"], "mark": "write_anyway"})
    assert not err and got["queue"]["left"] == 2, got



def test_staging_never_writes_for_a_job_marked_not_a_fit_or_sent(client, app_engine):
    """Codex, pass 2: Write it anyway on job B, a fit answer, or the night staged any other passing job, a rejected
    or sent one included. The filter is in careers.stage itself, which every path writes through."""
    from studybuddy_server import careers
    from tests.server.test_careers import PROFILE
    from tests.server.test_careers_pack import FIT, POSTING
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"resume_text": RESUME, "search": PROFILE,
                                           "plan": {"applications_week": 3, "messages_week": 0}})
    res, _ = _call(client, token, "careers_read", {"what": "resume"})
    _call(client, token, "careers_setup", {"confirm": {"digest": res["digest"],
                                                       "lines": [x for x in res["claims"] if "May 2028" in x]}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    careers.paste(app_engine, sid, POSTING, "https://boards.greenhouse.io/acme/jobs/1")
    careers.paste(app_engine, sid, POSTING + "\nSecond office.", "https://boards.greenhouse.io/acme/jobs/2")
    leads, _ = _call(client, token, "careers_read", {"what": "leads"})
    _call(client, token, "careers_sort", {"answers": [{"key": x["key"], "role": "internship", "role_confidence": 0.95,
                                                        "in_field": 0.95, "place_ok": 0.95} for x in leads["leads"]]})
    keys = [x["key"] for x in leads["leads"]]
    with student_scope(app_engine, sid) as c:              # A's cut passed, but the student said No before staging
        c.execute(text("UPDATE job_leads SET label = false WHERE lead_key = :k"), {"k": keys[0]})
    work, _ = _call(client, token, "list_work")
    for w in work:                                         # answer both fit questions: both pass
        _call(client, token, "submit_job_fit", {"id": w["id"], **FIT})
    with student_scope(app_engine, sid) as c:
        staged = {r.source_hash for r in c.execute(text(
            "SELECT source_hash FROM work_items WHERE student_id = :s AND kind IN ('tailored_resume', 'application_answers')"),
            {"s": sid})}
    assert staged == {keys[1]}
    assert careers.stage(app_engine, sid, anyway=keys[1]) == 0         # B again stages nothing for A either



def test_a_set_aside_item_survives_a_resume_change_and_the_jobs_list_says_why(client, app_engine):
    """Codex, pass 3: a skip was deleted by resume.confirm's unstage and offered again; the jobs list hid why."""
    from studybuddy_server import careers
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at) "
                       "VALUES (:s, 'p:only-li', 'Quant Intern', 'UBS', 'paste', now())"), {"s": sid})
        items = {k: str(c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                                       "VALUES (:s, :k, 'p:only-li', 'X', '{}'::jsonb) RETURNING id"),
                                  {"s": sid, "k": k}).scalar_one()) for k in ("find_posting", "tailored_resume")}
    for k, why in (("find_posting", "Only on LinkedIn."), ("tailored_resume", "The student will write this one.")):
        assert not _call(client, token, "careers_skip", {"id": items[k], "why": why})[1]
    with student_scope(app_engine, sid) as c:
        careers.unstage(c, sid, critique=True)                       # what a changed resume confirmation does
        left = {r.kind: r.status for r in c.execute(text("SELECT kind, status FROM work_items WHERE student_id = :s"),
                                                    {"s": sid})}
    assert left == {"find_posting": "needs_you", "tailored_resume": "needs_you"}
    jobs, _ = _call(client, token, "careers_read", {"what": "jobs"})
    (job,) = jobs["jobs"]
    assert {x["why"] for x in job["set_aside"]} == {"Only on LinkedIn.", "The student will write this one."}
    assert "needs_posting" not in job["can"]                          # looked for already


def test_a_rejected_job_offers_no_posting_work_and_the_jobs_list_pages(client, app_engine):
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at) "
                       "SELECT :s, 'p:' || g, 'Job ' || g, 'Co ' || g, 'paste', now() - make_interval(mins => g) "
                       "FROM generate_series(1, 65) g"), {"s": sid})
    _call(client, token, "careers_mark", {"lead_key": "p:1", "mark": "not_a_fit"})
    first, _ = _call(client, token, "careers_read", {"what": "jobs"})
    assert first["total"] == 65 and first["pages"] == 3 and len(first["jobs"]) == 30
    last, _ = _call(client, token, "careers_read", {"what": "jobs", "page": 3})
    assert len(last["jobs"]) == 5
    every = first["jobs"] + _call(client, token, "careers_read", {"what": "jobs", "page": 2})[0]["jobs"] + last["jobs"]
    assert len({j["lead_key"] for j in every}) == 65
    rejected = next(j for j in every if j["lead_key"] == "p:1")
    assert rejected["can"] == [] and rejected["state"] == "Not a fit (your mark)"
    msg, err = _call(client, token, "careers_read", {"what": "jobs", "page": 0})
    assert err



def test_a_job_alerted_twice_keeps_what_was_set_aside_on_either_listing(client, app_engine):
    """Codex, pass 4: the page shows the newer of two equal alerts; the older one's set-aside posting search must
    still show, and stop posting work being offered. A paste that merely looks alike stays apart."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        for key, source, age in (("h:old", "alert", 60), ("h:new", "alert", 5), ("p:look-alike", "paste", 1)):
            c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, source, received_at) "
                           "VALUES (:s, :k, 'Quant Intern', 'UBS', 'NYC', :src, now() - make_interval(mins => :a))"),
                      {"s": sid, "k": key, "src": source, "a": age})
        old = str(c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                                 "VALUES (:s, 'find_posting', 'h:old', 'Find', '{}'::jsonb) RETURNING id"),
                            {"s": sid}).scalar_one())
    assert not _call(client, token, "careers_skip", {"id": old, "why": "Only on LinkedIn."})[1]
    jobs, _ = _call(client, token, "careers_read", {"what": "jobs"})
    by_key = {j["lead_key"]: j for j in jobs["jobs"]}
    assert set(by_key) == {"h:new", "p:look-alike"}                   # the two alerts are one job
    assert by_key["h:new"]["set_aside"] == [{"kind": "find_posting", "why": "Only on LinkedIn."}]
    assert "needs_posting" not in by_key["h:new"]["can"]
    assert "set_aside" not in by_key["p:look-alike"] and "needs_posting" in by_key["p:look-alike"]["can"]



def test_an_aged_out_alert_that_holds_a_set_aside_reason_is_kept(client, app_engine):
    """Codex, pass 5: alerts are dropped after KEEP_DAYS; the older listing holding a set-aside posting search must
    stay, or a newer listing of the same job offers the search again."""
    from studybuddy_server import careers
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        for key, days in (("h:old", careers.KEEP_DAYS + 5), ("h:new", 1), ("h:stale", careers.KEEP_DAYS + 5)):
            c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, source, received_at, "
                           "reported_at) VALUES (:s, :k, :t, 'UBS', 'NYC', 'alert', now() - make_interval(days => :d), "
                           "now() - make_interval(days => :d))"),
                      {"s": sid, "k": key, "d": days, "t": "Other" if key == "h:stale" else "Quant Intern"})
        old = str(c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                                 "VALUES (:s, 'find_posting', 'h:old', 'Find', '{}'::jsonb) RETURNING id"),
                            {"s": sid}).scalar_one())
    _call(client, token, "careers_skip", {"id": old, "why": "Only on LinkedIn."})
    with student_scope(app_engine, sid) as c:
        careers.store(c, sid, [])                                      # the report's own prune
        left = set(c.execute(text("SELECT lead_key FROM job_leads WHERE student_id = :s"), {"s": sid}).scalars())
    assert left == {"h:old", "h:new"}                                  # the plain aged-out alert still goes
    jobs, _ = _call(client, token, "careers_read", {"what": "jobs"})
    (job,) = jobs["jobs"]
    assert job["set_aside"] == [{"kind": "find_posting", "why": "Only on LinkedIn."}] and "needs_posting" not in job["can"]



def test_an_agent_found_posting_is_offered_to_fill_without_naming_it(client, app_engine):
    """Codex, fill pass 1: answers.ready kept only board-found postings, so no-lead discovery missed the agent's."""
    from studybuddy_server import answers as answers_
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    _pack(app_engine, sid, "p:clay", "SWE Intern", 5, url="https://jobs.ashbyhq.com/clay/1")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_source = 'agent' WHERE lead_key = 'p:clay'"))
        _pack(app_engine, sid, "p:site", "At LinkedIn", 6, url="https://www.linkedin.com/jobs/view/1")
        c.execute(text("UPDATE job_leads SET posting_source = 'agent' WHERE lead_key = 'p:site'"))
        got = answers_.ready(c, sid)
    assert [g["lead"] for g in got] == ["p:clay"]
    listed, err = _call(client, token, "get_application", {})
    assert not err and [r["lead"] for r in listed["ready"]] == ["p:clay"]


def test_answer_patches_merge_under_the_row_lock(client, app_engine):
    """Codex, fill pass 1: the merge and the write are one transaction now; sequential disjoint patches keep both."""
    import inspect
    from studybuddy_server import careers_mcp
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"answers": {"authorised": "no"}})
    _call(client, token, "careers_setup", {"answers": {"phone": "212 555 0100"}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        said = c.execute(text("SELECT careers_answers FROM preferences WHERE student_id = :s"), {"s": sid}).scalar()
    assert said["authorised"] == "no" and said["phone"] == "212 555 0100"
    assert "FOR UPDATE" in inspect.getsource(careers_mcp._setup)



def test_postings_on_other_sites_do_not_crowd_out_a_fillable_one(client, app_engine):
    """Codex, fill pass 2: thirty agent postings on employers' own sites, newer than one ready board posting, took
    every slot of the ready list before the host check dropped them."""
    from studybuddy_server import answers as answers_
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    _pack(app_engine, sid, "p:board", "Ready on Lever", 500, url="https://jobs.lever.co/acme/1")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_source = 'board' WHERE lead_key = 'p:board'"))
    for n in range(answers_.READY_SHOWN):
        _pack(app_engine, sid, f"p:own{n}", f"At LinkedIn {n}", n, url=f"https://www.linkedin.com/jobs/view/{n}")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_source = 'agent' WHERE lead_key LIKE 'p:own%'"))
        assert [g["lead"] for g in answers_.ready(c, sid)] == ["p:board"]



@pytest.mark.parametrize("url", ["https://JOBS.lever.co/acme/1", "https://jobs.lever.co:443/acme/1",
                                 "HTTPS://jobs.lever.co/acme/1"])
def test_every_address_the_check_accepts_is_offered_to_fill(client, app_engine, url):
    """Codex, fill pass 3: a prefix filter in SQL hid board postings _employers accepts."""
    from studybuddy_server import answers as answers_
    assert answers_._employers(url, "board")
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    _pack(app_engine, sid, "p:board", "On Lever", 5, url=url)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_source = 'board' WHERE lead_key = 'p:board'"))
        assert [g["lead"] for g in answers_.ready(c, sid)] == ["p:board"]


def test_rejected_addresses_on_an_allowed_host_do_not_crowd_out_a_fillable_one(client, app_engine):
    """Codex, fill pass 3: more than a page of same-host addresses _employers rejects, newer than a good one."""
    from studybuddy_server import answers as answers_
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    _pack(app_engine, sid, "p:good", "Good", 1000, url="https://jobs.lever.co/acme/1")
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at, posting_url, "
                       "posting_source) SELECT :s, 'p:bad' || g, 'Bad ' || g, 'Acme', 'paste', now() - make_interval(mins => g), "
                       "'https://jobs.lever.co/acme/\\' || g, 'agent' FROM generate_series(1, :n) g"),
                  {"s": sid, "n": 130})
        c.execute(text("UPDATE job_leads SET posting_source = 'agent' WHERE lead_key = 'p:good'"))
        assert [g["lead"] for g in answers_.ready(c, sid)] == ["p:good"]



def test_the_ready_list_is_one_read_with_no_pack_words(client, app_engine):
    """Codex, fill passes 4 and 5: pages read one after another could repeat or skip a lead whose received_at an ingest
    rewrote between them, and every page read the packs' words. One statement is one snapshot."""
    from sqlalchemy import event
    from studybuddy_server import answers as answers_
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    for n in range(3):                                     # fillable rows tied on received_at, cut by lead_key
        _pack(app_engine, sid, f"p:good{n}", f"Good {n}", 500, url=f"https://jobs.lever.co/acme/{n}")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_source = 'agent', received_at = now() - interval '1 day' "
                       "WHERE lead_key LIKE 'p:good%'"))
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at, posting_url, "
                       "posting_source) SELECT :s, 'p:bad' || lpad(g::text, 5, '0'), 'Bad', 'Acme', 'paste', "
                       "now() - make_interval(mins => g % 7), 'https://acme.com/c/' || g, 'agent' "
                       "FROM generate_series(1, 250) g"), {"s": sid})
    reads: list[str] = []
    count = lambda *a: reads.append(a[2]) if "FROM job_leads l" in a[2] else None      # noqa: E731
    with student_scope(app_engine, sid) as c:
        event.listen(app_engine, "before_cursor_execute", count)
        try:
            got = answers_.ready(c, sid)
        finally:
            event.remove(app_engine, "before_cursor_execute", count)
    assert [g["lead"] for g in got] == ["p:good2", "p:good1", "p:good0"]          # each once, in the page's order
    assert len(reads) == 1 and "content" not in reads[0]



def _row(first, last, company, position, on="01 Oct 2025", url=None):
    return {"first": first, "last": last, "company": company, "position": position, "connected_on": on,
            "url": url or f"https://www.linkedin.com/in/{first.lower()}{last.lower()}"}


def test_connections_import_is_staged_and_switched_in_whole(client, app_engine):
    """Codex, connections pass 1: batches wrote the live set as they came, and any UUID could finish an import."""
    _sign_in(client)
    token = _connect_muse(client)
    live, _ = _call(client, token, "submit_connections", {"rows": [_row("Old", "One", "Clay", "Recruiter")],
                                                          "batch": 1, "of": 1})
    assert live["done"] and live["held"] == 1
    # A made-up upload id finishes nothing and deletes nothing.
    msg, err = _call(client, token, "submit_connections", {"rows": [], "batch": 2, "of": 2, "upload": str(uuid.uuid4())})
    assert err and "start again" in msg
    first, _ = _call(client, token, "submit_connections", {"rows": [_row("Ana", "Lee", "Clay", "Recruiter")],
                                                           "batch": 1, "of": 2})
    assert not first["done"] and first["held"] == 1                    # staged: the old set is still the live one
    second, _ = _call(client, token, "submit_connections", {"rows": [_row("Zed", "Ka", "Clay", "Recruiter")],
                                                            "batch": 1, "of": 2})
    assert second["held"] == 1                                         # starting again dropped the unfinished import
    msg, err = _call(client, token, "submit_connections", {"rows": [], "batch": 2, "of": 2, "upload": first["upload"]})
    assert err                                                         # the dropped import cannot finish
    msg, err = _call(client, token, "submit_connections", {"rows": [], "batch": 2, "of": 3, "upload": second["upload"]})
    assert err and "2 batches" in msg
    done, err = _call(client, token, "submit_connections", {"rows": [_row("Ben", "Ito", "Clay, Inc.", "Software Engineer")],
                                                            "batch": 2, "of": 2, "upload": second["upload"]})
    assert not err and done["done"] and done["held"] == 2              # Zed + Ben; Old is gone
    msg, err = _call(client, token, "submit_connections", {"rows": [], "batch": 2, "of": 2, "upload": second["upload"]})
    assert err                                                         # a replay of a finished import changes nothing
    msg, err = _call(client, token, "submit_connections", {"rows": [], "batch": 1, "of": 1000})
    assert err
    gone, _ = _call(client, token, "careers_forget_connections")
    assert gone == {"forgotten": 2}


def test_two_people_alike_in_name_and_company_stay_two(client):
    _sign_in(client)
    token = _connect_muse(client)
    got, _ = _call(client, token, "submit_connections", {"rows": [
        {"first": "Alex", "last": "Lee", "company": "Clay", "position": "Engineer", "email": "a1@x.com"},
        {"first": "Alex", "last": "Lee", "company": "Clay", "position": "Engineer", "email": "a2@x.com"}],
        "batch": 1, "of": 1})
    assert got["held"] == 2


def test_contacts_are_the_students_own_at_open_jobs_best_archetype_first(client, app_engine):
    from studybuddy_server import careers_contacts
    assert [careers_contacts.classify(p) for p in ("University Recruiter", "Co-Founder & CEO", "SWE Intern",
                                                   "Engineering Manager", "Senior Software Engineer", "Chef")] == [
        "recruiter", "founder", "recent_intern", "hiring_manager", "peer_engineer", "other"]
    # Codex, connections pass 1: loose matches are "other".
    assert [careers_contacts.classify(p) for p in ("Office Manager", "Assistant to the Engineering Manager",
                                                   "Investment Analyst", "Talent Software Engineer")] == [
        "other", "other", "other", "peer_engineer"]
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        for key, co, label in (("p:clay", "Clay", None), ("p:dandy", "Dandy", False)):
            c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at, label) "
                           "VALUES (:s, :k, 'SWE Intern', :c, 'paste', now(), :l)"), {"s": sid, "k": key, "c": co, "l": label})
    _call(client, token, "submit_connections", {"rows": [
        _row("Ben", "Ito", "Clay", "Software Engineer"), _row("Ana", "Lee", "Clay Inc", "Technical Recruiter"),
        _row("Dee", "Ro", "Dandy", "Engineering Manager"), _row("Eve", "Su", "Nowhere", "CEO")], "batch": 1, "of": 1})
    got, err = _call(client, token, "careers_read", {"what": "contacts"})
    assert not err and got["held"] == 4
    (clay,) = got["companies"]                                      # Dandy was marked not a fit; Nowhere has no job
    assert clay["jobs"] == [{"lead_key": "p:clay", "title": "SWE Intern"}]
    assert [(x["name"], x["archetype"]) for x in clay["contacts"]] == [("Ana Lee", "recruiter"), ("Ben Ito", "peer_engineer")]
    assert clay["contacts"][0]["how"] and clay["contacts"][0]["profile_url"].startswith("https://www.linkedin.com/in/")
    one, _ = _call(client, token, "careers_read", {"what": "contacts", "company": "Nowhere"})
    assert [x["name"] for x in one["companies"][0]["contacts"]] == ["Eve Su"]


def test_another_student_never_sees_my_connections(client, app_engine, migrated_db):
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "submit_connections", {"rows": [_row("Ana", "Lee", "Clay", "Recruiter")], "batch": 1, "of": 1})
    other = auth.sign_in(app_engine, auth.GoogleIdentity(uuid.uuid4().hex, "other@y.edu", "Other"))[0]
    with student_scope(app_engine, other) as c:
        assert c.execute(text("SELECT count(*) FROM connections")).scalar_one() == 0



def test_contacts_reach_companies_of_older_open_jobs(client, app_engine):
    """Codex, connections pass 1: the newest 200 jobs were read before the done filter."""
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at, sent_at) "
                       "SELECT :s, 'p:sent' || g, 'Old', 'Co' || g, 'paste', now(), now() FROM generate_series(1, 250) g"),
                  {"s": sid})
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at) "
                       "VALUES (:s, 'p:clay', 'SWE Intern', 'Clay', 'paste', now() - interval '20 days')"), {"s": sid})
    _call(client, token, "submit_connections", {"rows": [_row("Ana", "Lee", "Clay", "Recruiter")], "batch": 1, "of": 1})
    got, _ = _call(client, token, "careers_read", {"what": "contacts"})
    assert [g["company"] for g in got["companies"]] == ["Clay"]



def test_one_open_import_and_its_rows_go_with_it(client, app_engine):
    """Codex, connections pass 2: the schema itself holds one unfinished import a student, and a row with its import."""
    from sqlalchemy.exc import IntegrityError
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "submit_connections", {"rows": [_row("Ana", "Lee", "Clay", "Recruiter")], "batch": 1, "of": 2})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with pytest.raises(IntegrityError):
        with student_scope(app_engine, sid) as c:
            c.execute(text("INSERT INTO connection_imports (student_id, upload, batches) VALUES (:s, gen_random_uuid(), 1)"),
                      {"s": sid})
    _call(client, token, "careers_forget_connections")
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM connections WHERE student_id = :s"), {"s": sid}).scalar_one() == 0


def test_a_second_writer_waits_for_the_students_connections_lock(client, app_engine):
    """Codex, connections pass 2: overlapping imports and forget raced; every write now takes one per-student lock
    first. Held here in one transaction, a forget from another must wait until it ends, then finish."""
    import threading
    import time
    from studybuddy_server import careers_mcp
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "submit_connections", {"rows": [_row("Ana", "Lee", "Clay", "Recruiter")], "batch": 1, "of": 1})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    done = {}
    with student_scope(app_engine, sid) as c:
        careers_mcp._lock_connections(c, sid)
        worker = threading.Thread(target=lambda: done.setdefault("r", careers_mcp._call(
            app_engine, sid, "careers_forget_connections", {}, None)))
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive() and "r" not in done                   # waiting on the lock
    worker.join(10)
    assert done["r"] == {"forgotten": 1}



def test_account_deletion_takes_the_connections_lock_and_takes_them_all(client, app_engine, owner_engine):
    """Codex, connections pass 3: deleting the account bypassed the lock and could deadlock with an import restart.
    Held in one transaction here, the deletion must wait for it, then delete the student and every contact."""
    import base64
    import os
    import threading
    import time
    from studybuddy_server import account, careers_contacts, crypto
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "submit_connections", {"rows": [_row("Ana", "Lee", "Clay", "Recruiter")], "batch": 1, "of": 1})
    _call(client, token, "submit_connections", {"rows": [_row("Ben", "Ito", "Clay", "Engineer")], "batch": 1, "of": 2})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    keys = crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode())
    done = {}
    with student_scope(app_engine, sid) as c:
        careers_contacts.lock(c, sid)
        worker = threading.Thread(target=lambda: done.setdefault("r", account.delete_account(
            app_engine, keys, sid, google_revoke=lambda *a, **k: True, canvas_delete=lambda *a, **k: None)))
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive() and "r" not in done                   # waiting on the lock
    worker.join(10)
    assert done["r"]["deleted"] is True
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM connections WHERE student_id = :s"), {"s": sid}).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM connection_imports WHERE student_id = :s"), {"s": sid}).scalar_one() == 0



def test_the_billing_purge_waits_for_the_connections_lock(client, app_engine, owner_engine, billing_engine):
    """Codex, connections pass 4: billing.expire_and_purge deleted students in SQL without the lock."""
    import threading
    import time
    from datetime import date, timedelta
    from studybuddy_server import billing, careers_contacts
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "submit_connections", {"rows": [_row("Ana", "Lee", "Clay", "Recruiter")], "batch": 1, "of": 2})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired', expires_on = :d WHERE id = :s"),
                  {"s": sid, "d": date.today() - timedelta(days=60)})
    done = {}
    with student_scope(app_engine, sid) as c:
        careers_contacts.lock(c, sid)
        worker = threading.Thread(target=lambda: done.setdefault("r", billing.expire_and_purge(billing_engine)))
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive() and "r" not in done                   # waiting on the lock
    worker.join(10)
    assert done["r"][1] >= 1
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM students WHERE id = :s"), {"s": sid}).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM connection_imports WHERE student_id = :s"), {"s": sid}).scalar_one() == 0



def test_expiry_commits_before_the_purge_takes_its_locks(client, app_engine, owner_engine, billing_engine):
    """Codex, connections pass 5: expiry and purge shared one transaction, so the purge waited for a lock while holding
    the rows expiry updated. With the lock held elsewhere, an active-but-overdue student is expired (committed) at
    once, and the purge then waits, then deletes them."""
    import threading
    import time
    from datetime import date, timedelta
    from studybuddy_server import billing, careers_contacts
    _sign_in(client)
    _connect_muse(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'active', expires_on = :d WHERE id = :s"),
                  {"s": sid, "d": date.today() - timedelta(days=60)})
    done = {}
    with student_scope(app_engine, sid) as c:
        careers_contacts.lock(c, sid)
        worker = threading.Thread(target=lambda: done.setdefault("r", billing.expire_and_purge(billing_engine)))
        worker.start()
        time.sleep(0.5)
        with owner_engine.connect() as o:                   # expiry is in and visible while the purge waits
            assert o.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar() == "expired"
        assert worker.is_alive()
    worker.join(10)
    assert done["r"][1] >= 1


def test_the_purge_deletes_only_the_students_it_locked(owner_engine):
    """Codex, connections pass 5: the DELETE re-evaluated the rule over every student, so one made eligible after the
    locks were taken could be deleted without its lock. The function now deletes id = ANY(the ids it locked)."""
    with owner_engine.connect() as c:
        body = c.execute(text("SELECT prosrc FROM pg_proc WHERE proname = 'purge_accounts'")).scalar_one()
    assert "id = ANY(ids)" in body and "pg_advisory_xact_lock" in body
    assert body.index("array_agg") < body.index("pg_advisory_xact_lock") < body.index("DELETE")


# People found on public pages, their emails, and the outreach record (decision 2026-10-11).

def test_the_email_pattern_is_learnt_from_published_addresses_and_only_when_they_agree():
    from studybuddy_server import careers_people as cp
    assert cp.learn_pattern([{"name": "Ana Lee", "email": "ana.lee@clay.com"},
                             {"name": "Ben Ito", "email": "Ben.Ito@clay.com"}]) == ("first.last", "clay.com")
    assert cp.learn_pattern([{"name": "Ana Lee", "email": "alee@clay.com"}]) == ("flast", "clay.com")
    assert cp.learn_pattern([{"name": "Ana Lee", "email": "ana.lee@clay.com"},
                             {"name": "Ben Ito", "email": "bito@clay.com"}]) is None          # they disagree
    assert cp.learn_pattern([{"name": "Ana Lee", "email": "ana.lee@clay.com"},
                             {"name": "Ben Ito", "email": "ben.ito@clay.io"}]) is None       # two domains
    assert cp.learn_pattern([{"name": "Ana Lee", "email": "press@clay.com"}]) is None
    assert cp.guess("Dee Ro", ("first.last", "clay.com")) == "dee.ro@clay.com"
    assert cp.guess("Cher", ("first.last", "clay.com")) is None                             # one name, no guess
    with pytest.raises(cp.Refused):
        cp.learn_pattern([{"name": "Ana Lee", "email": "not an address"}])


def _people_student(client, app_engine, messages=None):
    _sign_in(client)
    token = _connect_muse(client)
    _call(client, token, "careers_setup", {"plan": {"applications_week": 1, **({"messages_week": messages}
                                                                               if messages is not None else {})}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at) "
                       "VALUES (:s, 'p:clay', 'SWE Intern', 'Clay', 'paste', now())"), {"s": sid})
    return token, sid


def test_people_are_kept_from_public_pages_never_linkedin_and_guessed_last(client, app_engine):
    token, _ = _people_student(client, app_engine)
    for url in ("https://www.linkedin.com/in/ana", "https://lnkd.in/x", "ftp://clay.com", "clay.com/team"):
        msg, err = _call(client, token, "submit_people", {"company": "Clay", "people": [
            {"name": "Ana Lee", "title": "Recruiter", "source_url": url}]})
        assert err and "source_url" in msg or "LinkedIn" in msg, url
    msg, err = _call(client, token, "submit_people", {"company": "Clay", "people": [
        {"name": "Ana Lee", "source_url": "https://clay.com/team", "email": "ana@clay.com", "email_basis": "guessed"}]})
    assert err and "email_basis" in msg                                   # the agent never marks its own guess
    got, err = _call(client, token, "submit_people", {"company": "Clay", "people": [
        {"name": "Ana Lee", "title": "University Recruiter", "source_url": "https://clay.com/team",
         "email": "Ana@Clay.com", "email_basis": "published", "why": "runs the intern programme"},
        {"name": "Ben Ito", "title": "Engineering Manager", "source_url": "https://clay.com/blog/ben"},
        {"name": "Ben Ito", "title": "Engineering Manager", "source_url": "https://clay.com/blog/ben"}],
        "pattern_examples": [{"name": "Kim Park", "email": "kim.park@clay.com"}]})
    assert not err and got["kept"] == 2 and got["guessed"] == 1 and got["pattern"] == "first.last"
    assert len(got["refs"]) == 2                                          # the same person twice is one
    # A later guess never replaces an address the page printed.
    again, _ = _call(client, token, "submit_people", {"company": "Clay", "people": [
        {"name": "Ana Lee", "title": "University Recruiter", "source_url": "https://clay.com/team"}],
        "pattern_examples": [{"name": "Kim Park", "email": "kpark@clay.com"}]})
    assert again["guessed"] == 1
    got, _ = _call(client, token, "careers_read", {"what": "contacts"})
    (clay,) = got["companies"]
    people = {p["name"]: p for p in clay["contacts"]}
    assert people["Ana Lee"]["email"] == "ana@clay.com" and people["Ana Lee"]["email_basis"] == "published"
    assert people["Ben Ito"]["email"] == "ben.ito@clay.com" and people["Ben Ito"]["email_basis"] == "guessed"
    assert people["Ana Lee"]["archetype"] == "recruiter" and people["Ana Lee"]["ref"].startswith("p:")
    assert people["Ana Lee"]["outreach"] is None


def _found(client, token, *people, examples=None):
    got, err = _call(client, token, "submit_people", {"company": "Clay", "people": list(people),
                                                      **({"pattern_examples": examples} if examples else {})})
    assert not err, got
    return got["refs"]


def _person(name, title="Engineer", email=None, basis=None):
    return {"name": name, "title": title, "source_url": "https://clay.com/team",
            **({"email": email, "email_basis": basis} if email else {})}


def _cite(app_engine, sid, ref):
    """One recent fact about a found person, for a draft to cite (decision 2026-10-24); its key."""
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO person_facts (student_id, person_key, fact_key, fact, source_url, fact_date) "
                       "VALUES (:s, :r, 'f:test', 'Gave a talk', 'https://clay.com/blog', CURRENT_DATE - 30) "
                       "ON CONFLICT DO NOTHING"), {"s": sid, "r": ref})
    return ["f:test"]


def _sent(client, token, ref, send):
    return _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "sent", "send": send})


def test_outreach_schedules_day_5_and_day_12_from_the_first_then_stops(client, app_engine):
    token, sid = _people_student(client, app_engine)
    (ref,) = _found(client, token, _person("Ana Lee", email="ana@clay.com", basis="published"))
    msg, err = _call(client, token, "submit_outreach", {"ref": "p:nobody", "channel": "email", "status": "drafted", "send": 1})
    assert err and "no such person" in msg
    msg, err = _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "sent"})
    assert err and "send" in msg                                          # a send is numbered
    msg, err = _sent(client, token, ref, 2)
    assert err and "send 1" in msg                                        # no skipping ahead
    from datetime import timedelta
    assert _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "drafted", "send": 1,
                                                    "facts": _cite(app_engine, sid, ref)})[0]["next_due"] is None
    first, _ = _sent(client, token, ref, 1)
    with student_scope(app_engine, sid) as c:                             # the day it went, not the wall clock's
        went = c.execute(text("SELECT (sends[1] AT TIME ZONE 'UTC')::date FROM outreach WHERE ref = :r"),
                         {"r": ref}).scalar_one()
    assert first["sent"] == 1 and first["next_due"] == (went + timedelta(days=5)).isoformat()
    again, _ = _sent(client, token, ref, 1)                               # the same report retried
    assert again["sent"] == 1 and "nothing changed" in again["note"]
    back, _ = _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "drafted", "send": 1,
                                                       "facts": _cite(app_engine, sid, ref)})
    assert back["status"] == "sent" and "nothing changed" in back["note"]  # a late draft report of the first
    with student_scope(app_engine, sid) as c:
        # The first went five minutes after a UTC midnight, before the New York fall-back. A fixed instant: `now() -
        # interval '8 days'` counted the days in the session's zone, so across a DST change it landed an hour off,
        # the UTC day before when run between 00:00 and 01:00 UTC.
        c.execute(text("UPDATE outreach SET sends = ARRAY[timestamptz '2026-10-27 00:05+00']"))
    second, _ = _sent(client, token, ref, 2)                              # a follow-up sent late
    assert second["sent"] == 2 and second["next_due"] == "2026-11-08"     # still day 12, of the UTC date it went
    third, _ = _sent(client, token, ref, 3)
    assert third["sent"] == 3 and third["next_due"] is None
    replied, _ = _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "replied"})
    assert replied["next_due"] is None
    late, _ = _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "stopped"})
    assert late["status"] == "replied" and "nothing changed" in late["note"]   # a reply is final
    seen, _ = _call(client, token, "careers_read", {"what": "outreach"})
    assert seen["written"][ref]["status"] == "replied" and seen["follow_ups_due"] == []
    assert seen["sent_this_week"] == 2                                    # the two follow-ups; the first was backdated


def test_a_reply_does_not_give_back_the_weeks_sends(client, app_engine):
    """Codex, people pass 1: the week counted rows still marked sent, so a reply refilled the allowance."""
    token, _ = _people_student(client, app_engine, messages=1)
    a, b = _found(client, token, _person("Ana Lee", email="ana@clay.com", basis="published"),
                  _person("Bo Kim", email="bo@clay.com", basis="published"))
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert len(week["messages"]) == 1
    _sent(client, token, week["messages"][0]["ref"], 1)
    _call(client, token, "submit_outreach", {"ref": week["messages"][0]["ref"], "channel": "email", "status": "replied"})
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert week["messages"] == []


def test_one_call_naming_a_person_twice_keeps_the_real_address(client, app_engine):
    """Codex, people pass 1: the second entry's guess replaced the first entry's printed address."""
    token, _ = _people_student(client, app_engine)
    got, _ = _call(client, token, "submit_people", {"company": "Clay", "people": [
        _person("Ana Lee", email="ana@clay.com", basis="published"), _person("Ana Lee")],
        "pattern_examples": [{"name": "Kim Park", "email": "kim.park@clay.com"}]})
    assert got["kept"] == 1 and got["guessed"] == 0
    contacts, _ = _call(client, token, "careers_read", {"what": "contacts"})
    (ana,) = contacts["companies"][0]["contacts"]
    assert (ana["email"], ana["email_basis"]) == ("ana@clay.com", "published")


def test_people_written_to_never_hide_the_rest_of_a_company(client, app_engine):
    """Codex, people pass 1: the ten-a-company cut came before the written-to filter and the email order."""
    token, sid = _people_student(client, app_engine, messages=20)
    guessed = _found(client, token, *[_person(f"Gu{chr(97 + n)} Recruit{chr(97 + n)}", title="Recruiter")
                                      for n in range(10)], examples=[{"name": "Kim Park", "email": "kim.park@clay.com"}])
    for ref in guessed[:10]:
        _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "drafted", "send": 1,
                                                 "facts": _cite(app_engine, sid, ref)})
    _found(client, token, _person("Pia Print", title="Chef", email="pia@clay.com", basis="published"),
           _person("Zed Guess", title="Chef"), examples=[{"name": "Kim Park", "email": "kim.park@clay.com"}])
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert [m["name"] for m in week["messages"]] == ["Pia Print", "Zed Guess"]


def test_the_week_writes_to_nobody_at_a_company_the_student_avoids(client, app_engine):
    token, sid = _people_student(client, app_engine, messages=5)
    (ana,) = _found(client, token, _person("Ana Lee", email="ana@clay.com", basis="published"))
    _call(client, token, "submit_people", {"company": "Dandy", "people": [
        {"name": "Dee Ro", "source_url": "https://dandy.com/team", "email": "dee@dandy.com", "email_basis": "published"}]})
    _sent(client, token, ana, 1)
    with student_scope(app_engine, sid) as c:              # Ana's follow-up is due
        c.execute(text("UPDATE outreach SET next_due = CURRENT_DATE, sends = ARRAY[now() - interval '8 days']"))
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert [m["name"] for m in week["messages"]] == ["Ana Lee", "Dee Ro"]
    _call(client, token, "careers_setup", {"plan": {"avoid": "Clay, Inc., Dandy"}})
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert week["messages"] == []


def test_a_drafted_follow_up_is_not_offered_again_until_it_is_sent(client, app_engine):
    """Codex, people pass 2: drafting follow-up 2 recorded nothing, so every run drafted it again."""
    token, sid = _people_student(client, app_engine, messages=5)
    (ana,) = _found(client, token, _person("Ana Lee", email="ana@clay.com", basis="published"))
    _sent(client, token, ana, 1)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE outreach SET next_due = CURRENT_DATE - 1, sends = ARRAY[now() - interval '8 days']"))
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert [(m["do"], m["follow_up"]) for m in week["messages"]] == [("follow_up", 2)]
    got, _ = _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "drafted", "send": 2,
                                                      "facts": _cite(app_engine, sid, ana)})
    assert got["drafted"] == 2 and got["status"] == "sent"
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert week["messages"] == []
    second, _ = _sent(client, token, ana, 2)                 # sending it schedules the third, from the first
    assert second["sent"] == 2 and second["next_due"]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE outreach SET next_due = CURRENT_DATE - 1"))
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert [(m["do"], m["follow_up"]) for m in week["messages"]] == [("follow_up", 3)]
    # Codex, people pass 3: follow-up 2's draft report retried after its send hid follow-up 3.
    late, _ = _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "drafted", "send": 2,
                                                       "facts": _cite(app_engine, sid, ana)})
    assert "nothing changed" in late["note"]
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert [(m["do"], m["send"]) for m in week["messages"]] == [("follow_up", 3)]


def test_a_draft_waiting_on_the_student_holds_its_place_in_the_week(client, app_engine):
    """Codex, people pass 3: a drafted follow-up left the week and a new message took its place past the target."""
    token, sid = _people_student(client, app_engine, messages=1)
    ana, bo = _found(client, token, _person("Ana Lee", email="ana@clay.com", basis="published"),
                     _person("Bo Kim", email="bo@clay.com", basis="published"))
    _sent(client, token, ana, 1)
    with student_scope(app_engine, sid) as c:              # sent last week, the follow-up due today
        c.execute(text("UPDATE outreach SET next_due = CURRENT_DATE - 1, sends = ARRAY[now() - interval '8 days']"))
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert [m["ref"] for m in week["messages"]] == [ana]
    _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "drafted", "send": 2,
                                             "facts": _cite(app_engine, sid, ana)})
    week, _ = _call(client, token, "careers_read", {"what": "week"})
    assert week["messages"] == []                          # the draft holds the week's one message
    msg, err = _call(client, token, "submit_outreach", {"ref": bo, "channel": "email", "status": "drafted", "send": 3,
                                                        "facts": _cite(app_engine, sid, bo)})
    assert err and "send 1" in msg


def test_a_published_address_keeps_the_page_that_printed_it(client, app_engine):
    """Codex, people pass 2: a later page without the address replaced the page that printed it."""
    token, sid = _people_student(client, app_engine)
    _call(client, token, "submit_people", {"company": "Clay", "people": [
        {"name": "Ana Lee", "source_url": "https://clay.com/team", "email": "ana@clay.com", "email_basis": "published"},
        {"name": "Ana Lee", "source_url": "https://conf.example/talks/ana"}]})
    _call(client, token, "submit_people", {"company": "Clay", "people": [
        {"name": "Ana Lee", "source_url": "https://blog.example/ana"}]})
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT email, email_basis, source_url FROM people")).one()
    assert tuple(row) == ("ana@clay.com", "published", "https://clay.com/team")
    # Codex, people pass 3: a new printed address must bring its own page with it.
    _call(client, token, "submit_people", {"company": "Clay", "people": [
        {"name": "Ana Lee", "source_url": "https://clay.com/press", "email": "ana.lee@clay.com",
         "email_basis": "published"}]})
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT email, email_basis, source_url FROM people")).one()
    assert tuple(row) == ("ana.lee@clay.com", "published", "https://clay.com/press")


def test_follow_ups_fall_due_by_the_utc_date_whatever_the_sessions_time_zone(app_engine, client):
    """Codex, people pass 2: next_due is a UTC date but was compared with the session's CURRENT_DATE."""
    from studybuddy_server import careers_people
    token, sid = _people_student(client, app_engine)
    (ana,) = _found(client, token, _person("Ana Lee", email="ana@clay.com", basis="published"))
    _sent(client, token, ana, 1)
    for zone in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):    # UTC+14 and UTC-11: a day apart either side
        with student_scope(app_engine, sid) as c:
            c.execute(text(f"SET LOCAL TIME ZONE '{zone}'"))
            c.execute(text("UPDATE outreach SET next_due = (now() AT TIME ZONE 'UTC')::date"))
            assert [f["ref"] for f in careers_people.due(c, sid)[0]] == [ana], zone
            c.execute(text("UPDATE outreach SET next_due = (now() AT TIME ZONE 'UTC')::date + 1"))
            assert careers_people.due(c, sid)[0] == [], zone


def test_the_student_can_forget_people_and_what_was_sent_to_them(client, app_engine):
    token, sid = _people_student(client, app_engine)
    a, b = _found(client, token, _person("Ana Lee", email="ana@clay.com", basis="published"), _person("Bo Kim"))
    _sent(client, token, a, 1)
    msg, err = _call(client, token, "careers_forget_people", {"refs": ["c:x"]})
    assert err
    got, err = _call(client, token, "careers_forget_people", {"refs": [a]})
    assert not err and got == {"forgotten": 1}
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT person_key FROM people")).scalars().all() == [b]
        assert c.execute(text("SELECT count(*) FROM outreach")).scalar_one() == 0


def test_another_student_never_sees_my_people(client, app_engine):
    token, _ = _people_student(client, app_engine)
    _call(client, token, "submit_people", {"company": "Clay", "people": [
        {"name": "Ana Lee", "source_url": "https://clay.com/team"}]})
    other = auth.sign_in(app_engine, auth.GoogleIdentity(uuid.uuid4().hex, "other@y.edu", "Other"))[0]
    with student_scope(app_engine, other) as c:
        assert c.execute(text("SELECT count(*) FROM people")).scalar_one() == 0


# The Muse page spike (2026-10-27): Muse alone is offered a small test page, to learn whether it draws a page a
# connector serves and which bridge the page gets back into StudyBuddy.

def test_muse_is_offered_the_test_page_and_can_read_it(client):
    _sign_in(client)
    token = _connect_muse(client)
    init = _careers(client, token, "initialize").json()["result"]
    assert "resources" in init["capabilities"]
    tools_ = {t["name"]: t for t in _careers(client, token, "tools/list").json()["result"]["tools"]}
    meta = tools_["show_test_page"]["_meta"]
    uri = meta["ui"]["resourceUri"]
    assert meta["ui/resourceUri"] == meta["openai/outputTemplate"] == uri
    listed = _careers(client, token, "resources/list").json()["result"]["resources"]
    assert [r["uri"] for r in listed] == [uri]
    page = _careers(client, token, "resources/read", {"uri": uri}).json()["result"]["contents"][0]
    assert page["mimeType"] == "text/html;profile=mcp-app"
    assert "careers_whoami" in page["text"] and "ui/initialize" in page["text"]
    shown, err = _call(client, token, "show_test_page")
    assert not err and "shown" in shown


def test_other_agents_are_not_offered_the_test_page(client):
    _sign_in(client)
    _, tok = _connect(client)
    token = tok["access_token"]
    assert "resources" not in _careers(client, token, "initialize").json()["result"]["capabilities"]
    names = [t["name"] for t in _careers(client, token, "tools/list").json()["result"]["tools"]]
    assert "show_test_page" not in names
    assert "error" in _careers(client, token, "resources/read", {"uri": "ui://studybuddy-careers/muse-test.html"}).json()
    _, err = _call(client, token, "show_test_page")
    assert err


def test_a_muse_that_registered_itself_is_offered_the_test_page(client):
    # Muse in production registers its own client (2026-10-27): known by where its codes go, as ChatGPT is.
    _sign_in(client)
    _, tok = _connect(client, "Muse", redirect=MUSE)
    names = [t["name"] for t in _careers(client, tok["access_token"], "tools/list").json()["result"]["tools"]]
    assert "show_test_page" in names
    shown, err = _call(client, tok["access_token"], "show_test_page")
    assert not err


def test_a_client_named_muse_elsewhere_is_not_offered_the_test_page(client):
    _sign_in(client)
    _, tok = _connect(client, "Muse")
    names = [t["name"] for t in _careers(client, tok["access_token"], "tools/list").json()["result"]["tools"]]
    assert "show_test_page" not in names


def test_the_agent_says_which_of_the_students_accounts_it_can_use(client):
    """StudyBuddy cannot see the agent's connectors (Ari, 2026-10-26): each run it says, and Connections shows it."""
    _sign_in(client)
    token = _connect_muse(client)
    got, err = _call(client, token, "careers_accounts", {"gmail": True, "happenstance": False, "apollo": True,
                                                         "cosign": False})
    assert not err and got["kept"] and got["missing"] == ["Happenstance", "Cosign"], got
    for bad in ({"gmail": True}, {"gmail": "yes", "happenstance": False, "apollo": False, "cosign": False},
                {"gmail": True, "happenstance": False, "apollo": False, "cosign": False, "linkedin": True}):
        got, err = _call(client, token, "careers_accounts", bad)
        assert err, bad
    got, err = _call(client, token, "careers_accounts", {"gmail": True, "happenstance": True, "apollo": True,
                                                         "cosign": True})
    assert not err and got["missing"] == [] and got["then"] == "Nothing missing."
    who, _ = _call(client, token, "careers_whoami")
    assert "careers_accounts" in who["rules"]
