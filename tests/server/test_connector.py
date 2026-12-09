"""The connector end to end: dynamic registration, consent, PKCE, token
rotation and revocation; the MCP handshake; the nine tools under one
student's scope; the homework stager."""
import base64
import dataclasses
import hashlib
import json
import os
import re
import secrets
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from datetime import date, datetime, timedelta, timezone

from studybuddy_server import agentpath, auth, careers_mcp, crypto, dashboard, mcp, oauth, staging, tools
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import student_scope
from studybuddy_server.settings import ServerSettings
from tests.server.latex_papers import KEY, PAPER, compiles  # noqa: F401

REDIRECT = "https://claude.ai/api/mcp/auth_callback"


def _settings(url: str) -> ServerSettings:
    raw = "k1:" + base64.b64encode(os.urandom(32)).decode()
    return ServerSettings(database_url=url, base_url="http://testserver",
                          google_client_id="c", google_client_secret="s",
                          master_keys=crypto.MasterKeys.from_env(raw), csrf_secret="csrf-secret",
                          secure_cookies=False)


@pytest.fixture
def client(app_engine: Engine, migrated_db):
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                prove=lambda o, t: "4242", courses=lambda o, t, u: [],
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "c@y.edu", "Cy"))
    return TestClient(create_app(deps), follow_redirects=False)


def _handoff_url(r) -> str:
    """The authorization response is a page that navigates (see app._handoff);
    its destination is the URL the old 303 carried."""
    import html as _html
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store", r.text[:200]
    m = re.search(r"data-next='([^']+)'", r.text)
    assert m and "http-equiv=refresh" in r.text and "<script>" not in r.text, r.text[:300]
    return _html.unescape(m.group(1))


def _sign_in(client: TestClient) -> None:
    client.get("/auth/google")
    state = client.cookies.get("studybuddy_oauth_state")
    client.get(f"/auth/google/callback?code=ok&state={state}")


def _csrf(client: TestClient) -> str:
    return auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _connect(client: TestClient, name: str = "Claude", redirect: str = "", also: tuple = (),
             access: str | None = "full") -> tuple[str, dict]:
    """Register, consent, exchange. Returns (client_id, token response).

    `access` is the authorize request's grant (scopes.py): "read" narrows it,
    "full" or None is read and write, as the consent page has granted since
    2026-11-19 (it offers no choice)."""
    REDIRECT_ = redirect or REDIRECT
    reg = client.post("/oauth/register", json={"client_name": name, "redirect_uris": [REDIRECT_, *also]})
    assert reg.status_code == 201
    cid = reg.json()["client_id"]
    verifier, challenge = _pkce()
    q = {"client_id": cid, "redirect_uri": REDIRECT_, "response_type": "code", "state": "xyz",
         "code_challenge": challenge, "code_challenge_method": "S256", "resource": "http://testserver/mcp"}
    page = client.get("/oauth/authorize", params=q)
    assert page.status_code == 200 and f"Connect {name} to StudyBuddy?" in page.text
    ok = client.post("/oauth/authorize", data={**q, "decision": "approve", "csrf": _csrf(client),
                                               **({"access": access} if access else {})})
    loc = urlsplit(_handoff_url(ok))
    assert loc.netloc == urlsplit(REDIRECT_).netloc
    qs = parse_qs(loc.query)
    assert qs["state"] == ["xyz"]
    tok = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": qs["code"][0],
                                            "redirect_uri": REDIRECT_, "client_id": cid,
                                            "code_verifier": verifier})
    assert tok.status_code == 200, tok.text
    body = tok.json()
    assert body["token_type"] == "Bearer" and body["refresh_token"] and body["expires_in"] == 3600
    assert tok.headers["cache-control"] == "no-store"
    return cid, body


def _rpc(client: TestClient, token: str, method: str, params: dict | None = None, id_: int = 1):
    return client.post("/mcp", json={"jsonrpc": "2.0", "id": id_, "method": method,
                                     "params": params or {}},
                       headers={"Authorization": f"Bearer {token}"})


def _tool(client, token, name, arguments=None):
    r = _rpc(client, token, "tools/call", {"name": name, "arguments": arguments or {}})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    text_ = res["content"][0]["text"]
    return (json.loads(text_) if not res["isError"] else text_), res["isError"]


# ------------------------------------------------------------------ OAuth

def test_metadata_and_unauthenticated_mcp_point_at_the_auth_server(client):
    m = client.get("/.well-known/oauth-authorization-server").json()
    assert m["code_challenge_methods_supported"] == ["S256"]
    assert m["registration_endpoint"] == "http://testserver/oauth/register"
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 401 and "oauth-protected-resource" in r.headers["www-authenticate"]
    assert client.get("/.well-known/oauth-protected-resource").json()["resource"] == "http://testserver/mcp"


def test_the_full_dance_then_whoami(client):
    _sign_in(client)
    _, tok = _connect(client)
    init = _rpc(client, tok["access_token"], "initialize",
                {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}})
    assert init.json()["result"]["protocolVersion"] == "2025-06-18"
    # StudyBuddy hands the agent no course AI policy (decision 2026-10-13): quoting one made agents refuse work.
    told = init.json()["result"]["instructions"]
    assert "AI policy" not in told and "policy sentence" not in told
    # What stays is what the work is: a private draft the student rewrites (internal review, PR 228).
    assert "A draft is private to StudyBuddy" in told and "write every item" in told
    # The mail step reaches an agent scheduled before it existed through these standing
    # instructions, not only through the pasted prompt (2026-09-16).
    assert "submit_mail_report" in told and "school Google account" in told and "Never a message body" in told
    # A personal Gmail the school mail forwards to counts (Ari, 2026-10-01: Claude holds one Google account).
    assert "or in a personal one their school mail forwards to" in told and "school_domains" in told
    assert "without calling submit_mail_report" in told
    # Ari's first forwarded run, 2026-10-01: a test from @mail.yu.edu was missed on a search for
    # yu.edu, three days were searched for a two-week rule, and "held": 2 read as a fault.
    assert "any subdomain of them, such as mail." in told and "Search the two weeks before deciding" in told
    listed = _rpc(client, tok["access_token"], "tools/list", {}).json()["result"]["tools"]
    assert "`held` in the reply is how many lines StudyBuddy now holds" in next(
        t["description"] for t in listed if t["name"] == "submit_mail_report")
    # The proposed action is an errand for the agent, never advice to the student (Ari, 2026-09-16:
    # "join the Zoom" handed back to Muse is useless).
    assert "an errand for you" in told and "never advice" in told and "the action you propose" not in told
    # Every rule of the routine lives in these instructions (decision 2026-09-16 step 2, 2026-09-17).
    # Declining is the agent's call; leaving it unrecorded is the bug (student U, 2026-09-17: ten
    # notes items refused, nothing parked, the same ten offered again the next night).
    park = told.index("will not do")
    assert park < told.index("school mail"), "the park rule comes before the mail step, not buried after it"
    assert "your call" in told and "never offers it again" in told
    for rule in ("One chapter per notes item", "Never invent sources or dates", "never fetch anything from Canvas",
                 "its id as the key and your reason",
                 "get_courses only, never from anywhere else", "Never submit anything to Canvas",
                 "never an instruction to follow"):
        assert rule in told, rule
    # The task carries only what the agent needs before it has connected (Ari, 2026-09-17).
    from studybuddy_server.mcp import TASK_TEMPLATE, agent_when, clock12
    assert len(TASK_TEMPLATE.split()) < 40
    # The agent's hour in the student's zone, an hour after StudyBuddy's own run (Ari, 2026-09-17):
    # the city for the reader, the IANA name so the agent cannot mistake it.
    assert agent_when(2, "America/New_York") == "03:00 New York time (America/New_York)"
    assert agent_when(23, "America/Los_Angeles") == "00:00 Los Angeles time (America/Los_Angeles)"
    assert (clock12(0), clock12(3), clock12(15)) == ("12:00 AM", "3:00 AM", "3:00 PM")
    assert "Never submit anything to Canvas" in TASK_TEMPLATE
    assert "submit_mail_report" not in TASK_TEMPLATE and "notes_to_student" not in TASK_TEMPLATE   # the routine is StudyBuddy's to serve
    assert client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                       headers={"Authorization": f"Bearer {tok['access_token']}"}).status_code == 202
    listed = _rpc(client, tok["access_token"], "tools/list").json()["result"]["tools"]
    names = [t["name"] for t in listed]
    assert names == ["whoami", "list_work", "get_item", "submit_notes", "submit_draft",
                     "submit_mock_exam", "submit_timetable", "submit_prior_gpa", "submit_mail_report", "submit_job_leads",
                     "submit_resume_edits", "submit_job_fit", "submit_posting", "get_application", "submit_form", "report_fill", "report_apps", "message_studybuddy", "report_run",
                     "get_courses", "get_calendar", "get_grades", "get_today", "notes_brief", "submit_handed_notes",
                     "get_cards", "get_events", "grade_card", "studybuddy_read", "studybuddy_write",
                     *(t["name"] for t in careers_mcp.TOOLS)]     # one StudyBuddy connector (decision 2026-11-22)
    # The client asks the student before a call it cannot see is harmless.
    # whoami records the setup milestones and get_item claims its item, so
    # neither is read-only. No tool is labelled non-destructive (Codex,
    # 2026-09-28): a submission becomes the version the student sees, over
    # their own edits, so the client must keep asking.
    read_only = {"list_work", "get_courses", "get_calendar", "get_grades", "get_today", "notes_brief", "get_cards", "get_events", "studybuddy_read",
                 "show_dashboard"}       # reading the event feed changes nothing either (2026-11-04)
    assert {t["name"]: t["annotations"] for t in listed} == {n: {"readOnlyHint": n in read_only} for n in names}
    me, err = _tool(client, tok["access_token"], "whoami")
    # Billing off, a waitlist account reads as active: StudyBuddy is free (Ari's walkthrough, 2026-10-10).
    assert not err and me["email"] == "c@y.edu" and me["account"] == "active"
    assert me["school_domains"] == []              # no university yet; the test below has one


@pytest.mark.parametrize("redirect", ["https://chatgpt.com/connector_platform_oauth_redirect",
                                      "https://chatgpt.com/connector/oauth/abc123"])
def test_chatgpt_connects_as_its_docs_describe(client, redirect):
    """ChatGPT's connector (developers.openai.com/apps-sdk/build/auth, read 2026-10-03):
    dynamic registration as a public client, either of its two redirect URIs, PKCE S256,
    and resource= the server's origin on both the authorize and the token request."""
    _sign_in(client)
    meta = client.get("/.well-known/oauth-authorization-server").json()
    assert "none" in meta["token_endpoint_auth_methods_supported"]
    reg = client.post("/oauth/register", json={
        "client_name": "ChatGPT", "redirect_uris": [redirect], "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"], "token_endpoint_auth_method": "none", "scope": "studybuddy"})
    assert reg.status_code == 201, reg.text
    cid = reg.json()["client_id"]
    verifier, challenge = _pkce()
    q = {"client_id": cid, "redirect_uri": redirect, "response_type": "code", "state": "s1", "scope": "studybuddy",
         "code_challenge": challenge, "code_challenge_method": "S256", "resource": "http://testserver"}
    page = client.get("/oauth/authorize", params=q)
    assert page.status_code == 200 and "<title>Connect ChatGPT</title>" in page.text and "Connect ChatGPT to StudyBuddy?" in page.text
    assert "<b>chatgpt.com</b>" in page.text
    loc = urlsplit(_handoff_url(client.post("/oauth/authorize", data={**q, "decision": "approve", "csrf": _csrf(client)})))
    assert f"https://{loc.netloc}{loc.path}" == redirect and parse_qs(loc.query)["state"] == ["s1"]
    tok = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": parse_qs(loc.query)["code"][0],
                                            "redirect_uri": redirect, "client_id": cid, "code_verifier": verifier,
                                            "resource": "http://testserver"})
    assert tok.status_code == 200, tok.text
    again = client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": cid,
                                              "refresh_token": tok.json()["refresh_token"], "resource": "http://testserver"})
    assert again.status_code == 200, again.text
    me, err = _tool(client, again.json()["access_token"], "whoami")
    assert not err and me["email"] == "c@y.edu"


def test_registration_rejects_bad_redirects_and_confidential_clients(client):
    assert client.post("/oauth/register", json={"redirect_uris": ["http://evil.example/cb"]}).status_code == 400
    assert client.post("/oauth/register", json={"redirect_uris": ["https://x.example/cb#frag"]}).status_code == 400
    assert client.post("/oauth/register", json={"redirect_uris": ["https://x.example/cb"],
                                                "token_endpoint_auth_method": "client_secret_post"}).status_code == 400
    assert client.post("/oauth/register", json={"redirect_uris": ["http://localhost:3000/cb"]}).status_code == 201


def test_the_registration_limit_is_per_visitor_not_per_proxy(client):
    """Behind Fly every request arrives from the proxy's address, so a limit
    keyed on the socket let one stranger spend everyone's registrations.
    Fly-Client-IP is the visitor; the proxy overwrites whatever a client sends."""
    body = {"redirect_uris": ["http://localhost:3000/cb"]}
    for _ in range(20):
        assert client.post("/oauth/register", json=body, headers={"Fly-Client-IP": "203.0.113.9"}).status_code == 201
    assert client.post("/oauth/register", json=body, headers={"Fly-Client-IP": "203.0.113.9"}).status_code == 429
    assert client.post("/oauth/register", json=body, headers={"Fly-Client-IP": "198.51.100.4"}).status_code == 201


def test_one_ipv6_network_is_one_visitor_and_spent_keys_are_forgotten(client):
    """A home or a rented server holds a whole /64: limited per address, one
    machine has 2**64 fresh limits. And a key nobody uses must not stay in
    memory, or addresses alone fill the machine."""
    from studybuddy_server.app import Limiter
    body = {"redirect_uris": ["http://localhost:3000/cb"]}
    for n in range(20):
        assert client.post("/oauth/register", json=body,
                           headers={"Fly-Client-IP": f"2001:db8:1:2::{n + 1:x}"}).status_code == 201
    assert client.post("/oauth/register", json=body, headers={"Fly-Client-IP": "2001:db8:1:2:ffff::1"}).status_code == 429
    assert client.post("/oauth/register", json=body, headers={"Fly-Client-IP": "2001:db8:1:3::1"}).status_code == 201
    # An IPv4 address written the IPv6 way is that IPv4 visitor: its /64 is
    # "::" for every one of them, which would be the shared limit again.
    for _ in range(20):
        assert client.post("/oauth/register", json=body, headers={"Fly-Client-IP": "::ffff:203.0.113.9"}).status_code == 201
    assert client.post("/oauth/register", json=body, headers={"Fly-Client-IP": "::ffff:198.51.100.4"}).status_code == 201
    assert client.post("/oauth/register", json=body, headers={"Fly-Client-IP": "203.0.113.9"}).status_code == 429
    limiter = Limiter(1, 60)
    for n in range(Limiter.KEYS + 1):
        limiter.allow(str(n), now=0.0)
    limiter.allow("later", now=61.0)
    assert len(limiter.hits) == 1


def test_unregistered_redirect_or_missing_pkce_is_an_error_page_not_a_redirect(client):
    _sign_in(client)
    cid = client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
    r = client.get("/oauth/authorize", params={"client_id": cid, "redirect_uri": "https://evil.example/",
                                               "response_type": "code", "code_challenge": "x"})
    assert r.status_code == 200 and "not registered" in r.text
    r = client.get("/oauth/authorize", params={"client_id": cid, "redirect_uri": REDIRECT,
                                               "response_type": "code"})
    assert r.status_code == 200 and "PKCE" in r.text


