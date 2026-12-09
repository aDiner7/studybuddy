"""Don't lose work, don't hide work (2026-11-08, spec items 4, 5, 6).

A submit that fails on StudyBuddy's side keeps its exact payload on the item
and leaves the item queued, so a later run resubmits the kept words byte
for byte; a refusal stamps no failure. An assignment Canvas holds with
no due date surfaces in get_today as undated — never with an invented
date, and never once handed in. A brief's own alternative deadline is
carried on the deadline record: the staged brief, the queue row and
get_today's owed entry all show it.
"""
import json
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from studybuddy import deadlines
from studybuddy_server import events, tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401 - the fixture

TZ = ZoneInfo("America/New_York")
DUE = "2026-11-10T23:45:00Z"          # Tue Nov 10, 18:45 in New York
FUTURE = "2027-01-15T04:59:00Z"
NOTES_MD = "## Takeaway\n\nEnergy is conserved.\n\n## Core ideas\n\nMore."


def _notes_args(item) -> dict:
    return {"id": str(item), "chapter": "Chapter 9", "notes_markdown": NOTES_MD,
            "quiz": [{"question": f"Q{n}?", "answer": "a"} for n in range(5)],
            "mermaid": ["flowchart TD\n  A-->B"]}


def test_a_failed_submit_keeps_its_payload_and_its_item(owner_engine, app_engine, client, monkeypatch):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"),
                           {"s": sid}).scalar_one()
        item = c.execute(text(
            "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
            "VALUES (:s, 'notes', :c, 'keep-1', 'PHY-1021: Chapter 9', '{}', 'queued') RETURNING id"),
            {"s": sid, "c": course}).scalar_one()
    # The store dies as it finishes (the event append stands for any write
    # inside the store's transaction): the whole store rolls back.
    def boom(*a, **k):
        raise RuntimeError("the store is down")
    monkeypatch.setattr(events, "emit", boom)
    with pytest.raises(RuntimeError):
        tools.call(app_engine, sid, "submit_notes", _notes_args(item))
    with student_scope(app_engine, sid) as c:
        row = c.execute(text(
            "SELECT status, kept_submit, submit_error, submit_failed_at, submit_attempts "
            "FROM work_items WHERE id = :i"), {"i": item}).mappings().one()
        landed = c.execute(text("SELECT count(*) FROM submissions WHERE item_id = :i"),
                           {"i": item}).scalar_one()
    assert landed == 0
    # The item is untouched and still the queue's; the failure and the exact
    # words are on it.
    assert row["status"] == "queued" and row["submit_attempts"] == 1
    assert row["submit_error"] == "RuntimeError" and row["submit_failed_at"] is not None
    assert row["kept_submit"]["kind"] == "notes" and row["kept_submit"]["content"] == NOTES_MD
    # list_work says so, in so many words.
    mine = [w for w in tools.call(app_engine, sid, "list_work", {}) if w["id"] == str(item)]
    assert len(mine) == 1 and mine[0]["status"] == "queued"
    assert mine[0]["kept_submit"]["attempts"] == 1 and mine[0]["kept_submit"]["error"] == "RuntimeError"
    # get_item hands the kept words back for a byte-identical retry.
    got = tools.call(app_engine, sid, "get_item", {"id": str(item)})
    assert got["kept_submit"]["content"] == NOTES_MD and got["submit_failed"]["error"] == "RuntimeError"
    # The retry, from the kept payload alone, lands as version 1 and clears
    # the keeping and the failure.
    monkeypatch.undo()
    kept = got["kept_submit"]
    out = tools.call(app_engine, sid, "submit_notes", {
        "id": str(item), "chapter": kept["meta"]["chapter"], "notes_markdown": kept["content"],
        "quiz": kept["meta"]["quiz"], "mermaid": kept["meta"]["mermaid"]})
    assert out["duplicate"] is False and out["version"] == 1
    with student_scope(app_engine, sid) as c:
        row = c.execute(text(
            "SELECT status, kept_submit, submit_error, submit_attempts FROM work_items WHERE id = :i"),
            {"i": item}).mappings().one()
        stored = c.execute(text("SELECT content FROM submissions WHERE item_id = :i"),
                           {"i": item}).scalar_one()
    assert stored == NOTES_MD
    assert row["status"] == "done" and row["kept_submit"] is None and row["submit_error"] is None
    assert row["submit_attempts"] == 2


def test_a_refusal_is_not_a_failed_store(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text(
            "INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
            "VALUES (:s, 'job_fit', 'keep-2', 'Globex: fit', '{}', 'queued') RETURNING id"),
            {"s": sid}).scalar_one()
    with pytest.raises(tools.ToolError):
        tools.call(app_engine, sid, "submit_draft", {"id": str(item), "kind": "doc", "content": "Fit text."})
    with student_scope(app_engine, sid) as c:
        row = c.execute(text(
            "SELECT status, submit_error, submit_attempts FROM work_items WHERE id = :i"),
            {"i": item}).mappings().one()
    # StudyBuddy answered deliberately; the attempt is counted, no failure stamped.
    assert row["status"] == "queued" and row["submit_error"] is None and row["submit_attempts"] == 1


