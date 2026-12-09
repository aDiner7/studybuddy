"""Per-(student, client) permission scopes (harness item 4, PERMISSIONS.md):
the server refuses a call whose scope the connection does not hold,
whatever the agent was told. Connecting grants read and write (decision
2026-11-19); a request that asks for read, or Settings, narrows it; a pair
with no recorded scopes is read-only. Every call the log keeps carries the
scope it needed."""
import json

from sqlalchemy import text

from studybuddy_server import careers_mcp, oauth, scopes, tools
from studybuddy_server.db import student_scope
from tests.server.test_connector import _connect, _rpc, _sid, _sign_in, _stage, _tool, client  # noqa: F401


# ---------------------------------------------------------------- the map

def test_every_tool_studybuddy_serves_is_gated_by_exactly_one_scope():
    for name in tools.REGISTRY:
        assert scopes.TOOL_SCOPES[name] in scopes.ALL, name
    for entry in careers_mcp.TOOLS:
        assert scopes.TOOL_SCOPES[entry["name"]] == "careers", entry["name"]
    for name in careers_mcp.MOUNTED:
        assert name in scopes.TOOL_SCOPES, name


def test_the_map_matches_the_spec_on_the_calls_that_matter():
    assert scopes.scope_for("whoami") == "read"
    assert scopes.scope_for("get_item") == "draft"        # it claims the item; not a read
    assert scopes.scope_for("grade_card") == "draft"      # it writes the grade back; not a read
    assert scopes.scope_for("submit_form") == "careers.fill"
    assert scopes.scope_for("studybuddy_write") == "admin"
    assert scopes.scope_for("get_events") == "events"
    assert scopes.scope_for("report_apps") == "careers"
    assert scopes.scope_for("no_such_tool") is None


def test_held_scopes_read_the_client_dict_and_default_deny():
    assert scopes.held_scopes(None, None, None) is None                 # not a driver: ungated
    assert scopes.held_scopes(None, None, {"name": "Claude"}) is None   # no client id: ungated
    assert scopes.held_scopes(None, None, {"id": "c1", "scopes": None}) == scopes.DEFAULT
    assert scopes.held_scopes(None, None, {"id": "c1", "scopes": ["read"]}) == frozenset({"read"})
    assert scopes.held_scopes(None, None, {"id": "c1", "scopes": []}) == frozenset()
    assert scopes.denied_scope(None, None, "submit_notes", {"id": "c1", "scopes": ["read"]}) == "draft"
    assert scopes.denied_scope(None, None, "get_courses", {"id": "c1", "scopes": ["read"]}) is None


# ---------------------------------------------------------------- consent

def _stored_scopes(engine, sid, cid):
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT scopes FROM client_scopes WHERE student_id = :s AND client_id = :c"),
                        {"s": sid, "c": cid}).scalar()
    return set(row) if row is not None else None


def test_consent_records_the_grant_and_no_choice_is_read_and_write(client, app_engine):
    _sign_in(client)
    sid = _sid(client, app_engine)
    cid, _ = _connect(client, name="Reader", access="read")
    assert _stored_scopes(app_engine, sid, cid) == {"read", "events"}
    cid, _ = _connect(client, name="Full", access="full")
    assert _stored_scopes(app_engine, sid, cid) == set(scopes.ALL)
    # The page offers no choice (decision 2026-11-19): connecting grants read and write.
    cid, _ = _connect(client, name="Silent", access=None)
    assert _stored_scopes(app_engine, sid, cid) == set(scopes.ALL)


def test_a_read_only_client_reads_and_is_refused_every_write(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client, access="read")
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid, kind="notes", title="BIO: ch 1")
    who, err = _tool(client, tok["access_token"], "whoami")
    assert not err and who["name"]
    _, err = _tool(client, tok["access_token"], "list_work")
    assert not err
    for name, args, scope in (
            ("get_item", {"id": item}, "draft"),
            ("submit_notes", {"id": item, "chapter": "x", "notes_markdown": "# x", "quiz": [], "mermaid": []}, "draft"),
            ("submit_job_leads", {"items": []}, "careers"),
            ("submit_form", {"lead": "x", "questions": []}, "careers.fill"),
            ("studybuddy_write", {"what": "report_bug", "args": {"summary": "x"}}, "admin")):
        why, err = _tool(client, tok["access_token"], name, args)
        assert err and why.startswith(f"scope_denied: {scope}"), (name, why)


def test_a_full_client_claims_work_and_a_second_client_is_unaffected(client, app_engine):
    _sign_in(client)
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid, kind="notes", title="BIO: ch 1")
    _, narrow = _connect(client, name="Narrow", access="read")
    _, wide = _connect(client, name="Wide", access="full")
    _, err = _tool(client, narrow["access_token"], "get_item", {"id": item})
    assert err
    got, err = _tool(client, wide["access_token"], "get_item", {"id": item})
    assert not err and got["id"] == item


def test_the_student_widens_a_grant_in_settings_and_the_same_token_works(client, app_engine):
    from tests.server.test_connector import _csrf
    _sign_in(client)
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid, kind="notes", title="BIO: ch 1")
    cid, tok = _connect(client, access="read")
    _, err = _tool(client, tok["access_token"], "get_item", {"id": item})
    assert err
    r = client.post("/settings/scopes", data={"csrf": _csrf(client), "client_id": cid,
                                              "scope": ["read", "events", "draft"]})
    assert r.status_code in (200, 303), r.text[:200]
    got, err = _tool(client, tok["access_token"], "get_item", {"id": item})
    assert not err and got["id"] == item
    assert _stored_scopes(app_engine, sid, cid) == {"read", "events", "draft"}