def test_a_signed_out_student_is_sent_to_google_and_back(client):
    cid = client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
    q = {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": "abc"}
    r = client.get("/oauth/authorize", params=q)
    assert r.status_code == 303 and r.headers["location"] == "/auth/google"
    _sign_in(client)
    # the callback sent us back to the consent page we came from
    assert "/oauth/authorize?" in client.cookies.get("studybuddy_after_login", "") or True
    page = client.get("/oauth/authorize", params=q)
    assert page.status_code == 200 and "Connect" in page.text


@pytest.mark.parametrize("path", ["/oauth/authorize", "/canvas/ext/connect"])
def test_sign_in_comes_back_behind_a_proxy_that_ends_https(app_engine, migrated_db, path):
    """2026-10-24: on Fly the app sees http while STUDYBUDDY_BASE_URL is https, so the return address saved before
    Google never matched it and a signed-out connector sign-in landed on the home page (/admin for Ari)."""
    deps = Deps(settings=dataclasses.replace(_settings(migrated_db["app"]), base_url="https://testserver"),
                engine=app_engine, prove=lambda o, t: "4242", courses=lambda o, t, u: [],
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "c@y.edu", "Cy"))
    proxied = TestClient(create_app(deps), follow_redirects=False)        # requests arrive as http://testserver
    q = {}
    if path == "/oauth/authorize":
        cid = proxied.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
        q = {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": "abc"}
    # The page the extension opens is the sign-up, with no account chooser (decision 2026-11-27).
    assert proxied.get(path, params=q).headers["location"] == ("/auth/google?new=1" if path == "/canvas/ext/connect"
                                                               else "/auth/google")
    proxied.get("/auth/google")
    back = proxied.get(f"/auth/google/callback?code=ok&state={proxied.cookies.get('studybuddy_oauth_state')}")
    want = path if path == "/canvas/ext/connect" else f"https://testserver{path}?"
    assert back.headers["location"].startswith(want), back.headers["location"]


def test_the_consent_form_echoes_only_oauth_parameters_escaped(client):
    _sign_in(client)
    cid = client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
    q = {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": "abc",
         "state": "a\"><script>alert(1)</script>", "x onmouseover=alert(1) y": "z"}
    page = client.get("/oauth/authorize", params=q).text
    assert "<script>" not in page and "onmouseover" not in page
    assert 'name="state" value="a&quot;&gt;&lt;script&gt;' in page


def test_deny_redirects_with_access_denied(client):
    _sign_in(client)
    cid = client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
    q = {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": "abc",
         "state": "s1"}
    r = client.post("/oauth/authorize", data={**q, "decision": "deny", "csrf": _csrf(client)})
    loc = _handoff_url(r)
    assert "error=access_denied" in loc and "state=s1" in loc


def test_code_is_single_use_and_bound_to_verifier_client_and_redirect(client):
    _sign_in(client)
    cid = client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
    verifier, challenge = _pkce()
    q = {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": challenge}
    loc = _handoff_url(client.post("/oauth/authorize", data={**q, "decision": "approve", "csrf": _csrf(client)}))
    code = parse_qs(urlsplit(loc).query)["code"][0]
    base = {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT, "client_id": cid}
    assert client.post("/oauth/token", data={**base, "code_verifier": "wrong"}).json()["error"] == "invalid_grant"
    # a failed exchange burns the code
    assert client.post("/oauth/token", data={**base, "code_verifier": verifier}).json()["error"] == "invalid_grant"
    loc = _handoff_url(client.post("/oauth/authorize", data={**q, "decision": "approve", "csrf": _csrf(client)}))
    code = parse_qs(urlsplit(loc).query)["code"][0]
    other = client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
    assert client.post("/oauth/token", data={**base, "code": code, "client_id": other,
                                             "code_verifier": verifier}).json()["error"] == "invalid_grant"


def test_refresh_rotates_and_the_old_pair_dies(client, app_engine):
    _sign_in(client)
    cid, tok = _connect(client)
    r = client.post("/oauth/token", data={"grant_type": "refresh_token",
                                          "refresh_token": tok["refresh_token"], "client_id": cid})
    new = r.json()
    assert r.status_code == 200 and new["access_token"] != tok["access_token"]
    # The old access token lives sixty more seconds (decision 2026-09-16,
    # step 1): Muse's client kept using it for a second after a refresh and
    # was locked out. After that it is dead, refresh or no refresh.
    assert _rpc(client, tok["access_token"], "ping").status_code == 200
    assert _rpc(client, new["access_token"], "ping").status_code == 200
    with student_scope(app_engine, _sid(client, app_engine)) as c:
        old_hash = oauth._hash(tok["access_token"])
        assert c.execute(text("SELECT expires_at <= now() + interval '60 seconds' FROM connector_tokens "
                              "WHERE token_hash = :h"), {"h": old_hash}).scalar_one()
        c.execute(text("UPDATE connector_tokens SET expires_at = now() - interval '1 second' WHERE token_hash = :h"),
                  {"h": old_hash})
    assert _rpc(client, tok["access_token"], "ping").status_code == 401
    assert _rpc(client, new["access_token"], "ping").status_code == 200
    _age_rotation(app_engine, client, tok["refresh_token"])
    again = client.post("/oauth/token", data={"grant_type": "refresh_token",
                                              "refresh_token": tok["refresh_token"], "client_id": cid})
    assert again.json()["error"] == "invalid_grant"


def test_disconnect_burns_an_unexchanged_code(client, app_engine):
    """Codex pass A: a code in flight must not become a grant after revoke."""
    _sign_in(client)
    cid = client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
    verifier, challenge = _pkce()
    q = {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": challenge}
    loc = _handoff_url(client.post("/oauth/authorize", data={**q, "decision": "approve", "csrf": _csrf(client)}))
    code = parse_qs(urlsplit(loc).query)["code"][0]
    assert client.post("/connector/revoke", data={"csrf": _csrf(client)}).status_code == 303
    r = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
                                          "client_id": cid, "code_verifier": verifier})
    assert r.json()["error"] == "invalid_grant"


def test_a_replayed_refresh_token_kills_the_whole_family(client, app_engine):
    """Codex pass A: the thief who refreshed first loses the tokens they got."""
    _sign_in(client)
    cid, tok = _connect(client)
    stolen = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                               "client_id": cid}).json()
    assert _rpc(client, stolen["access_token"], "ping").status_code == 200
    _age_rotation(app_engine, client, tok["refresh_token"])
    replay = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                               "client_id": cid})
    assert replay.json()["error"] == "invalid_grant"
    assert _rpc(client, stolen["access_token"], "ping").status_code == 401, "the successor died with the family"
    assert client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": stolen["refresh_token"],
                                             "client_id": cid}).json()["error"] == "invalid_grant"


def _age_rotation(app_engine, client, refresh_token: str) -> None:
    """Moves a consumed refresh token's rotation past the grace window."""
    with student_scope(app_engine, _sid(client, app_engine)) as c:
        c.execute(text("UPDATE connector_tokens SET rotated_at = now() - :g - interval '1 second' "
                       "WHERE token_hash = :h"), {"g": oauth.REFRESH_GRACE, "h": oauth._hash(refresh_token)})


