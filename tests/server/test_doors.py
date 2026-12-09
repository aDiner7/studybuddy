"""The two doors (decision 2026-10-02, a tool list that never has to change):
studybuddy_read and studybuddy_write take a `what`, so something new in StudyBuddy is a new
`what` and never a new tool, which a student's Claude would not see until its
tool list was refreshed. whoami says what exists, because an answer is live."""
import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import text

from studybuddy_server import calls, mcp, tools
from studybuddy_server.dashboard import CAMPUS
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401
from tests.server.test_shell_tools import _card, _due_on


def test_a_read_through_the_door_is_the_named_tools_own_answer(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    card = _card(app_engine, sid)
    read = lambda what, **args: tools.call(app_engine, sid, "studybuddy_read", {"what": what, "args": args})   # noqa: E731
    assert read("today") == tools.call(app_engine, sid, "get_today", {})
    assert read("grades") == tools.call(app_engine, sid, "get_grades", {})
    assert read("calendar", days=3) == tools.call(app_engine, sid, "get_calendar", {"days": 3})
    assert read("cards", course="PHY-1021")["cards"][0]["id"] == str(card)
    assert read("notes_brief", course="PHY-1021", chapter="Waves")["chapter"] == "Waves"
    assert tools.call(app_engine, sid, "studybuddy_read", {"what": "today"}) == read("today"), "args may be left out"


def test_the_door_refuses_what_it_does_not_have_and_arguments_that_do_not_fit(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with pytest.raises(tools.ToolError, match="StudyBuddy has nothing called 'weather' to read. It has: .*today"):
        tools.call(app_engine, sid, "studybuddy_read", {"what": "weather"})
    with pytest.raises(tools.ToolError, match="invalid arguments: days"):
        tools.call(app_engine, sid, "studybuddy_read", {"what": "calendar", "args": {"days": 0}})
    with pytest.raises(tools.ToolError, match="StudyBuddy has nothing called 'today' to write"):
        tools.call(app_engine, sid, "studybuddy_write", {"what": "today"})


def test_the_read_door_cannot_write(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    card = _card(app_engine, sid)
    with pytest.raises(tools.ToolError, match="nothing called 'grade_card' to read"):
        tools.call(app_engine, sid, "studybuddy_read", {"what": "grade_card", "args": {"card_id": str(card), "grade": "good"}})
    assert _due_on(app_engine, sid, card) == date(2026, 9, 14), "untouched"
    assert set(tools.READS.values()) <= tools.READ_ONLY, "every read behind the door is a read-only tool"
    assert not set(tools.WRITES.values()) & tools.READ_ONLY
    # Small and undoable only: what a student hands in, or files under their name, keeps its own tool.
    assert set(tools.WRITES) == {"grade_card"}


def test_a_write_through_the_door_is_the_named_tools_own_rule(client, app_engine, owner_engine, two_students):
    sid = _seed(owner_engine, app_engine, client)
    card = _card(app_engine, sid)
    for who, which in ((two_students[1], card), (sid, uuid.uuid4())):
        with pytest.raises(tools.ToolError, match="no such card"):
            tools.call(app_engine, who, "studybuddy_write", {"what": "grade_card", "args": {"card_id": str(which), "grade": "good"}})
    got = tools.call(app_engine, sid, "studybuddy_write", {"what": "grade_card", "args": {"card_id": str(card), "grade": "good"}})
    assert got == {"graded": True, "due": 0}
    assert (_due_on(app_engine, sid, card) - datetime.now(CAMPUS).date()).days == 4


def test_the_free_week_still_gates_what_is_behind_the_door(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:      # a fresh account's week has not started
        assert c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar_one() != "active"
    args = {"what": "notes_brief", "args": {"course": "PHY-1021", "chapter": "Waves"}}
    with pytest.raises(tools.ToolError, match="has not started"):
        tools.call(app_engine, sid, "studybuddy_read", args, paywall="https://studybuddy.test")
    assert tools.call(app_engine, sid, "studybuddy_read", {"what": "grades"}, paywall="https://studybuddy.test")["courses"]


def test_whoami_says_what_exists_because_an_answer_is_live(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    me = tools.call(app_engine, sid, "whoami", {})
    assert me["tools"] == list(tools.REGISTRY)
    can = {c["what"]: c for c in me["can"]}
    assert set(can) == (set(tools.READS) | set(tools.WRITES) | set(tools.DOOR_READS) | set(tools.DOOR_WRITES))
    assert can["today"]["door"] == "studybuddy_read" and can["grade_card"]["door"] == "studybuddy_write"
    assert can["calendar"]["args"] == {"days": "integer"} and can["today"]["args"] == {}
    assert set(can["grade_card"]["args"]) == {"card_id", "grade"} and all(c["does"] for c in me["can"])
    assert tools.call(app_engine, sid, "studybuddy_read", {"what": "index"}) == {"can": me["can"], "tools": me["tools"]}


def test_the_doors_are_listed_marked_and_the_agent_is_told_how_new_things_arrive(client, app_engine):
    listed = {t["name"]: t for t in tools.describe()}
    assert listed["studybuddy_read"]["annotations"] == {"readOnlyHint": True}
    assert listed["studybuddy_write"]["annotations"] == {"readOnlyHint": False}
    assert not {"studybuddy_read", "studybuddy_write"} & tools.DRAFTING, "the gate is the named tool's, behind the door"
    told = mcp.INSTRUCTIONS
    assert "whoami's `can`" in told and "never as a new tool" in told
    assert "Refresh tools list" in told and "tell the student once" in told


def test_the_call_log_names_what_was_done_not_the_door(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)

    def last():
        with student_scope(app_engine, sid) as c:
            return c.execute(text("SELECT tool FROM agent_calls ORDER BY at DESC, id DESC LIMIT 1")).scalar()
    calls.record(app_engine, sid, "studybuddy_read", {"what": "today"}, None, None)
    assert last() == "get_today"
    calls.record(app_engine, sid, "studybuddy_write", {"what": "grade_card", "args": {}}, "no such card", None)
    assert last() == "grade_card"
    calls.record(app_engine, sid, "studybuddy_read", {"what": "the agent's own words"}, "unknown what", None)
    assert last() == "studybuddy_read", "a name StudyBuddy does not know is never written down"


def test_the_process_that_serves_the_app_starts(migrated_db, monkeypatch):
    """2026-10-02: main.py still passed `scorer=` after Deps lost the field, and the web machine would not
    start (Fly v369). No test imported main.py, because it reads the production environment; this one gives
    it an environment and imports it, then asks it what Fly's check asks."""
    import base64
    import importlib
    import logging
    import os
    import sys

    from fastapi.testclient import TestClient

    for key, value in {"STUDYBUDDY_BASE_URL": "http://testserver", "STUDYBUDDY_DATABASE_URL": migrated_db["app"],
                       "STUDYBUDDY_BILLING_DATABASE_URL": migrated_db["billing"], "STUDYBUDDY_GOOGLE_CLIENT_ID": "c",
                       "STUDYBUDDY_GOOGLE_CLIENT_SECRET": "s", "STUDYBUDDY_CSRF_SECRET": "csrf-secret",
                       "STUDYBUDDY_MASTER_KEYS": "k1:" + base64.b64encode(os.urandom(32)).decode()}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("SENTRY_DSN", raising=False)         # a developer's own DSN must not hear from a test
    log = logging.getLogger("studybuddy_server")
    level = log.level                                       # main.py sets it; the next test gets it back
    sys.modules.pop("studybuddy_server.main", None)
    try:
        main = importlib.import_module("studybuddy_server.main")
        assert TestClient(main.app).get("/health").status_code == 200
    finally:
        sys.modules.pop("studybuddy_server.main", None)
        log.setLevel(level)


def test_today_names_the_student_for_the_email_they_sign(client, app_engine, owner_engine):
    # Ari, 2026-10-04: Finn signed his email "Finn"; it had no name of the student's to sign with.
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        name = c.execute(text("SELECT name FROM students WHERE id = :s"), {"s": sid}).scalar()
    assert tools.call(app_engine, sid, "get_today", {})["student_name"] == name
