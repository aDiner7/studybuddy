"""A student whose free week ended is told why and handed their link, not a dead login (Ari, 2026-11-17: a friend's
Muse said "StudyBuddy refused my access (login expired)" when the night expired the account, and he had never heard of
the three friends). Two halves: the connector answers an expired account's agent with the friends rule instead of a
bare 401, and whoami tells the friends rule in the last days of the week even with no friend news."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from studybuddy_server import billing, campus, oauth, tools
from tests.server.test_activations import MADE, _gone, _milestones, _student  # noqa: F401
from tests.server.test_connector import _connect, _rpc, _sign_in, _tool, client as _off_client  # noqa: F401
from tests.server.test_free_with_friends import _school


@pytest.fixture
def client(app_engine, migrated_db):
    """test_connector's client with STUDYBUDDY_REFERRALS on: the wall exists only then (decision 2026-11-21)."""
    import dataclasses
    import uuid as _uuid

    from fastapi.testclient import TestClient

    from studybuddy_server import auth
    from studybuddy_server.app import Deps, create_app
    from tests.server.test_connector import _settings
    deps = Deps(settings=dataclasses.replace(_settings(migrated_db["app"]), referrals=True), engine=app_engine,
                prove=lambda o, t: "4242", courses=lambda o, t, u: [],
                verify=lambda code, uri: auth.GoogleIdentity(_uuid.uuid4().hex, "c@y.edu", "Cy"))
    return TestClient(create_app(deps), follow_redirects=False)


@pytest.fixture(autouse=True)
def _referrals_on(monkeypatch):
    monkeypatch.setattr(tools, "REFERRALS", True)



def _today() -> date:
    """The day whoami counts the week's end from (tools._friends): the campus date, not the process's own, which
    is a day ahead in UTC every evening Eastern."""
    return datetime.now(ZoneInfo(campus.DEFAULT)).date()


def _week_from(owner_engine, app_engine, billing_engine, opened: date):
    sid = _school(owner_engine, app_engine, proved=True)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'waitlist', expires_on = NULL WHERE id = :s"), {"s": sid})
        c.execute(text("DELETE FROM payments WHERE student_id = :s"), {"s": sid})
    assert billing.open_week(billing_engine, sid, opened)
    return sid


def test_the_last_days_of_the_week_carry_its_end_with_no_news(owner_engine, app_engine, billing_engine):
    sid = _week_from(owner_engine, app_engine, billing_engine, _today() - timedelta(days=5))
    got = tools.whoami(app_engine, sid)["friends"]
    assert got["news"] == [] and got["week_ends"] == (_today() + timedelta(days=2)).isoformat()
    assert "week_ends" in got["rule"]


def test_early_in_the_week_nothing_is_said(owner_engine, app_engine, billing_engine):
    sid = _week_from(owner_engine, app_engine, billing_engine, _today())
    assert "week_ends" not in tools.whoami(app_engine, sid)["friends"]


def test_a_student_free_for_good_is_not_told_the_week_ends(owner_engine, app_engine, billing_engine):
    sid = _week_from(owner_engine, app_engine, billing_engine, _today() - timedelta(days=5))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET unlocked_at = now() WHERE id = :s"), {"s": sid})
    assert "week_ends" not in tools.whoami(app_engine, sid)["friends"]


def test_a_paying_student_is_not_told_the_week_ends(owner_engine, app_engine, billing_engine):
    sid = _week_from(owner_engine, app_engine, billing_engine, _today() - timedelta(days=5))
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO payments (session_id, student_id, product, amount_cents, expires_on, paid_at) "
                       "VALUES (:p, :s, 'renewal', 499, :x, now())"),
                  {"p": f"cs_{sid.hex}", "s": sid, "x": _today() + timedelta(days=30)})
    assert "week_ends" not in tools.whoami(app_engine, sid)["friends"]


def _expire(owner_engine, sid, state="expired"):
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = :st WHERE id = :s"), {"st": state, "s": sid})