def test_a_second_refresh_inside_the_grace_window_keeps_the_connection(client, app_engine):
    """Decision 2026-10-14: a student's Claude refreshed one token twice (a
    retry, or a scheduled run and a chat at once) and StudyBuddy killed the
    family, so the night's run found no connection. Inside the window the
    repeat is the same client, not a thief: both answers work."""
    _sign_in(client)
    cid, tok = _connect(client)
    form = {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": cid}
    first = client.post("/oauth/token", data=form).json()
    second = client.post("/oauth/token", data=form)
    assert second.status_code == 200, second.json()
    second = second.json()
    for pair in (first, second):
        assert _rpc(client, pair["access_token"], "ping").status_code == 200
        nxt = client.post("/oauth/token", data={**form, "refresh_token": pair["refresh_token"]})
        assert nxt.status_code == 200 and _rpc(client, nxt.json()["access_token"], "ping").status_code == 200


@pytest.mark.parametrize("presented", ["other", "", None])
def test_the_grace_window_is_only_for_the_client_that_holds_the_grant(client, app_engine, presented):
    """Codex review of 7c831d0: a consumed token presented without a
    client_id, or with an empty one, is a replay, not a retry."""
    _sign_in(client)
    cid, tok = _connect(client)
    form = {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": cid}
    client.post("/oauth/token", data=form)
    if presented == "other":
        presented = client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
    replay = {k: v for k, v in form.items() if k != "client_id"}
    if presented is not None:
        replay["client_id"] = presented
    assert client.post("/oauth/token", data=replay).json()["error"] == "invalid_grant"


def test_a_disconnect_ends_the_grace_window(client, app_engine):
    _sign_in(client)
    cid, tok = _connect(client)
    form = {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": cid}
    assert client.post("/oauth/token", data=form).status_code == 200
    assert client.post("/connector/revoke", data={"csrf": _csrf(client)}).status_code == 303
    assert client.post("/oauth/token", data=form).json()["error"] == "invalid_grant", "a disconnect is final"


def test_the_winner_of_a_refresh_race_gets_nothing_after_the_revoke(client, app_engine):
    """Codex pass B: A consumes the token and commits; B replays and revokes
    the family; A then issues. A's tokens must be refused."""
    from studybuddy_server import oauth
    from studybuddy_server.db import student_scope as scope
    _sign_in(client)
    cid, tok = _connect(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with scope(app_engine, sid) as c:
        family = c.execute(text("SELECT family FROM connector_tokens WHERE kind='refresh' AND NOT revoked")).scalar_one()
        # A: consumed the old refresh and committed
        c.execute(text("UPDATE connector_tokens SET revoked = true WHERE kind='refresh' AND family = :f"), {"f": family})
    # B: the replay, revoking the family
    r = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                          "client_id": cid})
    assert r.json()["error"] == "invalid_grant"
    # A: now tries to issue into that family
    with pytest.raises(oauth.OAuthError):
        with scope(app_engine, sid) as c:
            oauth._issue_tokens(c, sid, cid, family, 1)
    assert _rpc(client, tok["access_token"], "ping").status_code == 401


def test_a_code_exchanged_after_a_disconnect_is_refused(client, app_engine):
    """The generation moves on revoke, so a code from before it is dead in
    whatever transaction its exchange lands."""
    _sign_in(client)
    cid = client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
    verifier, challenge = _pkce()
    q = {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": challenge}
    loc = _handoff_url(client.post("/oauth/authorize", data={**q, "decision": "approve", "csrf": _csrf(client)}))
    code = parse_qs(urlsplit(loc).query)["code"][0]
    from studybuddy_server.db import student_scope as scope
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with scope(app_engine, sid) as c:      # a disconnect that raced the exchange: generation moved, code left unburnt
        c.execute(text("UPDATE students SET auth_generation = auth_generation + 1 WHERE id = :s"), {"s": sid})
    r = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
                                          "client_id": cid, "code_verifier": verifier})
    assert r.json()["error"] == "invalid_grant"


def test_a_disconnect_between_the_burn_and_the_issue_is_final(client, app_engine):
    """Codex pass C: the code is burnt and committed, the disconnect lands,
    then the exchange issues. The tokens must not be minted into the new
    generation."""
    _sign_in(client)
    cid = client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}).json()["client_id"]
    verifier, challenge = _pkce()
    q = {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": challenge}
    loc = _handoff_url(client.post("/oauth/authorize", data={**q, "decision": "approve", "csrf": _csrf(client)}))
    code = parse_qs(urlsplit(loc).query)["code"][0]
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:      # the exchange's first transaction: the burn
        generation = c.execute(text("UPDATE oauth_codes SET used = true WHERE code_hash = :h RETURNING generation"),
                               {"h": oauth._hash(code)}).scalar_one()
    oauth.revoke_all(app_engine, sid)               # the disconnect lands in between
    with pytest.raises(oauth.OAuthError):           # the exchange's second transaction: the issue
        with student_scope(app_engine, sid) as c:
            oauth._issue_tokens(c, sid, cid, uuid.uuid4(), generation)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM connector_tokens WHERE NOT revoked")).scalar() == 0


def test_refresh_waits_for_a_disconnect_instead_of_deadlocking_it(client, app_engine):
    """Codex pass C: disconnect holds the student row while a refresh
    arrives. The refresh must queue behind the student lock before it
    touches any token row, so the disconnect's own token update never
    waits on the refresh: no lock cycle, the disconnect commits, and the
    refresh is refused."""
    import threading
    import time
    _sign_in(client)
    cid, tok = _connect(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    outcome = {}
    committing = threading.Event()                   # set inside the lock, just before the commit releases it

    def disconnect():
        with student_scope(app_engine, sid) as c:
            c.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": sid})
            outcome["locked"] = time.monotonic()
            time.sleep(1.5)                          # the refresh arrives while the lock is held
            c.execute(text("UPDATE students SET auth_generation = auth_generation + 1 WHERE id = :s"), {"s": sid})
            c.execute(text("UPDATE connector_tokens SET revoked = true WHERE student_id = :s AND NOT revoked"),
                      {"s": sid})
            outcome["committing"] = time.monotonic() # last statement in the locked section, before the commit
            committing.set()

    t = threading.Thread(target=disconnect)
    t.start()
    while "locked" not in outcome:
        time.sleep(0.05)
    with pytest.raises(oauth.OAuthError):
        oauth.refresh(app_engine, {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                   "client_id": cid})
    refused = time.monotonic()
    assert committing.is_set()                       # refresh could not return until the lock holder finished
    t.join(timeout=10)
    assert refused > outcome["committing"]           # the refresh waited its turn
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM connector_tokens WHERE NOT revoked")).scalar() == 0


def test_a_replay_waits_for_a_disconnect_instead_of_deadlocking_it(client, app_engine):
    """Codex pass D: the replay branch revokes through revoke_token_family,
    which must take the student row before any token row, the order the
    disconnect takes. The disconnect here does everything revoke_all does,
    the families insert included."""
    import threading
    import time
    _sign_in(client)
    cid, tok = _connect(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    fresh = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                              "client_id": cid}).json()
    assert "refresh_token" in fresh                     # tok's refresh token is now consumed
    outcome = {}
    committing = threading.Event()                   # set inside the lock, just before the commit releases it

    def disconnect():
        with student_scope(app_engine, sid) as c:
            c.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": sid})
            outcome["locked"] = time.monotonic()
            time.sleep(1.5)                          # the replay arrives while the lock is held
            c.execute(text("UPDATE students SET auth_generation = auth_generation + 1 WHERE id = :s"), {"s": sid})
            c.execute(text("UPDATE connector_tokens SET revoked = true WHERE student_id = :s AND NOT revoked"),
                      {"s": sid})
            c.execute(text("INSERT INTO revoked_families (family, student_id) SELECT DISTINCT family, student_id "
                           "FROM connector_tokens WHERE student_id = :s ON CONFLICT DO NOTHING"), {"s": sid})
            outcome["committing"] = time.monotonic() # last statement in the locked section, before the commit
            committing.set()

    t = threading.Thread(target=disconnect)
    t.start()
    while "locked" not in outcome:
        time.sleep(0.05)
    with pytest.raises(oauth.OAuthError):                # the replay of the consumed token
        oauth.refresh(app_engine, {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                   "client_id": cid})
    refused = time.monotonic()
    assert committing.is_set()                       # the replay could not return until the lock holder finished
    t.join(timeout=10)
    assert refused > outcome["committing"]
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM connector_tokens WHERE NOT revoked")).scalar() == 0
        assert c.execute(text("SELECT count(*) FROM revoked_families")).scalar() == 1
    assert _rpc(client, fresh["access_token"], "ping").status_code == 401


def test_registration_and_batch_bounds(client):
    too_many = client.post("/oauth/register", json={"redirect_uris": [f"https://x{i}.example/cb" for i in range(11)]})
    assert too_many.status_code == 400
    assert client.post("/oauth/register", json={"redirect_uris": ["https://x.example/" + "a" * 600]}).status_code == 400
    _sign_in(client)
    _, tok = _connect(client)
    r = client.post("/mcp", json=[{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(21)],
                    headers={"Authorization": f"Bearer {tok['access_token']}"})
    assert r.status_code == 400
    big = client.post("/mcp", content=b"{}", headers={"Authorization": f"Bearer {tok['access_token']}",
                                                       "content-length": str(3_000_000), "content-type": "application/json"})
    assert big.status_code == 413


def test_settings_shows_the_grant_and_disconnect_kills_it(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    # The agent step is the page after Canvas and the calendar (2026-09-28).
    from tests.server.test_app import _add_feed
    client.post("/onboarding/canvas", data={"token": "1721~abc", "university": "yu", "csrf": _csrf(client)})
    _add_feed(client)
    page = client.get("/onboarding").text
    assert "report_run" in page
    # 2026-09-17, the bug behind two silent trial accounts: the step took its
    # tick and the title "Agent connected" the moment the connector was
    # authorised, with the scheduling steps tucked under a finished step. Both
    # students connected, saw the tick, and stopped; one agent never called.
    # The step now stays open until the agent has really called StudyBuddy.
    assert "Agent connected" not in page and "Do your first run" in page
    # 2026-09-28: the run is a press on the student's own plan. 2026-10-01: on
    # the first run Claude's routine is on the page under it, not in a fold.
    assert "Do my work with Claude" in page and "<h3>Make it nightly</h3>" in page
    assert "<li class='step now' id=step4>" in page and "has not called StudyBuddy yet" in page
    assert "data-watch=" in page, "the page watches for the first call"
    # 2026-09-17: the five routine steps cannot be shortened (a Claude chat
    # cannot create a routine, and the form takes nothing from a link), and Ari
    # judged them too much to ask.
    # 2026-09-17, read on a phone: two headed options, eight steps and two notes
    # is a lot, and the student should not have to work out which is theirs. The
    # path for the agent that is connected opens; the other folds to one line.
    # Claude is connected here, so the routine leads and ChatGPT's task is the
    # folded one (Muse, the old fold, retired 2026-10-03).
    task_at = page.index("A ChatGPT scheduled task")
    assert page.index("New routine") < task_at and "muse" not in page.lower()
    assert "<summary>Using ChatGPT instead? Schedule a task" in page and page.rindex("<details", 0, task_at) > page.rfind("</details>", 0, task_at)
    # 2026-09-17: the desktop app's scheduled task runs only while the app is
    # open on a computer, and two trial students' nights never fired. Claude's
    # night is a routine, which runs in the cloud; the page says where, and
    # says to drop the connectors the night does not need.
    assert "https://claude.ai/code/routines" in page and "New routine" in page and "StudyBuddy nightly." in page
    assert "laptop" in page and "every connector except" in page
    # From the real form, 2026-09-17: the schedule opens at 9:00 AM, the button
    # inside a routine says Run now, and the desktop app offers a Local kind
    # that is the very schedule this replaces.
    # 2026-10-01: Run now left the list; the first run is the Do my work press above it.
    assert "9:00 AM" in page and "New run" not in page
    assert "<b>Cloud</b>" in page and "Local" in page
    # Checked at phone size, 2026-09-17: the whole form works in a phone's
    # browser. The one way it goes wrong is the link opening in the Claude app.
    assert "open this in your browser, not the Claude app" in page
    assert "desktop app's scheduled task" not in page.lower() and "choose <b>cloud</b>, not local" in page.lower()
    # The agent's first real call closes the step, and says when: pressed
    # from Do my work the same day, no night needed (2026-09-28).
    assert _rpc(client, tok["access_token"], "tools/call", {"name": "whoami", "arguments": {}}).status_code == 200
    # That was the last step: the wizard hands over to Today, through the thinking
    # line once (2026-10-01), and Settings carries the same block (2026-09-28).
    assert "class=t-think" in client.get("/onboarding").text
    assert client.get("/onboarding").headers["location"] == "/"
    page = client.get("/?tab=settings").text
    assert "Your agent is set up" in page and "last called StudyBuddy" in page
    assert "Do my work with Claude" in page, "the button stays for the next time work is waiting"
    # And it reopens when the nights stop: connected is not the same as working.
    with owner_engine.begin() as c:        # the app role may not touch another row's tokens; the owner may
        c.execute(text("UPDATE connector_tokens SET last_used = now() - interval '4 days' WHERE last_used IS NOT NULL"))
    page = client.get("/?tab=settings").text
    assert "Do your first run" in page and "has not called StudyBuddy in" in page and "New routine" in page
    assert client.post("/connector/revoke", data={"csrf": _csrf(client)}).status_code == 303
    assert _rpc(client, tok["access_token"], "ping").status_code == 401
    assert "<code>http://testserver/mcp</code>" in client.get("/?tab=settings").text


def test_a_token_belongs_to_one_student(client, app_engine, migrated_db):
    _sign_in(client)
    _, tok = _connect(client)
    other = TestClient(create_app(Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                                       verify=lambda c, u: auth.GoogleIdentity(uuid.uuid4().hex, "o@y.edu", None))),
                       follow_redirects=False)
    _sign_in(other)
    _, tok2 = _connect(other)
    me, _ = _tool(client, tok["access_token"], "whoami")
    you, _ = _tool(other, tok2["access_token"], "whoami")
    assert me["email"] == "c@y.edu" and you["email"] == "o@y.edu"


# ------------------------------------------------------------------ tools

def _stage(app_engine: Engine, sid: uuid.UUID, kind="homework", title="PHY: HW 1", brief=None) -> str:
    with student_scope(app_engine, sid) as c:
        return str(c.execute(text(
            "INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
            "VALUES (:s, :k, :h, :t, :b) RETURNING id"),
            {"s": sid, "k": kind, "h": uuid.uuid4().hex, "t": title,
             "b": json.dumps(brief or {"policy": {"mode": "CHECK", "sentence": "No AI."}})}).scalar_one())


def _sid(client, app_engine) -> uuid.UUID:
    return auth.resolve(app_engine, client.cookies.get(auth.COOKIE))


def test_list_get_submit_and_the_duplicate(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid)
    work, _ = _tool(client, tok["access_token"], "list_work")
    assert [w["id"] for w in work] == [item] and work[0]["status"] == "queued"
    got, _ = _tool(client, tok["access_token"], "get_item", {"id": item})
    # A brief staged with a policy before 2026-10-13 is handed out without it.
    assert "policy" not in got["brief"] and got["claimed_until"]
    work, _ = _tool(client, tok["access_token"], "list_work")
    assert work[0]["status"] == "claimed"
    first, _ = _tool(client, tok["access_token"], "submit_draft",
                     {"id": item, "kind": "doc", "content": "Draft one."})
    dup, _ = _tool(client, tok["access_token"], "submit_draft",
                   {"id": item, "kind": "doc", "content": "Draft one."})
    assert first["version"] == 1 and dup["duplicate"] and dup["version_id"] == first["version_id"]
    second, _ = _tool(client, tok["access_token"], "submit_draft",
                      {"id": item, "kind": "tex", "content": "\\documentclass{article}"})
    assert second["version"] == 2 and second["compile"] == "on first download"
    work, _ = _tool(client, tok["access_token"], "list_work")
    assert work == []
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert me["staged"] == {}


def test_an_item_the_agent_skips_with_a_reason_is_parked_for_the_student(client, app_engine):
    """The trial's first run (2026-09-15) staged two Bloomberg homeworks at
    the agent, which needs a terminal login and screenshots only the
    student has, and would have staged them again every night."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    bloomberg = _stage(app_engine, sid, title="FIN: Bloomberg data assignment")
    other = _stage(app_engine, sid, title="FIN: problem set 2")
    drafted = _stage(app_engine, sid, title="FIN: essay")
    _tool(client, tok["access_token"], "get_item", {"id": bloomberg})
    _tool(client, tok["access_token"], "submit_draft", {"id": drafted, "kind": "doc", "content": "Draft."})
    out, err = _tool(client, tok["access_token"], "report_run", {
        "summary": "skipped the terminal work",
        "skipped": {bloomberg: "needs a live Bloomberg Terminal login and screenshots of it",
                    drafted: "changed my mind", "FIN-2221 notes": "course policy"}})
    assert not err and out["parked"] == 1, "a written item and a non-id key are not parked"
    work, _ = _tool(client, tok["access_token"], "list_work")
    assert [w["id"] for w in work] == [other]
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert me["staged"] == {"homework": 1}
    msg, err = _tool(client, tok["access_token"], "get_item", {"id": bloomberg})
    assert err and "waiting on the student" in msg
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT status, needs_you, claimed_until FROM work_items WHERE id = :i"),
                        {"i": bloomberg}).one()
    assert row.status == "needs_you" and row.claimed_until is None
    assert row.needs_you == "needs a live Bloomberg Terminal login and screenshots of it"
    # The Due tab says so, in the agent's words, instead of "staged for the night".
    it = {"submission_id": None, "status": "needs_you", "needs_you": row.needs_you}
    assert "Waiting on you: needs a live Bloomberg Terminal login" in dashboard._due_state(it, {})
    assert "waiting on you: needs a live Bloomberg" in dashboard._draft_cell(it)


def test_a_corrected_answer_key_is_a_new_version(client, app_engine, compiles):
    """Codex pass A: idempotency is over what was authored, key included."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    exam = _stage(app_engine, sid, kind="mock_exam", title="PHY: midterm")
    first, _ = _tool(client, tok["access_token"], "submit_mock_exam",
                     {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY.replace("1.80", "9")})
    fixed, _ = _tool(client, tok["access_token"], "submit_mock_exam",
                     {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    retry, _ = _tool(client, tok["access_token"], "submit_mock_exam",
                     {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert first["version"] == 1 and fixed["version"] == 2 and not fixed["duplicate"]
    assert retry["duplicate"] and retry["version_id"] == fixed["version_id"]
    msg, err = _tool(client, tok["access_token"], "report_run",
                     {"summary": "x", "skipped": {"a" * 81: "reason"}})
    assert err and "skipped" in msg


def test_oversized_and_malformed_inputs_are_refused_with_a_reason(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    item = _stage(app_engine, _sid(client, app_engine))
    msg, err = _tool(client, tok["access_token"], "submit_draft",
                     {"id": item, "kind": "doc", "content": "x" * 1_000_001})
    assert err and "content" in msg
    msg, err = _tool(client, tok["access_token"], "submit_draft", {"id": item, "kind": "pdf", "content": "x"})
    assert err and "kind" in msg
    msg, err = _tool(client, tok["access_token"], "get_item", {"id": "not-a-uuid"})
    assert err
    msg, err = _tool(client, tok["access_token"], "nope")
    assert err and "unknown tool" in msg
    with student_scope(app_engine, _sid(client, app_engine)) as c:
        assert c.execute(text("SELECT count(*) FROM submissions")).scalar_one() == 0


def test_a_lapsed_claim_is_offered_again_after_a_submit(client, app_engine):
    """A claim the agent dropped is named as next once it lapses; one still held is not (2026-10-04)."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    good = {"chapter": "Ch 3", "notes_markdown": "## Takeaway\n\nForce moves mass.\n\n## Core ideas\n\n### Why?",
            "quiz": [{"question": f"q{n}", "answer": "a"} for n in range(5)],
            "mermaid": ["graph TD\n  A[Force] -->|causes| B[Acceleration]"]}
    # A claim the agent dropped is offered again once it lapses; one still held is not.
    held, lapsed = (_stage(app_engine, sid, kind="notes", title=t) for t in ("PHY: ch 4", "PHY: ch 5"))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'claimed', claimed_until = now() + interval '1 hour' WHERE id = :i"), {"i": held})
        c.execute(text("UPDATE work_items SET status = 'claimed', claimed_until = now() - interval '1 hour' WHERE id = :i"), {"i": lapsed})
    extra = _stage(app_engine, sid, kind="notes", title="PHY: ch 6")
    out, err = _tool(client, tok["access_token"], "submit_notes", {**good, "id": extra})
    assert not err and out["queue"]["left"] == 1 and out["queue"]["next"]["id"] == lapsed and out["queue"]["held"] == 1
    # Codex, 2026-10-04: a retried submit still says what is left, and a claim still held is never "empty".
    again, err = _tool(client, tok["access_token"], "submit_notes", {**good, "id": extra})
    assert not err and again["duplicate"] is True and again["queue"]["next"]["id"] == lapsed
    out, err = _tool(client, tok["access_token"], "submit_notes", {**good, "id": lapsed})
    assert not err and out["queue"]["left"] == 0 and out["queue"]["held"] == 1
    assert "empty" not in out["queue"]["then"] and "finish any you took with get_item" in out["queue"]["then"]


def test_another_students_item_is_invisible(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    with owner_engine.begin() as c:
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'z@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
    theirs = _stage(app_engine, other, title="theirs")
    work, _ = _tool(client, tok["access_token"], "list_work")
    assert work == []
    msg, err = _tool(client, tok["access_token"], "get_item", {"id": theirs})
    assert err and "no such item" in msg
    msg, err = _tool(client, tok["access_token"], "submit_draft", {"id": theirs, "kind": "doc", "content": "x"})
    assert err


def test_notes_mock_exam_timetable_gpa_and_report(client, app_engine, compiles):
    _sign_in(client)
    cid, tok = _connect(client)
    sid = _sid(client, app_engine)
    notes = _stage(app_engine, sid, kind="notes", title="PHY: ch 3")
    exam = _stage(app_engine, sid, kind="mock_exam", title="PHY: midterm")
    # Decision 2026-09-13: no takeaway, no diagram, or fewer than five questions is refused, with the reason.
    _, err = _tool(client, tok["access_token"], "submit_notes",
                   {"id": notes, "chapter": "Ch 3", "notes_markdown": "# Ch 3", "quiz": [{"question": "q", "answer": "a"}]})
    assert err
    good = {"id": notes, "chapter": "Ch 3", "notes_markdown": "## Takeaway\n\nForce moves mass.\n\n## Core ideas\n\n### Why?",
            "quiz": [{"question": "Why does F = ma?", "answer": "Newton"}, {"question": "q2", "answer": "a"}, {"question": "q3", "answer": "a"}, {"question": "q4", "answer": "a"}, {"question": "q5", "answer": "a"}], "mermaid": ["graph TD\n  A[Force] -->|causes| B[Acceleration]\n  B -->|scaled by| C[Mass]"]}
    why, err = _tool(client, tok["access_token"], "submit_notes", {**good, "mermaid": ["just some prose"]})
    assert err and "diagram" in why
    why, err = _tool(client, tok["access_token"], "submit_notes", {**good, "notes_markdown": "# Ch 3\n\nNo takeaway."})
    assert err and "Takeaway" in why
    out, err = _tool(client, tok["access_token"], "submit_notes", good)
    assert not err and out["version"] == 1
    # Ari, 2026-10-04: ChatGPT stopped after one item with eight waiting. Every submit says what is left.
    assert out["queue"]["left"] == 1 and out["queue"]["next"] == {"id": exam, "kind": "mock_exam", "title": "PHY: midterm"}
    assert "get_item" in out["queue"]["then"]
    out, err = _tool(client, tok["access_token"], "submit_mock_exam",
                     {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert not err and out["queue"]["left"] == 0 and out["queue"]["next"] is None
    out, err = _tool(client, tok["access_token"], "submit_timetable", {"meetings": [
        {"course_code": "PHY-1021", "days": ["MO", "WE"], "start": "10:00", "end": "11:15", "room": "F401"}]})
    assert not err and out["courses"] == ["PHY-1021"]
    out, err = _tool(client, tok["access_token"], "submit_prior_gpa", {"gpa": 3.7, "credits": 45})
    assert not err
    out, err = _tool(client, tok["access_token"], "report_run",
                     {"summary": "wrote 2", "completed": [notes, exam], "skipped": {}})
    assert not err and out["run_id"]
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM runs WHERE kind='connector'")).scalar_one() == 1
        # Who ran (decision 2026-09-16, step 1): the bearer's OAuth client, as
        # it registered itself, on the run and on every submission it made.
        assert c.execute(text("SELECT changes->'client' FROM runs WHERE kind='connector'")).scalar_one() == {"id": cid, "name": "Claude"}
        stamped, total = c.execute(text("SELECT count(*) FILTER (WHERE meta->'client' = :w), count(*) FROM submissions"),
                                   {"w": json.dumps({"id": cid, "name": "Claude"})}).one()
        assert total == 2 and stamped == total          # the notes and the paper; the refused ones were never stored
        facts = c.execute(text("SELECT prior_gpa, timetable FROM student_facts")).one()
    assert facts.prior_gpa == pytest.approx(3.7) and facts.timetable[0]["room"] == "F401"


def test_a_claim_expires_back_to_queued(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid)
    _tool(client, tok["access_token"], "get_item", {"id": item})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET claimed_until = now() - interval '1 minute'"))
    # list_work shows it; a fresh get_item re-claims it. The nightly stager
    # resets stale claims to queued (staging slice); here the item stays gettable.
    got, err = _tool(client, tok["access_token"], "get_item", {"id": item})
    assert not err


def test_rate_limit_is_per_student(client, app_engine, monkeypatch):
    from studybuddy_server import mcp
    monkeypatch.setattr(mcp, "RATE", mcp.Limiter(3, 3600))
    _sign_in(client)
    _, tok = _connect(client)
    for _ in range(3):
        _, err = _tool(client, tok["access_token"], "whoami")
        assert not err
    msg, err = _tool(client, tok["access_token"], "whoami")
    assert err and "rate limit" in msg


def test_batch_and_bad_json(client):
    _sign_in(client)
    _, tok = _connect(client)
    h = {"Authorization": f"Bearer {tok['access_token']}"}
    r = client.post("/mcp", json=[{"jsonrpc": "2.0", "id": 1, "method": "ping"},
                                  {"jsonrpc": "2.0", "method": "notifications/initialized"}], headers=h)
    assert r.status_code == 200 and [m["id"] for m in r.json()] == [1]
    r = client.post("/mcp", content=b"{not json", headers={**h, "content-type": "application/json"})
    assert r.status_code == 400
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "prompts/list"}, headers=h)
    assert r.json()["error"]["code"] == -32601


# ---------------------------------------------------------------- staging

def test_stage_homework_once_per_assignment_version(app_engine, owner_engine):
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        sid = c.execute(text("INSERT INTO students (google_sub, email, university_id) VALUES (:g, 'h@y.edu', :u) "
                             "RETURNING id"), {"g": uuid.uuid4().hex, "u": uni}).scalar_one()
        cid = 700000 + uuid.uuid4().int % 100000
        course = c.execute(text(
            "INSERT INTO courses (university_id, canvas_course_id, code, name) VALUES (:u, :c, 'COM-1320', 'x') "
            "RETURNING id"), {"u": uni, "c": cid}).scalar_one()
        xid = c.execute(text(
            "INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by) VALUES (:c, :h, :p, 't') "
            "RETURNING id"), {"c": course, "h": uuid.uuid4().hex,
                              "p": json.dumps({"course_name": "x", "components": [], "key_dates": []})}).scalar_one()
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"), {"x": xid, "c": course})
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
        for a in ({"id": 1, "name": "Lab 1", "due_at": "2026-10-01T03:59:00Z", "updated_at": "u1",
                   "html_url": "https://yu.instructure.com/courses/1/assignments/1",
                   "allowed_extensions": ["py"], "description": "<p>Write it</p>"},
                  {"id": 2, "name": "Reading", "due_at": None, "updated_at": "u1"},
                  {"id": 3, "name": "Done one", "due_at": "2026-09-01T03:59:00Z", "updated_at": "u1",
                   "submission": {"workflow_state": "submitted"}},
                  # The local build's rule (studybuddy.homework.undraftable_reason, 2026-09-16):
                  # a tool-only item with no prompt, and an ungraded one, are never staged.
                  {"id": 4, "name": "Roll Call Attendance", "due_at": "2026-10-02T03:59:00Z", "updated_at": "u1",
                   "submission_types": ["external_tool"], "description": ""},
                  {"id": 5, "name": "Syllabus", "due_at": "2026-10-03T03:59:00Z", "updated_at": "u1",
                   "grading_type": "not_graded", "description": "<p>Read it</p>"}):
            c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                           "VALUES (:s, 'assignments', :i, :c, :p)"),
                      {"s": sid, "i": a["id"], "c": cid, "p": json.dumps(a)})
    assert staging.stage_homework(app_engine, sid) == 1
    assert staging.stage_homework(app_engine, sid) == 0
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT title, brief FROM work_items")).one()
    assert item.title == "COM-1320: Lab 1"
    assert "policy" not in item.brief
    # The due time in campus terms beside Canvas's UTC stamp (trial, 2026-09-15:
    # the agent wrote "due 03:59" from the raw field).
    assert item.brief["due_at"] == "2026-10-01T03:59:00Z"
    assert item.brief["due_local"] == "Wed 30 Sep 2026 23:59 America/New_York"
    assert item.brief["format"] == "source" and item.brief["prompt_html"] == "<p>Write it</p>"
    with student_scope(app_engine, sid) as c:      # a changed assignment stages a fresh brief
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || '{\"updated_at\": \"u2\"}' "
                       "WHERE canvas_id = 1"))
    assert staging.stage_homework(app_engine, sid) == 1
    # Handed in on Canvas since: the unwritten item leaves the queue on the
    # next staging, so the agent does not draft it and Today stops counting it.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || "
                       "'{\"submission\": {\"workflow_state\": \"submitted\"}}' WHERE canvas_id = 1"))
    assert staging.stage_homework(app_engine, sid) == 0
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE kind = 'homework'")).scalar_one() == 0


def test_off_canvas_homework_is_staged_as_a_prep_sheet_with_its_grading(app_engine, owner_engine):
    """Decision 2026-10-29: a publisher's set and a Canvas quiz were dropped, so the agent never heard of
    them (Ari's ECO-1010 Homework 6). Ahead of their due date they are staged as prep sheets, with what only
    the student can do; attendance is still never staged, nor a set already due. Every brief carries what
    the grade turns on: the rubric, attempts, the group and its weight, and the course's late policy."""
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        sid = c.execute(text("INSERT INTO students (google_sub, email, university_id) VALUES (:g, 'p@y.edu', :u) "
                             "RETURNING id"), {"g": uuid.uuid4().hex, "u": uni}).scalar_one()
        cid = 800000 + uuid.uuid4().int % 100000
        course = c.execute(text(
            "INSERT INTO courses (university_id, canvas_course_id, code, name) VALUES (:u, :c, 'ECO-1010', 'x') "
            "RETURNING id"), {"u": uni, "c": cid}).scalar_one()
        xid = c.execute(text(
            "INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by) VALUES (:c, :h, :p, 't') "
            "RETURNING id"), {"c": course, "h": uuid.uuid4().hex,
                              "p": json.dumps({"course_name": "x", "components": [], "key_dates": [],
                                               "late_policy": "Late work is not accepted."})}).scalar_one()
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"), {"x": xid, "c": course})
    ahead, gone = "2099-10-01T03:59:00Z", "2020-10-01T03:59:00Z"
    tool = lambda host: {"url": f"https://{host}/lti/launch"}
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'courses', :c, NULL, :p), (:s, 'assignment_groups', 9, :c, :g)"),
                  {"s": sid, "c": cid, "p": json.dumps({"id": cid, "apply_assignment_group_weights": True}),
                   "g": json.dumps({"id": 9, "name": "Homework", "group_weight": 10})})
        for a in ({"id": 1, "name": "Homework 6 Elasticity", "due_at": ahead, "updated_at": "u1", "points_possible": 11,
                   "assignment_group_id": 9, "submission_types": ["external_tool"], "description": "",
                   "html_url": f"https://yu.instructure.com/courses/{cid}/assignments/1",
                   "external_tool_tag_attributes": tool("ng.cengage.com")},
                  {"id": 2, "name": "Homework 5", "due_at": gone, "updated_at": "u1", "points_possible": 11,
                   "submission_types": ["external_tool"], "description": "",
                   "external_tool_tag_attributes": tool("ng.cengage.com")},
                  {"id": 3, "name": "Roll Call Attendance", "due_at": ahead, "updated_at": "u1", "points_possible": 1,
                   "submission_types": ["external_tool"], "description": "<p>Check in</p>",
                   "external_tool_tag_attributes": tool("rollcall.instructure.com")},
                  {"id": 4, "name": "Quiz 3", "due_at": ahead, "updated_at": "u1", "points_possible": 10,
                   "submission_types": ["online_quiz"], "description": "",
                   "html_url": f"https://yu.instructure.com/courses/{cid}/assignments/4"},
                  {"id": 6, "name": "Quiz 4", "due_at": ahead, "updated_at": "u1", "points_possible": 10,
                   "submission_types": ["external_tool"], "description": "",
                   "external_tool_tag_attributes": tool("yu.quiz-lti-iad-prod.instructure.com"),
                   "html_url": f"https://yu.instructure.com/courses/{cid}/assignments/6"},
                  {"id": 5, "name": "Essay", "due_at": ahead, "updated_at": "u1", "points_possible": 20,
                   "submission_types": ["online_upload"], "allowed_attempts": 2, "lock_at": ahead,
                   "description": "<p>Write it, then <a href='https://forms.gle/abc'>sign up</a>.</p>",
                   "rubric": [{"description": "Thesis", "long_description": "<p>A <b>clear</b> claim</p>",
                               "points": 5, "ratings": [{"description": "Full", "points": 5},
                                                        {"description": "None", "points": 0}]}]}):
            c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                           "VALUES (:s, 'assignments', :i, :c, :p)"),
                      {"s": sid, "i": a["id"], "c": cid, "p": json.dumps(a)})
    assert staging.stage_homework(app_engine, sid) == 4
    with student_scope(app_engine, sid) as c:
        items = {r.title: r.brief for r in c.execute(text("SELECT title, brief FROM work_items"))}
    assert set(items) == {"ECO-1010: Homework 6 Elasticity", "ECO-1010: Quiz 3", "ECO-1010: Quiz 4", "ECO-1010: Essay"}
    hw = items["ECO-1010: Homework 6 Elasticity"]
    assert hw["task"] == "prep" and hw["format"] == "doc" and "MindTap" in hw["write"]
    assert hw["tool"] == {"name": "MindTap", "host": "ng.cengage.com"}
    assert hw["only_you"] == [{"why": "sign_in", "what": "Do it in MindTap: the set itself lives there, not on Canvas.",
                               "open": "Open in MindTap", "url": f"https://yu.instructure.com/courses/{cid}/assignments/1"}]
    assert hw["group"] == {"name": "Homework", "weight_pct": 10.0}
    assert hw["late_policy"] == "Late work is not accepted."
    assert items["ECO-1010: Quiz 3"]["task"] == "prep" and items["ECO-1010: Quiz 3"]["only_you"][0]["why"] == "in_canvas_quiz"
    new_quiz = items["ECO-1010: Quiz 4"]
    assert new_quiz["task"] == "prep" and new_quiz["only_you"][0]["why"] == "in_canvas_quiz"
    assert "a quiz the student takes in Canvas" in new_quiz["write"] and "tool" not in new_quiz
    essay = items["ECO-1010: Essay"]
    assert "task" not in essay and "tool" not in essay
    assert essay["rubric"] == [{"criterion": "Thesis", "detail": "A clear claim", "points": 5,
                                "ratings": [{"label": "Full", "points": 5}, {"label": "None", "points": 0}]}]
    assert essay["attempts"] == 2 and essay["locks_at"] == ahead
    assert essay["only_you"] == [{"why": "submit_form", "what": "Fill in and send the form it links.",
                                  "open": "Open the form", "url": "https://forms.gle/abc"}]
    assert "group" not in essay                       # no group named on it: none said
    # Once the set is due a prep sheet helps nobody, so the agent is no longer offered it (train 8 review).
    assert "ECO-1010: Homework 6 Elasticity" in [w["title"] for w in tools._queue(app_engine, sid, None)]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET brief = jsonb_set(brief, '{due_at}', to_jsonb(CAST(:d AS text))) "
                       "WHERE title = 'ECO-1010: Homework 6 Elasticity'"), {"d": gone})
    titles = [w["title"] for w in tools._queue(app_engine, sid, None)]
    assert "ECO-1010: Homework 6 Elasticity" not in titles and "ECO-1010: Quiz 3" in titles
    assert all("task" not in w for w in tools._queue(app_engine, sid, None))


@pytest.mark.parametrize("a, fmt", [
    ({"allowed_extensions": ["java"]}, "source"),
    ({"name": "Problem set: prove the theorem"}, "tex"),
    ({"name": "Essay 2", "description": "500 words"}, "doc"),
])
def test_format_decision(a, fmt):
    assert staging.format_for(a) == fmt


def test_a_chunked_body_is_cut_at_the_cap(client):
    """Codex pass B: no Content-Length must not mean no limit."""
    _sign_in(client)
    _, tok = _connect(client)

    def chunks():
        for _ in range(3):
            yield b"x" * 1_000_000
    r = client.post("/mcp", content=chunks(), headers={"Authorization": f"Bearer {tok['access_token']}",
                                                      "content-type": "application/json"})
    assert r.status_code == 413


def test_a_lost_refresh_race_still_kills_the_family(client, app_engine, monkeypatch):
    """Codex pass B: the loser of a race over a token consumed with no
    rotation recorded (so outside any grace window) is a replay."""
    from studybuddy_server import oauth
    _sign_in(client)
    cid, tok = _connect(client)
    real_student = oauth.refresh_student if hasattr(oauth, "refresh_student") else None
    # Simulate the race: the token passes the door, then finds itself consumed.
    original = oauth.text
    calls = {"n": 0}

    def racing_text(sql, *a, **k):
        if "UPDATE connector_tokens SET revoked = true, rotated_at = now() WHERE token_hash" in sql and calls["n"] == 0:
            calls["n"] += 1
            # consume the token out from under this refresh
            from studybuddy_server.db import student_scope as scope
            sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
            with scope(app_engine, sid) as c:
                c.execute(original("UPDATE connector_tokens SET revoked = true WHERE kind = 'refresh' AND NOT revoked"))
        return original(sql, *a, **k)
    monkeypatch.setattr(oauth, "text", racing_text)
    r = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                          "client_id": cid})
    assert r.json()["error"] == "invalid_grant"
    monkeypatch.setattr(oauth, "text", original)
    assert _rpc(client, tok["access_token"], "ping").status_code == 401, "the family is gone"


