"""The calendar feed (hosted-behavior §8): class blocks from the registrar
timetable the student's agent submitted, or failing that from each course's
extract, and deadlines from the student's Canvas snapshots, as one ICS with
stable UIDs, behind a per-student secret that Settings can rotate.

The event builders are the library's own, so the feed and the local
build agree on every UID; study blocks come from `study_blocks`.
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import date
from urllib.parse import quote

from sqlalchemy import Engine, text

from studybuddy.calendar_sync import CalendarEvent, class_events, to_ics
from studybuddy.deadlines import bare_code, deadline_events
from studybuddy.extract.syllabus import SyllabusExtract
from studybuddy_server import campus, milestones, study_blocks
from studybuddy_server.db import student_scope
from studybuddy_server.extraction import READING

SECRET_BYTES = 32


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def has_feed(engine: Engine, student_id: uuid.UUID) -> bool:
    with student_scope(engine, student_id) as c:
        return c.execute(text("SELECT count(*) FROM feeds WHERE student_id = :s"),
                         {"s": student_id}).scalar_one() == 1


def rotate_secret(engine: Engine, student_id: uuid.UUID) -> str:
    """A new secret; only its hash is stored, so this is the one time the
    caller sees it. Creates the feed when there is none."""
    secret = secrets.token_urlsafe(SECRET_BYTES)
    with student_scope(engine, student_id) as c:
        c.execute(text(
            "INSERT INTO feeds (student_id, secret_hash) VALUES (:s, :k) "
            "ON CONFLICT (student_id) DO UPDATE SET secret_hash = EXCLUDED.secret_hash, "
            "rotated_at = now()"
        ), {"s": student_id, "k": _hash(secret)})
    milestones.record(engine, student_id, "feed_added")
    return secret


APPS = ("apple", "google")


def add_url(base_url: str, secret: str, app: str) -> str:
    """Where one press sends the browser so the calendar app subscribes
    itself (decision 2026-09-16): Apple Calendar on iOS and macOS opens a
    webcal: link with a confirm; Google Calendar's add-by-URL page takes the
    feed in `cid`, as webcal: too, since it ignores an https one (2026-09-29).
    The secret goes to the app and is displayed nowhere."""
    webcal = "webcal://" + f"{base_url}/feed/{secret}.ics".split("://", 1)[1]
    if app == "apple":
        return webcal
    if app == "google":
        return "https://calendar.google.com/calendar/r?cid=" + quote(webcal, safe="")
    raise ValueError(f"unknown calendar app {app!r}")


def student_for(engine: Engine, secret: str) -> uuid.UUID | None:
    with engine.connect() as c:
        return c.execute(text("SELECT feed_student(:k)"), {"k": _hash(secret)}).scalar()


def events_for(engine: Engine, student_id: uuid.UUID, today: date | None = None
               ) -> list[CalendarEvent]:
    """Everything StudyBuddy puts on the calendar. See _assemble."""
    return _assemble(engine, student_id, today)[0]


def review_gaps(engine: Engine, student_id: uuid.UUID, today: date | None = None) -> list[date]:
    """Days with cards due that get no calendar block, because nothing was
    free before the window closes. Goes through the SAME assembly the feed
    does rather than re-deriving the placement: two readers of one question
    is what put two blocks on one hour in the first place."""
    return _assemble(engine, student_id, today)[1]


def _assemble(engine: Engine, student_id: uuid.UUID, today: date | None = None
              ) -> tuple[list[CalendarEvent], list[date]]:
    with student_scope(engine, student_id) as c:
        courses = c.execute(text(
            "SELECT co.id, co.canvas_course_id, co.code, co.name, t.name AS term, x.payload AS extract "
            "FROM enrolments e JOIN courses co ON co.id = e.course_id "
            f"LEFT JOIN {READING} "
            "LEFT JOIN terms t ON t.id = co.term_id "
            "WHERE e.student_id = :s AND e.active AND NOT e.dropped ORDER BY co.code"
        ), {"s": student_id}).all()
        assignments = c.execute(text(
            "SELECT course_canvas_id, payload FROM canvas_snapshots "
            "WHERE student_id = :s AND endpoint = 'assignments'"
        ), {"s": student_id}).all()
        timetable = c.execute(text("SELECT timetable FROM student_facts WHERE student_id = :s"),
                              {"s": student_id}).scalar() or []
        school = c.execute(text("SELECT u.slug, u.timezone FROM students s JOIN universities u ON u.id = s.university_id "
                                "WHERE s.id = :s"), {"s": student_id}).first()
    slug, zone = (school.slug if school else ""), campus.zone(school.timezone if school else None)

    # GET /feed passes no date, and the server's own is UTC: tomorrow from 20:00 Eastern.
    today = today or campus.today(engine, student_id)
    events: list[CalendarEvent] = []
    classes: list[CalendarEvent] = []
    by_course: dict[int, list[dict]] = {}
    for row in assignments:
        if row.course_canvas_id is not None:
            by_course.setdefault(int(row.course_canvas_id), []).append(row.payload)
    by_code: dict[str, list[dict]] = {}
    for m in timetable:
        by_code.setdefault(bare_code(m.get("course_code") or "").upper(), []).append(m)
    for course in courses:
        # The bare, upper-case code: every UID in the local build is keyed on
        # it, so a migrated student's subscribed calendar updates in place.
        code = bare_code(course.code or str(course.canvas_course_id)).upper()
        extract = SyllabusExtract.model_validate(course.extract) if course.extract else None
        schedule = study_blocks.scheduled(extract, by_code.get(code), course.name,
                                          course.term, slug)
        if schedule is not None:
            classes.extend(class_events(schedule, code, today))
        events.extend(deadline_events(by_course.get(int(course.canvas_course_id), []), code, zone))
    events.extend(classes)
    # Order matters and is a decision (2026-09-19): classes are fixed, the
    # review block goes first because recall belongs at the fresh end of the
    # window, and study is laid behind whatever is already there. Each of the
    # three used to be placed without being told about the others, so a night
    # with cards due and an exam coming showed two blocks at the same hour.
    from studybuddy.study import window_hours
    from studybuddy_server import srs
    prefs = study_blocks.preferences(engine, student_id)
    start_hour, latest = window_hours(prefs)
    busy = [e for e in classes if not e.all_day]
    reviews, missed = srs.review_events(engine, student_id, today, start_hour, latest=latest,
                                        busy=busy, study_on_shabbat=prefs["study_on_shabbat"])
    events.extend(reviews)
    events.extend(study_blocks.study_events(
        study_blocks.sessions_for(engine, student_id, today, busy=reviews)))
    return events, missed


def build_ics(engine: Engine, student_id: uuid.UUID, today: date | None = None) -> str:
    return to_ics(events_for(engine, student_id, today), campus.tz(engine, student_id).key)
