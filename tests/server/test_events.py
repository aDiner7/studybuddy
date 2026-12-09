"""The event feed (EVENTS.md, 2026-11-04): an append-only, metadata-only
log per student, read through get_events with a cursor. These tests run on
the ephemeral Postgres cluster like every server test, and skip without it.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import events, tools
from studybuddy_server.db import student_scope


def _emit(engine, sid, type="work.queued", summary="PHY-1021: Waves", course="PHY-1021", ref="item-1"):
    with student_scope(engine, sid) as c:
        events.emit(c, sid, type, summary, course=course, ref=ref)


def _read(engine, sid, since=None, limit=50):
    return tools.get_events(engine, sid, tools.GetEvents(since=since, limit=limit))


def test_the_feed_is_empty_before_anything_happens(app_engine, two_students):
    sid, _ = two_students
    out = _read(app_engine, sid)
    assert out == {"events": [], "cursor": None, "resync_required": False}


def test_events_come_back_in_order_with_metadata_only(app_engine, two_students):
    sid, _ = two_students
    _emit(app_engine, sid)
    _emit(app_engine, sid, "work.completed", "PHY-1021: Waves filed", ref="item-1")
    out = _read(app_engine, sid)
    assert [e["type"] for e in out["events"]] == ["work.queued", "work.completed"]
    assert out["cursor"] == out["events"][-1]["id"]
    assert out["resync_required"] is False
    for e in out["events"]:
        assert set(e) == {"id", "ts", "type", "course", "summary", "ref"}
        assert e["course"] == "PHY-1021" and e["ref"] == "item-1"


def test_the_cursor_pages_without_repeating(app_engine, two_students):
    sid, _ = two_students
    for n in range(3):
        _emit(app_engine, sid, summary=f"PHY-1021: part {n}", ref=f"item-{n}")
    first = _read(app_engine, sid, limit=2)
    assert len(first["events"]) == 2 and first["more"] is True
    rest = _read(app_engine, sid, since=first["cursor"])
    assert [e["ref"] for e in rest["events"]] == ["item-2"]
    again = _read(app_engine, sid, since=rest["cursor"])
    assert again["events"] == [] and again["cursor"] == rest["cursor"]


def test_a_student_reads_only_their_own_events(app_engine, two_students):
    sid, other = two_students
    _emit(app_engine, sid)
    assert _read(app_engine, other)["events"] == []
    assert len(_read(app_engine, sid)["events"]) == 1


def test_a_pruned_cursor_answers_resync_required(app_engine, owner_engine, two_students):
    sid, _ = two_students
    _emit(app_engine, sid, summary="old", ref="old")
    first = _read(app_engine, sid)["events"][0]["id"]
    _emit(app_engine, sid, summary="newer", ref="newer")
    with owner_engine.begin() as c:                       # retention takes the first event
        c.execute(text("DELETE FROM events WHERE id = :i"), {"i": first})
    out = _read(app_engine, sid, since=first)
    assert out["resync_required"] is True and out["events"] == []
    assert out["cursor"] > first                          # the head, to continue from after re-reading state


def test_a_summary_is_one_line_and_capped(app_engine, two_students):
    sid, _ = two_students
    _emit(app_engine, sid, summary="first line\nsecond line " + "x" * 400)
    summary = _read(app_engine, sid)["events"][0]["summary"]
    assert "\n" not in summary and len(summary) == events.SUMMARY_CAP


def test_an_unknown_type_is_refused(app_engine, two_students):
    sid, _ = two_students
    with pytest.raises(ValueError):
        _emit(app_engine, sid, type="work.exploded")


def test_prune_takes_only_what_is_past_retention(app_engine, owner_engine, two_students):
    sid, _ = two_students
    _emit(app_engine, sid, summary="fresh")
    with student_scope(owner_engine, sid) as c:
        c.execute(text(
            "INSERT INTO events (student_id, type, summary, ts) "
            "VALUES (:s, 'account.notice', 'old', now() - interval '31 days')"), {"s": sid})
    assert events.prune(app_engine) >= 1
    assert [e["summary"] for e in _read(app_engine, sid)["events"]] == ["fresh"]


def test_a_stored_submit_appends_work_completed(app_engine, two_students):
    sid, _ = two_students
    with student_scope(app_engine, sid) as c:
        item = c.execute(text(
            "INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
            "VALUES (:s, 'notes', 'h1', 'PHY-1021: Waves', '{}'::jsonb) RETURNING id"),
            {"s": sid}).scalar_one()
    tools.submit_notes(app_engine, sid, tools.SubmitNotes(
        id=item, chapter="Waves",
        notes_markdown="## Takeaway\n\nWaves carry energy.\n\n## Core ideas\n\n### How?",
        quiz=[{"question": f"What is fact {n} about waves?", "answer": "a"} for n in range(5)],
        mermaid=["flowchart TD\n  A[Source] --> B[Wave]"]))
    out = _read(app_engine, sid)
    assert [(e["type"], e["ref"]) for e in out["events"]] == [("work.completed", str(item))]


def test_get_events_is_a_registered_read_only_tool():
    assert "get_events" in tools.REGISTRY
    assert "get_events" in tools.READ_ONLY
    assert tools.CHATGPT_EFFECTS["get_events"] == (False, False)
    listed = {t["name"]: t for t in tools.describe()}
    assert listed["get_events"]["annotations"] == {"readOnlyHint": True}