def _add_assignment(app_engine, sid, canvas_id, **bits):
    with student_scope(app_engine, sid) as c:
        cid = c.execute(text(
            "SELECT course_canvas_id FROM canvas_snapshots WHERE student_id = :s AND endpoint = 'courses'"),
            {"s": sid}).scalar_one()
        payload = {"id": canvas_id, "course_id": cid, "published": True,
                   "html_url": f"https://yu.instructure.com/courses/1/assignments/{canvas_id}", **bits}
        c.execute(text(
            "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
            "VALUES (:s, 'assignments', :a, :c, :p)"),
            {"s": sid, "a": canvas_id, "c": cid, "p": json.dumps(payload)})


def test_undated_work_surfaces_as_undated(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    _add_assignment(app_engine, sid, 9, name="Homework 9")                       # no date, not handed in
    _add_assignment(app_engine, sid, 10, name="Homework 10",
                    submission={"workflow_state": "submitted"})              # no date, handed in
    today = tools.call(app_engine, sid, "get_today", {})
    undated = today["undated"]
    assert [u["title"] for u in undated] == ["Homework 9"]
    assert undated[0]["course"] == "PHY-1021" and undated[0]["due"] is None and undated[0]["undated"] is True
    assert undated[0]["url"].endswith("/assignments/9")
    # Dated work is not undated, and undated work enters no dated list.
    assert all(o["title"] != "Homework 9" for o in today["owed"])


def test_fallback_reads_the_briefs_own_clause():
    fb = deadlines.due_fallback(
        "<p>First draft due Tuesday. <b>OR no later than Wed, Nov. 11, 6:45 PM, "
        "based on group's availability</b>. Revisions follow.</p>", DUE, TZ)
    assert fb == {"text": "OR no later than Wed, Nov. 11, 6:45 PM, based on group's availability",
                  "date": "2026-11-11T23:45:00Z"}


def test_fallback_needs_an_explicit_clause():
    assert deadlines.due_fallback("<p>Submit through Canvas by the deadline.</p>", DUE, TZ) is None
    assert deadlines.due_fallback("<p>Questions or by email to the TA.</p>", DUE, TZ) is None
    assert deadlines.due_fallback("<p>or by Friday, please.</p>", DUE, TZ) is None     # weak stem, no date


def test_fallback_ambiguous_is_the_excerpt_only():
    fb = deadlines.due_fallback("<p>No later than the end of the week, please.</p>", DUE, TZ)
    assert fb == {"text": "No later than the end of the week, please", "date": None}
    fb = deadlines.due_fallback("<p>Late work: or no later than Mon, Nov. 9, 6:45 PM, with a penalty.</p>", DUE, TZ)
    assert fb["date"] is None and "Nov. 9" in fb["text"]          # before the primary: a milestone, not a fallback


def test_fallback_restating_the_primary_is_no_fallback():
    assert deadlines.due_fallback("<p>Hard deadline: no later than Tue, Nov. 10, 6:45 PM.</p>", DUE, TZ) is None


def test_fallback_needs_a_primary():
    assert deadlines.due_fallback("<p>or no later than Wed, Nov. 11, 6:45 PM.</p>", None, TZ) is None


def test_a_briefs_fallback_rides_the_queue(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    fb = {"text": "OR no later than Sat, Jan. 16, 11:59 PM", "date": "2027-01-17T04:59:00Z"}
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"),
                           {"s": sid}).scalar_one()
        item = c.execute(text(
            "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
            "VALUES (:s, 'homework', :c, 'keep-3', 'PHY-1021: Problem set 3', :b, 'queued') RETURNING id"),
            {"s": sid, "c": course, "b": json.dumps(
                {"canvas_url": "https://yu.instructure.com/courses/1/assignments/7",
                 "due_at": FUTURE, "due_fallback": fb})}).scalar_one()
    mine = [w for w in tools.call(app_engine, sid, "list_work", {}) if w["id"] == str(item)]
    assert len(mine) == 1 and mine[0]["due_fallback"] == fb


def test_an_owed_entry_carries_its_briefs_fallback(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        payload = c.execute(text(
            "SELECT payload FROM canvas_snapshots WHERE student_id = :s "
            "AND endpoint = 'assignments' AND canvas_id = 5"), {"s": sid}).scalar_one()
        c.execute(text(
            "UPDATE canvas_snapshots SET payload = :p WHERE student_id = :s "
            "AND endpoint = 'assignments' AND canvas_id = 5"),
            {"s": sid, "p": json.dumps({**payload, "due_at": FUTURE,
                                        "description": "<p>First draft due Friday. OR no later than "
                                                       "Sat, Jan. 16, 2027, 11:59 PM, based on group's "
                                                       "availability.</p>"})})
    today = tools.call(app_engine, sid, "get_today", {})
    owed = [o for o in today["owed"] if o["url"] and o["url"].endswith("/assignments/5")]
    assert owed and owed[0]["fallback"]["date"] == "2027-01-17T04:59:00Z"
    assert "no later than" in owed[0]["fallback"]["text"]
