"""Study blocks for the feed (hosted-behavior §4 step 6), planned by the
library's own planner from the student's extracts, Canvas assignments,
preferences and the university's closed days. Same rules, same UIDs as
the local build's study_plan.py, so a migrated student's calendar does
not change shape.
"""
from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text

from studybuddy.calendar_sync import CalendarEvent, class_events, occurrences
from studybuddy.deadlines import bare_code, due_local_date
from studybuddy.extract.syllabus import MeetingTime, SyllabusExtract
from studybuddy.study import (Assessment, StudySession, deconflict, merge_assessments, plan,
                         weight_of, window_hours)
from studybuddy_server.db import student_scope
from studybuddy_server.extraction import READING

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY_UID_PREFIX = "canvas-agent-study-"
DEFAULT_PREFS = {"study_on_shabbat": False, "study_window": "evening",
                 "evening_start_hour": 20, "latest_start_hour": 23,
                 "hours_per_weight_point": 0.15}


def _calendar_file(university_slug: str, root: Path) -> dict:
    path = root / "data" / f"{university_slug}-no-class-days.json"
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def closed_days(university_slug: str, root: Path = REPO_ROOT) -> set[str]:
    """Observance and holiday days for a university, from its tracked file."""
    data = _calendar_file(university_slug, root)
    return set(data.get("all_schools", {})) | set(data.get("uts_only", {}))


def term_bounds(university_slug: str, zman: bool = False, root: Path = REPO_ROOT) -> tuple[str | None, str | None]:
    """The term's first day and last regular class day from the university's
    tracked file, ISO or None; the UTS track ends earlier for a Zman term.
    Class blocks for a course with a timetable but no syllabus run inside
    these (feed, 2026-09-16)."""
    data = _calendar_file(university_slug, root)
    last = data.get("last_regular_class_day") or {}
    return data.get("term_start"), last.get("uts" if zman else "general") or last.get("general")


def schedule_swaps(university_slug: str, root: Path = REPO_ROOT) -> dict[str, str]:
    """ISO date -> the weekday whose timetable runs that day ("Monday
    classes meet" on a Wednesday)."""
    data = _calendar_file(university_slug, root)
    return {k: v for k, v in (data.get("schedule_swaps") or {}).items() if isinstance(v, str)}


def preferences(engine: Engine, student_id: uuid.UUID) -> dict:
    with student_scope(engine, student_id) as c:
        row = c.execute(text(
            "SELECT study_on_shabbat, study_window, evening_start_hour, latest_start_hour, "
            "hours_per_weight_point FROM preferences WHERE student_id = :s"), {"s": student_id}
        ).mappings().first()
    return dict(row) if row else dict(DEFAULT_PREFS)


@dataclass(frozen=True)
class CourseData:
    code: str                     # bare, upper-case: the key every UID uses
    extract: SyllabusExtract | None
    assignments: list[dict]
    schedule: SyllabusExtract | None = None   # what class_events reads; see scheduled()


def scheduled(extract: SyllabusExtract | None, meetings: list[dict] | None,
              course_name: str | None, term: str | None, slug: str) -> SyllabusExtract | None:
    """What `class_events` should read for this course. The registrar's
    timetable, submitted through the connector, is the schedule (decision
    2026-08-28); the extract's meeting times are the fallback, and until
    2026-09-16 the feed read only those. A course with a timetable but no
    extract takes its term bounds from the university's calendar file, the
    UTS last class day for a Zman term.

    Lives here rather than in feed.py because the PLANNER needs the same
    answer: while it read the extract and the feed read the timetable, a
    course whose registrar hours differ from its syllabus -- or that has no
    syllabus at all -- was invisible to the planner, which then booked study
    on top of the lecture the feed was showing.
    """
    if not meetings:
        return extract
    base = extract or SyllabusExtract(course_name=course_name or "", components=[], key_dates=[])
    start, end = term_bounds(slug, zman="zman" in (term or "").lower())
    return base.model_copy(update={
        "meeting_times": [MeetingTime(days=m["days"], start=m.get("start"), end=m.get("end"),
                                      room=m.get("room"), label=m.get("label")) for m in meetings],
        "term_start": base.term_start or start, "term_end": base.term_end or end})


