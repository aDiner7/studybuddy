"""Muse's first run is three items (decision 2026-11-16): the soonest homework due this week, the newest chapter
taught this week, then the next of either, whichever is closer to now; with neither this week, the newest
chapter. No syllabus in the three. The batch ends at the first report_run after something was written, and
the queue is the usual one after that. Since 2026-11-22 Claude and ChatGPT on the chat path get the same;
an agent off it is served the whole queue as before."""
from datetime import datetime, timedelta, timezone

import pytest

from studybuddy_server import agentpath

from tests.server.test_connector import _connect, _stage, _tool
from tests.server.test_dashboard import client  # noqa: F401
from tests.server.test_onboarding_in_claude import _fresh
from tests.server.test_onboarding_in_muse import MUSE_REDIRECT, _canvas

NOW = datetime.now(timezone.utc)
DUE = lambda days: {"due_at": (NOW + timedelta(days=days)).isoformat()}  # noqa: E731
TAUGHT = lambda days: {"materials": [{"name": "s.pdf", "posted_on": (NOW + timedelta(days=days)).date().isoformat(),  # noqa: E731
                                      "text": "x"}]}


def _student(client, app_engine, name="Muse", redirect=MUSE_REDIRECT):
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, name, redirect) if redirect else _connect(client, name)
    return sid, tok["access_token"]


def _semester(app_engine, sid) -> dict[str, str]:
    return {name: _stage(app_engine, sid, kind=kind, title=name, brief=brief) for name, kind, brief in [
        ("syllabus", "syllabus", {"text": "rules"}),
        ("hw in 2 days", "homework", DUE(2)),
        ("hw in 5 days", "homework", DUE(5)),
        ("chapter 1 day ago", "notes", TAUGHT(-1)),
        ("chapter 3 days ago", "notes", TAUGHT(-3)),
        ("chapter 20 days ago", "notes", TAUGHT(-20)),
        ("hw in 30 days", "homework", DUE(30))]}


ANSWERED = {"night": "yes", "gmail": "connected", "drive": "declined"}


def _titles(client, tok) -> list[str]:
    work, err = _tool(client, tok, "list_work")
    assert not err
    return [w["title"] for w in work]


def test_muses_first_run_is_offered_three_items_and_no_syllabus(client, app_engine):
    sid, tok = _student(client, app_engine)
    _semester(app_engine, sid)
    # The third is the closer of the next homework (due in 5 days) and the next chapter (taught 3 days ago).
    assert _titles(client, tok) == ["hw in 2 days", "chapter 1 day ago", "chapter 3 days ago"]


def test_the_batch_shrinks_as_it_is_written_and_the_last_submit_says_report(client, app_engine):
    sid, tok = _student(client, app_engine)
    ids = _semester(app_engine, sid)
    for n, name in enumerate(["hw in 2 days", "chapter 1 day ago", "chapter 3 days ago"]):
        got, err = _tool(client, tok, "submit_draft", {"id": ids[name], "kind": "doc", "content": f"Draft {n}."})
        assert not err
        assert len(_titles(client, tok)) == 2 - n
    assert got["queue"]["left"] == 0 and "report_run" in got["queue"]["then"], "the third ends the run, not the semester"


def test_after_the_first_report_the_queue_is_the_whole_one(client, app_engine):
    sid, tok = _student(client, app_engine)
    ids = _semester(app_engine, sid)
    _tool(client, tok, "submit_draft", {"id": ids["hw in 2 days"], "kind": "doc", "content": "Draft."})
    _, err = _tool(client, tok, "report_run", {"summary": "first notes"})
    assert not err
    _, err = _tool(client, tok, "studybuddy_write", {"what": "setup", "args": ANSWERED})
    assert not err
    assert _titles(client, tok) == ["syllabus", "hw in 5 days", "chapter 1 day ago", "chapter 3 days ago",
                                    "chapter 20 days ago", "hw in 30 days"]


def test_a_report_with_nothing_written_does_not_spend_the_batch(client, app_engine):
    # Muse may connect before StudyBuddy has read Canvas: an empty first run must not cost the student the three.
    sid, tok = _student(client, app_engine)
    _, err = _tool(client, tok, "report_run", {"summary": "nothing staged yet"})
    assert not err
    _semester(app_engine, sid)
    assert _titles(client, tok) == ["hw in 2 days", "chapter 1 day ago", "chapter 3 days ago"]


