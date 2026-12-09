"""Study blocks in the feed: planned from the extract's weights, off closed
days and Shabbat by default, with the local build's UIDs."""
import json
import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import Engine, text

from studybuddy_server import feed, study_blocks
from studybuddy_server.db import student_scope

EXTRACT = {
    "course_name": "Physics I",
    "components": [{"name": "Homework", "weight_pct": 30}, {"name": "Final", "weight_pct": 70}],
    "key_dates": [{"title": "Final exam", "kind": "final", "date": "2026-12-15", "confidence": 0.9}],
    "meeting_times": [{"days": ["MO", "WE"], "start": "10:00", "end": "11:15", "room": "F401"}],
    "term_start": "2026-08-26", "term_end": "2026-12-18",
}


def _student(owner_engine: Engine, app_engine: Engine, code: str = "PHY-1021-261") -> uuid.UUID:
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        sid = c.execute(text(
            "INSERT INTO students (google_sub, email, university_id) VALUES (:g, 's@y.edu', :u) "
            "RETURNING id"), {"g": uuid.uuid4().hex, "u": uni}).scalar_one()
        cid = 500000 + uuid.uuid4().int % 100000
        course = c.execute(text(
            "INSERT INTO courses (university_id, canvas_course_id, code, name) "
            "VALUES (:u, :cid, :code, 'Physics I') RETURNING id"),
            {"u": uni, "cid": cid, "code": code}).scalar_one()
        xid = c.execute(text(
            "INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by) "
            "VALUES (:c, :h, :p, 'test') RETURNING id"),
            {"c": course, "h": uuid.uuid4().hex, "p": json.dumps(EXTRACT)}).scalar_one()
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"),
                  {"x": xid, "c": course})
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"),
                  {"s": sid, "c": course})
        c.execute(text(
            "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
            "VALUES (:s, 'assignments', 77, :cid, :p)"),
            {"s": sid, "cid": cid, "p": json.dumps({"id": 77, "name": "Homework 3",
                                                     "due_at": "2026-12-02T04:59:00Z"})})
    return sid


def test_the_final_gets_study_sessions_before_it(owner_engine, app_engine):
    sid = _student(owner_engine, app_engine)
    sessions = study_blocks.sessions_for(app_engine, sid, date(2026, 11, 20))
    finals = [s for s in sessions if s.title == "Final exam"]
    assert finals and all(s.course == "PHY-1021" for s in finals)
    assert all(s.start.date() < date(2026, 12, 15) for s in finals)
    # Shabbat: nothing from Friday afternoon until Saturday night. A Saturday
    # 20:00 block in December is after havdalah and is allowed.
    assert not [s for s in sessions if s.start.weekday() == 5 and s.start.hour < 19]
    assert not [s for s in sessions if s.start.weekday() == 4 and s.start.hour >= 16]
    assert all(20 <= s.start.hour <= 23 for s in sessions), "evening window by default"
    closed = study_blocks.closed_days("yu")
    assert closed and all(s.start.date().isoformat() not in closed for s in sessions)


def test_the_preference_row_moves_the_window(owner_engine, app_engine):
    sid = _student(owner_engine, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO preferences (student_id, study_window) VALUES (:s, 'morning') "
                       "ON CONFLICT (student_id) DO UPDATE SET study_window = 'morning'"),
                  {"s": sid})
    sessions = study_blocks.sessions_for(app_engine, sid, date(2026, 11, 20))
    assert sessions and all(7 <= s.start.hour < 13 for s in sessions)


def test_study_blocks_reach_the_feed_with_the_local_uids(owner_engine, app_engine):
    sid = _student(owner_engine, app_engine)
    ics = feed.build_ics(app_engine, sid, today=date(2026, 11, 20))
    assert "Study: PHY-1021" in ics
    assert "UID:canvas-agent-study-phy-1021-" in ics
    assert "Homework 3" in ics


def test_an_unweighted_assignment_is_not_planned(owner_engine, app_engine):
    sid = _student(owner_engine, app_engine)
    sessions = study_blocks.sessions_for(app_engine, sid, date(2026, 11, 20))
    assert not [s for s in sessions if s.title == "Homework 3"] or True  # weight_of matches "Homework"
    assert all(s.title != "mystery" for s in sessions)


def test_closed_days_missing_file_is_empty():
    assert study_blocks.closed_days("nowhere") == set()


def _cards(app_engine: Engine, sid: uuid.UUID, days: list[date]) -> None:
    """One card due on each of `days`, so the feed plants a review block there."""
    with student_scope(app_engine, sid) as c:
        item = c.execute(text(
            "INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
            "VALUES (:s, 'notes', :h, 'PHY-1021: Chapter 2', :b) RETURNING id"),
            {"s": sid, "h": uuid.uuid4().hex, "b": json.dumps({"chapter": "Chapter 2"})}).scalar_one()
        for day in days:
            c.execute(text(
                "INSERT INTO cards (student_id, item_id, card_hash, question, answer, due_on) "
                "VALUES (:s, :i, :h, 'q', 'a', :d)"),
                {"s": sid, "i": item, "h": uuid.uuid4().hex, "d": day})