def course_data(engine: Engine, student_id: uuid.UUID) -> tuple[list[CourseData], str | None, ZoneInfo]:
    from studybuddy_server import campus
    with student_scope(engine, student_id) as c:
        school = c.execute(text(
            "SELECT u.slug, u.timezone FROM students s JOIN universities u ON u.id = s.university_id "
            "WHERE s.id = :s"), {"s": student_id}).first()
        slug = school.slug if school else None
        courses = c.execute(text(
            "SELECT co.canvas_course_id, co.code, co.name, t.name AS term, x.payload AS extract "
            "FROM enrolments e JOIN courses co ON co.id = e.course_id "
            f"LEFT JOIN {READING} "
            "LEFT JOIN terms t ON t.id = co.term_id "
            "WHERE e.student_id = :s AND e.active AND NOT e.dropped ORDER BY co.code"
        ), {"s": student_id}).all()
        rows = c.execute(text(
            "SELECT course_canvas_id, payload FROM canvas_snapshots "
            "WHERE student_id = :s AND endpoint = 'assignments'"), {"s": student_id}).all()
        timetable = c.execute(text("SELECT timetable FROM student_facts WHERE student_id = :s"),
                              {"s": student_id}).scalar() or []
    by_course: dict[int, list[dict]] = {}
    for r in rows:
        if r.course_canvas_id is not None:
            by_course.setdefault(int(r.course_canvas_id), []).append(r.payload)
    by_code: dict[str, list[dict]] = {}
    for m in timetable:
        by_code.setdefault(bare_code(m.get("course_code") or "").upper(), []).append(m)
    out = []
    for co in courses:
        code = bare_code(co.code or str(co.canvas_course_id)).upper()
        extract = SyllabusExtract.model_validate(co.extract) if co.extract else None
        out.append(CourseData(code, extract, by_course.get(int(co.canvas_course_id), []),
                              scheduled(extract, by_code.get(code), co.name, co.term, slug or "")))
    return out, slug, campus.zone(school.timezone if school else None)


def assessments(courses: list[CourseData], tz: ZoneInfo) -> list[Assessment]:
    """Syllabus key dates merged with dated Canvas assignments, as the local
    planner does: Canvas wins a collision on (course, date)."""
    syllabus: list[Assessment] = []
    canvas: list[Assessment] = []
    for co in courses:
        if co.extract:
            for entry in co.extract.key_dates or []:
                try:
                    when = date.fromisoformat(entry.date)
                except (ValueError, TypeError):
                    continue
                syllabus.append(Assessment(course=co.code, title=entry.title, on=when,
                                           weight_pct=weight_of(co.extract, entry.title)))
        for item in co.assignments:
            due = item.get("due_at")
            if not due:
                continue
            try:
                when = due_local_date(due, tz)            # the campus's day (T4)
            except ValueError:
                continue
            title = item.get("name") or "assignment"
            canvas.append(Assessment(course=co.code, title=title, on=when,
                                     weight_pct=weight_of(co.extract, title) if co.extract else None))
    return merge_assessments(syllabus, canvas)


def class_busy(courses: list[CourseData], today: date, until: date) -> list[CalendarEvent]:
    """Every timed class meeting between `today` and `until`.

    Reads each course's resolved schedule -- the registrar timetable the feed
    itself draws, not the extract alone -- and expands the weekly rules, so a
    lecture is busy on every day it meets rather than only on the term's
    first one.
    """
    blocks = [e for co in courses if co.schedule
              for e in class_events(co.schedule, co.code, today) if not e.all_day]
    return occurrences(blocks, today, until)


def sessions_for(engine: Engine, student_id: uuid.UUID, today: date,
                 busy: Sequence[CalendarEvent] = ()) -> list[StudySession]:
    """The study plan. `busy` is anything else already holding the student's
    time -- the feed passes the review blocks it has placed, so study is laid
    after them instead of on top."""
    courses, slug, zone = course_data(engine, student_id)
    prefs = preferences(engine, student_id)
    blocked = closed_days(slug or "")
    start_hour, latest = window_hours(prefs)
    upcoming = sorted((a for a in assessments(courses, zone) if a.on > today), key=lambda a: a.on)
    if not upcoming:
        return []
    taken = class_busy(courses, today, upcoming[-1].on) + list(busy)
    planned: list[StudySession] = []
    for item in upcoming:
        planned.extend(plan(item, today, blocked, busy=taken, start_hour=start_hour,
                            latest=latest, per_point=prefs["hours_per_weight_point"],
                            study_on_shabbat=prefs["study_on_shabbat"]))
    return deconflict(planned, latest, busy=taken, study_on_shabbat=prefs["study_on_shabbat"])


def study_events(sessions: list[StudySession]) -> list[CalendarEvent]:
    return [
        CalendarEvent(
            uid=f"{STUDY_UID_PREFIX}{s.course}-{s.start:%Y%m%dT%H%M}".lower(),
            summary=s.summary, start=s.start, end=s.end,
            description=(f"Planned {s.days_before} day(s) before. "
                         "Created by StudyBuddy; edit or delete freely."))
        for s in sessions
    ]