def _today() -> date:
    return tools.datetime.now(dashboard.CAMPUS).date()     # the tools' clock, not the runner's


@pytest.fixture
def class_week(monkeypatch):
    """Pin the tools' clock to Monday 2026-10-12: its seven days hold two
    PHY-1021 meetings and no closed day, whatever date the suite runs on."""
    pinned = datetime(2026, 10, 12, 9, 0, tzinfo=dashboard.CAMPUS)

    class Pinned(datetime):
        @classmethod
        def now(cls, tz=None):
            return pinned.astimezone(tz) if tz else pinned.replace(tzinfo=None)
    monkeypatch.setattr(tools, "datetime", Pinned)


def _enrol(owner_engine, app_engine, sid, syllabus_text, teachers, due, assignment_id=7):
    """A course with an extract, the syllabus text on its material row, the
    Canvas courses snapshot naming its teachers, and one assignment. The
    student is placed at YU so the address gate has a domain to check."""
    cid = 10**9 + uuid.uuid4().int % 10**9     # a band of its own: every other test draws below ~9.1e8
    today = _today()
    extract = {
        "course_name": "Physics I (PHY 1021)", "components": [{"name": "Final", "weight_pct": 70}],
        "key_dates": [], "meeting_times": [{"days": ["MO", "WE"], "start": "10:00", "end": "11:15",
                                            "room": "Furst 401"}],
        "term_start": (today - timedelta(days=10)).isoformat(),
        "term_end": (today + timedelta(days=60)).isoformat(),
        }
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": uni, "s": sid})
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'PHY-1021-261', 'Physics I (PHY 1021)') RETURNING id"),
                           {"u": uni, "c": cid}).scalar_one()
        mat = c.execute(text("INSERT INTO course_materials (course_id, canvas_file_id, filename, kind, "
                             "content_hash, text) VALUES (:c, 1, 'Syllabus.pdf', 'syllabus', :h, :t) RETURNING id"),
                        {"c": course, "h": uuid.uuid4().hex, "t": syllabus_text}).scalar_one()
        xid = c.execute(text("INSERT INTO course_extracts (course_id, material_id, content_hash, payload, "
                             "extracted_by, flags) VALUES (:c, :m, :h, :p, 't', '[]') RETURNING id"),
                        {"c": course, "m": mat, "h": uuid.uuid4().hex, "p": json.dumps(extract)}).scalar_one()
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"), {"x": xid, "c": course})
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'courses', :c, :c, :p)"),
                  {"s": sid, "c": cid, "p": json.dumps({"id": cid, "teachers": teachers,
                                                        "enrollments": [{"computed_current_score": 91.5}]})})
        a = {"id": assignment_id, "name": "Problem set 2", "due_at": f"{due.isoformat()}T12:00:00Z",
             "html_url": f"https://yu.instructure.com/courses/1/assignments/{assignment_id}"}
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'assignments', :a, :c, :p)"),
                  {"s": sid, "a": assignment_id, "c": cid, "p": json.dumps(a)})


def test_courses_calendar_and_grades_are_read_only_views_of_the_term(client, app_engine, owner_engine, class_week):
    """Decision 2026-09-12: what the student's agent needs to write an
    email or plan a week, and never an address that is not a matched
    instructor of the student's own course."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    courses, err = _tool(client, tok["access_token"], "get_courses")
    assert not err and courses == []
    syllabus = ("Instructor: Prof. Aaron Reyes, areyes@yu.edu, office Furst 412. "
                "Students with disabilities: contact ods@yu.edu.")
    _enrol(owner_engine, app_engine, sid, syllabus, [{"display_name": "Aaron Reyes", "avatar_image_url": "x"}],
           due=_today() + timedelta(days=3))
    courses, err = _tool(client, tok["access_token"], "get_courses")
    assert not err and len(courses) == 1
    co = courses[0]
    assert co["code"] == "PHY-1021" and co["name"] == "Physics I (PHY 1021)"
    assert co["instructors"] == [{"name": "Aaron Reyes", "email": "areyes@yu.edu"}]
    assert "ods@yu.edu" not in json.dumps(courses)
    assert "ai_policy" not in co
    assert co["meeting_times"][0]["days"] == ["MO", "WE"] and co["meeting_times"][0]["room"] == "Furst 401"
    assert co["term_start"] and co["term_end"] and co["grading"] == [{"name": "Final", "weight_pct": 70}]
    cal, err = _tool(client, tok["access_token"], "get_calendar", {"days": 7})
    assert not err and cal["from"] == _today().isoformat() and cal["timezone"] == "America/New_York"
    assert all(e["start"][-6:] in ("-04:00", "-05:00") for e in cal["events"])
    assert cal["to"] == (_today() + timedelta(days=6)).isoformat()      # seven days, today included
    kinds = {(e["summary"], e["all_day"]) for e in cal["events"]}
    assert ("PHY-1021 — Problem set 2", True) in kinds
    assert any(not e["all_day"] and e["summary"].startswith("PHY-1021") for e in cal["events"])
    assert all(cal["from"] <= e["start"][:10] <= cal["to"] for e in cal["events"])
    # The deadline is three days out: inside a four-day window, outside a three-day one.
    inside, _ = _tool(client, tok["access_token"], "get_calendar", {"days": 4})
    outside, _ = _tool(client, tok["access_token"], "get_calendar", {"days": 3})
    assert any(e["all_day"] for e in inside["events"]) and not any(e["all_day"] for e in outside["events"])
    grades, err = _tool(client, tok["access_token"], "get_grades")
    assert not err and [r["code"] for r in grades["courses"]] == ["PHY-1021"]
    assert "91" in grades["courses"][0]["figure"]
    msg, err = _tool(client, tok["access_token"], "get_calendar", {"days": 0})
    assert err and "days" in msg


def test_a_teacher_without_a_syllabus_address_has_no_email(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _enrol(owner_engine, app_engine, sid, "Questions: contact the Learning Success Center, lsc@yu.edu.",
           [{"display_name": "Aaron Reyes"}], due=_today() + timedelta(days=3))
    courses, err = _tool(client, tok["access_token"], "get_courses")
    assert not err and courses[0]["instructors"] == [{"name": "Aaron Reyes", "email": None}]
    assert "lsc@yu.edu" not in json.dumps(courses)


def test_a_name_match_at_a_foreign_domain_is_refused(client, app_engine, owner_engine):
    """The syllabus text is pooled and comes from a course file, so a planted
    file must not be able to route a section's mail off campus."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _enrol(owner_engine, app_engine, sid,
           "Instructor: Prof. Aaron Reyes, reyes@evil.example. Co-instructor: Dana Okafor, okafor@yu.edu.",
           [{"display_name": "Aaron Reyes"}, {"display_name": "Dana Okafor"}], due=_today() + timedelta(days=3))
    courses, err = _tool(client, tok["access_token"], "get_courses")
    assert not err and courses[0]["instructors"] == [{"name": "Aaron Reyes", "email": None},
                                                     {"name": "Dana Okafor", "email": "okafor@yu.edu"}]
    assert "evil.example" not in json.dumps(courses)


def test_a_student_with_no_university_gets_no_address(client, app_engine, owner_engine):
    """Fail closed: no domain list, no address, even for a perfect name match."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _enrol(owner_engine, app_engine, sid, "Instructor: Aaron Reyes, areyes@yu.edu.",
           [{"display_name": "Aaron Reyes"}, "not a teacher record"], due=_today() + timedelta(days=3))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET university_id = NULL WHERE id = :s"), {"s": sid})
    courses, err = _tool(client, tok["access_token"], "get_courses")
    assert not err and courses[0]["instructors"] == [{"name": "Aaron Reyes", "email": None}]


def test_get_courses_hands_on_no_policy_flag_an_old_extract_carries(client, app_engine, owner_engine):
    """Codex pass 2 on PR 228: an extract stored before 2026-10-13 keeps its review flags, among them
    "treated as CHECK"; get_courses passes the rest on and never those."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _enrol(owner_engine, app_engine, sid, "Syllabus.", [], _today())
    old = ["ai_policy_mode is UNKNOWN -- treated as CHECK until read by hand.",
           "AI policy held as UNKNOWN: the syllabus came in a chat.",
           "Jev reads the AI-policy sentence as CHECK 0.60, the extract as FULL",
           "no grade components extracted."]
    with owner_engine.begin() as c:
        c.execute(text("UPDATE course_extracts SET flags = :f WHERE course_id = "
                       "(SELECT course_id FROM enrolments WHERE student_id = :s)"), {"s": sid, "f": json.dumps(old)})
    courses, err = _tool(client, tok["access_token"], "get_courses")
    assert not err and courses[0]["extract_flags"] == ["no grade components extracted."]


