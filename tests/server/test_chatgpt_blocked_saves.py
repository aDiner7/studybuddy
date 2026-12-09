"""ChatGPT's own safety checks block a StudyBuddy save now and then, mostly in its unattended 3-7 AM runs
(00-inbox/2026-10-12-chatgpt-safety-blocks-plan.md). The agent reports each block (tools.BLOCKED_RETRY);
Today in ChatGPT names what was held back so a Run now, with the student there, finishes it."""
from types import SimpleNamespace

from sqlalchemy import text

from studybuddy_server import calls, dashboard, pulse
from studybuddy_server.db import student_scope
from tests.server.test_onboarding_in_claude import _fresh
from tests.server.test_dashboard import client  # noqa: F401


def _view(agent, blocked):
    return SimpleNamespace(tz=dashboard.CAMPUS, last_run=None, agent_run={}, in_claude=True, first=False, items=[], setup=None,
                           prefs={"agent_path": True, "agent": agent, "run_hour": 2, "run_tz": None},
                           student={"connected": 1, "staged": 2, "connector_runs_3d": 1, "wrote_3d": 1,
                                    "agent_quiet_hours": 1, "timezone": "America/New_York", "reports_36h": [],
                                    "blocked": blocked})


def test_today_in_chatgpt_names_what_its_safety_checks_held_back():
    card = dashboard._finn(_view("chatgpt", ["submit_mail_report", "submit_notes"]))
    assert "ChatGPT's safety checks held back the mail report and notes" in card
    assert "Run Finn now" in card and "class='btn runq'" in card, "the press that finishes it is the card's own"
    assert "held back" not in dashboard._finn(_view("chatgpt", [])), "nothing blocked: no line"
    assert "held back" not in dashboard._finn(_view("claude", ["submit_notes"])), "ChatGPT's check only"


def test_a_block_is_held_back_until_the_same_save_goes_through(client, app_engine):
    sid = _fresh(client, app_engine)
    pulse.record_bug(app_engine, sid, "ChatGPT's safety checks blocked submit_mail_report", "",
                     "submit_mail_report", "agent", "chatgpt", "limit")
    pulse.record_bug(app_engine, sid, "StudyBuddy had no syllabus", "", "get_item", "agent", "chatgpt", "limit")
    with student_scope(app_engine, sid) as c:
        assert calls.today(c, sid)["blocked"] == ["submit_mail_report"], "only the safety-check reports"
        c.execute(text("INSERT INTO agent_calls (student_id, tool, ok, client) "
                       "VALUES (:s, 'submit_mail_report', true, 'ChatGPT')"), {"s": sid})
        assert calls.today(c, sid)["blocked"] == [], "the save went through after the report"
    # Blocked again the same day, in the same words (Codex, 2026-10-13): the day's repeat rule keeps it,
    # since the save went through in between, so Today shows it again.
    assert pulse.record_bug(app_engine, sid, "ChatGPT's safety checks blocked submit_mail_report", "",
                            "submit_mail_report", "agent", "chatgpt", "limit")
    with student_scope(app_engine, sid) as c:
        assert calls.today(c, sid)["blocked"] == ["submit_mail_report"]
    assert not pulse.record_bug(app_engine, sid, "ChatGPT's safety checks blocked submit_mail_report", "",
                                "submit_mail_report", "agent", "chatgpt", "limit"), "no save between: still a repeat"
