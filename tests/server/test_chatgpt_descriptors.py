"""Descriptor effects include the MCP wrapper, not just a retrieval handler."""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
import uuid

import pytest

from studybuddy_server import calls, mcp, oauth, scopes, tools



def _listed(identity=None, **params):
    """The school's part of the list: Careers' own tools follow it, unchanged for every client (decision 2026-11-22)."""
    got = mcp.handle(None, uuid.uuid4(), {
        "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": params,
    }, identity)["result"]["tools"]
    careers = mcp.careers_tools(chatgpt=bool((identity or {}).get("chatgpt")))
    assert got[len(got) - len(careers):] == careers
    return got[:len(got) - len(careers)]


def test_claude_descriptors_stay_exactly_as_before():
    listed = _listed({"name": "Claude"})
    assert listed == tools.describe() == _listed()
    for tool in listed:
        name = tool["name"]
        model, _, desc = tools.REGISTRY[name]
        assert tool["description"] == desc
        assert tool["annotations"] == {"readOnlyHint": name in tools.READ_ONLY}
        assert tool["inputSchema"] == (model.model_json_schema() if model else {"type": "object", "properties": {}})
        assert "_meta" not in tool          # no widget (2026-11-22)


def test_only_authenticated_client_selection_changes_descriptors():
    legacy = tools.describe()
    assert _listed({"name": "ChatGPT"}, chatgpt=True, clientInfo={"name": "ChatGPT"}) == legacy
    assert _listed(None, client={"chatgpt": True}) == legacy
    gpt = _listed({"name": "Anything", "chatgpt": True})
    assert gpt == tools.describe(chatgpt=True) and gpt != legacy
    # Refreshing descriptors cannot change a handler, schema or widget capability.
    for old, new in zip(legacy, gpt, strict=True):
        assert {k: v for k, v in old.items() if k not in {"annotations", "description"}} == {
            k: v for k, v in new.items() if k not in {"annotations", "description"}}
    assert tools.describe() == legacy, "ChatGPT's list must not mutate Claude's"


@pytest.mark.parametrize("uris,expected", [
    (["https://chatgpt.com/connector_platform_oauth_redirect"], True),
    (["https://chatgpt.com/a", "https://chatgpt.com/b"], True),
    (["https://claude.ai/cb"], False),
    (["https://chatgpt.com/cb", "https://claude.ai/cb"], False),
    (["https://chatgpt.com.evil.example/cb"], False),
    (["https://evil.example@chatgpt.com/cb"], False),
    (["https://evil.example\\@chatgpt.com/cb"], False),
    (["https://chatgpt.com:443/cb"], False),
    ([], False),
])
def test_existing_oauth_classification_selects_the_list(monkeypatch, uris, expected):
    # scopes: a fully-scoped grant, so this test stays about ChatGPT
    # classification; a restricted grant is served a different whoami
    # description by design (scopes.py's hygiene rule, test_scopes.py).
    row = SimpleNamespace(client_id="registered", client_name="ChatGPT", redirect_uris=uris,
                          scopes=sorted(scopes.FULL))
    class Connection:
        def execute(self, statement, parameters):
            assert parameters == {"h": oauth._hash("actual-token")}
            return SimpleNamespace(first=lambda: row)
    @contextmanager
    def scope(engine, sid):
        yield Connection()
    monkeypatch.setattr(oauth, "student_scope", scope)
    identity = oauth.bearer_client(None, uuid.uuid4(), "Bearer actual-token")
    assert bool(identity.get("chatgpt")) is expected
    assert _listed(identity) == tools.describe(chatgpt=expected)


def test_effects_cover_all_tools_and_keep_broad_doors_conservative():
    listed = {t["name"]: t for t in tools.describe(chatgpt=True)}
    assert listed.keys() == tools.REGISTRY.keys() == tools.CHATGPT_EFFECTS.keys()
    for name, tool in listed.items():
        # Reads stay read-only for ChatGPT too (Ari, 2026-10-07).
        assert tool["annotations"]["readOnlyHint"] is (name in tools.READ_ONLY)
        assert set(tool["annotations"]) == {"readOnlyHint", "destructiveHint", "openWorldHint", "idempotentHint"}
        if name in tools.READ_ONLY:
            assert tool["annotations"]["destructiveHint"] is False
        # ChatGPT's text is added to each tool's own description, never in place of it,
        # except where CHATGPT_DESCRIPTIONS replaces it.
        if name not in tools.CHATGPT_DESCRIPTIONS:
            assert tool["description"].startswith(tools.REGISTRY[name][2])
        assert "free trial" not in tool["description"]
    assert listed["studybuddy_write"]["annotations"] == {"readOnlyHint": False, "destructiveHint": True,
                                                    "openWorldHint": True, "idempotentHint": False}
    # A scheduled run has nobody to approve a destructive call, so ChatGPT blocked these (2026-10-22): versioned
    # and additive writes are not destructive.
    for name in ("submit_notes", "submit_draft", "submit_mock_exam", "submit_handed_notes"):
        assert listed[name]["annotations"] == {"readOnlyHint": False, "destructiveHint": False,
                                               "openWorldHint": False, "idempotentHint": True}
        assert "earlier versions are kept" in listed[name]["description"]
        assert "replacement" not in listed[name]["description"]
    for name in ("submit_mail_report", "report_run", "report_apps"):
        assert listed[name]["annotations"]["destructiveHint"] is False
        assert listed[name]["annotations"]["openWorldHint"] is False
    for name in ("submit_timetable", "submit_prior_gpa", "submit_form", "report_fill"):
        assert listed[name]["annotations"]["destructiveHint"] is True, "settings and external submits stay conservative"
    assert listed["submit_job_leads"]["annotations"]["openWorldHint"] is False, "TypeSafe is a bounded scoring API"
    assert listed["get_application"]["annotations"]["openWorldHint"] is False, "returns information; it never fills a site"
    assert "student's agreement" in listed["whoami"]["description"]
    assert "one hour" in listed["get_item"]["description"]
    assert "show_dashboard" not in listed


