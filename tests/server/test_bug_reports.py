"""The student's agent reports a bug to StudyBuddy (plan 2026-10-04): Claude or ChatGPT
writes through the door, the report is kept with the feedback, stamped with the
client the server knows rather than one the agent names, and Plane gets the
one line and never the details."""
import dataclasses
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import text

from studybuddy_server import legal, mcp, pulse, scopes, tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, _settings, client  # noqa: F401

# Full grants, as oauth.bearer_client carries them: report_bug is the admin scope's (scopes.py), which a new
# connection does not hold by default.
CLAUDE = {"id": "c1", "name": "Claude", "scopes": sorted(scopes.FULL)}
CHATGPT = {"id": "c2", "name": "ChatGPT", "chatgpt": True, "scopes": sorted(scopes.FULL)}


def _report(engine, sid, who=CLAUDE, **over):
    args = {"summary": "get_today answered an empty day", "details": "Asked for Today; it had no classes.",
            "tool": "get_today"} | over
    return tools.call(engine, sid, "studybuddy_write", {"what": "report_bug", "args": args}, who)


def _rows(engine, sid):
    with student_scope(engine, sid) as c:
        return c.execute(text("SELECT * FROM feedback ORDER BY at")).mappings().all()


def test_a_report_is_kept_with_the_client_the_server_knows(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert _report(app_engine, sid) == {"kept": True}
    assert _report(app_engine, sid, CHATGPT, reported_by="student") == {"kept": True}
    rows = _rows(app_engine, sid)
    assert [(r["source"], r["client"], r["tool"], r["verdict"]) for r in rows] == \
        [("agent", "named Claude", "get_today", "bug"), ("student", "chatgpt", "get_today", "bug")]
    assert rows[0]["body"] == "get_today answered an empty day\n\nAsked for Today; it had no classes."


def test_the_agent_cannot_name_its_own_client_or_add_fields(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with pytest.raises(tools.ToolError, match="invalid arguments: client"):
        _report(app_engine, sid, client="Claude")
    with pytest.raises(tools.ToolError, match="invalid arguments: summary"):
        _report(app_engine, sid, summary="s" * (pulse.SUMMARY_MAX + 1))
    with pytest.raises(tools.ToolError, match="invalid arguments: details"):
        _report(app_engine, sid, details="d" * (pulse.BODY_MAX + 1))
    with pytest.raises(tools.ToolError, match="invalid arguments: reported_by"):
        _report(app_engine, sid, reported_by="admin")
    assert _rows(app_engine, sid) == []


def test_a_day_holds_ten_reports_and_the_web_form_does_not_count(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    pulse.record_feedback(app_engine, sid, "better", "slow", "now")
    for _ in range(pulse.BUGS_A_DAY):
        _report(app_engine, sid)
    with pytest.raises(tools.ToolError, match="no more reports today"):
        _report(app_engine, sid)
    assert len(_rows(app_engine, sid)) == pulse.BUGS_A_DAY + 1


def test_reports_sent_at_once_cannot_pass_the_day_together(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    for _ in range(pulse.BUGS_A_DAY - 1):
        _report(app_engine, sid)

    def one(_):
        try:
            return _report(app_engine, sid)
        except tools.ToolError:
            return None
    with ThreadPoolExecutor(8) as pool:
        kept = [r for r in pool.map(one, range(8)) if r]
    assert len(kept) == 1 and len(_rows(app_engine, sid)) == pulse.BUGS_A_DAY


def test_plane_gets_a_bugs_one_line_and_never_its_details(client, app_engine, owner_engine):
    # A routine triages Plane and cannot read StudyBuddy's database, so a bug's one line goes too (Ari, 2026-10-10,
    # superseding 2026-10-04); the details, where an agent quotes the student's work, stay in StudyBuddy.
    sid = _seed(owner_engine, app_engine, client)
    sent = []
    tools.BUG_TO_PLANE = lambda *a: sent.append(a)
    try:
        _report(app_engine, sid, CHATGPT, summary="submit_notes blocked by\nsafety checks", details="PHY answer 4.2 m/s")
        _report(app_engine, sid, {"id": "c3", "name": "Claude" * 40, "scopes": sorted(scopes.FULL)}, tool="made up " * 7, summary="get_item timed out")
    finally:
        tools.BUG_TO_PLANE = None
    assert sent == [(sid, "get_today", "agent", True, "bug", "submit_notes blocked by\nsafety checks"),
                    (sid, "", "agent", False, "bug", "get_item timed out")], "a tool StudyBuddy has, or nothing"
    posted = []
    s = dataclasses.replace(_settings("postgresql://x"), plane_api_key="k", plane_workspace="w", plane_project_id="p")
    for args in sent:
        pulse.bug_to_plane(s, *args, post=lambda url, **kw: posted.append(kw) or httpx.Response(201))
    names = [p["json"]["issue"]["name"] for p in posted]
    assert names == ["Bug (agent, ChatGPT) in get_today: submit_notes blocked by safety checks",
                     "Bug (agent, Claude or another client): get_item timed out"]
    assert str(sid)[:8] in posted[0]["json"]["issue"]["description_html"]
    assert not any(w in str(posted) for w in ("PHY", "4.2", "ClaudeClaude")), "the details and a named client stay in StudyBuddy"


def test_limits_have_their_own_ten_and_the_same_limit_is_told_once_a_day(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert _report(app_engine, sid, summary="Send email", kind="limit") == {"kept": True}
    assert _report(app_engine, sid, summary="send EMAIL", kind="limit")["kept"] is False, "the same words, once a day"
    for n in range(pulse.BUGS_A_DAY - 1):
        _report(app_engine, sid, summary=f"limit {n}", kind="limit")
    assert _report(app_engine, sid, summary="one more", kind="limit")["kept"] is False
    assert _report(app_engine, sid) == {"kept": True}, "ten limits never crowd out a bug"
    assert [r["verdict"] for r in _rows(app_engine, sid)].count("limit") == pulse.BUGS_A_DAY


def test_a_limit_is_kept_apart_from_a_bug_and_plane_says_which(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    sent = []
    tools.BUG_TO_PLANE = lambda *a: sent.append(a)
    try:
        assert _report(app_engine, sid, CHATGPT, summary="cannot send an email to a professor", kind="limit",
                       tool="") == {"kept": True}
    finally:
        tools.BUG_TO_PLANE = None
    assert [(r["verdict"], r["source"]) for r in _rows(app_engine, sid)] == [("limit", "agent")]
    with pytest.raises(tools.ToolError, match="invalid arguments: kind"):
        _report(app_engine, sid, kind="wish")
    posted = []
    s = dataclasses.replace(_settings("postgresql://x"), plane_api_key="k", plane_workspace="w", plane_project_id="p")
    pulse.bug_to_plane(s, *sent[0], post=lambda url, **kw: posted.append(kw) or httpx.Response(201))
    issue = posted[0]["json"]["issue"]
    assert issue["name"] == "Limit (agent, ChatGPT): cannot send an email to a professor", \
        "a limit's own words are how the team triages it (Ari, 2026-10-04)"
    assert len(issue["name"]) <= 255


def test_a_long_limit_still_fits_plane(client, app_engine, owner_engine):
    s = dataclasses.replace(_settings("postgresql://x"), plane_api_key="k", plane_workspace="w", plane_project_id="p")
    posted = []
    longest = max((n for n in tools.REGISTRY), key=len)
    for tool in ("", "get_today", longest):
        pulse.bug_to_plane(s, uuid.uuid4(), tool, "student", False, "limit", "x\n" * 300,
                           post=lambda url, **kw: posted.append(kw) or httpx.Response(201))
    names = [p["json"]["issue"]["name"] for p in posted]
    assert all(len(n) <= pulse.PLANE_TITLE_MAX and "\n" not in n for n in names), [len(n) for n in names]
    assert names[1].startswith("Limit (student, Claude or another client) in get_today: x x")
    pulse.bug_to_plane(s, uuid.uuid4(), "get_today", "agent", True, "bug", "",
                       post=lambda url, **kw: posted.append(kw) or httpx.Response(201))
    assert posted[-1]["json"]["issue"]["name"] == "Bug (agent, ChatGPT) in get_today", "a bug's title is as it was"


def test_the_instructions_say_when_to_report(client, app_engine, owner_engine):
    for app in ("claude", "chatgpt"):
        told = mcp.instructions(False, app=app)
        assert "\"report_bug\"" in told and "only when they ask" in told
        assert "kind \"limit\"" in told and "never their words" in told and "only part of it" in told
    assert "report_bug" in {c["what"] for c in tools.can()}


def test_the_alert_counts_reports_apart_from_feedback(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with owner_engine.begin() as c:                  # the cluster is shared by the session's tests
        c.execute(text("TRUNCATE client_errors, feedback"))
    pulse.record_feedback(app_engine, sid, "better", "slow", "now")
    _report(app_engine, sid)
    _report(app_engine, sid, CHATGPT)
    _report(app_engine, sid, kind="limit")
    with owner_engine.connect() as c:
        lines = pulse.alert_lines(c, datetime.now(timezone.utc) + timedelta(minutes=1))
    assert "feedback: 1 new since yesterday, 1 could be better (read them: python -m studybuddy_server.pulse)" in lines
    assert "agents: 2 bug(s) and 1 limit(s) reported since yesterday (read them: python -m studybuddy_server.pulse)" in lines
    assert not any("empty day" in l for l in lines), "counts, never the words"


def test_the_privacy_page_says_a_reports_summary_goes_to_plane_and_its_details_stay():
    page = " ".join(legal.privacy_html("help@example.com", "https://studybuddy.test").split())
    assert "one-line summary, in your agent's words, is copied to StudyBuddy's issue tracker" in page
    assert "longer details stay in StudyBuddy" in page
    assert "the one-line summary of each report your agent files" in page