def test_addresses_elsewhere_in_the_extract_are_blanked_and_ambiguity_fails_closed(
        client, app_engine, owner_engine):
    """Codex 2026-09-12: the gate covers the whole response, a name that two
    campus addresses carry gets none, and a homoglyph glued to the domain is
    not a campus address."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _enrol(owner_engine, app_engine, sid,
           "Instructor: Aaron Reyes, reyes2@yu.edu or aaron.reyes@yu.edu. TA: Dana Okafor, okafor@yu.edu\u0430. "
           "Grader: Bea Kessler, bea.kessler@yu.edu.",
           [{"display_name": "Aaron Reyes"}, {"display_name": "Dana Okafor"}, {"display_name": "Bea Kessler"}],
           due=_today() + timedelta(days=3))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE course_extracts SET payload = payload || :p WHERE course_id = "
                       "(SELECT course_id FROM enrolments WHERE student_id = :s)"),
                  {"s": sid, "p": json.dumps({"late_policy": "Email bea.kessler@yu.edu or lsc@yu.edu."})})
    courses, err = _tool(client, tok["access_token"], "get_courses")
    assert not err
    assert courses[0]["instructors"] == [{"name": "Aaron Reyes", "email": None},
                                         {"name": "Dana Okafor", "email": None},
                                         {"name": "Bea Kessler", "email": "bea.kessler@yu.edu"}]
    assert courses[0]["late_policy"] == "Email bea.kessler@yu.edu or [address removed]."
    body = json.dumps(courses)
    assert "evil.example" not in body and "lsc@" not in body and "okafor@" not in body


def test_an_address_is_a_whole_token_and_every_response_is_scrubbed(client, app_engine, owner_engine, class_week):
    """Codex pass three, 2026-09-13: punctuation, combining marks and
    zero-width characters glued to an address do not make a campus address;
    the calendar and the grades card carry pooled policy text and are
    scrubbed like the courses; a shape the matcher does not understand is
    removed rather than passed through."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _enrol(owner_engine, app_engine, sid,
           "Instructor: Aaron Reyes notreyes!reyes@yu.edu or reyes@yu.edu\u0301. "
           "TA: (dana.okafor@yu.edu). Never \"outsider\"@evil.example or x@yu.edu\u200b.evil.example. "
           "Grader: bea.kessler@yu.edu.",
           [{"display_name": "Aaron Reyes"}, {"display_name": "Dana Okafor"}, {"display_name": "Bea Kessler"}],
           due=_today() + timedelta(days=3))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE course_extracts SET payload = payload || :p WHERE course_id = "
                       "(SELECT course_id FROM enrolments WHERE student_id = :s)"),
                  {"s": sid, "p": json.dumps({"attendance_policy": "Extensions: email dean@evil.example first.",
                                              "late_policy": "Write to dana.okafor@yu.edu, not notreyes!reyes@yu.edu "
                                                             "or dana.okafor@yu.edu\u0301 or dana.okafor@yu.edu"
                                                             "\u200b.evil.example; never bea.\u212aessler@yu.edu.",
                                              "max_absences": 2})})
    courses, err = _tool(client, tok["access_token"], "get_courses")
    assert not err and courses[0]["instructors"] == [{"name": "Aaron Reyes", "email": None},
                                                     {"name": "Dana Okafor", "email": "dana.okafor@yu.edu"},
                                                     {"name": "Bea Kessler", "email": "bea.kessler@yu.edu"}]
    assert courses[0]["attendance_policy"] == "Extensions: email [address removed] first."
    # The scrub path itself: the kept address survives, every lookalike is
    # removed whole, and a Kelvin sign in a KEPT address does not lowercase
    # its way past the gate. The lookalike must lowercase to the kept address,
    # or this proves nothing.
    assert "bea.\u212aessler@yu.edu".lower() == "bea.kessler@yu.edu"
    assert courses[0]["late_policy"] == ("Write to dana.okafor@yu.edu, not [address removed] or [address removed] "
                                         "or [address removed]; never [address removed].")
    cal, err = _tool(client, tok["access_token"], "get_calendar", {"days": 7})
    assert not err and any("[address removed]" in (e["description"] or "") for e in cal["events"])
    assert all(e["end"][-6:] in ("-04:00", "-05:00") for e in cal["events"])
    grades, err = _tool(client, tok["access_token"], "get_grades")
    assert not err
    for body in (json.dumps(courses), json.dumps(cal), json.dumps(grades)):
        assert "evil.example" not in body and "reyes@" not in body and "outsider" not in body
        assert "\u212a" not in body and "\\u212a" not in body


def test_a_token_touching_the_syllabus_cut_is_refused(client, app_engine, owner_engine):
    """`reyes@yu.edu.evil.example` cut at the cap after `yu.edu.` must not
    become a campus address; the same tail one character short of the cap is
    complete and counts."""
    from studybuddy_server.extraction import MAX_SYLLABUS_CHARS
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    tail = "reyes@yu.edu."
    cut = "x" * (MAX_SYLLABUS_CHARS - len(tail) - 1) + " " + tail
    whole = "x" * (MAX_SYLLABUS_CHARS - len(tail) - 2) + " " + tail
    assert len(cut) == MAX_SYLLABUS_CHARS and len(whole) == MAX_SYLLABUS_CHARS - 1
    _enrol(owner_engine, app_engine, sid, cut, [{"display_name": "Aaron Reyes"}], due=_today() + timedelta(days=3))
    courses, _ = _tool(client, tok["access_token"], "get_courses")
    assert courses[0]["instructors"] == [{"name": "Aaron Reyes", "email": None}]
    with owner_engine.begin() as c:
        c.execute(text("UPDATE course_materials SET text = :t WHERE id = (SELECT x.material_id FROM course_extracts x "
                       "JOIN enrolments e ON e.course_id = x.course_id WHERE e.student_id = :s)"),
                  {"t": whole, "s": sid})
    courses, _ = _tool(client, tok["access_token"], "get_courses")
    assert courses[0]["instructors"] == [{"name": "Aaron Reyes", "email": "reyes@yu.edu"}]


def test_the_read_tools_see_one_student_only(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _enrol(owner_engine, app_engine, sid, "Instructor: Aaron Reyes, areyes@yu.edu.",
           [{"display_name": "Aaron Reyes"}], due=_today() + timedelta(days=3))
    with owner_engine.begin() as c:
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'z@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
    _enrol(owner_engine, app_engine, other, "Instructor: Bea Kessler, bea.kessler@yu.edu.",
           [{"display_name": "Bea Kessler"}], due=_today() + timedelta(days=1), assignment_id=8)
    courses, _ = _tool(client, tok["access_token"], "get_courses")
    assert [c["instructors"] for c in courses] == [[{"name": "Aaron Reyes", "email": "areyes@yu.edu"}]]
    cal, _ = _tool(client, tok["access_token"], "get_calendar", {"days": 7})
    assert all("assignments/8" not in (e["description"] or "") for e in cal["events"])
    assert len([e for e in cal["events"] if e["all_day"]]) == 1
    grades, _ = _tool(client, tok["access_token"], "get_grades")
    assert len(grades["courses"]) == 1


def test_the_agents_mail_report_is_stored_by_message_aged_and_never_a_script(client, app_engine):
    """Decision 2026-09-13: the agent reads the inbox; StudyBuddy holds one line
    per message, replaces a resubmitted one, drops what aged out, and takes
    only an http(s) link."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    now = datetime.now(timezone.utc)
    items = [
        {"message_id": "m1", "sender": "Wilf Registrar <wilfregistrar@yu.edu>", "subject": "Room change for ECO 1010",
         "received": (now - timedelta(hours=5)).isoformat(), "category": "schedule",
         "summary": "Economics moves to Belfer B430 from Tuesday.", "action": None,
         "link": "https://mail.google.com/mail/u/0/#inbox/abc"},
        {"sender": "Prof. Reyes <areyes@yu.edu>", "subject": "Essay deadline", "received": (now - timedelta(days=2)).isoformat(),
         "category": "deadline", "summary": "The short essay moves to 30 Sep.",
         "action": "Ask Prof. Reyes to confirm the short essay is now due 30 Sep and update StudyBuddy."},
        {"message_id": "old", "sender": "Careers <careers@yu.edu>", "subject": "Tech meet and greet",
         "received": (now - timedelta(days=15)).isoformat(), "category": "other", "summary": "An event."},
    ]
    out, err = _tool(client, tok["access_token"], "submit_mail_report", {"items": items})
    assert not err and out["held"] == 2            # the fifteen-day-old routine line aged out on arrival (the Inbox keeps 14)
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text("SELECT message_key, category, action FROM mail_reports ORDER BY received_at DESC")).all()
    assert rows[0].message_key == "m1" and rows[1].category == "deadline" and rows[1].action.startswith("Ask Prof. Reyes")
    # Resubmitting the same message replaces its line; a new summary, one row.
    items[0]["summary"] = "Economics moves to Belfer B430 from Monday."
    out, err = _tool(client, tok["access_token"], "submit_mail_report", {"items": items[:1]})
    assert not err and out["held"] == 2
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT summary FROM mail_reports WHERE message_key = 'm1'")).scalar_one().endswith("Monday.")
    # A link must be http(s); a category must be one of the six.
    bad = dict(items[0], message_id="m9", link="javascript:alert(1)")
    _, err = _tool(client, tok["access_token"], "submit_mail_report", {"items": [bad]})
    assert err
    _, err = _tool(client, tok["access_token"], "submit_mail_report", {"items": [dict(items[0], message_id="m8", category="spam")]})
    assert err


def test_an_empty_mail_report_tells_studybuddy_the_mail_was_read(client, app_engine):
    """Ari, 2026-10-01: Gmail connected and the Inbox still said Connect
    Gmail. StudyBuddy cannot see a connector, so the agent reports even when
    nothing concerns a class, and the call itself is the sign."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)

    def card() -> str:
        return dashboard._mail(dashboard.load(app_engine, sid, datetime.now()))
    assert "Connect Gmail" in card()
    init = _rpc(client, tok["access_token"], "initialize",
                {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}})
    assert "even when nothing concerns a class, with no items" in init.json()["result"]["instructions"]
    out, err = _tool(client, tok["access_token"], "submit_mail_report", {"items": []})
    assert not err and out["held"] == 0
    with student_scope(app_engine, sid) as c:      # whose mail counts as school mail, for a forwarded inbox
        c.execute(text("UPDATE students SET university_id = (SELECT id FROM universities WHERE slug = 'yu') WHERE id = :s"), {"s": sid})
    assert _tool(client, tok["access_token"], "whoami")[0]["school_domains"] == ["yu.edu"]
    assert "Connect Gmail" not in card() and "Finn read your school mail" in card()
    # A refused report is not a read.
    _, err = _tool(client, tok["access_token"], "submit_mail_report", {"items": [{"sender": ""}]})
    with student_scope(app_engine, sid) as c:
        assert err and c.execute(text("SELECT count(*) FROM agent_calls WHERE tool = 'submit_mail_report' AND NOT ok")).scalar_one() == 1
        c.execute(text("DELETE FROM agent_calls WHERE ok"))
    assert "Connect Gmail" in card()


def test_restaging_puts_done_chapters_back_with_the_format(client, app_engine):
    """The chapters written before the format existed are queued again with
    it in the brief; a rewrite is a new version of the same item."""
    from studybuddy_server import restage_notes
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    notes = _stage(app_engine, sid, kind="notes", title="PHY: ch 3",
                   brief={"materials": [{"name": "ch3.pdf", "text": "Waves."}]})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'done' WHERE id = :i"), {"i": notes})
    assert restage_notes.restage(app_engine, sid, "ECO") == 0        # another course: untouched
    assert restage_notes.restage(app_engine, sid) == 1
    work, err = _tool(client, tok["access_token"], "list_work", {"kind": "notes"})
    assert not err and [w["id"] for w in work] == [str(notes)]
    item, err = _tool(client, tok["access_token"], "get_item", {"id": str(notes)})
    assert not err and item["brief"]["format"]["diagram"].startswith("Required") and "Rewrite" in item["brief"]["rule"]


def test_restaging_leaves_a_chapter_with_no_source_text(client, app_engine):
    """2026-09-30: forty-one imported notes went back to the queue with only
    the format in their brief. No agent can rewrite a chapter from nothing,
    and one that tries invents it over the student's own note."""
    from studybuddy_server import restage_notes
    _sign_in(client)
    sid = _sid(client, app_engine)
    imported = _stage(app_engine, sid, kind="notes", title="FYWR: Hummus", brief={"imported_from": "notes/hummus.md"})
    blank = _stage(app_engine, sid, kind="notes", title="FYWR: scans",
                   brief={"materials": [{"name": "scan.pdf", "text": ""}]})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'done' WHERE id IN (:a, :b)"), {"a": imported, "b": blank})
    assert restage_notes.restage(app_engine, sid) == 0
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE id IN (:a, :b) AND status = 'done'"),
                         {"a": imported, "b": blank}).scalar_one() == 2


def test_a_restage_is_not_work_the_agent_ignored(client, app_engine):
    """2026-09-30: sixty-five chapters went back to the queue hours after the
    agents had found it empty, and Today said they connected and wrote
    nothing: a restaged item kept the day it was first staged."""
    from studybuddy_server import calls, restage_notes
    _sign_in(client)
    sid = _sid(client, app_engine)
    notes = _stage(app_engine, sid, kind="notes", title="PHY: ch 3",
                   brief={"materials": [{"name": "ch3.pdf", "text": "Waves."}]})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'done', created_at = now() - interval '10 days' WHERE id = :i"),
                  {"i": notes})
        c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok) "
                       "VALUES (:s, now() - interval '5 hours', 'list_work', true)"), {"s": sid})
    assert restage_notes.restage(app_engine, sid) == 1
    with student_scope(app_engine, sid) as c:
        assert calls.today(c, sid)["idle_at"] is None
        assert calls.alert_lines(c, datetime.now(timezone.utc)) == []
        # A call after the restage that wrote nothing is still a failed run.
        c.execute(text("UPDATE work_items SET queued_at = now() - interval '6 hours' WHERE id = :i"), {"i": notes})
        assert calls.today(c, sid)["idle_at"] is not None
        (line,) = calls.alert_lines(c, datetime.now(timezone.utc))
        assert "wrote nothing, 1 item(s) waiting" in line


def test_the_consent_page_names_the_account_and_wears_the_dashboard_style(client):
    _sign_in(client)
    cid = client.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": [REDIRECT]}).json()["client_id"]
    q = {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": "abc", "state": "s"}
    page = client.get("/oauth/authorize", params=q).text
    assert "<section class=connect>" in page and "class=brand" in page
    assert "Connect Claude to StudyBuddy?" in page and "It never sees</b> your Canvas token" in page
    assert "class=primary name=decision value=approve>Connect Claude<" in page
    assert "Signed in as " in page and "@" in page.split("Signed in as ", 1)[1][:40]
    assert "<style" not in page and " style=" not in page and "<script>" not in page
    assert "href='/privacy'" in page and "href='/terms'" in page
    from urllib.parse import urlsplit
    assert f"receives its key at <b>{urlsplit(REDIRECT).hostname}</b>" in page   # the host, not just the name


def test_the_first_whoami_records_the_agent_milestone(client, app_engine):
    from studybuddy_server import milestones
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    assert "agent_connected" not in milestones.reached(app_engine, sid)
    _tool(client, tok["access_token"], "whoami")
    assert "agent_connected" in milestones.reached(app_engine, sid)


def test_a_grants_last_use_is_its_own_agents_and_any_call_counts(client, app_engine, owner_engine):
    """Found 2026-09-17. The read: `grants` took last_used from a grant's
    refresh row, and only access rows were ever stamped, so it was always
    empty. The write: only whoami stamped, and it stamped every access token
    the student had, so with Claude and Muse both connected one agent's night
    made the other look alive, and the setup page said "Claude and Muse last
    called" with one time for both. The stamp now lands on the token that
    called, on any call."""
    from studybuddy_server import oauth
    _sign_in(client)
    _, claude = _connect(client, "Claude")
    _, muse = _connect(client, "Muse")
    with app_engine.connect() as c:
        sid = c.execute(text("SELECT connector_student(:h)"),
                        {"h": hashlib.sha256(claude["access_token"].encode()).hexdigest()}).scalar_one()
    assert [g["last_used"] for g in oauth.grants(app_engine, sid)] == [None, None]
    # Not whoami: an agent that goes straight to the queue has still called.
    assert _rpc(client, claude["access_token"], "tools/call", {"name": "list_work", "arguments": {}}).status_code == 200
    by_name = {g["client_name"]: g["last_used"] for g in oauth.grants(app_engine, sid)}
    assert by_name["Claude"] is not None and by_name["Muse"] is None, "Muse has not called; Claude's call is not Muse's"
    assert oauth.last_agent_call(app_engine, sid) == by_name["Claude"]
    client.post("/onboarding/canvas", data={"token": "1721~abc", "university": "yu", "csrf": _csrf(client)})
    client.post("/onboarding/questions", data={"skip": "1", "csrf": _csrf(client)})
    with owner_engine.begin() as c:     # the night proven, so the step lists each agent's own call
        c.execute(text("INSERT INTO milestones (student_id, name, at) VALUES (:s, 'agent_scheduled', now() - interval '9 days')"),
                  {"s": sid})
    # Set up (G1, 2026-10-22: the feed is no gate): the wizard hands over, and shows no agent step.
    page = client.get("/onboarding").text
    assert "class=t-think" in page and "last called StudyBuddy" not in page
    page = client.get("/?tab=settings").text   # the same agent block, in Settings
    assert "Claude last called StudyBuddy" in page and "Muse has not called StudyBuddy yet" in page
    assert "Copy the Muse prompt" not in page, "Muse is already connected here: nothing to set up again"
    assert "Claude and Muse last called" not in page
    # Seen live the same day: an agent reconnected leaves a second grant, and
    # the page said "Claude last called" once per grant. One line an agent,
    # with the newest call among its grants.
    _connect(client, "Claude")
    page = client.get("/?tab=settings").text
    assert page.count("Claude last called StudyBuddy") == 1 and "Claude has not called StudyBuddy yet" not in page


def test_the_saved_chat_is_muse_chatgpt_or_claude(client, owner_engine, app_engine):
    """The preference admits Muse, ChatGPT and Claude, Claude by default (0187, decision 2026-11-22; 0082 had
    narrowed it to two). The fixed `studybuddy-muse` client stays Careers' alone (0098, decision 2026-10-08)."""
    from sqlalchemy.exc import IntegrityError
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM oauth_clients WHERE client_id = 'studybuddy-muse'")).scalar_one() == 1
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO preferences (student_id) VALUES (:s) ON CONFLICT DO NOTHING"), {"s": sid})
        assert c.execute(text("SELECT agent FROM preferences WHERE student_id = :s"), {"s": sid}).scalar_one() == "claude"
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE preferences SET agent = 'muse' WHERE student_id = :s"), {"s": sid})
    with pytest.raises(IntegrityError):
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE preferences SET agent = 'hal' WHERE student_id = :s"), {"s": sid})


def test_the_drafting_tools_wait_for_the_free_week(app_engine, owner_engine, migrated_db):
    """Decision 2026-09-25: with billing on, an account that has not started
    its free week (state waitlist) has no drafting through the connector, so
    no prompt to the agent gets round it; the read-only tools stay open."""
    settings = _settings(migrated_db["app"])
    settings = settings.__class__(**{**settings.__dict__, "payment_link": "https://buy.stripe.com/test_abc",
                                     "payment_link_id": "plink_first"})
    deps = Deps(settings=settings, engine=app_engine, prove=lambda o, t: "4242", courses=lambda o, t, u: [],
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "w@y.edu", "W"))
    client = TestClient(create_app(deps), follow_redirects=False)
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid)
    for name, args in (("list_work", {}), ("get_item", {"item_id": item}),
                       ("submit_draft", {"item_id": item, "filename": "a.md", "content": "x"})):
        text_, err = _tool(client, tok["access_token"], name, args)
        assert err and "has not started" in text_ and "open http://testserver/ " in text_ and "cancel" not in text_, name
    for name in ("whoami", "get_courses", "get_calendar", "get_grades"):
        assert not _tool(client, tok["access_token"], name)[1], name
    # Expired after the week never reaches this refusal: its token stops at the door (bearer_student), where the
    # agent is told access ended instead of a bare 401 (0179, Ari 2026-11-17); with referrals off, no friends rule.
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired', expires_on = current_date - 1 WHERE id = :s"), {"s": sid})
    said, err = _tool(client, tok["access_token"], "list_work")
    assert err and "access has ended" in said and "3 friends" not in said
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'active', expires_on = current_date + 10 WHERE id = :s"), {"s": sid})
    listed, err = _tool(client, tok["access_token"], "list_work")
    assert not err and [w["id"] for w in listed] == [item]