def test_a_tool_missing_from_the_effects_is_listed_conservatively(monkeypatch):
    monkeypatch.setitem(tools.REGISTRY, "new_tool", (None, None, "Something new."))
    listed = {t["name"]: t for t in tools.describe(chatgpt=True)}
    assert listed["new_tool"]["annotations"] == {"readOnlyHint": False, "destructiveHint": True,
                                                 "openWorldHint": True, "idempotentHint": False}


def test_report_apps_is_its_own_tool_and_the_instructions_name_it():
    assert tools.REGISTRY["report_apps"][0] is tools.ChatApps
    assert tools.REGISTRY["report_apps"][1] is tools.DOOR_WRITES["apps"][1]
    assert "report_apps" in mcp.INSTRUCTIONS


@pytest.mark.parametrize("tool,arguments,activates,logged", [
    ("get_courses", {}, True, True), ("get_item", {}, True, True),
    ("whoami", {}, True, True), ("show_dashboard", {}, True, True),
    ("studybuddy_read", {"what": "notes_brief"}, True, True),
    # The page's doors are deleted (2026-11-22-the-dashboard-code-is-deleted): a stale page's call is logged under
    # the door, as any `what` StudyBuddy does not have, and counts as the agent's.
    ("studybuddy_read", {"what": "page"}, True, True),
    ("studybuddy_write", {"what": "form"}, True, True),
    ("studybuddy_read", {"what": "run"}, True, True),
    ("studybuddy_write", {"what": "nudge"}, True, True),
])
def test_actual_call_log_activation_and_page_exceptions(monkeypatch, tool, arguments, activates, logged):
    sid, statements, opened = uuid.uuid4(), [], []
    class Connection:
        def execute(self, statement, parameters):
            sql = str(statement)
            statements.append(sql)
            return SimpleNamespace(scalar=lambda: "record_milestone" in sql)
    @contextmanager
    def scope(engine, student):
        assert student == sid
        yield Connection()
    monkeypatch.setattr(calls, "student_scope", scope)
    monkeypatch.setattr(calls, "ON_CONNECTED", opened.append)
    monkeypatch.setattr(calls, "KEPT", SimpleNamespace(allow=lambda _: True))
    calls.record(None, sid, tool, arguments, None, {"chatgpt": True})
    assert bool(statements) is logged
    assert opened == ([sid] if activates else [])
    if logged:
        assert ("record_milestone" in statements[0]) is activates


def test_claim_lifetimes_and_public_share_route_boundaries():
    for client, lifetime in (({"chatgpt": True}, timedelta(hours=1)), (None, timedelta(hours=6))):
        token = tools.CLIENT.set(client)
        try:
            assert tools._claim() == lifetime
        finally:
            tools.CLIENT.reset(token)


@pytest.mark.parametrize("name,redirect,also,chatgpt", [
    ("Anything", "https://chatgpt.com/connector_platform_oauth_redirect", (), True),
    ("ChatGPT", "https://claude.ai/api/mcp/auth_callback", (), False),
    ("ChatGPT", "https://chatgpt.com/connector_platform_oauth_redirect",
     ("https://claude.ai/api/mcp/auth_callback",), False),
])
def test_tools_list_after_real_oauth_exchange(client, name, redirect, also, chatgpt):
    # Local integration only: the fixture simulates Google; no live credentials.
    from tests.server.test_connector import _connect, _rpc, _sign_in
    _sign_in(client)
    _, token = _connect(client, name, redirect, also)
    response = _rpc(client, token["access_token"], "tools/list", {
        "chatgpt": not chatgpt, "clientInfo": {"name": "ChatGPT", "chatgpt": True},
    })
    assert response.status_code == 200
    assert response.json()["result"]["tools"] == tools.describe(chatgpt=chatgpt) + mcp.careers_tools(chatgpt=chatgpt)


@pytest.fixture
def client(app_engine, migrated_db):
    from tests.server.test_connector import client as connector_client
    # Reuse the existing local OAuth fixture without applying that module's old_path mark.
    return connector_client.__wrapped__(app_engine, migrated_db)


def test_chatgpt_studybuddy_write_says_what_it_does_without_classing_or_authorising_itself():
    # ChatGPT flagged the old wording as a Suspicious Instruction (2026-10-08).
    gpt = {t["name"]: t["description"] for t in tools.describe(chatgpt=True)}["studybuddy_write"]
    for phrase in ("small", "undoable", "Only on", "own word", "Not every"):
        assert phrase not in gpt
    assert "whoami's `can`" in gpt
    assert tools.CHATGPT_DESCRIPTIONS.keys() == {"studybuddy_write"}
    # The consent rules ChatGPT's text no longer carries stay with each operation.
    does = {c["what"]: c["does"] for c in tools.can() if c["door"] == "studybuddy_write"}
    assert "Only on the student's word" in does["grade_card"]
    # Claude's keeps its consent rule.
    claude = {t["name"]: t["description"] for t in tools.describe()}["studybuddy_write"]
    assert "Only on the student's own word" in claude
