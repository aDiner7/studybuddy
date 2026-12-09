"""The count of deadlines that beat the night (decision 2026-10-17, relay decision item 2)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from studybuddy_server import late_deadlines as ld

T0 = datetime(2026, 10, 5, 6, 0, tzinfo=timezone.utc)      # a Monday, 02:00 New York
JOINED = T0 - timedelta(days=30)


def _a(created: datetime, due: datetime, **kw) -> dict:
    return {"id": 1, "created_at": created.isoformat(), "due_at": due.isoformat(),
            "submission_types": ["online_upload"], "html_url": "https://x/1", **kw}


def test_posted_in_the_morning_due_that_night_is_not_reached():
    nights = [T0, T0 + timedelta(days=1)]
    agent = [T0 + timedelta(minutes=20), T0 + timedelta(days=1, minutes=20)]
    a = _a(T0 + timedelta(hours=8), T0 + timedelta(hours=22))
    assert ld.classify(a, JOINED, nights, agent, None) == ("not_reached_not_handed_in", 14.0)


def test_handed_in_by_the_student_is_split_out():
    a = _a(T0 + timedelta(hours=8), T0 + timedelta(hours=22),
           submission={"submitted_at": (T0 + timedelta(hours=20)).isoformat(), "workflow_state": "submitted"})
    assert ld.classify(a, JOINED, [T0], [T0], None)[0] == "not_reached_handed_in"


def test_a_run_after_the_next_night_but_before_the_deadline_reaches_it():
    nights = [T0, T0 + timedelta(days=1)]
    agent = [T0 + timedelta(days=1, minutes=20)]
    a = _a(T0 + timedelta(hours=8), T0 + timedelta(days=2))
    assert ld.classify(a, JOINED, nights, agent, None)[0] == "reached"


def test_an_agent_call_before_the_night_does_not_count():
    """The night has to stage it first: a get_item between posting and the refresh
    could not have taken this assignment."""
    nights = [T0 + timedelta(days=1)]
    agent = [T0 + timedelta(hours=10)]
    a = _a(T0 + timedelta(hours=8), T0 + timedelta(days=2))
    assert ld.classify(a, JOINED, nights, agent, None)[0] == "not_reached_not_handed_in"


def test_a_draft_by_the_deadline_is_drafted_and_a_late_one_is_not():
    a = _a(T0 - timedelta(days=3), T0 + timedelta(days=1))
    agent = [T0 + timedelta(minutes=20)]
    assert ld.classify(a, JOINED, [T0], agent, T0 + timedelta(hours=1))[0] == "drafted"
    assert ld.classify(a, JOINED, [T0], agent, T0 + timedelta(days=2))[0] == "reached"


def test_visible_is_the_latest_of_posting_unlock_and_sign_up():
    a = _a(T0 - timedelta(days=60), T0 + timedelta(hours=10), unlock_at=(T0 + timedelta(hours=4)).isoformat())
    assert ld.classify(a, JOINED, [T0], [T0], None)[1] == 6.0
    joined_late = T0 + timedelta(hours=2)
    b = _a(T0 - timedelta(days=60), T0 + timedelta(hours=10))
    assert ld.classify(b, joined_late, [T0], [T0], None)[1] == 8.0


def test_undraftable_undated_and_already_past_are_not_counted():
    assert ld.classify(_a(T0, T0 + timedelta(hours=5), submission_types=["online_quiz"]), JOINED, [], [], None) is None
    assert ld.classify({**_a(T0, T0), "due_at": None}, JOINED, [], [], None) is None
    assert ld.classify(_a(T0, T0 - timedelta(hours=1)), JOINED, [], [], None) is None


def test_report_counts_buckets_and_windows():
    rep = ld.Report(students=1)
    for got in [("drafted", 50.0), ("not_reached_handed_in", 10.0), ("not_reached_not_handed_in", 30.0),
                ("reached", 70.0), None]:
        rep.add(got)
    assert rep.counted == 4
    lines = "\n".join(rep.lines(T0, T0))
    assert "no agent run before the deadline:    2" in lines
    assert "under 12h 1, 12-24h 0, 24-48h 1, 48h or more 0" in lines


def test_gather_reads_every_student_as_the_owner(owner_engine, two_students):
    first, second = two_students
    now = datetime.now(timezone.utc)
    night = now - timedelta(days=3)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET created_at = :t WHERE id IN (:a, :b)"),
                  {"t": now - timedelta(days=40), "a": first, "b": second})
        c.execute(text("INSERT INTO runs (student_id, kind, started_at, status) VALUES (:s, 'nightly', :t, 'ok')"),
                  {"s": first, "t": night})
        c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok) VALUES (:s, :t, 'get_item', true)"),
                  {"s": first, "t": night + timedelta(minutes=30)})
        late = _a(night + timedelta(hours=6), night + timedelta(hours=20), id=2, html_url=f"https://x/{uuid.uuid4()}")
        ontime = _a(night - timedelta(days=2), night + timedelta(days=1), id=3, html_url=f"https://x/{uuid.uuid4()}")
        for a in (late, ontime):
            c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                           "VALUES (:s, 'assignments', :i, 1, :p)"), {"s": first, "i": a["id"], "p": json.dumps(a)})
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              "VALUES (:s, 'homework', :h, 't', :b, 'done') RETURNING id"),
                         {"s": first, "h": uuid.uuid4().hex, "b": json.dumps({"canvas_url": ontime["html_url"]})}
                         ).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, created_at) "
                       "VALUES (:s, :i, 'doc', 1, 'h', 'x', :t)"), {"s": first, "i": item, "t": night + timedelta(hours=1)})
    rep = ld.gather(owner_engine, now - timedelta(days=10), now)
    assert rep.buckets["drafted"] >= 1
    assert rep.buckets["not_reached_not_handed_in"] >= 1