def test_with_nothing_this_week_the_newest_chapter_comes_first(client, app_engine):
    sid, tok = _student(client, app_engine)
    for name, kind, brief in [("syllabus", "syllabus", {"text": "rules"}),
                              ("hw in 30 days", "homework", DUE(30)),
                              ("chapter 20 days ago", "notes", TAUGHT(-20)),
                              ("chapter 10 days ago", "notes", TAUGHT(-10))]:
        _stage(app_engine, sid, kind=kind, title=name, brief=brief)
    assert _titles(client, tok) == ["chapter 10 days ago", "chapter 20 days ago", "hw in 30 days"]


@pytest.mark.parametrize("name,redirect", [("Claude", ""), ("ChatGPT", "https://chatgpt.com/connector_platform_oauth_redirect")])
def test_claude_and_chatgpt_on_the_chat_path_get_the_batch_and_the_gate(client, app_engine, name, redirect):
    # Decision 2026-11-22: the three chats set up alike.
    sid, tok = _student(client, app_engine, name=name, redirect=redirect)
    ids = _semester(app_engine, sid)
    assert "syllabus" not in _titles(client, tok) and len(_titles(client, tok)) <= 3
    _tool(client, tok, "submit_draft", {"id": ids["hw in 2 days"], "kind": "doc", "content": "Draft."})
    _tool(client, tok, "report_run", {"summary": "first notes"})
    work, err = _tool(client, tok, "list_work")
    assert err and "setup_owed" in str(work)


def test_an_agent_off_the_chat_path_is_offered_the_whole_queue(client, app_engine):
    sid, tok = _student(client, app_engine, name="Claude", redirect="")
    agentpath.switch(app_engine, sid, False)
    _semester(app_engine, sid)
    assert _titles(client, tok)[:2] == ["syllabus", "hw in 2 days"] and len(_titles(client, tok)) == 7


def test_a_finished_homework_owed_to_canvas_does_not_keep_the_run_going(client, app_engine):
    # Codex pass 1 P1: a drafted homework with a Canvas link stays in the queue as owed, and _left counted it free.
    sid, tok = _student(client, app_engine)
    owed = _stage(app_engine, sid, kind="homework", title="hw owed",
                  brief={**DUE(2), "canvas_url": "https://canvas.example.edu/courses/1/assignments/9"})
    notes = [_stage(app_engine, sid, kind="notes", title=f"chapter {d} days ago", brief=TAUGHT(-d)) for d in (1, 3)]
    for item in [owed, *notes]:
        got, err = _tool(client, tok, "submit_draft", {"id": item, "kind": "doc", "content": f"Draft {item}."})
        assert not err
    assert got["queue"]["left"] == 0 and got["queue"]["next"] is None and "report_run" in got["queue"]["then"]


def test_items_taken_and_not_yet_written_stay_in_the_batch(client, app_engine):
    # Codex pass 1 P2: a recount after one submit dropped a chapter Muse had already taken.
    sid, tok = _student(client, app_engine)
    ids = _semester(app_engine, sid)
    for name in ("hw in 2 days", "chapter 1 day ago", "chapter 3 days ago"):
        _tool(client, tok, "get_item", {"id": ids[name]})
    _tool(client, tok, "submit_draft", {"id": ids["hw in 2 days"], "kind": "doc", "content": "Draft."})
    assert _titles(client, tok) == ["chapter 1 day ago", "chapter 3 days ago"]


def test_careers_work_never_fills_the_first_batch(client, app_engine):
    # Codex pass 1 P2: the fallback took any kind but a syllabus.
    from sqlalchemy import text

    from studybuddy_server.db import student_scope
    sid, tok = _student(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO preferences (student_id, careers_on) VALUES (:s, true) "
                       "ON CONFLICT (student_id) DO UPDATE SET careers_on = true"), {"s": sid})
    _stage(app_engine, sid, kind="resume_critique", title="resume", brief={"careers": True})
    _stage(app_engine, sid, kind="notes", title="chapter 1 day ago", brief=TAUGHT(-1))
    assert _titles(client, tok) == ["chapter 1 day ago"]