def test_an_expired_accounts_agent_is_told_the_friends_rule_not_a_dead_login(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = oauth.bearer_student(app_engine, f"Bearer {tok['access_token']}")
    _expire(owner_engine, sid)
    assert _rpc(client, tok["access_token"], "ping").status_code == 200
    init = _rpc(client, tok["access_token"], "initialize").json()["result"]
    assert "3 friends" in init["instructions"]
    for name in ("whoami", "list_work", "submit_notes"):
        said, err = _tool(client, tok["access_token"], name)
        assert err and "3 friends" in said and "/r/" in said and "reconnect" in said, said
    with owner_engine.connect() as c:
        code = c.execute(text("SELECT referral_code FROM students WHERE id = :s"), {"s": sid}).scalar()
    assert code and f"/r/{code}" in said


def test_a_deleted_or_disconnected_account_still_gets_a_401(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = oauth.bearer_student(app_engine, f"Bearer {tok['access_token']}")
    _expire(owner_engine, sid, "deleted")
    assert _rpc(client, tok["access_token"], "ping").status_code == 401
    _expire(owner_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE connector_tokens SET revoked = true WHERE student_id = :s"), {"s": sid})
    assert _rpc(client, tok["access_token"], "ping").status_code == 401


def _locked_client(client, app_engine, owner_engine):
    _sign_in(client)
    cid, tok = _connect(client)
    sid = oauth.bearer_student(app_engine, f"Bearer {tok['access_token']}")
    _expire(owner_engine, sid)
    return cid, tok, sid


def test_an_expired_account_keeps_refreshing_into_the_locked_answer(client, app_engine, owner_engine):
    """Codex pass 1: access tokens live an hour, and refresh refused an expired account, so by morning it was a bare
    401 again. The refreshed token still reaches only the locked answer, never the careers door."""
    cid, tok, sid = _locked_client(client, app_engine, owner_engine)
    r = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                          "client_id": cid})
    assert r.status_code == 200, r.text
    fresh = r.json()["access_token"]
    said, err = _tool(client, fresh, "whoami")
    assert err and "3 friends" in said
    assert oauth.bearer_student(app_engine, f"Bearer {fresh}") is None
    careers = client.post("/careers/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                          headers={"Authorization": f"Bearer {fresh}"})
    assert careers.status_code == 401


def test_the_locked_answer_refuses_an_oversized_batch_whole(client, app_engine, owner_engine):
    from studybuddy_server import app as app_module
    _, tok, _ = _locked_client(client, app_engine, owner_engine)
    batch = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(app_module.MCP_BATCH + 1)]
    r = client.post("/mcp", json=batch, headers={"Authorization": f"Bearer {tok['access_token']}"})
    assert r.status_code == 400


def test_params_that_are_not_an_object_are_an_error_not_a_crash(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    bad = {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": [1]}
    for _ in range(2):                       # live, then locked
        r = client.post("/mcp", json=[bad, {"jsonrpc": "2.0", "id": 8, "method": "ping"}],
                        headers={"Authorization": f"Bearer {tok['access_token']}"})
        assert r.status_code == 200 and [m["id"] for m in r.json()] == [7, 8]
        assert r.json()[0]["error"]["code"] == -32602
        _expire(owner_engine, oauth.bearer_student(app_engine, f"Bearer {tok['access_token']}")
                or oauth.expired_student(app_engine, f"Bearer {tok['access_token']}"))


def test_the_warning_names_the_day_the_account_expires(owner_engine, app_engine, billing_engine):
    """Codex pass 1: start_trial_clock moves the account's expiry past the week's payment row; the warning names the
    date the night expires the account on."""
    sid = _week_from(owner_engine, app_engine, billing_engine, _today() - timedelta(days=6))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET expires_on = :x WHERE id = :s"),
                  {"x": _today() + timedelta(days=2), "s": sid})
    assert tools.whoami(app_engine, sid)["friends"]["week_ends"] == (_today() + timedelta(days=2)).isoformat()


def test_a_code_taken_before_end_access_gives_nothing_after(client, app_engine, owner_engine, billing_engine):
    """Codex, train 82 pass 1: revoking the token rows left a code in flight, exchanged after End access into a
    fresh family that reached the locked answer. End access moves the grant generation on instead."""
    from urllib.parse import parse_qs, urlsplit
    from studybuddy_server import admin
    from tests.server.test_connector import REDIRECT, _csrf, _handoff_url, _pkce
    _sign_in(client)
    _, tok = _connect(client)
    sid = oauth.bearer_student(app_engine, f"Bearer {tok['access_token']}")
    reg = client.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": [REDIRECT]}).json()
    verifier, challenge = _pkce()
    q = {"client_id": reg["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "state": "s",
         "code_challenge": challenge, "code_challenge_method": "S256", "resource": "http://testserver/mcp"}
    ok = client.post("/oauth/authorize", data={**q, "decision": "approve", "access": "full", "csrf": _csrf(client)})
    code = parse_qs(urlsplit(_handoff_url(ok)).query)["code"][0]
    assert admin.end_access(billing_engine, sid)
    got = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
                                            "client_id": reg["client_id"], "code_verifier": verifier})
    assert got.status_code == 400 or _rpc(client, got.json()["access_token"], "ping").status_code == 401
    assert _rpc(client, tok["access_token"], "ping").status_code == 401


def test_a_code_issued_after_end_access_reaches_nothing(client, app_engine, owner_engine, billing_engine):
    """Codex, train 82 pass 2: /oauth/authorize checks the account before it issues the code, so End access can land
    in between and the code takes the live generation. The doors refuse an ended account at use, not at issue."""
    from studybuddy_server import admin
    from tests.server.test_connector import REDIRECT, _pkce
    _sign_in(client)
    _connect(client)
    sid = _school(owner_engine, app_engine, proved=True)
    reg = client.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": [REDIRECT]}).json()
    verifier, challenge = _pkce()
    q = {"client_id": reg["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "state": "s",
         "code_challenge": challenge, "code_challenge_method": "S256", "resource": "http://testserver/mcp"}
    req = oauth.check_authorize(app_engine, q)
    assert admin.end_access(billing_engine, sid)
    code = oauth.issue_code(app_engine, sid, req)
    got = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
                                            "client_id": reg["client_id"], "code_verifier": verifier})
    assert got.status_code == 200
    tok = got.json()
    assert _rpc(client, tok["access_token"], "ping").status_code == 401
    again = client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": reg["client_id"],
                                              "refresh_token": tok["refresh_token"]})
    assert again.status_code == 400