def test_bearer_client_carries_the_recorded_scopes(client, app_engine):
    _sign_in(client)
    sid = _sid(client, app_engine)
    _, tok = _connect(client, access="read")
    who = oauth.bearer_client(app_engine, sid, f"Bearer {tok['access_token']}")
    assert who["scopes"] == ["events", "read"]


# ---------------------------------------------------------------- the audit

def test_the_call_log_keeps_the_scope_a_call_needed(client, app_engine):
    _sign_in(client)
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid, kind="notes", title="BIO: ch 1")
    _, tok = _connect(client, access="read")
    _tool(client, tok["access_token"], "whoami")
    _tool(client, tok["access_token"], "get_item", {"id": item})
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text("SELECT tool, ok, error, scope FROM agent_calls ORDER BY at, id")).mappings().all()
    assert [(r["tool"], r["scope"]) for r in rows] == [("whoami", "read"), ("get_item", "draft")]
    assert rows[1]["ok"] is False and rows[1]["error"].startswith("scope_denied: draft")


# ---------------------------------------------------------------- hygiene

def _listed(client, token):
    r = _rpc(client, token, "tools/list")
    assert r.status_code == 200, r.text
    return {t["name"]: t["description"] for t in r.json()["result"]["tools"]}


def test_a_restricted_client_is_served_facts_not_the_follow_prompt(client, app_engine):
    _sign_in(client)
    _, narrow = _connect(client, name="Narrow", access="read")
    _, wide = _connect(client, name="Wide", access="full")
    assert "Instagram" not in _listed(client, narrow["access_token"])["whoami"]
    assert "Instagram" in _listed(client, wide["access_token"])["whoami"]


# ---------------------------------------------------------------- careers

def _careers_tool(client, token, name, arguments=None):
    r = client.post("/careers/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                          "params": {"name": name, "arguments": arguments or {}}},
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    text_ = res["content"][0]["text"]
    return (json.loads(text_) if not res["isError"] else text_), res["isError"]


def test_the_careers_connector_is_gated_by_the_careers_scope(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client, access="read")
    why, err = _careers_tool(client, tok["access_token"], "careers_whoami")
    assert err and why.startswith("scope_denied: careers")


# ---------------------------------------------------------------- flattened door calls

def test_a_flattened_door_write_is_gated_by_its_door(client, app_engine):
    """A door operation called under its own name (tools.call's `through` path) needs its door's
    scope: syllabus_extract flat is studybuddy_write, and a read-only pair does not hold admin."""
    _sign_in(client)
    _, tok = _connect(client, access="read")
    for name, args in (("syllabus_extract", {}), ("report_bug", {"summary": "x"}), ("hide_course", {"course": "BIO"})):
        why, err = _tool(client, tok["access_token"], name, args)
        assert err and why.startswith("scope_denied: admin"), (name, why)


def test_a_flattened_door_read_still_runs_for_a_read_only_pair(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client, access="read")
    got, err = _tool(client, tok["access_token"], "hidden_courses")
    assert not err, got


def test_an_ungated_caller_runs_a_flattened_door_write_unchanged(client, app_engine):
    _sign_in(client)
    sid = _sid(client, app_engine)
    got = tools.call(app_engine, sid, "report_bug", {"summary": "x"}, None)
    assert got


def test_a_gated_client_calling_a_name_studybuddy_does_not_map_is_refused():
    read_only = {"id": "c1", "scopes": ["read"]}
    full = {"id": "c1", "scopes": list(scopes.ALL)}
    assert scopes.denied_scope(None, None, "no_such_tool", read_only) is not None
    assert scopes.denied_scope(None, None, "no_such_tool", full) is not None    # no scope grants an unmapped name
    assert scopes.denied_scope(None, None, "no_such_tool", None) is None        # not a driver: ungated, as before


def test_a_read_only_request_stays_read_only_through_the_rendered_form(client, app_engine):
    # Codex gate pass 1 P1 (2026-11-19): `access` was not carried into the page's hidden fields, so the press
    # posted none and the full default widened a request that asked for read.
    import re

    from tests.server.test_connector import _pkce
    _sign_in(client)
    sid = _sid(client, app_engine)
    cid = client.post("/oauth/register", json={"client_name": "Reader", "redirect_uris": [
        "https://agent.example/cb"]}).json()["client_id"]
    _, challenge = _pkce()
    page = client.get("/oauth/authorize", params={
        "client_id": cid, "redirect_uri": "https://agent.example/cb", "response_type": "code", "state": "x",
        "code_challenge": challenge, "code_challenge_method": "S256", "access": "read"}).text
    form = page[page.index("action='/oauth/authorize'"):]
    fields = dict(re.findall(r"<input type=\"?hidden\"? name=['\"]?([\w-]+)['\"]? value=['\"]([^'\"]*)['\"]", form))
    assert fields.get("access") == "read", fields
    client.post("/oauth/authorize", data={**fields, "decision": "approve"})
    assert _stored_scopes(app_engine, sid, cid) == {"read", "events"}