def test_a_chapter_dated_ahead_is_not_the_newest_taught(client, app_engine):
    # Codex pass 1 P2: the fallback sorted a chapter dated next month first.
    sid, tok = _student(client, app_engine)
    for name, days in (("chapter dated ahead", 30), ("chapter 20 days ago", -20)):
        _stage(app_engine, sid, kind="notes", title=name, brief=TAUGHT(days))
    assert _titles(client, tok) == ["chapter 20 days ago", "chapter dated ahead"]


def test_a_claimed_syllabus_does_not_take_a_slot(client, app_engine):
    # Codex pass 2 P2: an item taken earlier joined the batch whatever its kind.
    sid, tok = _student(client, app_engine)
    ids = _semester(app_engine, sid)
    _tool(client, tok, "get_item", {"id": ids["syllabus"]})
    assert _titles(client, tok) == ["hw in 2 days", "chapter 1 day ago", "chapter 3 days ago"]


def test_after_the_first_batch_no_more_work_until_the_setup_questions_are_answered(client, app_engine):
    # Ari, 2026-11-19: a friend's Muse ran the first batch and never offered the night or Gmail and Drive. The gate
    # holds the rest of the queue until Muse saves the student's answers, so it cannot skip asking.
    sid, tok = _student(client, app_engine)
    ids = _semester(app_engine, sid)
    _tool(client, tok, "submit_draft", {"id": ids["hw in 2 days"], "kind": "doc", "content": "Draft."})
    _tool(client, tok, "report_run", {"summary": "first notes"})
    work, err = _tool(client, tok, "list_work")
    assert err and "setup_owed" in str(work)
    for asked in ("nightly.ask", "Gmail", "Google Drive", "\"setup\""):
        assert asked in str(work), asked
    _tool(client, tok, "studybuddy_write", {"what": "setup", "args": ANSWERED})
    assert len(_titles(client, tok)) == 6


def test_the_gate_holds_only_muse_students_not_yet_set_up(client, app_engine):
    # A student whose questions are answered (the site's page, or an earlier setup) never meets it.
    sid, tok = _student(client, app_engine)
    ids = _semester(app_engine, sid)
    _tool(client, tok, "studybuddy_write", {"what": "setup", "args": ANSWERED})
    _tool(client, tok, "submit_draft", {"id": ids["hw in 2 days"], "kind": "doc", "content": "Draft."})
    _tool(client, tok, "report_run", {"summary": "first notes"})
    assert len(_titles(client, tok)) == 6


def test_with_no_school_work_the_batch_holds_nothing_back(client, app_engine):
    # Codex gate pass 1 P1: a queue of a syllabus alone had no picks, and with nothing written the batch never ended.
    sid, tok = _student(client, app_engine)
    _stage(app_engine, sid, kind="syllabus", title="syllabus", brief={"text": "rules"})
    assert _titles(client, tok) == ["syllabus"]


def test_a_batch_that_wrote_its_school_work_ends_rather_than_reopening_the_queue(client, app_engine):
    # Codex gate pass 2 P2: the no-school fallback reopened the syllabus once the last chapter was written.
    sid, tok = _student(client, app_engine)
    _stage(app_engine, sid, kind="syllabus", title="syllabus", brief={"text": "rules"})
    notes = [_stage(app_engine, sid, kind="notes", title=f"chapter {d}", brief=TAUGHT(-d)) for d in (1, 2, 3)]
    for item in notes:
        got, err = _tool(client, tok, "submit_draft", {"id": item, "kind": "doc", "content": f"Draft {item}."})
        assert not err
    assert got["queue"]["left"] == 0 and "report_run" in got["queue"]["then"]
    assert _titles(client, tok) == []


def test_a_kind_filter_shows_only_the_batchs_own_items(client, app_engine):
    # Codex gate pass 1 P2 (2026-11-22): the batch is chosen from the whole queue, then filtered, so asking
    # for one kind can neither widen the batch nor swap its urgent homework for something else.
    sid, tok = _student(client, app_engine, name="Claude", redirect="")
    _semester(app_engine, sid)
    work, err = _tool(client, tok, "list_work", {"kind": "homework"})
    assert not err and [w["title"] for w in work] == ["hw in 2 days"]


def test_muse_off_the_chat_path_is_offered_the_whole_queue(client, app_engine):
    # Codex gate pass 1 P2 (2026-11-22): one rule for every chat, Muse included.
    sid, tok = _student(client, app_engine)
    agentpath.switch(app_engine, sid, False)
    _semester(app_engine, sid)
    assert len(_titles(client, tok)) == 7
