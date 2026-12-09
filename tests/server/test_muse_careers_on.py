"""Careers is on for every student in Muse (decision 2026-11-11): Muse's whoami turns it on for an account that has
never had it on, and Muse turns it off when the student asks. Once it has been on, a whoami never turns it back on,
so off is the student's to keep."""
from sqlalchemy import text

from studybuddy_server import careers
from studybuddy_server.db import student_scope
from tests.server.test_connector import _connect, _tool
from tests.server.test_dashboard import client  # noqa: F401
from tests.server.test_onboarding_in_claude import _fresh
from tests.server.test_onboarding_in_muse import MUSE_REDIRECT, _canvas


def _on(app_engine, sid) -> bool:
    with student_scope(app_engine, sid) as c:
        return careers.is_on(c, sid)


def _muse(client, app_engine):
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, "Muse", MUSE_REDIRECT)
    return sid, tok["access_token"]


def test_muses_whoami_turns_careers_on(client, app_engine):
    sid, tok = _muse(client, app_engine)
    assert not _on(app_engine, sid)
    who, err = _tool(client, tok, "whoami")
    assert not err and _on(app_engine, sid)
    assert "Careers is on for this student" in who["instructions"]


def test_another_agents_whoami_leaves_careers_off(client, app_engine):
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, "Claude")
    assert not _tool(client, tok["access_token"], "whoami")[1]
    assert not _on(app_engine, sid)


def test_muse_turns_careers_off_when_asked_and_whoami_keeps_it_off(client, app_engine):
    sid, tok = _muse(client, app_engine)
    _tool(client, tok, "whoami")
    said, err = _tool(client, tok, "studybuddy_write", {"what": "careers", "args": {"on": False}})
    assert not err and not _on(app_engine, sid), said
    _tool(client, tok, "whoami")
    assert not _on(app_engine, sid)
    said, err = _tool(client, tok, "studybuddy_write", {"what": "careers", "args": {"on": True}})
    assert not err and _on(app_engine, sid), said


def test_a_student_who_turned_careers_off_before_muse_keeps_it_off(client, app_engine):
    sid = _fresh(client, app_engine)
    careers.switch(app_engine, sid, True)
    careers.switch(app_engine, sid, False)
    _canvas(client)
    _, tok = _connect(client, "Muse", MUSE_REDIRECT)
    _tool(client, tok["access_token"], "whoami")
    assert not _on(app_engine, sid)


def test_the_gate_closed_again_keeps_muse_from_turning_careers_on(client, app_engine, monkeypatch):
    monkeypatch.setattr(careers, "GATE", True)
    sid, tok = _muse(client, app_engine)
    assert not _tool(client, tok, "whoami")[1]
    assert not _on(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT careers_plan->>'started_at' FROM preferences WHERE student_id = :s"),
                         {"s": sid}).scalar() is None


def test_a_read_only_muse_does_not_turn_careers_on(client, app_engine):
    """Codex, 2026-11-11: the grant must hold careers, or Careers work would be queued for an agent refused it."""
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, "Muse", MUSE_REDIRECT, access="read")
    assert not _tool(client, tok["access_token"], "whoami")[1]
    assert not _on(app_engine, sid)


def test_a_muse_that_could_not_turn_careers_off_does_not_turn_it_on(client, app_engine):
    """Codex pass 2: off is through studybuddy_write, which needs admin; a grant without it must not be switched on."""
    from studybuddy_server import scopes
    sid = _fresh(client, app_engine)
    _canvas(client)
    cid, tok = _connect(client, "Muse", MUSE_REDIRECT)
    scopes.set_scopes(app_engine, sid, cid, {"read", "events", "careers"})
    assert not _tool(client, tok["access_token"], "whoami")[1]
    assert not _on(app_engine, sid)


def test_turning_careers_on_through_the_door_needs_the_careers_scope(client, app_engine):
    """Security review, 2026-11-11: studybuddy_write is admin, but on is a Careers act; off stays admin alone."""
    from studybuddy_server import scopes
    sid = _fresh(client, app_engine)
    _canvas(client)
    cid, tok = _connect(client, "Muse", MUSE_REDIRECT)
    tok = tok["access_token"]
    _tool(client, tok, "whoami")
    scopes.set_scopes(app_engine, sid, cid, {"read", "events", "admin"})
    assert not _tool(client, tok, "studybuddy_write", {"what": "careers", "args": {"on": False}})[1]
    why, err = _tool(client, tok, "studybuddy_write", {"what": "careers", "args": {"on": True}})
    assert err and why.startswith("scope_denied: careers") and not _on(app_engine, sid)