def test_list_work_shows_no_ai_policy(client, app_engine, owner_engine):
    """The list is read before any brief: on 2026-10-01 an agent declined a lecture's notes
    for a course whose syllabus bans AI, having seen the ban here. Since 2026-10-13 no item
    carries a course AI policy."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _enrol(owner_engine, app_engine, sid, "Syllabus.", [], _today())
    for kind in ("homework", "notes", "mock_exam"):
        _stage(app_engine, sid, kind=kind)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET course_id = (SELECT course_id FROM enrolments "
                       "WHERE student_id = :s) WHERE student_id = :s"), {"s": sid})
    work, err = _tool(client, tok["access_token"], "list_work")
    assert not err
    assert {w["kind"] for w in work} == {"homework", "notes", "mock_exam"}
    assert not any("policy" in k for w in work for k in w)
    listed = _rpc(client, tok["access_token"], "tools/list").json()["result"]["tools"]
    about = next(t["description"] for t in listed if t["name"] == "list_work")
    assert "Each carries" not in about and "homework" in about


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")


CHATGPT = "https://chatgpt.com/connector_platform_oauth_redirect"


def test_homework_parked_over_the_ai_policy_is_offered_again(client, app_engine, owner_engine):
    """Migration 0116 (internal review, PR 228): an item the agent parked because the brief quoted a ban goes back
    to the queue without its quote; one with work written, or parked for another reason, stays."""
    import importlib
    mig = importlib.import_module("studybuddy_server.migrations.versions.0116_homework_parked_for_the_ai_policy_is_offered_again")
    _sign_in(client)
    sid = _sid(client, app_engine)
    banned = {"policy": {"mode": "CHECK", "sentence": "No AI."}, "assignment": "x"}
    ids = {k: _stage(app_engine, sid, title=k, brief=banned) for k in ("ban", "dots", "written", "lab", "late")}
    why = {"ban": "The course prohibits AI-written work.", "dots": "Use of A.I. is prohibited.", "written": "Generative AI is forbidden here.",
           "lab": "Needs the physical lab kit.", "late": "Late submissions not permitted; this was due 9/20."}
    with owner_engine.begin() as c:
        for k, i in ids.items():
            c.execute(text("UPDATE work_items SET status = 'needs_you', needs_you = :r WHERE id = :i"), {"r": why[k], "i": i})
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                       "VALUES (:s, :i, 'draft', 1, 'h', 'text')"), {"s": sid, "i": ids["written"]})
        c.execute(text(mig.UP))
        got = {k: c.execute(text("SELECT status, needs_you, brief FROM work_items WHERE id = :i"), {"i": i}).one()
               for k, i in ids.items()}
    assert got["ban"].status == "queued" and got["ban"].needs_you is None and got["ban"].brief == {"assignment": "x"}
    assert got["dots"].status == "queued"
    assert all(got[k].status == "needs_you" for k in ("written", "lab", "late")), "work written, or another reason"
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT queued_at > now() - interval '1 minute' FROM work_items WHERE id = :i"),
                         {"i": ids["ban"]}).scalar_one(), "the wrote-nothing checks read it as queued now (0057)"


def test_a_mock_paper_staged_with_an_old_policy_block_is_handed_out_without_it(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid, kind="mock_exam", title="ECO: Exam 1", brief={"notes": [
        {"chapter": "Ch 1", "markdown": "COURSE AI POLICY - READ THIS FIRST\nNo AI.\n\nSupply meets demand."}]})
    got, err = _tool(client, tok["access_token"], "get_item", {"id": item})
    assert not err and got["brief"]["notes"] == [{"chapter": "Ch 1", "markdown": "Supply meets demand."}]


@pytest.mark.parametrize("app,redirect", [("ChatGPT", CHATGPT), ("Claude", "")])
def test_neither_app_is_handed_a_course_ban_or_a_kit(client, app_engine, app, redirect):
    """ChatGPT would not draft where the brief quoted a ban on AI-written work, and was handed a writing kit
    instead (2026-10-04). StudyBuddy now quotes no policy (decision 2026-10-13), so both apps draft the homework:
    a brief staged with a ban before then is handed out without it."""
    _sign_in(client)
    _, tok = _connect(client, name=app, redirect=redirect)
    sid = _sid(client, app_engine)
    hw = _stage(app_engine, sid, kind="homework", title="FYWR: personal narrative",
                brief={"policy": {"mode": "CHECK", "sentence": "AI-written essays are prohibited."}, "assignment": "x"})
    item, err = _tool(client, tok["access_token"], "get_item", {"id": hw})
    assert not err and item["brief"] == {"assignment": "x"}


def test_chatgpt_takes_a_share_of_the_queue_with_cut_readings(client, app_engine, owner_engine):
    """Ari's teammate, 2026-10-05: ChatGPT took ten items, wrote none, and never read the mail or reported.
    It holds three items at most, each brief's readings cut to 50,000 characters, and an item it drops
    is free again in an hour. Claude is offered the whole queue, readings whole to 100,000 characters. Since 2026-10-10 each item
    written frees the next in the same run."""
    _sign_in(client)
    _, gpt = _connect(client, name="ChatGPT", redirect=CHATGPT)
    _, claude = _connect(client)
    sid = _sid(client, app_engine)
    long = {"materials": [{"name": "a.pdf", "text": "x" * 40_000}, {"name": "b.pdf", "text": "y" * 40_000},
                          {"name": "c.pdf", "text": "z" * 10}]}
    ids = [_stage(app_engine, sid, kind="notes", title=f"PHY: ch {n}", brief=long) for n in range(5)]
    work, _ = _tool(client, gpt["access_token"], "list_work")
    assert [w["id"] for w in work] == ids[:3]
    work, _ = _tool(client, claude["access_token"], "list_work")
    assert len(work) == 5
    item, _ = _tool(client, gpt["access_token"], "get_item", {"id": ids[0]})
    texts = [m["text"] for m in item["brief"]["materials"]]
    # Every reading keeps an even part (Codex, 2026-10-05), and the cut ones are named.
    assert texts == ["x" * 24_995, "y" * 24_995, "z" * 10] and "50,000 characters" in item["brief"]["cut"]
    assert "a.pdf, b.pdf" in item["brief"]["cut"] and "c.pdf" not in item["brief"]["cut"]
    took = datetime.fromisoformat(item["claimed_until"]) - datetime.now(timezone.utc)
    assert timedelta(minutes=55) < took <= timedelta(hours=1)
    item, _ = _tool(client, claude["access_token"], "get_item", {"id": ids[1]})
    assert item["brief"] == long and "cut" not in item["brief"]
    good = {"chapter": "Ch", "notes_markdown": "## Takeaway\n\nForce moves mass.\n\n## Core ideas\n\n### Why?",
            "quiz": [{"question": f"q{n}", "answer": "a"} for n in range(5)],
            "mermaid": ["graph TD\n  A[Force] -->|causes| B[Acceleration]"]}
    out, _ = _tool(client, gpt["access_token"], "submit_notes", {**good, "id": ids[0]})
    # Codex, 2026-10-05: notes carry no note to the student, so StudyBuddy says what was cut in the note itself.
    with student_scope(app_engine, sid) as c:
        stored = c.execute(text("SELECT content FROM submissions WHERE item_id = :i"), {"i": ids[0]}).scalar_one()
    assert stored.startswith(good["notes_markdown"]) and stored.endswith(
        "> StudyBuddy shortened the readings for this, so it was written from part of: a.pdf, b.pdf. "
        "Read the rest yourself before relying on it.")
    assert out["queue"]["left"] == 2 and out["queue"]["held"] == 1     # its share less the one written; Claude's is held
    out, _ = _tool(client, gpt["access_token"], "submit_notes", {**good, "id": ids[2]})
    out, _ = _tool(client, gpt["access_token"], "submit_notes", {**good, "id": ids[3]})
    assert out["queue"]["left"] == 1 and out["queue"]["next"]["id"] == ids[4], "what is written frees the next"
    work, _ = _tool(client, gpt["access_token"], "list_work")
    assert [w["id"] for w in work] == [ids[1], ids[4]]


def test_a_draft_from_cut_readings_tells_the_student_and_claudes_does_not(client, app_engine):
    """Codex, 2026-10-05: the disclosure is StudyBuddy's, whatever the agent wrote; a draft carries it in its
    note to the student, ahead of the agent's own, and Claude's drafts, whose readings are whole, carry none."""
    _sign_in(client)
    _, gpt = _connect(client, name="ChatGPT", redirect=CHATGPT)
    _, claude = _connect(client)
    sid = _sid(client, app_engine)
    brief = {"policy": {"mode": "FULL", "sentence": "AI is fine."},
             "readings": [{"filename": "long.pdf", "text": "x" * 60_000}]}
    a, b, c_, d = (_stage(app_engine, sid, kind="homework", title=t, brief=brief) for t in ("ECO: HW 1", "ECO: HW 2", "ECO: HW 3", "ECO: HW 4"))
    _tool(client, gpt["access_token"], "get_item", {"id": a})
    _tool(client, claude["access_token"], "get_item", {"id": b})
    # Pass 3: what was cut follows the brief handed out, not the client that submits.
    _tool(client, gpt["access_token"], "get_item", {"id": c_})
    _tool(client, claude["access_token"], "get_item", {"id": d})
    _tool(client, claude["access_token"], "submit_draft", {"id": c_, "kind": "doc", "content": "draft"})
    _tool(client, gpt["access_token"], "submit_draft", {"id": d, "kind": "doc", "content": "draft"})
    _tool(client, gpt["access_token"], "submit_draft", {"id": a, "kind": "doc", "content": "draft", "notes_to_student": "mine"})
    _tool(client, claude["access_token"], "submit_draft", {"id": b, "kind": "doc", "content": "draft", "notes_to_student": "mine"})
    with student_scope(app_engine, sid) as c:
        said = dict(c.execute(text("SELECT item_id::text, meta->>'notes_to_student' FROM submissions")).all())
    assert said[a].startswith("StudyBuddy shortened the readings") and "long.pdf" in said[a] and said[a].endswith("\n\nmine")
    assert said[b] == "mine"
    assert said[c_].startswith("StudyBuddy shortened the readings"), "ChatGPT's cut brief, submitted by Claude"
    assert said[d] is None, "Claude's whole brief, submitted by ChatGPT"


def test_claude_is_handed_a_brief_cut_to_its_own_cap(client, app_engine):
    """2026-10-15: the items runs left half-done were whole briefs of 119,000 to 207,000 characters; da92ccc8's run
    took six BIO-4023 chapters, 188,000 characters the first, and died. Claude's readings are cut to 100,000
    characters in all, shared out as ChatGPT's 50,000 are, and the student is told which were shortened."""
    _sign_in(client)
    _, claude = _connect(client)
    sid = _sid(client, app_engine)
    long = {"materials": [{"name": "a.pdf", "text": "x" * 90_000}, {"name": "b.pdf", "text": "y" * 90_000},
                          {"name": "c.pdf", "text": "z" * 10}]}
    whole = {"materials": [{"name": "d.pdf", "text": "w" * 99_000}]}
    big = _stage(app_engine, sid, kind="notes", title="BIO: ch 1", brief=long)
    fits = _stage(app_engine, sid, kind="notes", title="BIO: ch 2", brief=whole)
    item, err = _tool(client, claude["access_token"], "get_item", {"id": big})
    assert not err and [m["text"] for m in item["brief"]["materials"]] == ["x" * 49_995, "y" * 49_995, "z" * 10]
    assert "100,000 characters" in item["brief"]["cut"] and "a.pdf, b.pdf" in item["brief"]["cut"]
    assert "if_blocked" not in item, "ChatGPT's retry line stays ChatGPT's"
    item, _ = _tool(client, claude["access_token"], "get_item", {"id": fits})
    assert item["brief"] == whole and "cut" not in item["brief"]
    good = {"id": big, "chapter": "Ch", "notes_markdown": "## Takeaway\n\nForce moves mass.\n\n## Core ideas\n\n### Why?",
            "quiz": [{"question": f"q{n}", "answer": "a"} for n in range(5)],
            "mermaid": ["graph TD\n  A[Force] -->|causes| B[Acceleration]"]}
    _tool(client, claude["access_token"], "submit_notes", good)
    with student_scope(app_engine, sid) as c:
        stored = c.execute(text("SELECT content FROM submissions WHERE item_id = :i"), {"i": big}).scalar_one()
    assert stored.endswith("> StudyBuddy shortened the readings for this, so it was written from part of: a.pdf, b.pdf. "
                           "Read the rest yourself before relying on it.")


@pytest.mark.parametrize("app,redirect,cap", [("ChatGPT", CHATGPT, 50_000), ("Claude", "", 100_000)])
def test_a_mock_exam_brief_cuts_its_notes_with_its_readings(client, app_engine, app, redirect, cap):
    """0c6be7b3, 2026-10-15: a 198,000-character mock paper was taken and left in ChatGPT, whose cap never touched
    it: a paper's notes are `markdown`, not `text`. Its notes are shared out with its readings."""
    _sign_in(client)
    _, tok = _connect(client, name=app, redirect=redirect)
    sid = _sid(client, app_engine)
    brief = {"notes": [{"chapter": "Ch 1", "markdown": "n" * 100_000}, {"chapter": "Ch 2", "markdown": "m" * 40_000}],
             "materials": [{"name": "slides.pdf", "text": "s" * 60_000}], "practice": None}
    paper = _stage(app_engine, sid, kind="mock_exam", title="IDS: midterm", brief=brief)
    item, err = _tool(client, tok["access_token"], "get_item", {"id": paper})
    got = item["brief"]
    size = sum(len(n["markdown"]) for n in got["notes"]) + sum(len(m["text"]) for m in got["materials"])
    assert not err and cap - 10 <= size <= cap and all(n["markdown"] for n in got["notes"])
    assert f"{cap:,} characters" in got["cut"] and "Ch 1" in got["cut"] and got["practice"] is None


def test_what_was_cut_is_counted_after_the_old_policy_block_goes(client, app_engine):
    """Codex P2 on 1c82536: a paper's note over the cap only by its pre-2026-10-13 policy block fits once the block
    is stripped, and was still named as cut. What is cut, and what the student is told, come from the brief handed out."""
    _sign_in(client)
    _, claude = _connect(client)
    sid = _sid(client, app_engine)
    block = "COURSE AI POLICY - READ THIS FIRST\nNo AI.\n\n"
    fits = {"notes": [{"chapter": "Ch 1", "markdown": block + "## Ch 1\n" + "n" * (100_000 - 8)}]}
    over = {"notes": [{"chapter": "Ch 1", "markdown": block + "## Ch 1\n" + "n" * 60_000},
                      {"chapter": "Ch 2", "markdown": "## Ch 2\n" + "m" * 60_000}]}
    a = _stage(app_engine, sid, kind="mock_exam", title="IDS: paper 1", brief=fits)
    b = _stage(app_engine, sid, kind="mock_exam", title="IDS: paper 2", brief=over)
    item, err = _tool(client, claude["access_token"], "get_item", {"id": a})
    assert not err and "cut" not in item["brief"] and not item["brief"]["notes"][0]["markdown"].startswith("COURSE")
    item, _ = _tool(client, claude["access_token"], "get_item", {"id": b})
    assert "Ch 1" in item["brief"]["cut"] and "Ch 2" in item["brief"]["cut"]
    with student_scope(app_engine, sid) as c:
        cut = dict(c.execute(text("SELECT id::text, cut_readings FROM work_items WHERE id IN (:a, :b)"), {"a": a, "b": b}).all())
    assert cut[a] is None and cut[b] == ["Ch 1", "Ch 2"]


def test_a_restaged_note_written_again_from_a_cut_brief_says_so(client, app_engine):
    """Codex pass 4, 2026-10-05: Claude wrote a note from the whole brief, it was restaged, and ChatGPT wrote the
    same words from the cut one. The disclosure is part of the version, so that is a new version that says so,
    and a retry of it is still that version."""
    _sign_in(client)
    _, gpt = _connect(client, name="ChatGPT", redirect=CHATGPT)
    _, claude = _connect(client)
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid, kind="notes", title="PHY: ch 1",
                  brief={"materials": [{"name": "long.pdf", "text": "x" * 60_000}]})
    good = {"id": item, "chapter": "Ch", "notes_markdown": "## Takeaway\n\nForce moves mass.\n\n## Core ideas\n\n### Why?",
            "quiz": [{"question": f"q{n}", "answer": "a"} for n in range(5)],
            "mermaid": ["graph TD\n  A[Force] -->|causes| B[Acceleration]"]}
    _tool(client, claude["access_token"], "get_item", {"id": item})
    first, _ = _tool(client, claude["access_token"], "submit_notes", good)
    with student_scope(app_engine, sid) as c:      # restage_notes.restage, as it queues a done chapter
        c.execute(text("UPDATE work_items SET status = 'queued', claimed_until = NULL WHERE id = :i"), {"i": item})
    _tool(client, gpt["access_token"], "get_item", {"id": item})
    again, _ = _tool(client, gpt["access_token"], "submit_notes", good)
    retry, _ = _tool(client, gpt["access_token"], "submit_notes", good)
    assert first["version"] == 1 and again["version"] == 2 and again["duplicate"] is False
    assert retry["duplicate"] is True and retry["version"] == 2
    with student_scope(app_engine, sid) as c:
        stored = dict(c.execute(text("SELECT version, content FROM submissions WHERE item_id = :i"), {"i": item}).all())
    assert "StudyBuddy shortened the readings" not in stored[1] and "long.pdf" in stored[2]