def test_an_ended_account_restored_and_lapsed_hears_the_friends_rule(client, app_engine, owner_engine, billing_engine):
    """Codex, train 82 pass 2: an account ended, then restored (Stripe, Give time, three friends), then expired by
    the night is an ordinary lapsed account. Leaving `expired` clears the mark, whatever path does it."""
    from studybuddy_server import admin
    _sign_in(client)
    _, tok = _connect(client)
    sid = oauth.bearer_student(app_engine, f"Bearer {tok['access_token']}")
    assert admin.end_access(billing_engine, sid)
    assert _rpc(client, tok["access_token"], "ping").status_code == 401
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'active' WHERE id = :s"), {"s": sid})
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    said, is_error = _tool(client, tok["access_token"], "whoami")
    assert is_error and "3 friends" in said


def test_accounts_ended_before_the_migration_are_marked_by_it(owner_engine, app_engine):
    """Codex, train 82 passes 1-2: an account ended under 0060 kept live tokens, which 0179 would let reach /mcp.
    Audit rows are written apart from the state change, so their order proves nothing: every expired account with
    an `end` on record is marked, failing closed (it gets the 401 it gets today)."""
    import importlib.util
    from studybuddy_server import db
    spec = importlib.util.spec_from_file_location("m0179", db.MIGRATIONS / "versions" / "0179_expired_connector.py")
    m0179 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m0179)
    ended, comped_later, lapsed, back = (_school(owner_engine, app_engine, proved=True) for _ in range(4))
    with owner_engine.begin() as c:
        for sid in (ended, comped_later, lapsed):
            c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
        for sid, action, ago in ((ended, "end", 2), (comped_later, "end", 3), (comped_later, "comp", 1),
                                 (back, "end", 3)):
            c.execute(text("INSERT INTO admin_actions (admin_email, action, target, at) "
                           "VALUES ('a@y.edu', :a, :s, now() - make_interval(days => :d))"),
                      {"a": action, "s": sid, "d": ago})
        c.execute(text("UPDATE students SET access_ended = false WHERE id IN (:a, :b, :c, :d)"),
                  {"a": ended, "b": comped_later, "c": lapsed, "d": back})
        c.execute(text(m0179.ENDED_BEFORE))
        marked = dict(c.execute(text("SELECT id, access_ended FROM students WHERE id IN (:a, :b, :c, :d)"),
                                {"a": ended, "b": comped_later, "c": lapsed, "d": back}).all())
    assert marked == {ended: True, comped_later: True, lapsed: False, back: False}


def test_the_locked_answer_keeps_the_client_checks(client, app_engine, owner_engine):
    """Codex, train 82 pass 3: the expired branch answered before the client checks. The Mac app's client is the one
    left to refuse, since the Careers-only Muse client is served on the one StudyBuddy connector (decision 2026-11-22)."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = oauth.bearer_student(app_engine, f"Bearer {tok['access_token']}")
    _expire(owner_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO oauth_clients (client_id, client_name, redirect_uris) VALUES (:c, 'StudyBuddy for Mac', "
                       "'[]'::jsonb) ON CONFLICT DO NOTHING"), {"c": oauth.MAC_CLIENT_ID})
        c.execute(text("UPDATE connector_tokens SET client_id = :c WHERE student_id = :s"), {"c": oauth.MAC_CLIENT_ID, "s": sid})
    try:
        got = _rpc(client, tok["access_token"], "initialize")
        assert got.status_code == 403 and "3 friends" not in got.text
    finally:                 # the Mac client stays absent for test_mac_retired, which shares this database
        with owner_engine.begin() as c:
            c.execute(text("DELETE FROM connector_tokens WHERE client_id = :c"), {"c": oauth.MAC_CLIENT_ID})
            c.execute(text("DELETE FROM oauth_clients WHERE client_id = :c"), {"c": oauth.MAC_CLIENT_ID})


def test_an_expired_creator_is_not_sent_to_find_friends(client, app_engine, owner_engine):
    """Codex, train 82 pass 3: a creator's friends never unlock them (0177), so the friends rule would be a lie."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = oauth.bearer_student(app_engine, f"Bearer {tok['access_token']}")
    _expire(owner_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET creator = true WHERE id = :s"), {"s": sid})
    said, err = _tool(client, tok["access_token"], "whoami")
    assert err and "3 friends" not in said and "/r/" not in said and "reconnect" in said, said