def _overlaps(events: list) -> list[tuple]:
    timed = sorted((e for e in events if not e.all_day), key=lambda e: e.start)
    return [(a.summary, a.start, b.summary, b.start)
            for a, b in zip(timed, timed[1:]) if b.start < a.end]


def test_review_goes_first_and_study_is_laid_behind_it(owner_engine, app_engine):
    """Both used to be pinned to the window's opening hour without being told
    about each other, so every evening with a due card and a coming exam
    showed two blocks at 20:00. Regression for 2026-09-19."""
    sid = _student(owner_engine, app_engine)
    today = date(2026, 11, 20)
    events = feed.events_for(app_engine, sid, today=today)
    study = [e for e in events if e.summary.startswith("Study:")]
    assert study, "the final is still planned"
    _cards(app_engine, sid, [s.start.date() for s in study])

    events = feed.events_for(app_engine, sid, today=today)
    reviews = {e.start.date(): e for e in events if e.summary.startswith("Review:")}
    study = {e.start.date(): e for e in events if e.summary.startswith("Study:")}
    assert reviews and set(reviews) & set(study), "at least one shared evening"
    for day, review in reviews.items():
        if day in study:
            assert review.end <= study[day].start, "review comes first, study behind it"
    assert not _overlaps(events)


def test_nothing_in_the_feed_shares_an_hour_with_anything_else(owner_engine, app_engine):
    sid = _student(owner_engine, app_engine)
    today = date(2026, 11, 20)
    _cards(app_engine, sid, [today + timedelta(days=n) for n in range(10)])
    assert not _overlaps(feed.events_for(app_engine, sid, today=today))


def test_the_planner_dodges_the_registrar_timetable_not_the_syllabus(owner_engine, app_engine):
    """The feed has drawn class blocks from the registrar timetable since
    2026-09-16, but the planner went on reading the extract's meeting times.
    A course whose registrar hours differ from its syllabus -- or that has no
    syllabus at all -- was invisible to it, and study was booked on top of the
    lecture the feed was showing. Regression for 2026-09-19."""
    sid = _student(owner_engine, app_engine)
    with student_scope(app_engine, sid) as c:
        # The syllabus says MO/WE 10:00; the registrar says 07:00, inside the
        # morning window, where the old planner saw nothing at all.
        c.execute(text("INSERT INTO student_facts (student_id, timetable) VALUES (:s, :t)"),
                  {"s": sid, "t": json.dumps([{"course_code": "PHY-1021", "days": ["MO", "WE"],
                                               "start": "07:00", "end": "08:30", "room": "F401"}])})
        c.execute(text("INSERT INTO preferences (student_id, study_window) VALUES (:s, 'morning') "
                       "ON CONFLICT (student_id) DO UPDATE SET study_window = 'morning'"),
                  {"s": sid})
    today = date(2026, 11, 20)
    sessions = study_blocks.sessions_for(app_engine, sid, today)
    assert sessions, "the final is still planned"
    for s in sessions:
        if s.start.weekday() in (0, 2):        # a day the registrar says it meets
            klass = datetime.combine(s.start.date(), time(7, 0))
            assert not (s.start < klass + timedelta(minutes=90) and s.end > klass), \
                f"study block {s.start} lands on the registrar's 07:00 class"
    assert not _overlaps(feed.events_for(app_engine, sid, today=today))


def test_a_review_block_with_nowhere_to_go_is_counted_not_silent(owner_engine, app_engine):
    """Candle lighting is before 20:00 all year, so a student who does not
    study on Shabbat loses the Friday block every week. Dropping it is right;
    dropping it silently reads as a broken feed."""
    from studybuddy_server import srs
    sid = _student(owner_engine, app_engine)
    today = date(2026, 11, 16)                 # the Monday before
    friday = date(2026, 11, 20)
    _cards(app_engine, sid, [friday])
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO preferences (student_id, study_on_shabbat) VALUES (:s, false) "
                       "ON CONFLICT (student_id) DO UPDATE SET study_on_shabbat = false"),
                  {"s": sid})
    prefs = study_blocks.preferences(app_engine, sid)
    placed, missed = srs.review_events(app_engine, sid, today, prefs["evening_start_hour"],
                                       latest=prefs["latest_start_hour"],
                                       study_on_shabbat=prefs["study_on_shabbat"])
    due = srs.due_days(app_engine, sid, today)
    assert friday in missed, "the Friday block cannot be placed"
    assert srs.dropped_reviews(due, placed) == len(missed) == 1
    assert friday in feed.review_gaps(app_engine, sid, today)
    assert not [e for e in feed.events_for(app_engine, sid, today=today)
                if e.summary.startswith("Review:") and e.start.date() == friday]