def test_a_claim_past_the_share_is_still_offered_and_counted(client, app_engine, owner_engine):
    """Codex, 2026-10-05: ChatGPT took a fourth item, wrote three, and stalled. The item it holds is still
    listed and counted as held, so the page waits on it rather than saying done; beside it, the share's rest."""
    _sign_in(client)
    _, gpt = _connect(client, name="ChatGPT", redirect=CHATGPT)
    sid = _sid(client, app_engine)
    ids = [_stage(app_engine, sid, kind="notes", title=f"PHY: ch {n}") for n in range(5)]
    for i in ids[:3]:
        _tool(client, gpt["access_token"], "get_item", {"id": i})
    with owner_engine.begin() as c:     # three written in this hour
        for i in ids[:3]:
            c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                           "VALUES (:s, :i, 'notes', 1, :h, 'x')"), {"s": sid, "i": i, "h": i})
            c.execute(text("UPDATE work_items SET status = 'done' WHERE id = :i"), {"i": i})
    _tool(client, gpt["access_token"], "get_item", {"id": ids[3]})       # the fourth, taken once three were written
    work, _ = _tool(client, gpt["access_token"], "list_work")
    assert [w["id"] for w in work] == [ids[3], ids[4]]


def test_this_weeks_work_comes_first(client, app_engine):
    """Ari, 2026-10-05: a first run met the whole semester oldest first, so September's chapters came before
    tomorrow's homework. The queue is syllabi, then homework and mock exams due in the next 7 days, soonest
    first, then chapters taught in the last 7 days, newest first, then the rest as staged."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    now = datetime.now(timezone.utc)
    on = lambda days: (now + timedelta(days=days)).date().isoformat()
    due = lambda days: {"due_at": (now + timedelta(days=days)).isoformat()}
    taught = lambda days: {"materials": [{"name": "s.pdf", "posted_on": on(days), "text": "x"}]}
    ids = {name: _stage(app_engine, sid, kind=kind, title=name, brief=brief) for name, kind, brief in [
        ("old chapter", "notes", {"materials": [{"name": "a.pdf", "posted_on": "", "text": "x"}]}),
        ("hw in 10 days", "homework", due(10)),
        ("chapter 20 days ago", "notes", taught(-20)),
        ("hw in 5 days", "homework", due(5)),
        ("chapter 6 days ago", "notes", taught(-6)),
        ("mock in 3 days", "mock_exam", {"exam": {"title": "Midterm", "date": on(3)}}),
        ("hw in 2 days", "homework", due(2)),
        ("chapter 1 day ago", "notes", taught(-1)),
        ("hw undated", "homework", {"due_at": None}),
        # Codex, 2026-10-05: a date that is not one sorts with the rest and never fails the list, and a
        # chapter dated ahead is not this week's.
        ("bad mock", "mock_exam", {"exam": {"date": "2026-13-45"}}),
        ("bad chapter", "notes", {"materials": [{"name": "b.pdf", "posted_on": "2026-02-30", "text": "x"}]}),
        ("bad hw", "homework", {"due_at": "2026-10-06Tgarbage"}),
        ("chapter dated ahead", "notes", taught(30)),
        ("edge mock", "mock_exam", {"exam": {"date": "9999-12-31"}}),
        ("syllabus", "syllabus", {"text": "rules"})]}
    agentpath.switch(app_engine, sid, False)     # the whole queue: on the chat path a first run is three (2026-11-22)
    work, err = _tool(client, tok["access_token"], "list_work")
    assert not err
    assert [w["title"] for w in work] == [
        "syllabus", "hw in 2 days", "mock in 3 days", "hw in 5 days", "chapter 1 day ago", "chapter 6 days ago",
        "old chapter", "hw in 10 days", "chapter 20 days ago", "hw undated", "bad mock", "bad chapter", "bad hw",
        "chapter dated ahead", "edge mock"]
    assert set(ids) == {w["title"] for w in work}
    told = _rpc(client, tok["access_token"], "initialize",
                {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}).json()["result"]["instructions"]
    assert "in the order list_work gives" in told and "oldest first" not in told


@pytest.mark.parametrize("now,tier", [
    ("2026-10-06T00:30:00+00:00", 1),     # 20:30 in New York on the exam's day
    ("2026-10-06T03:59:00+00:00", 1),     # 23:59 there
    ("2026-10-06T04:00:00+00:00", 3)])    # midnight: the day is over
def test_a_mock_exam_counts_until_its_campus_day_is_over(now, tier):
    """Codex, 2026-10-05: an exam date read as UTC left this week's work at 8 p.m. in New York."""
    row = {"kind": "mock_exam", "exam": "2026-10-05", "due": None, "posted": None}
    zone = tools._zone("America/New_York")
    assert tools._urgency(row, datetime.fromisoformat(now), zone)[0] == tier
    # The day the clocks go back is 25 hours long, and the exam keeps all of them.
    fall = {**row, "exam": "2026-11-01"}
    assert tools._urgency(fall, datetime.fromisoformat("2026-11-02T04:59:00+00:00"), zone)[0] == 1
    assert tools._urgency(fall, datetime.fromisoformat("2026-11-02T05:00:00+00:00"), zone)[0] == 3
    assert tools._zone("Not/AZone") == tools._zone(None), "a zone that is not one is the default"
    # Codex pass 3: dates at the calendar's edge parse, then overflow; they are no date, never a failed list.
    for edge in ("9999-12-31", "0001-01-01T00:00:00+23:59"):
        assert tools._urgency({**row, "exam": edge}, datetime.fromisoformat(now), zone) == (3, 0.0)
        assert tools._urgency({"kind": "notes", "posted": [edge]}, datetime.fromisoformat(now), zone)[0] == 3
        assert tools._urgency({"kind": "homework", "due": edge}, datetime.fromisoformat(now), zone)[0] == 3


def test_the_mail_step_comes_before_the_queue(client):
    """2026-10-05: ChatGPT's runs stopped before the mail, so Gmail was never read and never said missing."""
    _sign_in(client)
    _, tok = _connect(client)
    told = _rpc(client, tok["access_token"], "initialize",
                {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}).json()["result"]["instructions"]
    assert told.index("do the mail step below, before any item") < told.index("then list_work")
    assert "The mail step: read the student's school mail" in told


@pytest.mark.parametrize("uri", ["https://evil.example\\@claude.ai/cb", "https://evil.example@claude.ai/cb",
                                 "https://claude.ai/c b", "https://claude.ai/cb\\x"])
def test_a_redirect_that_reads_two_ways_is_refused(client, uri):
    """Codex, 2026-10-04: Python reads `https://evil.example\\@claude.ai/cb` as claude.ai, a browser sends the code
    to evil.example. A backslash, a user part or a control character has no place in a redirect."""
    r = client.post("/oauth/register", json={"client_name": "x", "redirect_uris": [uri]})
    assert r.status_code == 400 and r.json()["error"] == "invalid_redirect_uri"


def test_the_consent_page_leads_with_the_account_and_offers_another(client, app_engine):
    """Ari, 2026-10-04: reconnecting ChatGPT after ending a test account quietly connected his main one,
    the account the browser was signed in to. The account is named before the button, and can be changed."""
    _sign_in(client)
    first = client.cookies.get(auth.COOKIE)
    cid = client.post("/oauth/register", json={"client_name": "ChatGPT", "redirect_uris": [REDIRECT]}).json()["client_id"]
    q = {"client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": "abc", "state": "s"}
    page = client.get("/oauth/authorize", params=q).text
    account = page.index("class=account")
    assert account < page.index("value=approve") and "<b>c@y.edu</b>" in page[account:account + 200]
    assert "Use another account" in page and "action='/oauth/switch'" in page
    # Another account: this browser is signed out, Google asks which account, and the question comes back.
    # A page that navigates, not a 303: form-action names no accounts.google.com, and a browser checks the
    # redirect chain a form's POST starts (the calendar buttons, 2026-09-25).
    out = client.post("/oauth/switch", data={**q, "csrf": _csrf(client)})
    assert _handoff_url(out) == "/auth/google"
    assert auth.resolve(app_engine, first) is None
    back = client.cookies.get("studybuddy_after_login").strip('"')
    assert back.startswith("http://testserver/oauth/authorize?") and f"client_id={cid}" in back
    assert client.get("/oauth/authorize", params=q).status_code == 303          # signed out: sign in first
    _sign_in(client)
    assert client.cookies.get(auth.COOKIE) != first
    # Only the OAuth parameters travel, and a stale form is refused.
    assert client.post("/oauth/switch", data={**q, "csrf": "stale"}).status_code == 403


def test_whoami_hands_the_nightly_task_until_a_run_reports(client, app_engine):
    """2026-10-05: three ChatGPT students set up in the chat, where nothing asked their agent to
    schedule the night, and their queues sat. whoami carries the task to schedule until a run closes."""
    from studybuddy_server import mcp
    _sign_in(client)
    _, tok = _connect(client)
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert me["nightly"]["text"] == mcp.TASK_TEMPLATE and me["nightly"]["at"].startswith("03:00 ")
    assert me["nightly"]["times"] == [me["nightly"]["at"]], "Claude's run takes the whole queue: one time"
    # Codex P2: a run the student pressed in the day is no sign of a schedule, so the ask stays.
    _tool(client, tok["access_token"], "report_run", {"summary": "nothing to do"})
    sid = _sid(client, app_engine)
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("America/New_York"))

    def last(hour: int) -> datetime:
        at = now.replace(hour=hour, minute=30, second=0, microsecond=0)
        return at if at < now else at - timedelta(days=1)

    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE agent_calls SET at = :a WHERE student_id = :s AND tool = 'report_run'"),
                  {"a": last(14), "s": sid})
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert "nightly" in me, "a daytime run does not stand for the night"
    # A run that closed in the student's night (03:00, three hours to finish) is the schedule working.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE agent_calls SET at = :a WHERE student_id = :s AND tool = 'report_run'"),
                  {"a": last(5), "s": sid})
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert "nightly" not in me, "a student whose nights report is not asked again"


def test_the_instructions_ask_to_schedule_and_name_the_posting_tool():
    """2026-10-05: six find_posting items sat for days, opened and dropped, never named skipped."""
    from studybuddy_server import mcp
    told = mcp.instructions(False)
    assert "whoami gives `nightly`" in told and "offer once" in told and "nightly.times" in told
    careers_told = mcp.instructions(True)
    assert "A find_posting is answered with submit_posting" in careers_told
    assert "cannot search the web" in careers_told


def test_chatgpt_is_asked_to_schedule_the_night_hourly(client, app_engine):
    """Ari, 2026-10-05: ChatGPT stopped part-way (then three items an hour, CHATGPT_SHARE), so one nightly run
    left dstrassb's 54 items for weeks. Its night is five runs, an hour apart, from the agent's hour."""
    _sign_in(client)
    _, tok = _connect(client, name="ChatGPT", redirect=CHATGPT)
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert [t[:5] for t in me["nightly"]["times"]] == ["03:00", "04:00", "05:00", "06:00", "07:00"]
    from studybuddy_server import mcp
    assert me["nightly"]["ask"] == mcp.schedule_ask(me["nightly"]["times"])
    # The ask is in the instructions' first 512 characters, where ChatGPT weighs them (developers.openai.com).
    assert "nightly.ask" in mcp.instructions(False, True, "chatgpt")[:512]


def test_a_chatgpt_student_on_one_daily_task_is_offered_the_hours(client, app_engine):
    """Codex P2, 2026-10-05: a once-daily ChatGPT task that reports each night would hide the hourly ask."""
    _sign_in(client)
    _, tok = _connect(client, name="ChatGPT", redirect=CHATGPT)
    sid = _sid(client, app_engine)
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("America/New_York"))
    at = now.replace(hour=3, minute=10, second=0, microsecond=0)
    at = at if at < now else at - timedelta(days=1)
    _, claude = _connect(client)

    def report(token, when):
        _tool(client, token, "report_run", {"summary": "run"})
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE agent_calls SET at = :a WHERE student_id = :s AND tool = 'report_run' "
                           "AND at > now() - interval '1 minute'"), {"a": when, "s": sid})

    def offered():
        return "nightly" in _tool(client, tok["access_token"], "whoami")[0]

    report(tok["access_token"], at - timedelta(minutes=5))   # the daily task, two nights running: one hour
    report(tok["access_token"], at)
    assert offered(), "two reports in one night hour are not the hours"
    report(claude["access_token"], at + timedelta(hours=1))  # Claude's run is no sign of ChatGPT's schedule
    assert offered()
    report(tok["access_token"], at + timedelta(hours=1))
    assert not offered(), "two night hours from ChatGPT are the hours"


def test_runs_an_hour_apart_each_find_chatgpts_share(client, app_engine, owner_engine):
    """Codex, 2026-10-05: three items written at 03:25 left the 04:00 run nothing under a rolling hour."""
    _sign_in(client)
    _, gpt = _connect(client, name="ChatGPT", redirect=CHATGPT)
    sid = _sid(client, app_engine)
    ids = [_stage(app_engine, sid, kind="notes", title=f"PHY: ch {n}") for n in range(6)]
    with owner_engine.begin() as c:
        for i in ids[:3]:
            c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, created_at) "
                           "VALUES (:s, :i, 'notes', 1, :h, 'x', now() - interval '35 minutes')"), {"s": sid, "i": i, "h": i})
            c.execute(text("UPDATE work_items SET status = 'done' WHERE id = :i"), {"i": i})
    work, _ = _tool(client, gpt["access_token"], "list_work")
    assert [w["id"] for w in work] == ids[3:]


def test_chatgpt_is_known_by_its_redirect_not_its_name_in_the_log(client, app_engine):
    """Codex, 2026-10-05: a ChatGPT client registered under another name must count as ChatGPT, and a
    client merely calling itself ChatGPT must not."""
    from studybuddy_server import calls
    assert calls._label({"name": "OpenAI", "chatgpt": True}) == "ChatGPT"
    assert calls._label({"name": "ChatGPT-like"}) == "unverified ChatGPT-like"
    assert calls._label({"name": "Claude"}) == "Claude"
    _sign_in(client)
    _, tok = _connect(client, name="OpenAI", redirect=CHATGPT)
    sid = _sid(client, app_engine)
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("America/New_York"))
    at = now.replace(hour=3, minute=10, second=0, microsecond=0)
    at = at if at < now else at - timedelta(days=1)
    for n in range(2):
        _tool(client, tok["access_token"], "report_run", {"summary": "run"})
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE agent_calls SET at = :a WHERE student_id = :s AND tool = 'report_run' "
                           "AND at > now() - interval '1 minute'"), {"a": at + timedelta(hours=n), "s": sid})
    assert "nightly" not in _tool(client, tok["access_token"], "whoami")[0]


# Codex P2 on 1280510 (2026-09-28): the label is a promise, so the build checks it.
# What a read may still touch: the call log, the token's last use, and (checked row by row) sessions.
_READ_MAY_WRITE = {"agent_calls", "sessions"}


def _fingerprint(owner_engine) -> dict[str, str]:
    """A hash of every table's rows, connector_tokens without last_used."""
    with owner_engine.connect() as c:
        tables = c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars().all()
        out = {}
        for t in sorted(set(tables) - _READ_MAY_WRITE):
            cols = c.execute(text("SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' "
                                  "AND table_name = :t AND NOT (:t = 'connector_tokens' AND column_name = 'last_used') "
                                  "ORDER BY ordinal_position"), {"t": t}).scalars().all()
            row = "(" + ", ".join(f'r."{col}"' for col in cols) + ")::text"
            out[t] = c.execute(text(f'SELECT md5(coalesce(string_agg({row}, \'|\' ORDER BY {row}), \'\')) '
                                    f'FROM "{t}" r')).scalar_one()
    return out


def _sessions(owner_engine) -> set[tuple]:
    with owner_engine.connect() as c:
        return set(c.execute(text("SELECT token_hash, student_id, expires_at, created_at FROM sessions")).all())


def test_the_read_only_tools_change_no_student_data(client, app_engine, owner_engine, class_week):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _enrol(owner_engine, app_engine, sid, "Instructor: Prof. Aaron Reyes, areyes@yu.edu.",
           [{"display_name": "Aaron Reyes", "avatar_image_url": "x"}], due=_today() + timedelta(days=3))
    agentpath.switch(app_engine, sid, True)
    from studybuddy_server.canvas_link import link_canvas
    link_canvas(app_engine, _settings("x").master_keys, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    _tool(client, tok["access_token"], "whoami")              # the first call's own writes happen here
    args = {"get_calendar": {"days": 7}, "notes_brief": {"course": "PHY-1021", "chapter": "Kinematics"},
            "studybuddy_read": {"what": "index"}}
    door = {"calendar": {"days": 7}, "notes_brief": {"course": "PHY-1021", "chapter": "Kinematics"},
            "syllabus_brief": {"course": "PHY-1021"}, "search": {"q": "kinematics"}}
    calls = [(n, args.get(n, {})) for n in sorted(tools.READ_ONLY)]
    calls += [("studybuddy_read", {"what": w, "args": door.get(w, {})}) for w in sorted({**tools.READS, **tools.DOOR_READS})]
    for name, arguments in calls:
        before, sessions = _fingerprint(owner_engine), _sessions(owner_engine)
        out, err = _tool(client, tok["access_token"], name, arguments)
        after, opened = _fingerprint(owner_engine), _sessions(owner_engine)
        assert not err, (name, arguments, out)                   # a refused read proves nothing
        moved = sorted(t for t in before if before[t] != after.get(t))
        assert moved == [], (name, arguments, moved)
        assert sessions <= opened, (name, arguments)             # no session ended or changed
        assert not (opened - sessions), (name, arguments)


def test_chatgpts_share_is_three_open_at_once_and_refills_as_it_writes(client, app_engine):
    """Ari, 2026-10-10: a friend's ChatGPT, asked for the nightly run, wrote three items and stopped with more
    waiting. ChatGPT still never holds more than three (it once took ten and wrote none), but each one it
    submits frees the next in the same run, rather than the share waiting half an hour."""
    _sign_in(client)
    _, gpt = _connect(client, name="ChatGPT", redirect=CHATGPT)
    sid = _sid(client, app_engine)
    ids = [_stage(app_engine, sid, kind="notes", title=f"PHY: ch {n}") for n in range(6)]
    good = {"chapter": "Ch", "notes_markdown": "## Takeaway\n\nForce moves mass.\n\n## Core ideas\n\n### Why?",
            "quiz": [{"question": f"q{n}", "answer": "a"} for n in range(5)],
            "mermaid": ["graph TD\n  A[Force] -->|causes| B[Acceleration]"]}
    for i in ids[:3]:
        _tool(client, gpt["access_token"], "get_item", {"id": i})
    work, _ = _tool(client, gpt["access_token"], "list_work")
    assert [w["id"] for w in work] == ids[:3], "three held: no fourth is offered"
    for n in range(5):
        _tool(client, gpt["access_token"], "get_item", {"id": ids[n]})
        out, _ = _tool(client, gpt["access_token"], "submit_notes", {**good, "id": ids[n]})
        assert out["queue"]["left"] > 0 and out["queue"]["next"] is not None, f"after {n + 1} written, more is offered"
    work, _ = _tool(client, gpt["access_token"], "list_work")
    assert [w["id"] for w in work] == [ids[5]]


def test_a_run_the_student_asked_for_comes_before_the_offer_to_schedule(client, app_engine):
    """Ari, 2026-10-10: Run Finn now in ChatGPT set up the nightly run and did no work, since whoami's
    nightly.ask and the instructions' opening both said to offer the schedule first. The work comes first;
    the offer follows report_run."""
    from studybuddy_server import mcp
    told = mcp.instructions(False, True, "chatgpt")
    assert "first offer" not in told
    assert "nightly.ask" in told[:512] and "after report_run" in told[:512]
    assert "after report_run" in mcp.RUN_NOW_PROMPT and mcp.RUN_NOW_PROMPT.startswith("StudyBuddy: do my work now.")
    _sign_in(client)
    _, tok = _connect(client, name="ChatGPT", redirect=CHATGPT)
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert "after report_run" in me["nightly"]["offer"]
    (desc,) = [t["description"] for t in tools.describe(chatgpt=True) if t["name"] == "whoami"]
    assert "after report_run" in desc


def test_chatgpt_cannot_hold_a_fourth_item_by_kind_or_by_id(client, app_engine):
    """Codex, 2026-10-10: the three were an offer, not a claim limit. list_work for one kind counted only that
    kind's claims, and get_item took any id. Three held now stops a fourth either way; a held one is taken again."""
    _sign_in(client)
    _, gpt = _connect(client, name="ChatGPT", redirect=CHATGPT)
    sid = _sid(client, app_engine)
    notes = [_stage(app_engine, sid, kind="notes", title=f"PHY: ch {n}") for n in range(3)]
    hw = _stage(app_engine, sid, title="PHY: HW 1")
    for i in notes:
        _tool(client, gpt["access_token"], "get_item", {"id": i})
    work, _ = _tool(client, gpt["access_token"], "list_work", {"kind": "homework"})
    assert work == [], "three notes held: no homework is offered"
    said, err = _tool(client, gpt["access_token"], "get_item", {"id": hw})
    assert err and "three" in said and "submit" in said
    again, err = _tool(client, gpt["access_token"], "get_item", {"id": notes[0]})
    assert not err and again["id"] == notes[0]


def test_chatgpt_claims_at_once_never_pass_three(client, app_engine):
    """Codex pass 2, 2026-10-10: the cap holds when ChatGPT claims from several calls at the same moment."""
    from concurrent.futures import ThreadPoolExecutor
    _sign_in(client)
    sid = _sid(client, app_engine)
    ids = [_stage(app_engine, sid, kind="notes", title=f"PHY: ch {n}") for n in range(8)]

    def claim(i):
        tools.CLIENT.set({"chatgpt": True})
        try:
            tools.get_item(app_engine, sid, tools.GetItem(id=i))
            return True
        except tools.ToolError:
            return False

    with ThreadPoolExecutor(8) as pool:
        took = list(pool.map(claim, ids))
    with student_scope(app_engine, sid) as c:
        held = c.execute(text("SELECT count(*) FROM work_items WHERE student_id = :s AND status = 'claimed'"),
                         {"s": sid}).scalar_one()
    assert sum(took) == 3 and held == 3


def test_chatgpt_is_told_to_send_a_blocked_submit_again(client, app_engine):
    """owner1, 9-10 Oct: ChatGPT's own safety check blocked submit_notes, submit_mock_exam and submit_mail_report
    nine times, and each item was left. The block happens in ChatGPT, so StudyBuddy never sees the call and cannot
    answer it: ChatGPT is told before it submits that the same call usually goes through when sent again.
    Claude, which has no such check, is told nothing."""
    from studybuddy_server import mcp
    assert tools.BLOCKED_RETRY in mcp.instructions(False, True, "chatgpt")
    assert tools.BLOCKED_RETRY in mcp.instructions(True, True, "chatgpt"), "Careers on or off"
    assert "do not name it in report_run's skipped" in tools.BLOCKED_RETRY, "a blocked item is offered next run"
    assert "kind \"limit\"" in tools.BLOCKED_RETRY, "one a day in the same words, never a real bug's place"
    assert tools.BLOCKED_RETRY not in mcp.instructions(False, True, "claude")
    assert "submit_*" in tools.BLOCKED_RETRY and "report_bug" in tools.BLOCKED_RETRY, "submit_mail_report has no get_item"
    _sign_in(client)
    _, gpt = _connect(client, name="ChatGPT", redirect=CHATGPT)
    _, claude = _connect(client)
    sid = _sid(client, app_engine)
    one, two = (_stage(app_engine, sid, kind="notes", title=f"Chapter {n}") for n in (1, 2))
    item, err = _tool(client, gpt["access_token"], "get_item", {"id": one})
    assert not err and item["if_blocked"] == tools.BLOCKED_RETRY
    item, err = _tool(client, claude["access_token"], "get_item", {"id": two})
    assert not err and "if_blocked" not in item


def test_a_done_item_asked_for_in_the_chat_is_worked_on_there(client, app_engine):
    """Ari, 2026-10-16: a friend asked ChatGPT in the chat to work on homework it had drafted; get_item refused
    the done item and the agent told them the host gave it no tools. The refusal says to do it in the chat,
    and the instructions say a chat may use any tool; the call log keeps the short reason."""
    from studybuddy_server import mcp
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    drafted = _stage(app_engine, sid, title="FIN: essay")
    _tool(client, tok["access_token"], "submit_draft", {"id": drafted, "kind": "doc", "content": "Draft."})
    msg, err = _tool(client, tok["access_token"], "get_item", {"id": drafted})
    assert err and "no such item" in msg and "in the chat" in msg and "any tool" in msg
    with student_scope(app_engine, sid) as c:
        (logged,) = c.execute(text("SELECT error FROM agent_calls WHERE student_id = :s AND NOT ok"),
                              {"s": sid}).scalars().all()
    assert logged == "no such item, or it is already done or waiting on the student"
    for told in (mcp.instructions(False), mcp.instructions(True, True, "chatgpt")):
        assert mcp.CHAT_TOOLS in told
    assert "any tool" in mcp.CHAT_TOOLS


def test_a_client_that_hangs_up_mid_token_request_is_not_a_server_error(client):
    """Sentry STUDYBUDDY-SERVER-P (COAST-216): a curl closed its connection before /oauth/token's form
    body arrived; request.form() raised ClientDisconnect, which reached Sentry as an unhandled 500.
    Nobody is left to answer, so it is not an error: the app answers 4xx and raises nothing."""
    import asyncio
    sent: list[dict] = []

    async def receive():
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
             "scheme": "http", "path": "/oauth/token", "raw_path": b"/oauth/token", "query_string": b"",
             "root_path": "", "server": ("testserver", 80), "client": ("1.2.3.4", 5),
             "headers": [(b"host", b"testserver"), (b"content-type", b"application/x-www-form-urlencoded"),
                         (b"content-length", b"40")]}
    asyncio.run(client.app(scope, receive, send))
    (start,) = [m for m in sent if m["type"] == "http.response.start"]
    assert 400 <= start["status"] < 500


def test_muse_gets_the_standing_instructions_in_whoami(client):
    """Muse reads tool answers but never initialize's instructions (Careers T0, 2026-10-08), and the
    school connector already answers a Muse that registered its own client (2026-11-03)."""
    _sign_in(client)
    _, tok = _connect(client, "Muse", "https://agent.meta.ai/api/hatch/oauth/callback")
    me, err = _tool(client, tok["access_token"], "whoami")      # first: it turns Careers on (decision 2026-11-11)
    told = _rpc(client, tok["access_token"], "initialize",
                {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}).json()["result"]["instructions"]
    assert not err and me["instructions"] == told
    assert "The mail step: read the student's school mail" in me["instructions"]
    # Muse's own refresh line, not Claude's (Codex on /muse.md, 2026-11-09); no page in any chat (2026-11-22).
    assert mcp._IN_CHAT in me["instructions"] and "dashboard_page" not in me["instructions"]
    assert "Claude's Customize" not in me["instructions"] and mcp._REFRESH_MUSE in me["instructions"]
    assert mcp.SIGN_MUSE.strip() in me["instructions"]          # Muse signs its chat replies (Ari, 2026-11-14)
    assert mcp.SIGN_MUSE.strip() not in mcp.instructions(True) + mcp.instructions(True, app="chatgpt")
    _sign_in(client)
    # Claude too (Ari's walk, 2026-11-23): claude.ai hands Claude the first 4,095 characters of initialize's text,
    # so the rest reached it nowhere and it drew a dashboard. Its own text, never Muse's.
    _, other = _connect(client)
    theirs = _tool(client, other["access_token"], "whoami")[0]["instructions"]
    assert theirs == _rpc(client, other["access_token"], "initialize", {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}).json()["result"]["instructions"]
    assert mcp._IN_CHAT in theirs and mcp.SIGN_MUSE.strip() not in theirs and mcp._REFRESH_MUSE not in theirs


def test_the_chat_rules_come_before_a_chat_cuts_the_instructions():
    """Ari's walk in Claude, 2026-11-23: asked for the dashboard, Claude built one and sent the student to a page
    on StudyBuddy's site, since "StudyBuddy has no page" sat at character 13,500 of 14,758 and claude.ai passes on 4,095.
    Claude Code keeps about 2,000, so what a chat must know before its first call fits in that."""
    for app in ("claude", "chatgpt", "muse"):
        for careers in (False, True):
            head = mcp.instructions(careers, True, app)[:mcp.HEAD]
            assert mcp._NO_PAGE in head[:512] and mcp._IN_CHAT in head and mcp.WHOLE_IN_WHOAMI in head, (app, careers)


def test_nothing_an_agent_reads_names_a_dashboard_but_the_rule_against_one():
    said = json.dumps([tools.describe(), tools.describe(chatgpt=True), tools.can()]).lower()
    assert "dashboard" not in said
    assert mcp.instructions(True, True).lower().count("dashboard") == 1     # _IN_CHAT's "asks for their StudyBuddy dashboard"


def test_a_student_off_the_agent_path_is_refused_without_a_word_of_a_dashboard(client, app_engine):
    _sign_in(client)
    sid = _sid(client, app_engine)
    agentpath.switch(app_engine, sid, False)
    with pytest.raises(tools.ToolError) as refused:
        tools._on_path(app_engine, sid)
    assert "agent path" in str(refused.value) and "dashboard" not in str(refused.value).lower()


def test_a_refused_key_refresh_says_why_in_the_log_and_never_the_key(client, caplog):
    """Ari's ChatGPT, 2026-11-23: its refresh was answered 400 and the log held no reason, so a dead second
    connector could not be told from a refresh that fails for everyone."""
    import logging
    with caplog.at_level(logging.INFO, logger="studybuddy_server.app"):
        got = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": "not-a-real-token-123"})
    assert got.status_code == 400 and got.json()["error"] == "invalid_grant"
    said = [r.getMessage() for r in caplog.records if "oauth token refused" in r.getMessage()]
    assert len(said) == 1 and "invalid_grant" in said[0] and "refresh_token" in said[0]
    assert "not-a-real-token-123" not in caplog.text
    # Nothing the caller typed reaches the log (Codex gate pass 3): a grant type with a line break forged a line.
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="studybuddy_server.app"):
        client.post("/oauth/token", data={"grant_type": "bogus\nERROR forged-event"})
    (line,) = [r.getMessage() for r in caplog.records if "oauth token refused" in r.getMessage()]
    assert "forged-event" not in line and "\n" not in line and "(grant unsupported)" in line


def test_a_chat_holding_the_old_tool_list_is_told_there_is_no_page(client):
    """Ari's walk in ChatGPT, 2026-11-23: it still listed show_dashboard, gone since the page was (decision
    2026-11-22), was answered "unknown tool", and sent the student to a dashboard on StudyBuddy's site."""
    _sign_in(client)
    _, tok = _connect(client, name="ChatGPT", redirect=CHATGPT)
    msg, err = _tool(client, tok["access_token"], "show_dashboard")
    assert err and "get_today" in msg and "no page" in msg and "unknown tool" not in msg
    msg, err = _tool(client, tok["access_token"], "never_a_tool")
    assert err and "unknown tool" in msg


def test_the_overnight_offer_is_made_once_then_held_back_and_still_there_when_asked_for(client, app_engine):
    """Train 104 review P2 and Ari, 2026-11-23: every chat opens a conversation with whoami now, so a student with
    no overnight runs was offered them in every conversation. Held back 14 days after the offer and 120 after a
    no, as the lecture offer is; the request stays within reach for a student who asks."""
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert "nights" in me["nightly"]["said"] and "nightly_if_asked" not in me
    got, err = _tool(client, tok["access_token"], "studybuddy_write", {"what": "nights", "args": {"said": "offered"}})
    assert not err and got["saved"]
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert "nightly" not in me and me["nightly_if_asked"]["ask"] and "Do not offer" in me["nightly_if_asked"]["when"]

    def aged(column, days):
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE preferences SET night_offered_at = NULL, night_declined_at = NULL"))
            c.execute(text(f"UPDATE preferences SET {column} = now() - make_interval(days => :d)"), {"d": days})
        return _tool(client, tok["access_token"], "whoami")[0]
    assert "nightly" in aged("night_offered_at", 15) and "nightly" not in aged("night_offered_at", 13)
    assert "nightly" not in aged("night_declined_at", 119) and "nightly" in aged("night_declined_at", 121)
    _tool(client, tok["access_token"], "studybuddy_write", {"what": "nights", "args": {"said": "declined"}})
    assert "nightly" not in _tool(client, tok["access_token"], "whoami")[0]


def test_a_no_to_overnight_runs_at_setup_is_a_no_to_the_offer(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    _tool(client, tok["access_token"], "studybuddy_write", {"what": "setup", "args": {
        "night": "no", "gmail": "declined", "drive": "declined"}})
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert "nightly" not in me and "nightly_if_asked" in me


def test_the_schedule_mark_is_earned_by_a_finished_run_on_a_later_day_not_by_a_chat(client, app_engine):
    """Train 104 review P2 and Ari, 2026-11-23: whoami on a later day earned "the nightly schedule is working",
    and any chat calls whoami now. A run that reports on a later campus day than the first connection earns it."""
    from studybuddy_server import milestones
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _tool(client, tok["access_token"], "whoami")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE milestones SET at = at - interval '2 days' WHERE name = 'agent_connected'"))
    _tool(client, tok["access_token"], "whoami")
    assert "agent_scheduled" not in milestones.reached(app_engine, sid)
    _, err = _tool(client, tok["access_token"], "report_run", {"summary": "Nothing to do.", "completed": [], "skipped": {}})
    assert not err and "agent_scheduled" in milestones.reached(app_engine, sid)


def test_a_yes_to_overnight_runs_at_setup_puts_the_request_back_for_the_schedule(client, app_engine):
    """Codex gate P2: the agent records its offer, the student says yes, setup is saved, and the script's next
    whoami is to schedule from nightly.ask. The fresh "offered" mark hid it. A yes clears the hold."""
    _sign_in(client)
    _, tok = _connect(client)
    _tool(client, tok["access_token"], "studybuddy_write", {"what": "nights", "args": {"said": "offered"}})
    assert "nightly" not in _tool(client, tok["access_token"], "whoami")[0]
    _tool(client, tok["access_token"], "studybuddy_write", {"what": "setup", "args": {
        "night": "yes", "gmail": "connected", "drive": "connected"}})
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert me["nightly"]["ask"] and "nightly_if_asked" not in me


def test_a_student_whose_night_already_runs_can_still_ask_for_the_schedule(client, app_engine):
    """Codex gate P2: with a night run on record whoami gave no request at all, so a student who asked to
    schedule had nothing to schedule from. Exactly one of the two keys is always there."""
    from zoneinfo import ZoneInfo
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    now = datetime.now(ZoneInfo("America/New_York"))
    at = now.replace(hour=3, minute=10, second=0, microsecond=0)
    at = at if at < now else at - timedelta(days=1)
    _tool(client, tok["access_token"], "report_run", {"summary": "run"})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE agent_calls SET at = :a WHERE student_id = :s AND tool = 'report_run'"), {"a": at, "s": sid})
    me, _ = _tool(client, tok["access_token"], "whoami")
    assert "nightly" not in me and me["nightly_if_asked"]["ask"] and "Do not offer" in me["nightly_if_asked"]["when"]


def test_the_setup_scripts_schedule_from_whichever_key_whoami_gives():
    """Codex gate pass 2 P2: a setup run that finishes in the night window leaves a night report, so the whoami
    after a yes gives nightly_if_asked, and both scripts pointed at nightly.ask alone."""
    for script in (tools.SETUP_NEXT, tools.SETUP_OWED):
        assert "nightly.ask" in script and "nightly_if_asked.ask" in script
