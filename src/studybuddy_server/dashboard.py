"""The dashboard behind sign-in (hosted-behavior §7): Now, Due,
Classes, Status, Settings. Rendered on request from the database with the
library's own decisions (`studybuddy.dashboard`), so a class block, a deadline
tier or a countdown reads the same as on the local build. Every size is
in rem off a root multiplier; theme and text size come from the account.
"""
from __future__ import annotations

import functools
import hashlib
import html
import json
import re
import uuid
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import quote
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text

from studybuddy.calendar_sync import CalendarEvent
from studybuddy.dashboard import (course_key, day_deadlines, day_schedule, display_name, due_countdown, due_tier,
                             is_submitted, next_up, previous_class, short_room, upcoming_deadlines)
from studybuddy.deadlines import bare_code, due_fallback
from studybuddy.exams import MOCK_LEAD_DAYS
from studybuddy.homework import only_you
from studybuddy.drive import folder_url
from studybuddy.schedule import session_dates
from studybuddy_server.oauth import AGENT_GRANT
from studybuddy_server import agentpath, assets, campus, documents, feed, finn, follow, naming, onboarding, scopes, status, study_blocks, upload, weekly
from studybuddy_server.google_mirror import OWN_UID_PREFIX
from studybuddy_server.extraction import READING, READING_ID
from studybuddy_server.db import student_scope

CAMPUS = ZoneInfo("America/New_York")
# Apple's Dynamic Type steps live in static/studybuddy.css as html[data-type] rules.
# Status is shelved (Ari, 2026-09-29: not working properly): off the rail and
# out of the page; ?tab=status opens Today. Its code stays, and so does the
# card, which the connector's get_grades reads. Empty the set to bring it back.
SHELVED = frozenset({"status"})
TABS = tuple(t for t in ("now", "classes", "inbox", "upload", "connections", "earn", "status", "tips", "settings")
             if t not in SHELVED)
SETTINGS_TABS = ("subscription", "connectors", "schedule", "syllabi", "appearance", "account")   # 2026-09-29
# A class's tabs, in Ari's order (decision 2026-09-29, classes hold
# everything): what used to be Assignments, Notes and Review.
FOLDERS = (("assignments", "Assignments"), ("lectures", "Lecture notes"), ("weeks", "Week summaries"),
           ("cards", "Flashcards"), ("quizzes", "Quizzes"), ("exams", "Mock exams"))
# ?tab= names that open the class page on a tab: each tab by its own name
# (the address the page keeps), and the old pages' names on the tab that
# took them over, so bookmarks and old links still land.
DEEP = {**{f: f for f, _ in FOLDERS}, "due": "assignments", "review": "cards", "classes": "lectures"}

# The bottom bar on a phone is icons over names, so every tab carries one
# (Ari, 2026-09-15). Outlines on currentColor: the checked tab inherits the
# ink colour from the same rule that darkens its name, so there is no second
# active state to keep in step. From 700px the rail serves, and above 1100px the nav is words.
def _icon(body: str) -> str:
    return ("<svg class=tico viewBox='0 0 24 24' fill=none stroke=currentColor stroke-width=1.6 "
            "stroke-linecap=round stroke-linejoin=round aria-hidden=true>" + body + "</svg>")

# The feedback button's flag: not a tab either.
SAY_ICON = _icon("<path d='M5.4 21V4'/><path d='M5.4 4.6h11.8l-2.4 4.4 2.4 4.4H5.4'/>")
# The admin link's shield: a page of its own (/admin), so not a tab.
ADMIN_ICON = _icon("<path d='M12 3.2 5 6v5.4c0 4.4 2.9 7.9 7 9.4 4.1-1.5 7-5 7-9.4V6z'/>")
# Careers' briefcase: a page of its own (/careers), beside Admin while only an admin sees it (plan 2026-10-01).
CAREERS_ICON = _icon("<rect x='3.6' y='7.4' width='16.8' height='12' rx='2.4'/>"
                     "<path d='M9 7.4V5.8a1.4 1.4 0 0 1 1.4-1.4h3.2A1.4 1.4 0 0 1 15 5.8v1.6M3.6 12.6h16.8'/>")

# The Settings categories' icons, System Settings' way (Ari, 2026-09-29), in the rail's line.
SETTINGS_ICONS = {
    "subscription": _icon("<rect x='3' y='5.5' width='18' height='13' rx='2'/><path d='M3 10h18'/><path d='M7 15h3'/>"),
    "connectors": _icon("<path d='M9 7V3.5'/><path d='M15 7V3.5'/><path d='M6.5 7h11v4a5.5 5.5 0 0 1-11 0z'/>"
                        "<path d='M12 16.5v4'/>"),
    "schedule": _icon("<circle cx='12' cy='12' r='8.5'/><path d='M12 7.5V12l3 2'/>"),
    "syllabi": _icon("<path d='M12 6.7C10.4 5.2 8.5 4.5 6 4.4a1 1 0 0 0-1 1v12.2a1 1 0 0 0 1 1"
                     "c2.5.1 4.4.8 6 2.3 1.6-1.5 3.5-2.2 6-2.3a1 1 0 0 0 1-1V5.4a1 1 0 0 0-1-1"
                     "c-2.5.1-4.4.8-6 2.3z'/><path d='M12 6.7v14.2'/>"),
    "appearance": _icon("<circle cx='12' cy='12' r='8.5'/><path d='M12 3.5v17a8.5 8.5 0 0 0 0-17z' fill=currentColor/>"),
    "account": _icon("<circle cx='12' cy='8.5' r='3.8'/><path d='M4.8 20.5c.9-3.6 3.7-5.6 7.2-5.6s6.3 2 7.2 5.6'/>"),
}

ICONS = {
    "now": _icon("<path d='M3.2 10.4 12 3.3l8.8 7.1V20a1 1 0 0 1-1 1h-4.6v-6.1H8.8V21H4.2a1 1 0 0 1-1-1z'/>"),
    "classes": _icon("<path d='M12 6.7C10.4 5.2 8.5 4.5 6 4.4a1 1 0 0 0-1 1v12.2a1 1 0 0 0 1 1"
                     "c2.5.1 4.4.8 6 2.3 1.6-1.5 3.5-2.2 6-2.3a1 1 0 0 0 1-1V5.4a1 1 0 0 0-1-1"
                     "c-2.5.1-4.4.8-6 2.3z'/><path d='M12 6.7v14.2'/>"),
    # The Inbox's tray (decision 2026-09-29, the Inbox).
    "inbox": _icon("<path d='M3.5 13.5 6 5.2a1 1 0 0 1 1-.7h10a1 1 0 0 1 1 .7l2.5 8.3V19a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1z'/>"
                   "<path d='M3.5 13.5h4.8l1.4 2.4h4.6l1.4-2.4h4.8'/>"),
    # Upload's plus (Ari, 2026-09-30).
    "upload": _icon("<path d='M12 5v14M5 12h14'/>"),
    "connections": SETTINGS_ICONS["connectors"],
    # Earn's gift (decision 2026-09-30, Earn is its own tab).
    "earn": _icon("<rect x='3.6' y='8.4' width='16.8' height='4.2' rx='1'/><path d='M5.2 12.6V20a1 1 0 0 0 1 1h11.6a1 1 0 0 0 1-1v-7.4'/>"
                  "<path d='M12 8.4V21'/><path d='M12 8.4C10.6 5 8.2 3.9 7.1 5s.3 3.4 4.9 3.4zM12 8.4c1.4-3.4 3.8-4.5 4.9-3.4s-.3 3.4-4.9 3.4z'/>"),
    "status": _icon("<path d='M5 20.4V12.2'/><path d='M12 20.4V4.6'/><path d='M19 20.4v-5.6'/>"),
    # Tips' bulb (Ari, 2026-10-12): how-tos, in the menu beside Earn.
    "tips": _icon("<path d='M9 18.2h6M10 21h4'/><path d='M12 3.2a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.4 1.1 2.3v.2h5v-.2"
                  "c0-.9.4-1.7 1.1-2.3A6 6 0 0 0 12 3.2z'/>"),
    "settings": _icon("<circle cx='12' cy='12' r='3.1'/>"
                      "<path d='M12 2.8v2.4M12 18.8v2.4M21.2 12h-2.4M5.2 12H2.8"
                      "M18.5 5.5 16.8 7.2M7.2 16.8 5.5 18.5M18.5 18.5 16.8 16.8M7.2 7.2 5.5 5.5'/>"),
}
# Assignments' clipboard: the nav's Assignments is the class page across
# every class (Ari, 2026-09-29), not a page of its own, so not in ICONS.
DUE_ICON = _icon("<rect x='4.2' y='4.6' width='15.6' height='16.2' rx='3'/>"
                 "<path d='M9 4.6V3.9a.8.8 0 0 1 .8-.8h4.4a.8.8 0 0 1 .8.8v.7'/>"
                 "<path d='m8.7 13.2 2.4 2.4 4.4-4.7'/>")


# State icons (2026-09-25, contrast pass): the countdown and "Draft ready" carry a
# shape as well as a colour, so red/brass/green is never the only signal.
def _state_icon(body: str) -> str:
    return ("<svg class=sico viewBox='0 0 24 24' fill=none stroke=currentColor stroke-width=2.6 "
            "stroke-linecap=round stroke-linejoin=round aria-hidden=true>" + body + "</svg>")


CLOCK_ICON = _state_icon("<circle cx='12' cy='12' r='9'/><path d='M12 7v5l3 2'/>")
CHECK_ICON = _state_icon("<path d='m5 12.5 4.5 4.5L19 7.5'/>")
WARN_ICON = _state_icon("<path d='M12 3.5 21 19H3z'/><path d='M12 10v4M12 16.5v.01'/>")


def esc(v) -> str:
    return html.escape("" if v is None else str(v), quote=True)


@dataclass
class View:
    student: dict
    prefs: dict
    courses: list[dict]
    events: list[CalendarEvent]
    items: list[dict]            # work items with their latest submission
    last_run: dict | None
    token_expires: date | None
    weekend_quizzes: list[dict] = field(default_factory=list)
    week_docs: list[weekly.WeekGroup] = field(default_factory=list)
    chapters: list[weekly.Chapter] = field(default_factory=list)   # the Classes tab
    assignments: dict[str, dict] = field(default_factory=dict)      # Canvas assignment by its URL
    card: status.Card | None = None
    cards_due: int = 0
    cards_by_lecture: list[tuple[uuid.UUID, str, str, int]] = field(default_factory=list)   # the decks with a card due: (item, code, lecture, due)
    decks: list[tuple[uuid.UUID, str, str, int, int]] = field(default_factory=list)   # Review's Flashcards folder: (item, code, lecture, cards, due)
    next_note: dict | None = None    # the panel under Today: the next class's last notes
    stamp: str = ""                  # the page's data-stamp; a changed one reloads the tab
    course_docs: dict[str, str] = field(default_factory=dict)   # the course-wide Google Doc, by code
    drive_folders: dict[str, str] = field(default_factory=dict)  # the mirror's folders, by scope: root, term, a course code
    mail: list[dict] = field(default_factory=list)   # the agent's report of the school inbox, newest first
    messages: list[dict] = field(default_factory=list)   # what StudyBuddy said to the student, newest first (the Inbox)
    announcements: list[dict] = field(default_factory=list)   # Canvas announcements, two weeks, each with its canvas_id and course_canvas_id
    inbox_done: set[str] = field(default_factory=set)   # Inbox lines marked Done that have no done_at of their own (0056)
    uploaded: set[str] = field(default_factory=set)  # course codes whose syllabus is uploaded and not yet read
    checkout: str = ""               # the student's own subscribe link, once the account has expired
    agent_run: dict | None = None    # the agent's latest report_run: finished_at, changes (with its client)
    own: list[CalendarEvent] = field(default_factory=list)   # the student's own Google Calendar, timed, this week
    run_now: dict | None = None      # today's asked-for refresh (the `now` job), if any: status, updated_at
    setup: onboarding.Setup | None = None   # the connector blocks Settings shares with the setup page
    said: bool = False               # the feedback form was just sent: its box opens to thank, once
    first: bool = False              # setup just handed over to Today (?first=1): ChatGPT's page starts the first run
    admin: bool = False              # the signed-in email is on the admin list: the menu links /admin
    mail_open: bool = False          # a mail line was just marked done: the fold comes back open
    lecture_gaps: list[tuple[str, CalendarEvent]] = field(default_factory=list)   # (code, last class): met this week, no notes since
    uploads: list[dict] = field(default_factory=list)   # the Upload page: files held for a check, and what was filed (upload.listing)
    upload_said: str = ""            # what became of the last upload post: a count filed, moved, removed, or a refusal's key
    settings_tab: str = ""           # ?s=: the Settings tab to open on (2026-09-29); the first when unknown
    in_claude: str = ""              # the site's address when drawn for the student's own Claude page (inclaude.py)
    in_mac: bool = False             # drawn for StudyBuddy for Mac, whose web view names itself StudyBuddyMac in its user agent
    replay: tuple[str, str] | None = None   # (PostHog key, host): this page is recorded, masked (static/replay.js)
    tz: ZoneInfo = CAMPUS            # the campus's clock (universities.timezone): every time on the page is read on it
    now: datetime | None = None      # load's now on that clock, naive: what a caller that passed UTC renders with


def stamp(engine: Engine, sid: uuid.UUID) -> str:
    """When this student's data last moved: the latest run, nightly or
    connector, or the latest submission. A tab left open compares it with
    the server's and reloads itself when it changes.
    A row dated in the future would pin the stamp there and the tab would
    never reload (the live data had one in December), so nothing after
    now counts. The Inbox's messages ride along as the set now showing
    (Codex, 2026-09-29): a send, an expiry or a Done each changes it, with
    no run or submission, and it is the same query."""
    with student_scope(engine, sid) as c:
        when, shown = c.execute(text(
            "SELECT greatest((SELECT max(started_at) FROM runs WHERE student_id = :s AND started_at <= now()), "
            "                (SELECT max(created_at) FROM submissions WHERE student_id = :s AND created_at <= now())), "
            "       (SELECT md5(string_agg(id::text, ',' ORDER BY id)) FROM messages WHERE student_id = :s "
            "        AND done_at IS NULL AND (expires_at IS NULL OR expires_at > now()))"),
            {"s": sid}).one()
    # Never empty (in-house review): studybuddy.js skips an empty stamp, and a new
    # student's has no time part, so "none showing" is a mark of its own.
    return f"{when.isoformat() if when else ''}~{shown[:12] if shown else '0'}"


def _held(events: list[CalendarEvent], code: str, now: datetime) -> int:
    return len([e for e in events if not e.all_day and e.end <= now
                and e.summary.split(" — ")[0].partition(" (")[0].strip().upper() == code])


def _roll_call(assignments: list[dict]) -> tuple[float | None, float | None]:
    for a in assignments:
        if "attend" in (a.get("name") or "").lower():
            sub = a.get("submission") or {}
            return sub.get("score"), a.get("points_possible")
    return None, None


def handed_in(a: dict | None) -> bool:
    """Whether Canvas says this assignment is handed in. The one predicate
    every owed surface reads — Today's owed list here, list_work's drafted
    rows in tools — so the two can never disagree about it (2026-11-08)."""
    return bool(a) and (a.get("submission") or {}).get("workflow_state") in ("submitted", "graded")


def _items_figure(course_canvas: dict | None, assignments: list[dict],
                  groups: list[dict]) -> tuple[float | None, tuple]:
    """(percent, graded items) computed from the graded items StudyBuddy's
    snapshot holds, by Canvas's own algorithm (studybuddy.grading): the
    course's assignment groups and drop rules, group weights only when
    the course says it weights them. The percent is None when no figure
    can be computed (graded items are still returned, as
    (name, earned, possible) triples, so the surface can list them)."""
    from studybuddy.grading import Group, ScoredItem, WeightedGradingPeriodError, course_score
    graded: list[tuple] = []
    by_group: dict[str, list] = {}
    for a in assignments:
        sub = a.get("submission") or {}
        if sub.get("score") is None:
            continue
        item = ScoredItem(assignment_id=str(a.get("id")), earned=float(sub["score"]),
                          possible=a.get("points_possible"), excused=bool(sub.get("excused")),
                          omit_from_final_grade=bool(a.get("omit_from_final_grade")),
                          grading_type=a.get("grading_type") or "points")
        graded.append((a.get("name") or "?", float(sub["score"]),
                       float(a["points_possible"]) if a.get("points_possible") is not None else None))
        by_group.setdefault(str(a.get("assignment_group_id")), []).append(item)
    if not graded:
        return None, ()
    known = {str(g.get("id")) for g in groups}
    pools = [Group(group_id=str(g.get("id")), weight=float(g.get("group_weight") or 0),
                   rules=g.get("rules"), items=by_group.get(str(g.get("id")), []))
             for g in groups]
    stray = [i for gid, items in by_group.items() if gid not in known for i in items]
    if stray:
        # A graded item whose group the snapshot does not hold: pooled, and
        # the course is read unweighted rather than weighted wrong.
        pools.append(Group(group_id="unmatched", weight=0.0, rules=None, items=stray))
    weighted = bool((course_canvas or {}).get("apply_assignment_group_weights")) and bool(groups) and not stray
    try:
        return course_score(pools, apply_weights=weighted), tuple(graded)
    except WeightedGradingPeriodError:
        return None, tuple(graded)


def status_card(engine: Engine, sid: uuid.UUID, view: "View", now: datetime,
                all_events: list[CalendarEvent], assignments: list | None = None,
                groups: list | None = None, synced: dict | None = None) -> status.Card:
    with student_scope(engine, sid) as c:
        uni = c.execute(text(
            "SELECT u.grade_points, u.default_scale FROM students s JOIN universities u ON u.id = s.university_id "
            "WHERE s.id = :s"), {"s": sid}).first()
        facts = c.execute(text("SELECT timetable, prior_gpa, prior_credits FROM student_facts WHERE student_id = :s"),
                          {"s": sid}).first()
        scales = dict(c.execute(text(
            "SELECT co.canvas_course_id, COALESCE(e.grading_scale, co.grading_scale) FROM enrolments e "
            "JOIN courses co ON co.id = e.course_id "
            "WHERE e.student_id = :s"), {"s": sid}).all())
        if assignments is None:
            assignments = c.execute(text(
                "SELECT course_canvas_id, payload FROM canvas_snapshots WHERE student_id = :s AND endpoint = 'assignments'"),
                {"s": sid}).all()
        if groups is None:
            groups = c.execute(text(
                "SELECT course_canvas_id, payload FROM canvas_snapshots WHERE student_id = :s "
                "AND endpoint = 'assignment_groups'"), {"s": sid}).all()
        if synced is None:
            synced = {int(cid): at for cid, at in c.execute(text(
                "SELECT course_canvas_id, max(fetched_at) FROM canvas_snapshots WHERE student_id = :s "
                "AND course_canvas_id IS NOT NULL GROUP BY course_canvas_id"), {"s": sid}).all()
                if cid is not None}
    # The professor as the connector states it: a Canvas teacher, with an
    # address only when the syllabus gives exactly one on a campus domain
    # for that name (tools.people_for, the same gate), so the card carries
    # nothing the agent may not see. Two small queries; the courses and
    # their Canvas payloads are the ones the view already holds.
    from studybuddy_server import tools
    with student_scope(engine, sid) as c:
        syllabi = dict(c.execute(text(
            "SELECT co.canvas_course_id, m.text FROM enrolments e JOIN courses co ON co.id = e.course_id "
            f"JOIN {READING} JOIN course_materials m ON m.id = x.material_id "
            "WHERE e.student_id = :s"), {"s": sid}).all())
        domains = c.execute(text("SELECT u.email_domains FROM students s JOIN universities u ON u.id = s.university_id "
                                 "WHERE s.id = :s"), {"s": sid}).scalar() or []
    credits: dict[str, float] = {}
    for m in (facts.timetable if facts and facts.timetable else []):
        if m.get("credits") is not None:
            credits.setdefault(bare_code(m["course_code"]).upper(), float(m["credits"]))
    by_course: dict[int, list[dict]] = {}
    for r in assignments:
        if r.course_canvas_id is not None:
            by_course.setdefault(int(r.course_canvas_id), []).append(r.payload)
    groups_by_course: dict[int, list[dict]] = {}
    for r in groups:
        if r.course_canvas_id is not None:
            groups_by_course.setdefault(int(r.course_canvas_id), []).append(r.payload)
    inputs = []
    for co in view.courses:
        code = bare_code(co["code"] or "").upper()
        x = co.get("extract") or {}
        sc = scales.get(co["canvas_course_id"])
        pct = None
        for e in (co.get("canvas") or {}).get("enrollments") or []:
            if e.get("computed_current_score") is not None:
                pct = float(e["computed_current_score"])
        # Canvas publishes no current total for this course: the graded
        # items in the same snapshot are the truth the row must show
        # (2026-11-08), never a bare "no score yet".
        items_percent, graded_items = (None, ())
        if pct is None:
            items_percent, graded_items = _items_figure(
                co.get("canvas"), by_course.get(int(co["canvas_course_id"]), []),
                groups_by_course.get(int(co["canvas_course_id"]), []))
        inputs.append(status.CourseInput(
            code=code, name=display_name(co["name"], code), percent=pct, credits=credits.get(code),
            scale=[(str(l), float(f)) for l, f in sc] if sc else None,
            max_absences=x.get("max_absences"), attendance_policy=x.get("attendance_policy"),
            roll_call=_roll_call(by_course.get(int(co["canvas_course_id"]), [])),
            held=_held(all_events, code, now),
            instructors=tuple((p["name"], p["email"]) for p in tools.people_for(
                syllabi.get(co["canvas_course_id"]), (co.get("canvas") or {}).get("teachers") or [], domains)),
            items_percent=items_percent, graded_items=graded_items,
            synced_at=synced.get(int(co["canvas_course_id"]))))
    points = {k: float(v) for k, v in (uni.grade_points if uni else {}).items()}
    default_scale = [(str(l), float(f)) for l, f in (uni.default_scale if uni else [])]
    return status.build(inputs, points, default_scale,
                        facts.prior_gpa if facts else None, float(facts.prior_credits or 0) if facts else 0.0)


def expand(events: list[CalendarEvent], first: date, last: date, skip: set[str],
           swaps: dict[str, str]) -> list[CalendarEvent]:
    """Dated occurrences of recurring class blocks inside [first, last], the
    way the library turns a weekly pattern into real class dates: closed
    days skipped, timetable swaps honoured. Dated events pass through."""
    out: list[CalendarEvent] = []
    for e in events:
        if not e.rrule:
            out.append(e)
            continue
        parts = dict(p.split("=", 1) for p in e.rrule.split(";") if "=" in p)
        days = [d for d in parts.get("BYDAY", "").split(",") if d]
        until = parts.get("UNTIL", "")
        try:
            until_day = date(int(until[:4]), int(until[4:6]), int(until[6:8]))
        except ValueError:
            until_day = last
        start_day, end_day = max(first, e.start.date()), min(last, until_day)
        if end_day < start_day or not days:
            continue
        for iso in session_dates(days, start_day, end_day, skip, swaps):
            day = date.fromisoformat(iso)
            out.append(CalendarEvent(
                uid=f"{e.uid}-{iso}", summary=e.summary,
                start=datetime.combine(day, e.start.time()), end=datetime.combine(day, e.end.time()),
                location=e.location, description=e.description))
    return out


def load(engine: Engine, sid: uuid.UUID, now: datetime, own: list[CalendarEvent] | None = None) -> View:
    with student_scope(engine, sid) as c:
        st = c.execute(text(
            "SELECT s.name, s.email, s.state, s.expires_on, sec.canvas_expires_on, sec.google_status, u.slug, "
            # The member number and how many have joined (plan 2026-10-03): the Settings line.
            "u.timezone, s.member_no, members_so_far() AS members FROM students s LEFT JOIN student_secrets sec ON sec.student_id = s.id "
            "LEFT JOIN universities u ON u.id = s.university_id WHERE s.id = :s"
        ), {"s": sid}).mappings().one()
        # The campus's clock (tasks/campus-timezone-plan.md, T3): an aware now is read on it; a naive one is it.
        tz = campus.zone(st["timezone"])
        now = now.astimezone(tz).replace(tzinfo=None) if now.tzinfo else now
        today = now.date()
        # The LinkedIn export's count rides on the preferences read (the Connections tab, 2026-11-03): no query of its own.
        prefs = c.execute(text(
            "SELECT p.*, (SELECT count(*) FROM connections x WHERE x.student_id = :s AND x.live) AS linkedin_people, "
            "(SELECT max(finished_at) FROM connection_imports i WHERE i.student_id = :s) AS linkedin_uploaded "
            "FROM preferences p WHERE p.student_id = :s"), {"s": sid}).mappings().first()
        courses = c.execute(text(
            "SELECT co.canvas_course_id, co.code, co.name, x.payload AS extract, x.flags, e.no_syllabus, e.finn_on, "
            "x.own AS own_reading, x.created_at AS read_at, "
            "EXISTS (SELECT 1 FROM work_items w WHERE w.student_id = :s AND w.course_id = co.id AND w.kind = 'syllabus' "
            " AND w.status IN ('queued', 'claimed')) AS syllabus_waiting, "
            "(SELECT payload FROM canvas_snapshots cs WHERE cs.student_id = :s "
            " AND cs.endpoint = 'courses' AND cs.canvas_id = co.canvas_course_id) AS canvas "
            "FROM enrolments e JOIN courses co ON co.id = e.course_id "
            f"LEFT JOIN {READING} "
            "WHERE e.student_id = :s AND e.active AND NOT e.dropped ORDER BY co.code"
        ), {"s": sid}).mappings().all()
        from studybuddy_server.careers import KINDS_SQL as careers_kinds      # careers imports nothing of this module
        items = c.execute(text(
            "SELECT w.id, w.kind, w.title, w.status, w.needs_you, w.claimed_until, w.created_at, w.brief->>'canvas_url' AS canvas_url, w.brief->>'task' AS task, w.brief->'tool'->>'name' AS tool, w.brief->>'publisher_answer' AS publisher_answer, w.brief->'exam' AS exam, w.brief ? 'imported_from' AS imported, "
            "sub.id AS submission_id, sub.kind AS sub_kind, sub.created_at AS written_at, sub.meta, "
            "(SELECT min(created_at) FROM submissions f WHERE f.item_id = w.id) AS first_at, "
            # When the agent last wrote it: an edit on the site or a Docs read-back is the student's (2026-10-08).
            "(SELECT max(created_at) FROM submissions f WHERE f.item_id = w.id "
            " AND NOT (f.meta ?| array['edited_on_site', 'edited_in_docs']) "
            # Nor is an import's version 1, stamped with its week, often ahead (2026-10-09).
            " AND NOT (w.brief ? 'imported_from' AND f.version = 1)) AS agent_at "
            "FROM work_items w LEFT JOIN LATERAL (SELECT * FROM submissions s WHERE s.item_id = w.id "
            " ORDER BY version DESC LIMIT 1) sub ON true "
            # The dashboard's work is school's: what the agent writes for Careers lives on /careers alone.
            # Nor is a syllabus to read: it is answered with a reading, not written, and shows under Settings.
            f"WHERE w.student_id = :s AND w.kind NOT IN ({careers_kinds}, 'syllabus') "
            # Nor a hidden class's (COAST-60): its drafts and notes stay, out of sight.
            "AND NOT EXISTS (SELECT 1 FROM enrolments e WHERE e.student_id = :s AND e.course_id = w.course_id AND e.dropped) "
            "ORDER BY w.created_at DESC"), {"s": sid}).mappings().all()
        run = c.execute(text(
            "SELECT started_at, finished_at, status, failed_step, changes FROM runs "
            "WHERE student_id = :s AND kind = 'nightly' ORDER BY started_at DESC LIMIT 1"),
            {"s": sid}).mappings().first()
        connector_runs = c.execute(text(
            "SELECT count(*) FROM runs WHERE student_id = :s AND kind = 'connector' "
            "AND started_at > now() - interval '3 days'"), {"s": sid}).scalar_one()
        # The agent's last real call, from the tokens the endpoint stamps: with work
        # waiting the notice keeps the morning alert's 36 hours (2026-09-17).
        agent_called = c.execute(text("SELECT max(last_used) FROM connector_tokens WHERE student_id = :s"),
                                 {"s": sid}).scalar()
        agent_run = c.execute(text(
            "SELECT finished_at, changes FROM runs WHERE student_id = :s AND kind = 'connector' "
            "ORDER BY started_at DESC LIMIT 1"), {"s": sid}).mappings().first()
        course_docs = dict(c.execute(text(
            "SELECT course_code, doc_url FROM course_docs WHERE student_id = :s"), {"s": sid}).all())
        drive_folders = {scope: folder_url(fid) for scope, fid in c.execute(text(
            "SELECT scope, folder_id FROM drive_folders WHERE student_id = :s"), {"s": sid}).all()}
        # Settings says what a press of Refresh from Canvas did (2026-09-17): one a day,
        # and the second press used to vanish without a word.
        zone = (prefs["run_tz"] if prefs else None) or st["timezone"] or "America/New_York"
        run_now = c.execute(text(
            "SELECT status, updated_at FROM jobs WHERE student_id = :s AND kind = 'now' AND due_on = :d"),
            # now is the campus wall clock; astimezone alone would read it as the server's.
            {"s": sid, "d": now.replace(tzinfo=tz).astimezone(ZoneInfo(zone)).date()}).mappings().first()
        # Whether any agent holds a live grant: the banner for "no run" reads
        # differently on an account that has never connected one.
        connected = c.execute(text(
            "SELECT count(*) FROM connector_tokens WHERE student_id = :s AND NOT revoked "
            f"AND kind = 'refresh' AND expires_at > now() AND {AGENT_GRANT}"), {"s": sid}).scalar_one()
        # Which agents: the banner's fix is for the one connected, whatever
        # the preference says (2026-09-17).
        agents = {(n or "").strip().lower() for n in c.execute(text(
            "SELECT DISTINCT cl.client_name FROM connector_tokens t JOIN oauth_clients cl ON cl.client_id = t.client_id "
            f"WHERE t.student_id = :s AND NOT t.revoked AND t.kind = 'refresh' AND t.expires_at > now() AND t.{AGENT_GRANT}"),
            {"s": sid}).scalars()} - {""}
        # What Today offers next (decision 2026-09-16): the calendar until a
        # feed exists, the agent once work is staged for it.
        has_feed = c.execute(text("SELECT count(*) FROM feeds WHERE student_id = :s"), {"s": sid}).scalar_one() == 1
        staged = c.execute(text("SELECT count(*) FROM work_items WHERE student_id = :s AND status IN ('queued', 'claimed')"),
                           {"s": sid}).scalar_one()
        from studybuddy_server import calls                     # calls imports app, which imports this module
        agent_calls = calls.today(c, sid)
        mail = [dict(r) for r in c.execute(text(
            "SELECT message_key, sender, subject, received_at, category, summary, action, link FROM mail_reports "
            "WHERE student_id = :s AND done_at IS NULL AND received_at >= now() - interval '14 days' "
            "ORDER BY (category = 'other'), received_at DESC"), {"s": sid}).mappings()]
        # StudyBuddy's own messages (decision 2026-09-29, the Inbox): until Done or their expiry.
        sent = [dict(r) for r in c.execute(text(
            "SELECT id, body, link, sent_at FROM messages WHERE student_id = :s AND done_at IS NULL "
            "AND (expires_at IS NULL OR expires_at > now()) ORDER BY sent_at DESC"), {"s": sid}).mappings()]
    from studybuddy_server import srs
    raw = feed.events_for(engine, sid, today)
    with student_scope(engine, sid) as c:
        # A syllabus handed in by hand, waiting for the run that reads it.
        waiting_syllabi = {bare_code(r or "").upper() for r in c.execute(text(
            "SELECT co.code FROM enrolments e JOIN courses co ON co.id = e.course_id "
            "JOIN course_materials m ON m.course_id = co.id AND m.kind = 'syllabus' "
            f"AND m.canvas_file_id IS NULL WHERE e.student_id = :s AND {READING_ID} IS NULL"),
            {"s": sid}).scalars()}
    view = View(tz=tz, now=now, student={**dict(st), "connector_runs_3d": connector_runs, "connected": connected, "id": sid,
                         "has_feed": has_feed, "staged": staged, "agents": agents, **agent_calls,
                         "agent_quiet_hours": (None if agent_called is None else
                                               int((datetime.now(timezone.utc) - agent_called).total_seconds() // 3600))},
                prefs=dict(prefs) if prefs else {"theme": "system", "text_size": 0, "agent": "claude",
                                                 "study_on_shabbat": False, "study_window": "evening",
                                                 "run_tz": None, "run_hour": 2, "run_days": "1111111"},
                courses=[dict(r) for r in courses],
                events=expand(raw, today - timedelta(days=1),
                              today + timedelta(days=8), study_blocks.closed_days(st["slug"] or ""),
                              study_blocks.schedule_swaps(st["slug"] or "")),
                items=[dict(r) for r in items], last_run=dict(run) if run else None,
                agent_run=dict(agent_run) if agent_run else None,
                run_now=dict(run_now) if run_now else None,
                token_expires=st["canvas_expires_on"], stamp=stamp(engine, sid), course_docs=course_docs, drive_folders=drive_folders,
                mail=mail, messages=sent, uploaded=waiting_syllabi, own=list(own or []))
    # One fetch each of the things several tabs read: the calendar, the
    # assignment snapshot, the notes. Live the database is another machine,
    # and every statement is a round trip (Ari, 2026-09-13: the latency).
    term_events = expand(raw, today - timedelta(days=140), today, study_blocks.closed_days(st["slug"] or ""),
                         study_blocks.schedule_swaps(st["slug"] or ""))
    with student_scope(engine, sid) as c:
        # The announcements ride the same statement (the Inbox, 2026-09-29): no round trip of their own.
        # So do the Inbox's Done keys (0056), one row each.
        rows = c.execute(text("SELECT endpoint, canvas_id, course_canvas_id, payload, fetched_at FROM canvas_snapshots WHERE student_id = :s "
                              "AND endpoint IN ('assignments', 'announcements', 'assignment_groups') "
                              "UNION ALL SELECT 'inbox_done', NULL, NULL, to_jsonb(key), NULL FROM inbox_done WHERE student_id = :s"),
                         {"s": sid}).all()
        notes = [n for n in weekly._notes_in(c, sid) if not n["hidden"]]     # a hidden class's stay, out of sight
        view.uploads = upload.listing(c, sid)
    snapshot = [r for r in rows if r.endpoint == "assignments"]
    # The status card's item-level grades and per-course last sync ride the
    # same statement (2026-11-08): the groups were already snapshotted by
    # ingest, and a course's last sync is its snapshots' latest fetch.
    card_groups = [r for r in rows if r.endpoint == "assignment_groups"]
    synced: dict[int, datetime] = {}
    for r in rows:
        if r.course_canvas_id is not None and r.fetched_at is not None:
            if r.course_canvas_id not in synced or r.fetched_at > synced[r.course_canvas_id]:
                synced[r.course_canvas_id] = r.fetched_at
    view.inbox_done = {r.payload for r in rows if r.endpoint == "inbox_done"}
    # Two weeks of the classes the student is in (in-house review): a dropped
    # class's rows, or a course Canvas has refused since, are never pruned by
    # ingest, so the page keeps the promise itself.
    current = {co.get("canvas_course_id") for co in view.courses}
    since = now.replace(tzinfo=None) - timedelta(days=14)
    view.announcements = sorted(
        (a for a in ({**r.payload, "canvas_id": r.canvas_id, "course_canvas_id": r.course_canvas_id}
                     for r in rows if r.endpoint == "announcements")
         if a["course_canvas_id"] in current and (at := _posted(a)) is not None
         and _campus(at, view.tz).replace(tzinfo=None) >= since),
        key=lambda a: _campus(_posted(a), view.tz).replace(tzinfo=None), reverse=True)   # a zoneless row never meets an aware one
    for r in snapshot:
        if r.payload.get("html_url"):
            view.assignments[r.payload["html_url"]] = r.payload
    view.card = status_card(engine, sid, view, now, term_events, snapshot, card_groups, synced)
    view.cards_due = srs.due_count(engine, sid, today)
    view.decks = srs.decks(engine, sid, today)
    view.cards_by_lecture = [(item, code, lecture, n) for item, code, lecture, _, n in view.decks if n]
    view.next_note = _next_note(engine, sid, view, now, term_events)
    view.week_docs = weekly.groups(engine, sid, today, notes)
    view.lecture_gaps = _lecture_gaps(term_events, notes, now, view.tz)
    view.chapters = weekly.chapters(engine, sid, today, notes)
    if today.weekday() in (5, 6):
        monday = today - timedelta(days=today.weekday())
        for it in view.items:
            # Keyed on the week the note was FIRST written, like the week
            # document: an edit is a new version, not a new lecture.
            if it["sub_kind"] == "notes" and it["first_at"] and weekly.week_of(it["first_at"]) == monday:
                for q in (it["meta"] or {}).get("quiz", []):
                    view.weekend_quizzes.append({"title": it["title"], **q,
                                                 "from_lecture": bool((it["meta"] or {}).get("from_lecture"))})
    return view


# ------------------------------------------------------------- rendering

def _score(course: dict) -> str:
    canvas = course.get("canvas") or {}
    for e in canvas.get("enrollments") or []:
        s = e.get("computed_current_score")
        if s is not None:
            return f"{s:g}%"
    return "no score recorded"


def _course_names(view: View) -> dict[str, str]:
    return {bare_code(c["code"] or "").upper(): display_name(c["name"], bare_code(c["code"] or ""))
            for c in view.courses}


def _event_line(e: CalendarEvent, names: dict[str, str]) -> str:
    code = e.summary.split(" — ")[0].partition(" (")[0].strip()
    label = names.get(code.upper(), code)
    if e.all_day:
        title = e.summary.split(" — ", 1)[1] if " — " in e.summary else e.summary
        return f"<li class=due-line><span class=t>due</span> {esc(label)}: {esc(title)}</li>"
    room = f" · {esc(short_room(e.location))}" if e.location else ""
    return f"<li><span class=t>{e.start:%H:%M}–{e.end:%H:%M}</span> {esc(label)}{room}</li>"


def _ended(view: View, today: date) -> str:
    """The ended account's prompt (decision 2026-09-30): above the tabs, so
    every tab carries it, with the day a free trial ended, a button, and what
    is due this week that has no draft. The count is of deadlines the page
    already holds, so it costs no query. Supersedes the line among Today's
    banners."""
    if view.student["state"] != "expired":
        return ""
    v = view.setup
    lead = (f"Your free trial ended on {onboarding.short_date(v.trial_ended)}." if v is not None and v.trial_ended
            else "Your StudyBuddy has ended.")
    drafted = {it["canvas_url"] for it in view.items if it["kind"] == "homework" and it["canvas_url"] and it["submission_id"]}
    n = sum(1 for e in _week_due(view, today)
            if next((part for part in (e.description or "").split() if part.startswith("http")), None) not in drafted)
    pile = f" {n} thing{'' if n == 1 else 's'} due this week that StudyBuddy has not prepared." if n else ""
    button = (f"<a class='btn primary' href='{esc(view.checkout)}'>Subscribe, $4.99 a month</a>" if view.checkout else
              "<a class='btn primary' href='/earn'>Bring 3 friends</a>" if v is not None and v.referrals else "")
    return (f"<aside class=ended><p><b>{lead}</b>{pile} Your dashboard and downloads stay for 30 days; "
            f"nothing new is staged.</p>{button}</aside>")


def _banners(view: View, today: date, quiet: bool = False) -> list[str]:
    """The red notes. `quiet` the day of setup, when You're set already says when the first run is."""
    out = []
    run = view.last_run
    if run is None:
        if not quiet:
            hour, zone = _run_clock(view)
            out.append(f"No nightly run yet. The first one runs at {hour:02d}:00 {zone_words(zone)} time.")
    elif run["status"] != "ok":
        out.append(f"Last night's run: {esc(run['status'])} at step {esc(run['failed_step'] or '?')}.")
    if view.student.get("google_status") == "broken":
        out.append("Google's grant has expired; the Docs and calendar mirror is paused. "
                   "<a href='/google/connect'>Reconnect Google</a>. The feed keeps working.")
    if not view.student.get("connected"):
        # Never connected an agent: nothing broke, nothing has started. Asked
        # for once there is work for it (decision 2026-09-16), with the count.
        n = view.student.get("staged") or 0
        if n:
            out.append(f"{n} item{'s' if n != 1 else ''} waiting for your agent: notes, drafts and quizzes it "
                       "would write tonight. <a href='/onboarding#step4'>Connect Claude or ChatGPT</a>.")
    # A connected agent that is idle or silent is said in its own card, beside its button (_finn_warn).
    return out


def _finn_warn(view: View) -> str:
    """Why the connected agent needs a press, said in its card beside the
    button (decision 2026-10-03), not as a banner pointing at it."""
    run = view.last_run
    if view.student.get("idle_at") and (view.student.get("staged") or 0):
        # It came and wrote nothing (tasks/agent-call-log-plan.md): a plan
        # limit, a crash, or every submit refused. Not silence, so not the
        # schedule's fix; why it failed is StudyBuddy's to find, in the alert.
        return f"{_named(view)} connected {_campus(view.student['idle_at'], view.tz):%a at %H:%M} and wrote nothing."
    if run is not None and (view.student["connector_runs_3d"] + (view.student.get("wrote_3d") or 0) == 0 or (
            (view.student.get("staged") or 0) and (view.student.get("agent_quiet_hours") is None
                                                   or view.student["agent_quiet_hours"] >= 36))):
        # Connected and silent (2026-09-17, two trial students for days): whether
        # it ever ran, and the nightly schedule as the fix after the button
        # (2026-09-28: the run is the student's press, on their own plan).
        hours = view.student.get("agent_quiet_hours")
        # No run reported is said as just that, however lately it called (Ari, 2026-10-10: setup's whoami
        # minutes ago read as "No call from Finn in two nights" on a first Today). Not "never run": it may have
        # written, or read a syllabus, without report_run (Codex, 2026-10-10).
        silent = (f"{_named(view)} has not finished a run yet" if view.agent_run is None else
                  f"No call from {_named(view)} in two nights" if hours is not None and hours < 72 else
                  f"No run from {_named(view)} in three nights")
        if view.in_claude and _agent(view)[0] == "chatgpt":
            # In ChatGPT the page sends a chatgpt.com/?q= link into the chat as the student's own message
            # (2026-10-06: three students' nights were never scheduled, though StudyBuddy asked the agent).
            from urllib.parse import quote
            from studybuddy_server import mcp, tools         # mcp imports app; app imports this
            zone = view.prefs.get("run_tz") or view.student.get("timezone") or "America/New_York"
            ask = mcp.schedule_ask(mcp.night_times(int(view.prefs.get("run_hour", 2) or 0), zone, tools.CHATGPT_NIGHT_RUNS))
            return (f"{silent}. <a href='https://chatgpt.com/?q={quote(ask, safe='')}'>Set it up to run overnight</a>"
                    " and it runs without a press.")
        if view.in_claude:
            return f"{silent}. {_schedule_copy(view)}"
        where = "/?tab=settings&amp;s=connectors" if view.in_claude else "/onboarding#step4"
        return f"{silent}. <a href='{where}'>Schedule it nightly</a> and it runs without a press."
    return ""


def _night_zone(view: View) -> str:
    return view.prefs.get("run_tz") or view.student.get("timezone") or "America/New_York"


def _scheduled(view: View) -> bool:
    """Whether a run closed in the student's night in 36 hours, as whoami reads it: the schedule working."""
    hour, zone = int(view.prefs.get("run_hour", 2) or 0), ZoneInfo(_night_zone(view))
    return any(campus.in_night(at.astimezone(zone).hour, hour) for at in view.student.get("reports_36h") or [])


def _schedule_copy(view: View) -> str:
    """In Claude, the ask that sets up the night (Ari, 2026-10-08: Claude students got the steps, ChatGPT
    students one press). Claude's page cannot open claude.ai, so the press copies the ask (data-copies)."""
    from studybuddy_server import mcp                   # mcp imports app; app imports this
    ask = mcp.schedule_ask(mcp.night_times(int(view.prefs.get("run_hour", 2) or 0), _night_zone(view), 1))
    return (f"<button type=button class=ask data-copies='{esc(ask)}'>Copy the ask</button> "
            "and paste it into a new Claude chat; it then runs every night without a press.")


def _apps_line(view: View, name: str) -> str:
    """In the chat app, what the agent cannot use, by its own last word (Ari, 2026-10-10): every app until it
    has said, nothing once it has all three."""
    if not view.in_claude:
        return ""
    from studybuddy_server.tools import CHAT_APPS          # tools imports this module's neighbours
    # Only the app in use now: another's report says nothing of this one (Codex, 2026-10-10).
    has = view.prefs.get("chat_apps") if view.prefs.get("chat_apps_app") == _agent(view)[0] else None
    missing = None if has is None else [label for k, label in CHAT_APPS.items() if k not in has]
    # Each account's state and its fix are on Connections (decision 2026-11-03).
    return "" if missing == [] else onboarding.chat_apps_line(_agent(view)[0], name, missing).replace(
        "</p>", " <label class=golab for=pg-connections>See Connections</label></p>")


HELD = {"submit_mail_report": "the mail report", "submit_notes": "notes", "submit_mock_exam": "a mock paper",
        "submit_draft": "a draft", "report_run": "the run's report"}


def _held_back(view: View) -> str:
    """What ChatGPT's own safety checks blocked in the last day (plan 2026-10-12): mostly in its unattended
    night runs, while the same save goes through with the student there. Run now, on this card, finishes it."""
    blocked = view.student.get("blocked") or []
    if not (blocked and view.in_claude and _agent(view)[0] == "chatgpt"):
        return ""
    what = list(dict.fromkeys(HELD.get(t, "a save") for t in blocked))
    said = what[0] if len(what) == 1 else ", ".join(what[:-1]) + " and " + what[-1]
    return (f"<p class=tsub>ChatGPT's safety checks held back {esc(said)} in the last day. "
            f"Run {esc(naming.of(view.prefs))} now while you're here and it usually goes through.</p>")


def _publisher_cards(view: View, csrf: str) -> str:
    """Today asks, set by set, before the agent may open a publisher set (decisions 2026-11-03, 2026-11-09):
    Allow covers that set only, for any platform a set names. The student's own Claude page cannot post a
    form, so there it links to StudyBuddy."""
    out = []
    for it in view.items:
        if not it.get("tool") or it.get("status") not in ("queued", "claimed") \
                or it.get("task") != "prep" or it.get("publisher_answer"):
            continue
        name, tool = _named(view), it["tool"]
        act = (f"<p class=tact><a class=btn href='{esc(view.in_claude)}/' target=_blank rel=noopener>Answer on StudyBuddy</a></p>"
               if view.in_claude else
               f"<form method=post action='/publisher' class=tact><input type=hidden name=csrf value='{esc(csrf)}'>"
               f"<input type=hidden name=item value='{esc(it['id'])}'><button class=btn name=answer value=allow>Allow</button>"
               "<button class=btn name=answer value=deny>Don't allow</button></form>")
        out.append(f"<section class=wide data-page=now><div class=tcard><p class=tk>{esc(tool)}</p>"
                   f"<h2>Let {name} do {esc(it['title'])} in {esc(tool)}?</h2>"
                   f"<p class=tsub>{name} opens it from Canvas, enters the answers and stops before Submit, which stays "
                   f"yours. If {esc(tool)} asks for its own sign-in, it uses the login you stored for it in your agent's "
                   "vault, never one from a chat, and it stops at a quiz, a test or anything that uses an attempt. "
                   f"This yes is for this set only. {esc(tool)}'s own terms may not allow this: the account is "
                   f"yours, and so is the choice.</p>{act}</div></section>")
    return "".join(out)


def _finn(view: View) -> str:
    """The agent's card beside Next and Do next (decision 2026-10-03): what
    waits for it, why it needs a press if it does, and Run Finn now. Shown
    whenever an agent is connected, with nothing waiting too (Ari,
    2026-10-01: a run still reads the mail)."""
    if not view.student.get("connected"):
        return ""
    name, n = _named(view), view.student.get("staged") or 0
    warn = _finn_warn(view)
    run = view.agent_run or {}
    last = f"last ran {_campus(run['finished_at'], view.tz):%a %H:%M}" if run.get("finished_at") else ""   # never run: the warning says it
    label = f"Run {naming.of(view.prefs)} now"     # unescaped: run_now escapes it
    if view.in_claude:
        # In the student's own Claude the work is written on the page (plan 2026-10-02): no new chat.
        # In ChatGPT, whose page cannot write, the page sends data-ask into the chat (2026-10-03).
        from studybuddy_server.mcp import RUN_NOW_PROMPT     # mcp imports app; app imports this
        # Setup just finished in ChatGPT and no run yet: the page presses it itself (Ari, 2026-10-10).
        auto = " data-autorun" if view.first and run == {} and _agent(view)[0] == "chatgpt" else ""
        button = (f"<button type=button class='btn runq'{auto} data-ask='{esc(RUN_NOW_PROMPT)}'>{esc(label)}</button>"
                  "<span class=runline></span>")
        hint = ""
    else:
        agent = onboarding.run_agent(view.student.get("agents") or set(), _agent(view)[0])
        button = onboarding.run_now(agent, label=label)
        hint = f"<p class=thint>Opens {AGENTS[agent]} with the ask filled in. You press Send.</p>"
    # A warning is something the student must do, so the dolphin waves for it (Ari, 2026-10-14).
    return (f"<div class='tcard tfinn'{' data-finn=input' if warn else ''}><p class=tk>{finn.avatar()}<span class='live{' warn' if warn else ''}' aria-hidden=true></span>{name}"
            + (f"<span>{last}</span>" if last else "") + "</p>"
            + (f"<h2>{n} item{'' if n == 1 else 's'} waiting</h2><p class=tsub><span>Notes, drafts and mock papers StudyBuddy staged for {name}.</span></p>"
               if n else "<h2>Nothing waiting</h2><p class=tsub><span>A run now still reads your school mail.</span></p>")
            + _just_set(view, name)
            + (f"<p class=twarn>{warn}</p>" if warn else "")
            + _held_back(view)
            + _apps_line(view, name)
            # From the first day, not after two silent nights (Ari, 2026-10-08): a Claude night not yet scheduled.
            + (f"<p class=tsub>Not set to run overnight yet. {_schedule_copy(view)}</p>"
               if not warn and view.in_claude and _agent(view)[0] == "claude" and not _scheduled(view) else "")
            + f"<p class=tact>{button}</p>{hint}</div>")


def _just_set(view: View, name: str) -> str:
    """The day of setup, one line in the agent's card (Ari, 2026-11-03: not a paragraph under the top row).
    StudyBuddy's own Canvas update is not Finn's run: no red alarm beside this the day of setup (Ari, 2026-10-08)."""
    if view.setup is None or not onboarding.just_set(view.setup):
        return ""
    hour, zone = _run_clock(view)
    first = (f" StudyBuddy updates from Canvas every night; the first update is at {hour:02d}:00 {zone_words(zone)} time."
             if view.last_run is None else "")
    return f"<p class='tsub tset'>You're set: {name} has done its first run.{first}</p>"


def _offer(view: View) -> str:
    """The free week's end date while it runs, a quiet line in the rail just
    above Settings on every tab (Ari, 2026-11-03: not under Today's top row).
    Opened at sign-up with no card (decision 2026-09-29), it offers the
    subscription; Stripe's card-first week (2026-09-25) already has one, to
    cancel from Settings."""
    if view.setup is None or not view.setup.trial_ends:
        return ""
    ends = onboarding.short_date(view.setup.trial_ends)
    if view.setup.no_card and not view.setup.checkout:
        return f"<p class=roffer>Free until {ends} · <a href='/earn'>3 friends keep it free</a></p>"
    if view.setup.no_card:
        return f"<p class=roffer>Free until {ends} · <a href='{esc(view.setup.checkout)}'>Subscribe</a></p>"
    return f"<p class=roffer>Free until {ends}, then $4.99 a month. Cancel any time from Settings.</p>"


def _syllabus_notice(view: View, names: dict[str, str]) -> str:
    """The classes still missing a syllabus, named, with the way to fix it
    (Ari, 2026-09-16): the upload lives under Settings behind the menu, and
    a class with no syllabus quietly gets a worse StudyBuddy -- no weights,
    no exam dates, so no mock papers. Quiet, not an
    alarm. An upload waiting to be read is not missing, and a class the
    student says has none is left alone."""
    missing, reading = [], []
    for c in view.courses:
        if c.get("extract"):
            continue
        code = bare_code(c["code"] or "").upper()
        if code in view.uploaded:
            reading.append(names.get(code, code))
        elif not c.get("no_syllabus"):
            missing.append(names.get(code, code))
    out = []
    if missing:
        n = len(missing)
        out.append(f"{n} of your classes {'has' if n == 1 else 'have'} no syllabus, so StudyBuddy does not know "
                   f"{'its' if n == 1 else 'their'} grading or exam dates: {esc(', '.join(missing))}. "
                   + (f"Open a regular {_agent(view)[1]} chat, upload the syllabus, and paste these words: "
                      + " ".join(_copy_words(f"Here's my syllabus for {name}. Read it into StudyBuddy.") for name in missing)
                      + " Or <a href='/?tab=settings&amp;s=syllabi'>say a class has none</a>."
                      if view.in_claude else
                      "<a href='/?tab=settings&amp;s=syllabi'>Upload the syllabus</a>, or say a class has none."))
    if reading:
        out.append(f"Reading the syllabus you uploaded for {esc(', '.join(reading))}.")
    return " ".join(out)


def _copy_words(words: str) -> str:
    """Words to paste beside a file in a chat, shown and copied by one press (data-copies, studybuddy.js)."""
    return f"\u201c{esc(words)}\u201d <button type=button class=ask data-copies='{esc(words)}'>Copy the words</button>"


def _lecture_gaps(events: list[CalendarEvent], notes: list[dict], now: datetime, tz: ZoneInfo,
                  days: int = 7) -> list[tuple[str, CalendarEvent]]:
    """Each class that met in the last `days` with no note for it first written
    since its last meeting began (decision 2026-10-04, uploads go into a chat):
    its code and that meeting. A handed note carries no lecture date, so a note
    for the class written after the class is taken to be its notes."""
    at = now.replace(tzinfo=None)
    last: dict[str, CalendarEvent] = {}
    for e in events:
        if e.all_day or e.summary.startswith(("Study", "Review:")) or not at - timedelta(days=days) <= e.end <= at:
            continue
        code = _code_of(e.summary).upper()
        if code and (code not in last or e.start > last[code].start):
            last[code] = e
    newest: dict[str, datetime] = {}
    for n in notes:
        code, first = bare_code(n["code"] or "").upper(), n["first_at"]
        if first is not None:
            newest[code] = max(newest.get(code, datetime.min), _campus(first, tz).replace(tzinfo=None))
    return [(code, e) for code, e in sorted(last.items()) if newest.get(code, datetime.min) < e.start]


MAIL_TODAY_DAYS = 3     # Today's glance; the Inbox keeps the fourteen the connector holds (2026-09-29)


def _mail_row(m: dict, label: str, csrf: str, page: str, tz: ZoneInfo, today: date | None = None) -> str:
    """One reported message: who, when, the agent's line, and Open, Ask and
    Done. Done from the Inbox comes back to the Inbox, where the line is the
    Inbox's one-line row and says it is email (decisions 2026-09-30, one
    Inbox and the Inbox is a dense list)."""
    from studybuddy.mail import sender_name
    when = _campus(m["received_at"], tz)
    where = []
    if m.get("link"):
        where.append(f"<a href='{esc(m['link'])}' target=_blank rel='noopener noreferrer'>Open</a>")
    if m.get("action"):
        where.append(f"<button type=button class=ask data-task='{esc(m['action'])}'>Ask {label}</button>")
    # Done takes the line off at once (Ari, 2026-09-28: it never cleared).
    back = "<input type=hidden name=tab value=inbox>" if page == "inbox" else ""
    where.append(f"<form method=post action='/mail/done' class=mdone><input type=hidden name=csrf value='{esc(csrf)}'>"
                 f"<input type=hidden name=key value='{esc(m['message_key'])}'>{back}<button class=ask>Done</button></form>")
    if page == "inbox":
        return _inbox_row("mail", "Email", f"<span class=sname title='{esc(m['sender'])}'>{esc(sender_name(m['sender']))}</span>",
                          f"<b>{esc(m['subject'])}</b><span class=dim>{esc(m['summary'])}</span>",
                          m["received_at"], today, "".join(where), esc(m["summary"]), tz)
    return (f"<div class=row><span class=who title='{esc(m['sender'])}'>{esc(sender_name(m['sender']))}"
            f"<span class=dim>{esc(f'{when:%a %-d %b}')}</span></span>"
            f"<span class=what><b>{esc(m['subject'])}</b><span class=dim>{esc(m['summary'])}</span></span>"
            f"<span class=where>{''.join(where)}</span></div>")


def _connect_gmail(view: View) -> str:
    """Students add Gmail to their agent from here once set up (Ari,
    2026-09-28), so the empty mail says how for the agent they use: the
    one connected, whatever the preference says (alight, 2026-09-29)."""
    read = view.student.get("mail_read_at")
    if read:    # the agent reported, so Gmail is connected: say so, not how (decision 2026-10-01)
        return (f"<p class=note>{_named(view)} read your school mail {_campus(read, view.tz):%a %-d %b at %H:%M}. "
                "Nothing new about a class.</p>")
    agent = onboarding.run_agent(view.student.get("agents") or set(), _agent(view)[0])
    how = ("<a href='https://claude.ai/customize/connectors' target=_blank rel=noopener>"
           "Connect Gmail</a> with your school account." if agent == "claude" else
           "Connect Gmail with your school account: ChatGPT, <b>Plugins</b>, "
           "<b>Gmail</b>." if agent == "chatgpt" else
           f"Connect Gmail in {AGENTS[agent]} with your school account.")
    # StudyBuddy cannot see the connector: the line stays until a report comes (Ari, 2026-10-01).
    return (f"<p class=note>{how} A personal Gmail works once your school mail forwards to it. Email shows here after "
            f"{_named(view)}'s next run. <label class=golab for=pg-connections>See Connections</label></p>")


def _mail(view: View, csrf: str = "", now: datetime | None = None) -> str:
    """School mail on Today (decision 2026-09-13; the Inbox, 2026-09-29): the
    last three days' messages that concern a class, at most three, each with
    the agent's line and its action handed back with "Ask <agent>", and the way
    to the Inbox, which holds the rest. Labelled as the agent's report."""
    label = _ask_label(view)  # the task button names the agent the box hands to (2026-09-16)
    since = (now or datetime.now()).replace(tzinfo=None) - timedelta(days=MAIL_TODAY_DAYS)
    recent = [m for m in view.mail if _campus(m["received_at"], view.tz).replace(tzinfo=None) >= since]
    news = [m for m in recent if m["category"] != "other"]
    head = (f"<div class=shead><h2>Inbox</h2><span>{_named(view)}'s report · {len(news)} to read</span></div>"
            if view.mail else f"<div class=shead><h2>Inbox</h2><span>{_named(view)}'s report</span></div>")
    if not view.mail:
        body = _connect_gmail(view)
    else:
        body = (f"<div class=rows>{''.join(_mail_row(m, label, csrf, 'now', view.tz) for m in news[:3])}</div>"
                + ("<p class=note>Nothing about a class in the last three days.</p>" if not news else ""))
    body += "<p class=note><label class=golab for=pg-inbox>See all in Inbox</label></p>"
    # A fold, closed by default: the header with the count is the summary
    # line, the rows come out on a click (Ari, 2026-09-17: open, the
    # section cluttered Today).
    # Empty, it opens: the how-to is the whole point, and folded it never showed.
    unread = not view.mail and not view.student.get("mail_read_at")
    fold = "<details class=mfold open>" if view.mail_open or unread else "<details class=mfold>"
    return f"<section data-page=now id=mail>{fold}<summary>{head}</summary>{body}</details></section>"


def _notices(view: View, today: date, names: dict[str, str]) -> list[tuple[str, str]]:
    """What StudyBuddy has to tell the student that is not today's (decision
    2026-09-29): the Canvas token running out, the classes with no
    syllabus, why the agent left an item, and a referred friend joining,
    paying and paying a third time. Worked out on each load, so
    each goes by itself once it is fixed. Each has a key naming what it is
    about, the token's expiry date, the syllabus line's words, the parked
    item or the friend, so Done hides it until it changes (decision 2026-09-30, one Inbox)."""
    out = []
    if view.token_expires and (view.token_expires - today).days <= 7:
        out.append((f"token:{view.token_expires.isoformat()}",
                    f"Your Canvas token expires in {(view.token_expires - today).days} day(s). "
                    "<a href='/onboarding'>Add StudyBuddy to Chrome</a> to keep Canvas connected."))
    notice = _syllabus_notice(view, names)
    if notice:
        out.append(("syl:" + hashlib.sha256(notice.encode()).hexdigest()[:16], notice))
    for code, e in view.lecture_gaps:
        name, day = names.get(code, code), f"{e.start:%a %-d %b}"
        # The code hashed: a code may hold a space, & or /, which a key may not (Codex, 2026-10-12).
        out.append((f"notes:{hashlib.sha256(code.encode()).hexdigest()[:16]}:{e.start:%Y-%m-%d}",
                    f"No notes yet for <b>{esc(name)}</b> from {day}. "
                    + esc(f"Open a regular {_agent(view)[1]} chat, upload the lecture's transcript or recording notes, "
                          "and paste these words: ")
                    + _copy_words(f"Here's my {name} lecture from {day}. Write the notes and file them in StudyBuddy.")))
    for it in view.items:
        if it["status"] == "needs_you":
            code, sep, rest = it["title"].partition(": ")
            what = f"{names.get(bare_code(code).upper(), code)}: {rest}" if sep else it["title"]
            could_not = f"{naming.of(view.prefs)} could not do this one"
            out.append((f"parked:{it['id']}", f"{_named(view)} left <b>{esc(what)}</b>: "
                        f"{esc(it.get('needs_you') or could_not)}."))
    # A referred friend (decision 2026-09-30, the Inbox tells the referrer): from the
    # friends Earn lists, masked. Joined goes once they pay; a reward that was voided
    # by a refund, or never earned, is not announced.
    for f in (view.setup.friends if view.setup is not None else []):
        who = f"<b>{esc(f['email'])}</b>"
        earned = {r["stage"]: r for r in f["rewards"] if r["status"] != "void"}
        if not f["paid"] and not f["rewards"]:
            out.append((f"ref:{f['key']}-joined",
                        f"{who} signed up with your link. "
                        + ("You earn $3 when they start paying." if view.setup.creator else
                           "Once 3 friends start using StudyBuddy, it is free for good.")))
        if 0 in earned:     # the third activated friend (decision 2026-11-16)
            # Free for good only once the unlock is applied (Codex pass 10); the night's pass may still owe it, and the
            # pending line has its own key, so the applied one still shows after Done on the first.
            done = view.setup.unlocked or view.setup.founding
            out.append((f"ref:{f['key']}-third" + ("" if done else "-pending"),
                        f"{who} is your third friend using StudyBuddy. "
                        + ("StudyBuddy is free for good: " if done else "StudyBuddy unlocks for good tonight: ")
                        + "<label class=golab for=pg-earn>Earn</label>."))
        for stage, did in ((1, "started paying"), (3, "made a third payment")):
            if stage in earned:
                r = earned[stage]
                what = "a free month" if r["kind"] == "month" else f"${r['amount_cents'] / 100:.0f}"
                out.append((f"ref:{f['key']}-paid{stage}",
                            f"{who} {did}. You earned {what}: <label class=golab for=pg-earn>Earn</label>."))
    return [(k, n) for k, n in out if k not in view.inbox_done]


def _posted(a: dict) -> datetime | None:
    try:
        return datetime.fromisoformat((a.get("posted_at") or "").replace("Z", "+00:00"))
    except ValueError:
        return None


# What Done on an Inbox line with no row of its own may store (0056): the
# kinds _notices and the announcements key, and a short plain name.
# A "No notes yet" line is keyed by its class and day (Ari, 2026-10-12: it was missing, so Done never held).
INBOX_KEY = re.compile(r"(ann|token|syl|parked|ref):[A-Za-z0-9._-]{1,64}"
                       r"|notes:[0-9a-f]{16}:\d{4}-\d{2}-\d{2}", re.ASCII)


def _news(view: View) -> list[dict]:
    """The announcements the student has not marked Done."""
    return [a for a in view.announcements if f"ann:{a['canvas_id']}" not in view.inbox_done]


def _inbox_count(view: View, notices: list[tuple[str, str]]) -> int:
    """What the rail counts (decision 2026-09-30, one Inbox): every line on
    the Inbox, routine mail too, since every line has Done. It is the number
    of Done buttons there."""
    return len(notices) + len(view.messages) + len(_news(view)) + len(view.mail)


_SCRIPTISH = re.compile(r"<(script|style)\b.*?</\1\s*>", re.S | re.I)


def _announcement_text(message: str | None) -> str:
    """The professor's rich text as words: script and style blocks dropped,
    tags removed, entities decoded once, spaces collapsed. Escaped by the
    caller, last, so a decoded "<" is text on the page."""
    words = re.sub(r"<[^>]+>", " ", _SCRIPTISH.sub(" ", message or ""))
    words = re.sub(r"\s+", " ", html.unescape(words))
    return re.sub(r"\s+([,.;:!?)\]])", r"\1", words).strip()     # a removed tag leaves "goggles ."


def _announcement_row(a: dict, names: dict[str, str], tint: dict[str, str], code_of: dict, done: str,
                      today: date, tz: ZoneInfo) -> str:
    """One Canvas announcement (Ari, 2026-09-29): the class in its colour,
    the title and a plain-text excerpt. The professor's HTML is never shown:
    the excerpt is escaped, and the Canvas link only when it is http(s).
    Done is StudyBuddy's own; StudyBuddy never writes to Canvas."""
    code = code_of.get(a.get("course_canvas_id"), "")
    text_ = _announcement_text(a.get("message"))
    excerpt = text_ if len(text_) <= 220 else text_[:220].rsplit(" ", 1)[0] + "…"
    who = (a.get("author") or {}).get("display_name") or a.get("user_name") or ""
    url = a.get("html_url") or ""
    link = (f"<a href='{esc(url)}' target=_blank rel='noopener noreferrer'>Open</a>"
            if url.startswith(("https://", "http://")) else "")
    return _inbox_row("canvas", "Canvas", f"<span class='cname {tint.get(code, '')}'>{esc(names.get(code, code) or 'A class')}</span>",
                      f"<b>{esc(a.get('title') or 'Announcement')}</b>"
                      f"<span class=dim>{esc(excerpt)}{esc(' · ' + who) if who else ''}</span>",
                      _posted(a), today, link + done, esc(text_), tz)


def _inbox_row(kind: str, source: str, who: str, what: str, at: datetime | None, today: date | None, where: str,
               full: str = "", tz: ZoneInfo = CAMPUS) -> str:
    """The Inbox's one-line row (decision 2026-09-30, the Inbox is a dense
    list): the source's icon, where from in words and who, the subject and
    its line, the time, then the buttons. With `full`, escaped by the
    caller, the line opens to it (Ari, 2026-09-30: the cut line had no way
    to be read): a details, so a click or Enter opens it without script."""
    when = ""
    if at is not None:
        t = _campus(at, tz)
        when = f"{t:%-I:%M} {t:%p}".lower() if today is None or t.date() >= today - timedelta(days=1) else f"{t:%a %-d %b}"
    src = {"mail": "email"}.get(kind, kind)
    return (f"<div class='row src-{kind}' data-src={src}><span class=who><b class=src>{source}</b>{who}</span>"
            + (f"<details class=what><summary>{what}</summary><p class=full>{full}</p></details>" if full else
               f"<span class=what>{what}</span>")
            + f"<time>{esc(when)}</time><span class=where>{where}</span></div>")


def _tab_inbox(view: View, notices: list[tuple[str, str]], csrf: str, names: dict[str, str], now: datetime) -> str:
    """The Inbox (decisions 2026-09-30, one Inbox and the Inbox is a dense
    list): one list, every line saying where it is from, StudyBuddy, Canvas or
    email, and every line with Done. StudyBuddy's warnings are a strip on top;
    then StudyBuddy's messages, class announcements and the mail about a class,
    newest first under Today, Yesterday and Earlier; routine mail folds
    under them. All, StudyBuddy, Canvas and Email show one source at a time,
    radio buttons the stylesheet reads, so it works without script. StudyBuddy's
    messages are one-way: Done is all a student does to one."""
    hidden = f"<input type=hidden name=csrf value='{esc(csrf)}'>"
    today = _campus(now, view.tz).date()

    def done(name: str, value: str) -> str:
        return (f"<form method=post action='/inbox/done' class=mdone>{hidden}"
                f"<input type=hidden name={name} value='{esc(value)}'><button class=ask>Done</button></form>")
    pins = [f"<div class='row pin src-studybuddy' data-src=studybuddy><span class=what><b class=src>From StudyBuddy</b>"
            f"<span class=msg>{n}</span></span><span class=where>{done('key', k)}</span></div>" for k, n in notices]
    tint = {k.upper(): v for k, v in _tints(view).items()}
    code_of = {c.get("canvas_course_id"): bare_code(c["code"] or "").upper() for c in view.courses}
    label = _ask_label(view)
    news = _news(view)
    # A message's own StudyBuddy page under it (0088): the welcome's card, and a tip's Tips tab (0111).
    lines = [(_campus(m["sent_at"], view.tz), _inbox_row("studybuddy", "StudyBuddy", "", f"<span class=msg>{esc(m['body'])}</span>"
                                                + (f" <a class=mlink href='{esc(m['link'])}'>See your card</a>"
                                                   if m.get("link") == "/member/card" else
                                                   " <a class=mlink href='/?tab=tips'>Open Tips</a>"
                                                   if m.get("link") == "/tips" else ""),
                                                m["sent_at"], today, done("id", str(m["id"])), tz=view.tz))
             for m in view.messages]
    lines += [(_campus(_posted(a), view.tz), _announcement_row(a, names, tint, code_of, done("key", f"ann:{a['canvas_id']}"), today, view.tz))
              for a in news]
    lines += [(_campus(m["received_at"], view.tz), _mail_row(m, label, csrf, "inbox", view.tz, today))
              for m in view.mail if m["category"] != "other"]
    lines.sort(key=lambda t: t[0].replace(tzinfo=None), reverse=True)     # a zoneless row never meets an aware one
    groups: dict[str, list[str]] = {}
    for at, row in lines:
        day = at.date()
        groups.setdefault("Today" if day >= today else "Yesterday" if day == today - timedelta(days=1) else "Earlier", []).append(row)
    rest = [m for m in view.mail if m["category"] == "other"]
    total = len(pins) + len(lines) + len(rest)          # the rail's number (_inbox_count), on the All tab
    counts = {"all": total, "studybuddy": len(pins) + len(view.messages), "canvas": len(news), "email": len(view.mail)}
    radios = "".join(f"<input type=radio name=ibf id=ibf-{k} class=ibfin{' checked' if k == 'all' else ''}>" for k in counts)
    tabs = "".join(f"<label for=ibf-{k}>{'StudyBuddy' if k == 'studybuddy' else k.capitalize()} <b>{n}</b></label>" for k, n in counts.items())
    body = f"<div class='rows pins'>{''.join(pins)}</div>" if pins else ""
    body += "".join(f"<div class=ibday><h3>{g}</h3><div class=rows>{''.join(rows)}</div></div>" for g, rows in groups.items())
    if rest:
        body += (f"<details class=mrest data-src=email><summary>{len(rest)} other email(s) <span>not about a class</span></summary>"
                 f"<div class=rows>{''.join(_mail_row(m, label, csrf, 'inbox', view.tz, today) for m in rest)}</div></details>")
    if not total:
        body += "<p class=note>All clear. Nothing new from StudyBuddy, Canvas or your email.</p>"
    if not view.mail:
        body += _connect_gmail(view)
    # No title or count in sight (Ari, 2026-09-30): the rail names the page and carries the number,
    # and All says it again. The heading stays for a screen reader.
    return (f"<section data-page=inbox id=inboxlist>{radios}<div class=shead><h2>Inbox</h2>"
            f"<div class=ibf role=group aria-label='Show'>{tabs}</div></div><div class=ibbody>{body}</div></section>")


def _week_due(view: View, today: date) -> list[CalendarEvent]:
    """What is owed in the next seven days: the count under the picture and
    the "Due this week" list are the same events, so they never disagree."""
    return [e for e in upcoming_deadlines(view.events, today, limit=None) if (e.start.date() - today).days <= 7]


def _in_time(start: datetime, clock: datetime) -> str:
    """How long until a class later today: 'in 40 min', 'in 2 h 5 min'."""
    mins = max(1, int((start - clock).total_seconds() // 60))
    if mins < 60:
        return f"in {mins} min"
    h, m = divmod(mins, 60)
    return f"in {h} h" + (f" {m} min" if m else "")


def _last_class(n: dict, names: dict[str, str], slot: dict[str, int] | None = None,
                agent: str = naming.DEFAULT) -> str:
    """What the next class's last session covered, in its card on Today
    (decision 2026-09-30, Today leads with what to do): the whole takeaway,
    a paragraph a line (Ari, 2026-10-19: two lines cut it off), and the way
    to the notes."""
    if not n["excerpt"]:
        return ("<p class=tlast>No notes for this class yet. Recorded it? "
                "<label class=golab for=pg-upload>Upload its transcript</label>, and the notes come after "
                f"{esc(agent)}'s next run.</p>")
    k = (slot or {}).get(n["code"].upper(), "all")
    first, *rest = n["excerpt"].split("\n\n")
    return (f"<p class=tlast><b>Last time</b>{esc(first)}</p>" + "".join(f"<p class=tlast>{esc(p)}</p>" for p in rest)
            + f"<p class=tact><label class=golab for=pg-classes data-rail='clf-lectures cl-{k}'>Read notes</label></p>")


# The day as a timeline (redesign 2026-09-25): quarter hours from 08:00
# (earlier when the day starts earlier) to 21:00 at the least, stretched to
# the hour after the day's last class or deadline and at most midnight, so
# nothing is clamped to the edge (Codex, 2026-09-25). Laid out by classes the
# stylesheet reads (.h<hours> on the day, .s<column>, .d<span>) because the
# CSP allows no inline style. On a phone the same day is the rows under it.
DAY_END = 21


def _slot(t: datetime, origin: datetime, slots: int) -> int:
    """The 1-based quarter-hour column of `t` in the window from `origin`, clamped to it."""
    return max(1, min(slots, int((t - origin).total_seconds() // 900) + 1))


def _hour_after(t: datetime, day: date) -> int:
    """The hour of `day` at or after `t`; 24 for midnight and anything later."""
    if t.date() > day:
        return 24
    return t.hour + (t.minute > 0 or t.second > 0 or t.microsecond > 0)


def _timeline(todays: list[CalendarEvent], deadlines: list[CalendarEvent], clock: datetime,
              names: dict[str, str], tint: dict[str, str]) -> str:
    if not todays and not deadlines:
        return ""
    day = clock.date()
    # Only the day's events open the window early: work due at 00:00 marks
    # the first quarter rather than dragging the day back to midnight.
    first = min(8, min((e.start.hour for e in todays), default=8))
    # A deadline's mark takes its quarter, so the window must hold it whole.
    last = max([_hour_after(e.end, day) for e in todays]
               + [_hour_after(e.start + timedelta(minutes=15), day) for e in deadlines])
    span = min(24, max(DAY_END, last)) - first
    slots = span * 4
    origin = datetime.combine(day, time(first))
    # Google Calendar's gutter (Ari, 2026-09-29): "9 AM", not "09:00".
    hours = "".join(f"<span>{(origin + timedelta(hours=h)).hour % 12 or 12} {'AM' if (origin + timedelta(hours=h)).hour < 12 else 'PM'}</span>"
                    for h in range(span))
    # The day runs down the page (decision 2026-09-29). Every item sits in
    # the one lane column, so nothing opens a column for the whole day; only
    # items that overlap share the width, side by side (.lw<n> .lx<i>).
    items = []
    for e in todays:
        s = _slot(e.start, origin, slots)
        d = max(1, _slot(e.end - timedelta(seconds=1), origin, slots) - s + 1)
        # where is HTML from here on: escaped once, or the Join link.
        if e.uid.startswith(OWN_UID_PREFIX):
            # The accent already says it is the student's own; the chip shows where, as Google Calendar does.
            cls, name = "blk own", esc(e.summary)
            where = esc(e.location) if e.location and "://" not in e.location else ""
            # An online event's link is its Join, in the block: the rows that carried it are hidden on
            # every width since the mockup's day (review 2026-09-30).
            if (e.location or "").startswith(("https://", "http://")):
                where = f"<a href='{esc(e.location)}' target=_blank rel='noopener noreferrer'>Join</a>"
        else:
            code = _code_of(e.summary)
            cls, name = f"blk {tint.get(code, '')}".rstrip(), esc(names.get(code.upper(), code))
            where = esc(short_room(e.location)) if e.location else ""
        if e.end <= clock:
            cls += " past"
        items.append([e, s, d, cls, name, where])
    starts = {it[1] for it in items}
    for it in items:
        e, s, d = it[0], it[1], it[2]
        # Under an hour: its name and time on one line. A quarter hour takes
        # a second row for the line only when that row is free, so a review
        # just before a class does not overlap it (in-house review).
        if d < 4:
            it[3] += " pin"
            if d == 1 and s + 1 <= slots and s + 1 not in starts:
                it[2] = d = 2
        it[1] = min(s, slots - d + 1)          # the last quarter's item ends inside the window
    items.sort(key=lambda it: it[1])
    blocks, group, reach = [], [], 0

    def flush(group: list) -> None:
        lanes: list[int] = []                   # each lane's last row
        for it in group:
            k = next((i for i, end in enumerate(lanes) if end < it[1]), None)
            if k is None:
                lanes.append(0)
                k = len(lanes) - 1
            lanes[k] = it[1] + it[2] - 1
            it.append(k)
        n = min(len(lanes), 4)
        for e, s, d, cls, name, where, k in group:
            lane = f" lw{n} lx{min(k, n - 1)}" if n > 1 else ""
            blocks.append(f"<li class='{cls} s{s} d{d}{lane}' title='{name} {e.start:%H:%M}–{e.end:%H:%M}'><b>{name}</b>"
                          f"<span>{_span12(e.start, e.end)}{', ' + where if where else ''}</span></li>")
    for it in items:
        if group and it[1] > reach:
            flush(group)
            group = []
        group.append(it)
        reach = max(reach if len(group) > 1 else 0, it[1] + it[2] - 1)
    if group:
        flush(group)
    # A red tag at the lane's right edge, one per quarter (decision
    # 2026-09-29): deadlines sharing a quarter, several due at 23:59, say,
    # share one tag that names the first and counts the rest, every title
    # in its tooltip (in-house review).
    by_slot: dict[int, list[CalendarEvent]] = {}
    for e in sorted(deadlines, key=lambda e: (e.start, e.summary)):
        by_slot.setdefault(_slot(e.start, origin, slots), []).append(e)
    marks = []
    for s, group in sorted(by_slot.items()):
        titles = [e.summary.split(" — ", 1)[1] if " — " in e.summary else e.summary for e in group]
        more = f" + {len(titles) - 1} more" if len(titles) > 1 else ""
        tip = f" title='{esc(' · '.join(titles))}'"   # every title: the tag is cut short on a class
        past = " past" if group[-1].start <= clock else ""
        marks.append(f"<li class='dl{past} s{s}'{tip}>Due {group[0].start:%H:%M} · {esc(titles[0])}{more}</li>")
    now = ""
    if origin <= clock < origin + timedelta(hours=span):
        # A tag in the hours at its quarter, never a line through the lane,
        # which hid the next class (Ari, 2026-09-28).
        now = f"<div class=nowat aria-hidden=true><span class=s{_slot(clock, origin, slots)}>Now {clock:%H:%M}</span></div>"
    # The day's header, as Google Calendar's day view has it: the short day name over the date in a filled circle.
    return (f"<div class=dayhead aria-hidden=true><span>{day:%a}</span><b>{day.day}</b></div>"
            f"<div class='day h{span}'><div class=hrs aria-hidden=true>{hours}</div>"
            + (f"<ol class=lane>{''.join(blocks)}</ol>" if blocks else "")
            + (f"<ol class=dls>{''.join(marks)}</ol>" if marks else "")
            + now + "</div>")


def _span12(start: datetime, end: datetime) -> str:
    """Google Calendar's way with a span: "10 – 11:15am", "11:30am – 1pm"."""
    def clock(t: datetime, mark: bool) -> str:
        h = t.hour % 12 or 12
        return (f"{h}" if t.minute == 0 else f"{h}:{t.minute:02d}") + (("am" if t.hour < 12 else "pm") if mark else "")
    same = (start.hour < 12) == (end.hour < 12)
    return f"{clock(start, not same)} – {clock(end, True)}"


def _due_time(e: CalendarEvent, view: View) -> datetime:
    """When a deadline is due, in campus time. A deadline is an all-day event
    starting at midnight, so its start is only its day: the time is the
    assignment's due_at, else the "due HH:MM" its description opens with
    (Ari, 2026-09-25: Today drew work due at 23:59 at 00:00)."""
    url = next((part for part in (e.description or "").split() if part.startswith("http")), None)
    a = view.assignments.get(url) if url else None
    if a and a.get("due_at"):
        try:
            at = _campus(datetime.fromisoformat(a["due_at"].replace("Z", "+00:00")), view.tz).replace(tzinfo=None)
            if at.date() == e.start.date():     # a due_at synced to another day since the feed is not this one
                return at
        except ValueError:
            pass
    m = re.match(r"due (\d\d):(\d\d)\b", e.description or "")
    return e.start.replace(hour=int(m.group(1)), minute=int(m.group(2))) if m else e.start


def _exam_papers(view: View) -> list[tuple[date, dict]]:
    """Every written mock paper with its exam's date, soonest first."""
    out = []
    for it in view.items:
        if it.get("sub_kind") != "mock_exam" or not it.get("submission_id"):
            continue
        try:
            out.append((date.fromisoformat((it.get("exam") or {}).get("date") or ""), it))
        except ValueError:
            continue
    return sorted(out, key=lambda di: di[0])


def _owed(view: View, clock: datetime) -> list[dict]:
    """What needs the student (decision 2026-09-30, Today leads with what to
    do): every deadline of the next seven days, and every later one with a
    draft written, not yet handed in, soonest first. One list, where Ready
    for you and Assignments were two that repeated each other."""
    today = clock.date()
    by_url = {it["canvas_url"]: it for it in view.items if it["kind"] == "homework" and it["canvas_url"]}
    out, seen = [], set()
    for e in upcoming_deadlines(view.events, today, limit=None):
        url = next((part for part in (e.description or "").split() if part.startswith("http")), None)
        it, a = by_url.get(url), view.assignments.get(url) if url else None
        seen.add(url)
        if (e.start.date() - today).days > 7 and not (it and it["submission_id"]):
            continue
        if handed_in(a):
            continue                                     # handed in: Canvas says so before the calendar does
        code = _code_of(e.summary).upper()
        out.append({"due": _due_time(e, view), "title": e.summary.split(" — ", 1)[1] if " — " in e.summary else e.summary,
                    "code": code, "url": url, "it": it, "a": a})
    # A draft whose deadline is not on the calendar still waits to be read.
    for it in view.items:
        if it.get("kind") != "homework" or not it.get("submission_id") or it.get("canvas_url") in seen:
            continue
        a = view.assignments.get(it["canvas_url"]) if it.get("canvas_url") else None
        if handed_in(a):
            continue
        due = None
        if a and a.get("due_at"):
            try:
                due = _campus(datetime.fromisoformat(a["due_at"].replace("Z", "+00:00")), view.tz).replace(tzinfo=None)
            except ValueError:
                due = None
        if due is not None and due < clock:
            continue
        code, sep, rest = it["title"].partition(": ")
        out.append({"due": due, "title": rest if sep else it["title"], "code": bare_code(code).upper() if sep else "",
                    "url": it.get("canvas_url"), "it": it, "a": a})
    # A brief's own alternative deadline travels with its entry (2026-11-08):
    # the date above is the brief header's, and a fallback the professor
    # wrote in the body ("OR no later than Wed, Nov. 11, 6:45 PM, based on
    # group's availability") is part of the deadline, not a footnote a
    # reader has to dig out of the brief.
    for o in out:
        if o["a"]:
            fb = due_fallback(o["a"].get("description"), o["a"].get("due_at"), view.tz)
            if fb:
                o["fallback"] = fb
    return sorted(out, key=lambda o: o["due"] or datetime.max)


def undated(view: View) -> list[dict]:
    """Assignments Canvas holds with no due date, not handed in (spec
    2026-11-08, item 4): real work no dated surface can place — ECO's
    Homework 9–11 sit in Canvas dateless, and an in-class paper exam may
    be dated only in a syllabus PDF. They surface as what they are,
    exists-with-no-date, in get_today's own list; no date is invented
    for them and they enter no dated view. Current classes only (a left
    class's snapshot lingers in view.assignments), and only what Canvas
    has published to the student."""
    codes = {co["canvas_course_id"]: bare_code(co["code"]).upper()
             for co in view.courses if co.get("canvas_course_id") is not None}
    out = []
    for a in view.assignments.values():
        if a.get("due_at") or handed_in(a) or a.get("published") is False:
            continue
        code = codes.get(a.get("course_id"))
        if code is None:
            continue
        out.append({"course": code, "title": a.get("name") or "", "url": a.get("html_url")})
    return sorted(out, key=lambda o: (o["course"], o["title"]))


def _canvas_links(url: str | None, a: dict | None) -> list[str]:
    """The Canvas page, labelled for what the student does there when only they can (decision 2026-10-29):
    Open in MindTap, Open the quiz. A form the assignment links is its own link after it."""
    mine = only_you(a) if a else []
    first = next((m for m in mine if m["why"] in ("sign_in", "in_canvas_quiz")), None)
    links = ([f"<a href='{esc(url)}' target=_blank rel='noopener noreferrer'>{esc(first['open'] if first else 'on Canvas')}</a>"]
             if url else [])
    links += [f"<a href='{esc(m['url'])}' target=_blank rel='noopener noreferrer'>{esc(m['open'])}</a>"
              for m in mine if m["why"] == "submit_form"]
    return links


def _owed_links(o: dict) -> list[str]:
    """The draft first, in its Doc or in StudyBuddy, then the Canvas page."""
    it = o["it"]
    links = ((_doc_link(it["meta"]) or [f"<a href='/work/{it['submission_id']}'>Read</a>"])
             if it and it["submission_id"] else [])
    return links + _canvas_links(o["url"], o["a"])


def _due_words(due: datetime | None, today: date) -> str:
    if due is None:
        return ""
    gap = (due.date() - today).days
    return (f"due today {due:%H:%M}" if gap <= 0 else f"due tomorrow {due:%H:%M}" if gap == 1 else f"due {due:%a %-d %b}")


def _card_minutes(n: int) -> int:
    """About how long the day's flashcards take: some twenty-five seconds a card, a minute at the least."""
    return max(1, round(n * 25 / 60))


def _next_paper(view: View, today: date) -> tuple[date, dict] | None:
    """The next exam with a mock paper written (decision 2026-09-29, two
    rounds), from two weeks out: its day and its newest paper."""
    ahead = [(d, it) for d, it in _exam_papers(view) if today <= d <= today + timedelta(days=MOCK_LEAD_DAYS)]
    if not ahead:
        return None
    day = ahead[0][0]
    return day, max((it for d, it in ahead if d == day), key=lambda it: str(it.get("written_at") or ""))


def _do_next(view: View, owed: list[dict], clock: datetime, names: dict[str, str], tint: dict[str, str]) -> str:
    """The one thing to do now (decision 2026-10-01, Do next is the day's
    study): the day's flashcards, with the next exam's mock paper beside
    Start; failing that the mock paper itself; failing that the soonest
    draft waiting to be read; failing that the soonest deadline of the week
    with something to hand in. Nothing, and the card is not there."""
    today = clock.date()
    paper = _next_paper(view, today)
    mock = f"<a href='/exam/{paper[1]['submission_id']}'>Mock paper</a>" if paper else ""
    if view.cards_due:
        n, codes = view.cards_due, []
        for _, code, _, _ in view.cards_by_lecture:
            if code and names.get(code, code) not in codes:
                codes.append(names.get(code, code))
        return ("<div class='tcard tdo'><p class=tk>Do next</p>"
                f"<h2>Review {n} flashcard{'' if n == 1 else 's'}</h2>"
                f"<p class=tsub><span>about {_card_minutes(n)} minute{'' if _card_minutes(n) == 1 else 's'}</span>"
                + (f"<span>{esc(', '.join(codes[:3]))}</span>" if codes else "")
                + f"</p><p class=tact><a href='/review?back=now'>Start</a>{mock}</p></div>")
    if paper:
        day, it = paper
        code, sep, rest = it["title"].partition(": ")
        code = bare_code(code).upper() if sep else ""
        title = (it["exam"] or {}).get("title") or rest or it["title"]
        return (f"<div class='tcard tdo'><p class=tk>Do next</p><h2>{esc(title)}</h2><p class=tsub>"
                + (f"<span class='cname {tint.get(code, '')}'>{esc(names.get(code, code))}</span>" if code else "")
                + f"<span>{esc(due_countdown(day, today))}</span><span>{day:%a %-d %b}</span></p>"
                f"<p class=tact>{mock}</p></div>")
    draft = next((o for o in owed if o["it"] and o["it"]["submission_id"]), None)
    todo = draft or next((o for o in owed if _due_status(o["it"], o["a"])[0] not in ("Nothing to hand in", "Handed in")), None)
    if todo is None:
        return ""
    code, a = todo["code"], todo["a"]
    facts = [f"<span class='cname {tint.get(code, '')}'>{esc(names.get(code, code))}</span>" if code else "",
             f"<span>{esc(_due_words(todo['due'], today))}</span>" if todo["due"] else "",
             f"<span>{a['points_possible']:g} pts</span>" if a and a.get("points_possible") is not None else ""]
    links = _owed_links(todo)
    if not draft:
        facts.append(f"<span>{_due_status(todo['it'], a)[0]}</span>")
        if todo["url"]:
            links.append(_agent_start(_agent(view)[0], todo["title"], names.get(code, code), todo["url"]))
    title = f"Review your draft of {esc(todo['title'])}" if draft else esc(todo["title"])
    return (f"<div class='tcard tdo'><p class=tk>Do next</p><h2>{title}</h2><p class=tsub>{''.join(facts)}</p>"
            + (f"<p class=tact>{''.join(links)}</p>" if links else "") + "</div>")


def _side(view: View, owed: list[dict], clock: datetime, names: dict[str, str], tint: dict[str, str],
          between: str | None = None) -> str:
    """Beside the day (decision 2026-09-30, Today leads with what to do):
    Needs you, the five soonest things owed with the state of each draft,
    and What the agent did, the last day's work behind a fold (decision
    2026-10-02). The day's study is Do next (decision 2026-10-01).
    With `between`, StudyBuddy for Mac's order: Needs you, then `between`, then What the agent did."""
    today = clock.date()

    def row(o: dict) -> str:
        code, due = o["code"], o["due"]
        tier = _tier(due.date(), today) if due else ""
        when = ("" if due is None else f"<span class=cd>{CLOCK_ICON}{esc(due_countdown(due.date(), today))}</span>" if tier
                else f"<span>{due:%a %-d %b}</span>")
        label, why, st = _due_status(o["it"], o["a"], naming.of(view.prefs))
        return (f"<li class='tn{f' due-{tier}' if tier else ''}'><span class=tnt>{esc(o['title'])}</span>"
                f"<span class=tna>{''.join(_owed_links(o))}</span><span class=tnm>{when}"
                + (f"<span class='cname {tint.get(code, '')}'>{esc(names.get(code, code))}</span>" if code else "")
                + f"<span class='state st-{st}' title='{esc(why)}'>{label}</span></span></li>")

    # What only the student can do (decision 2026-10-29): a platform's set, a quiz in Canvas, a form to send. Its own
    # list under Needs you, each once, so a set the agent cannot reach is never lost among the drafts.
    # Only work done inside a tool or a Canvas quiz leaves Needs you; a draft with a form to send stays there.
    def theirs(o):
        return bool(o["a"]) and any(m["why"] in ("sign_in", "in_canvas_quiz") for m in only_you(o["a"]))
    mine = [o for o in owed if theirs(o)]
    rest = [o for o in owed if not theirs(o)]
    rows = [row(o) for o in rest[:5]]
    more = f"{len(rest) - 5} more · " if len(rest) > 5 else ""
    needs = (f"<div class=shead><h2>Needs you</h2><span>{len(rest)}</span></div>" + (f"<ul class=tlist>{''.join(rows)}</ul>" if rows else
                                                             "<p class=tnight>Nothing due this week.</p>")
             + (f"<div class=shead><h2>Only you</h2><span>{len(mine)}</span></div>"
                f"<ul class=tlist>{''.join(row(o) for o in mine[:5])}</ul>" if mine else "")
             + f"<p class=tmore><label class=golab for=pg-classes data-rail='clf-assignments cl-all'>{more}All assignments</label></p>")
    # What the agent wrote last night, counted from the work itself: from 18:00
    # yesterday, and from 18:00 today once the evening starts (Ari, 2026-10-03).
    since = datetime.combine(clock.date() - timedelta(days=0 if clock.hour >= NIGHT_FROM else 1), time(NIGHT_FROM))
    # Dated by the agent's own newest version: a Docs read-back or an edit is not its work (Ari, 2026-10-08).
    wrote = [it for it in view.items if it.get("submission_id") and it.get("agent_at")
             and _campus(it["agent_at"], view.tz).replace(tzinfo=None) >= since]
    papers = sum(1 for it in wrote if it["sub_kind"] == "mock_exam")
    drafts = sum(1 for it in wrote if it["kind"] == "homework" and it["sub_kind"] != "mock_exam")
    notes = sum(1 for it in wrote if it["sub_kind"] == "notes")
    said = [x for x in ((f"{drafts} draft{'' if drafts == 1 else 's'}" if drafts else ""),
                        (f"notes for {notes} lecture{'' if notes == 1 else 's'}" if notes else ""),
                        (f"{papers} mock paper{'' if papers == 1 else 's'}" if papers else "")) if x]
    did = _did(view, wrote, said, since, clock, names, tint)
    if between is not None:
        return "<section data-page=now id=side>" + needs + "</section>" + between + did
    return did + "<section data-page=now id=side>" + needs + "</section>"


SAID_MAX = 280
DID_SHOWN = 4       # rows What Finn did shows before Show all
NIGHT_FROM = 18     # the hour a night's work starts counting, and What Finn did starts over


def _did(view: View, wrote: list[dict], said: list[str], since: datetime, clock: datetime, names: dict[str, str],
         tint: dict[str, str]) -> str:
    """What the agent did, its own sheet above Needs you (decision
    2026-10-03, superseding the fold of 2026-10-02): when, the count, the
    sentence the agent closed its run with and a row for each thing it
    wrote, newest first, each with one way in. From what the page already
    holds, so no statement of its own. A run that died before report_run
    still lists its work, dated by the last thing written; an older run's
    sentence is not shown. Last night only, from `since` (Ari, 2026-10-03):
    with nothing written it says so, unless no agent is connected (the
    banner asks for one)."""
    head = f"<section data-page=now id=lastnight><div class=shead><h2>What {_named(view)} did</h2>"
    if not said:
        empty = "Nothing yet tonight." if clock.hour >= NIGHT_FROM else "Nothing written last night."
        return head + f"</div><p class=tnight>{empty}</p></section>" if view.student.get("connected") else ""
    at = lambda ts: _campus(ts, view.tz).replace(tzinfo=None)   # noqa: E731
    run = view.agent_run or {}
    closed = at(run["finished_at"]) if run.get("finished_at") else None
    closed = closed if closed and closed >= since else None
    when = closed or max(at(it["agent_at"]) for it in wrote)
    gap = (clock.date() - when.date()).days
    # The agent's own words: untrusted, so escaped, one line and short.
    words = " ".join(str(_json(run.get("changes")).get("summary") or "").split()) if closed else ""
    words = words if len(words) <= SAID_MAX else words[:SAID_MAX - 1].rstrip() + "…"
    rows = []
    for it in sorted(wrote, key=lambda it: at(it["agent_at"]), reverse=True):
        code, sep, rest = it["title"].partition(": ")
        code = bare_code(code).upper() if sep else ""
        paper = it["sub_kind"] == "mock_exam"
        link = ([f"<a href='/exam/{it['submission_id']}'>Open</a>"] if paper else
                _doc_link(it["meta"]) or [f"<a href='/work/{it['submission_id']}'>Read</a>"])
        kind = "Mock paper" if paper else "Notes" if it["sub_kind"] == "notes" else "Draft"
        rows.append(f"<li class=tn><span class=tnt>{esc(rest if sep else it['title'])}</span><span class=tna>{link[0]}</span>"
                    "<span class=tnm>"
                    + (f"<span class='cname {tint.get(code, '')}'>{esc(names.get(code, code))}</span>" if code else "")
                    + f"<span>{kind}</span></span></li>")
    return (head + f"<span>{'last night' if (gap == 0 and when.hour < 6) or (gap == 1 and when.hour >= 18) else 'today' if gap == 0 else 'yesterday'}"
            f" {when:%H:%M}</span></div>"
            f"<p class=tnight>Wrote {', '.join(said[:-1]) + ' and ' + said[-1] if len(said) > 1 else said[0]}.</p>"
            + (f"<p class=tsaid>{esc(words)}</p>" if words else "")
            + f"<ul class=tlist>{''.join(rows[:DID_SHOWN])}</ul>"
            # A heavy night stretched the page (Ari, 2026-10-03): the rest open in place, closed until asked.
            + (f"<details class=tall><summary><span class=rd>Show all {len(rows)}</span><span class=cl>Show less</span></summary>"
               f"<ul class=tlist>{''.join(rows[DID_SHOWN:])}</ul></details>" if len(rows) > DID_SHOWN else "")
            + "</section>")


def _tab_now(view: View, now: datetime, names: dict[str, str], csrf: str = "") -> str:
    """Today (decision 2026-09-30, Today leads with what to do): whatever
    comes next on the calendar beside the one thing to do next, then the
    day as a timeline down the left beside Needs you and What the agent did."""
    today = now.date()
    tint = _tints(view)
    parts = []
    nxt = next_up(view.events, now.replace(tzinfo=None))
    clock = now.replace(tzinfo=None)
    owed = _owed(view, clock)
    upper = {k.upper(): v for k, v in tint.items()}
    # What comes next on the calendar first, then Do next (Ari, 2026-09-30).
    # A phone's bar is icons alone, so the page names itself there (decision 2026-09-30); a laptop's rail already does.
    # On a weekend with the week's quizzes, the review takes Next's place (Ari, 2026-10-03).
    first = _weekend(view, names, tint) if view.weekend_quizzes else _next_item(view, nxt, clock, names, tint)
    # StudyBuddy for Mac's window (decision 2026-11-03): what comes next is one band across the top, and Do next and the
    # agent's card join Needs you in the column beside the day.
    beside = f"{_do_next(view, owed, clock, names, upper)}{_finn(view)}"
    parts.append(f"<section class='wide tlead' data-page=now><h1 class=phh>Today</h1>{first}"
                 f"{'' if view.in_mac else beside}</section>")
    parts.append(_publisher_cards(view, csrf))
    just = view.setup is not None and onboarding.just_set(view.setup)
    for b in _banners(view, today, quiet=just):
        parts.append(f"<section class=wide data-page=now><p class='note alarm'>{b}</p></section>")
    deadlines = [replace(e, start=_due_time(e, view)) for e in day_deadlines(view.events, today) if not is_submitted(e)]
    rows = [_due_row(e, today, names, tint) for e in deadlines]
    # The student's own calendar sits in the day with the classes (decision
    # 2026-09-16): read from Google, never written back, never the headline.
    todays = sorted(day_schedule(view.events, today) + [e for e in view.own if e.start.date() == today],
                    key=lambda e: e.start)
    rows += [_own_row(e) if e.uid.startswith(OWN_UID_PREFIX) else _class_row(e, names, tint) for e in todays]
    # The week lives in Google Calendar (the feed or the mirror), so the
    # day's schedule links there instead of a Week tab (Ari, 2026-09-14).
    # A study or flashcard review session is on the day and is not a class (Ari, 2026-09-30).
    classes = sum(1 for e in todays if not e.uid.startswith(OWN_UID_PREFIX) and not e.summary.startswith(("Study", "Review:")))
    count = " · ".join(x for x in (f"{classes} class{'' if classes == 1 else 'es'}" if classes else "",
                                   f"{len(deadlines)} deadline{'' if len(deadlines) == 1 else 's'}" if deadlines else "") if x)
    # Two columns (decision 2026-09-29, Today in two columns): the day down
    # the left, as a vertical timeline at every width (the rows are hidden);
    # Needs you and What the agent did in one sheet on the right. On a
    # phone the stylesheet puts that sheet under the two cards and the day last.
    day_html = ("<section data-page=now id=yourday><div class=shead><h2>Your day</h2><span>"
                 + (f"{count} · " if count else "")
                 + "<a href='https://calendar.google.com/calendar/r/week' target=_blank rel='noopener noreferrer'>Google Calendar</a></span></div>"
                 + _timeline(todays, deadlines, clock, names, tint)
                 + f"<div class=rows id=today>{''.join(rows)}</div>"
                 + ("<p class=note>Nothing on today.</p>" if not rows else "") + "</section>")
    right = _side(view, owed, clock, names, upper,
                  between=f"<section data-page=now id=tnextup>{beside}</section>" if view.in_mac else None)
    parts.append(f"<section class='wide todaycols' data-page=now><div class=tleft>{day_html}</div>"
                 f"<div class=tright>{right}</div></section>")
    return "".join(parts)


def _coming(view: View, nxt: CalendarEvent | None, clock: datetime) -> tuple[CalendarEvent, str] | None:
    """Whatever comes next on the student's day and its kind: a class, their own event or a deadline."""
    own = min((e for e in view.own if e.start > clock), key=lambda e: e.start, default=None)
    dues = [replace(e, start=_due_time(e, view)) for e in upcoming_deadlines(view.events, clock.date(), limit=None)
            if not is_submitted(e)]
    due = min((e for e in dues if e.start > clock), key=lambda e: e.start, default=None)
    kinds = [(e, k) for e, k in ((nxt, "class"), (own, "own"), (due, "due")) if e is not None]
    return min(kinds, key=lambda ek: ek[0].start) if kinds else None


def panel(view: View) -> dict:
    """The Mac panel's Today as data (decision 2026-11-02): the next thing, the day's flashcards and the
    counts and classes its rail and the window's sidebar carry, by the rules Today draws them with."""
    clock, today = view.now, view.now.date()
    names = _course_names(view)
    coming = _coming(view, next_up(view.events, clock), clock)
    nxt = None
    if coming:
        e, kind = coming
        gap = (e.start.date() - today).days
        code = _code_of(e.summary).upper() if kind != "own" else ""
        title = {"class": names.get(code, code), "own": e.summary,
                 "due": e.summary.split(" — ", 1)[1] if " — " in e.summary else e.summary}[kind]
        place = "" if kind == "due" or not e.location or "://" in e.location else short_room(e.location)
        nxt = {"kind": kind, "title": title, "code": code, "course": names.get(code, code), "place": place,
               "day": "Today" if gap == 0 else "Tomorrow" if gap == 1 else f"{e.start:%a %-d %b}",
               "start": f"{e.start:%H:%M}", "end": "" if kind == "due" else f"{e.end:%H:%M}",
               "soon": _in_time(e.start, clock) if gap == 0 else f"in {gap} days" if gap > 1 else ""}
    tint = {k.upper(): int(v.removeprefix("ci-")) for k, v in _tints(view).items()}
    return {"next": nxt,
            "cards": {"due": view.cards_due, "minutes": _card_minutes(view.cards_due)},
            "inbox": _inbox_count(view, _notices(view, today, names)),
            "due_week": sum(1 for e in upcoming_deadlines(view.events, today, limit=30) if _tier(e.start.date(), today)),
            "classes": [{"code": code, "name": names.get(code, code), "tint": tint.get(code, 8),
                         "href": f"/?tab=due&cl={quote(code, safe='')}"} for code in _slots(view) if code],
            "drafts": [f"/work/{o['it']['submission_id']}" if o["it"] and o["it"]["submission_id"] else None
                       for o in _owed(view, clock)],    # in the order get_today lists what is owed
            "earn": bool(_tab_earn(view))}


def _next_item(view: View, nxt: CalendarEvent | None, clock: datetime, names: dict[str, str],
               tint: dict[str, str]) -> str:
    """Whatever comes next on the student's day (decision 2026-09-29, Today
    in two columns), a class, one of their own events or a deadline, as the
    card beside Do next (decision 2026-09-30): what it is and how soon, its
    title, when and where. Only a class carries its last lecture's
    summary."""
    today = clock.date()
    coming = _coming(view, nxt, clock)
    if coming is None:
        return ("<div class='tcard tnext'><p class=tk>Next</p><h2>Nothing scheduled</h2>"
                "<p class=tsub><span>No class, event or deadline in the next week.</span></p></div>")
    e, kind = coming
    day = e.start.date()
    gap = (day - today).days
    facts = ["Today" if gap == 0 else "Tomorrow" if gap == 1 else f"{e.start:%a %-d %b}"]
    join = ""
    if kind == "due":
        code = _code_of(e.summary).upper()
        title = esc(e.summary.split(" — ", 1)[1] if " — " in e.summary else e.summary)
        label, facts = "Due", facts + [f"{e.start:%H:%M}", names.get(code, code)]
    elif kind == "own":
        # A meeting link is a Join, never printed (in-house review 2026-09-30: the band
        # showed a Zoom URL with its password, and a long URL scrolled a phone sideways).
        title, label = esc(e.summary), "Your calendar"
        place = e.location if e.location and "://" not in e.location else ""
        facts += [f"{e.start:%H:%M}–{e.end:%H:%M}", place]
        if (e.location or "").startswith(("https://", "http://")):
            join = f"<p class=tact><a href='{esc(e.location)}' target=_blank rel='noopener noreferrer'>Join</a></p>"
    else:
        title, label = _name(e, names, tint), "Next class"
        facts += [f"{e.start:%H:%M}–{e.end:%H:%M}"] + ([short_room(e.location)] if e.location else [])
    soon = _in_time(e.start, clock) if gap == 0 else f"in {gap} days" if gap > 1 else ""
    summary = _last_class(view.next_note, names, _slots(view), naming.of(view.prefs)) if kind == "class" and view.next_note else ""
    return (f"<div class='tcard tnext next-{kind}'><p class=tk>{label}" + (f"<span>{esc(soon)}</span>" if soon else "")
            + f"</p><h2>{title}</h2><p class=tsub>{''.join(f'<span>{esc(x)}</span>' for x in facts if x)}</p>"
            f"{summary}{join}</div>")


def _agent(view: View) -> tuple[str, str]:
    """The student's agent by preference: its key and its name. Only the
    two names reach the page."""
    # On the agent path, the chat app they set up in (2026-10-02; ChatGPT too since 2026-10-03).
    from studybuddy_server import accounts
    agent = accounts.app_in_use(view.prefs)
    return agent, AGENTS[agent]


def _named(view: View) -> str:
    """What the student calls their agent (decision 2026-10-01), escaped for the page."""
    return esc(naming.of(view.prefs))


def _ask_label(view: View) -> str:
    """The name on every Ask (Ari, 2026-10-03): the student's agent, Finn until they name it."""
    return _named(view)


def _ask_button(view: View) -> str:
    """The nav's ask button (decision 2026-09-16, ask the agent from every
    page): after the five sections on the rail on a desktop, and at the top
    of a phone screen beside the three-line button (Ari, 2026-09-16: not in
    the bottom bar), and opens the ask box. Named for the agent chosen."""
    label = _ask_label(view)
    return (f"<button type=button class='pgbtn askbtn' aria-controls=askbox aria-expanded=false>"
            f"{finn.avatar()}<span>Ask {label}</span></button>")     # Finn on its own button (Ari, 2026-10-14)


def _ask(view: View) -> str:
    """The ask box: a popover after the nav, on every page, closed until
    the ask button or a task button opens it. The student types, and
    studybuddy.js hands the text to the agent they chose, prefixed so the agent
    reaches for the StudyBuddy connector. StudyBuddy sends nothing and stores nothing;
    the answer appears in the agent's own window. The form's own action is
    the page, so without the script a press only reloads it. Until an
    agent holds a grant the box is a quiet line to the setup step: the
    agent cannot answer about the student's term before it is connected
    (Ari, 2026-09-16). Replaces the chat box under Today's band of the
    same morning."""
    agent, app = _agent(view)
    label = _ask_label(view)
    if not view.student.get("connected"):
        body = (f"<p class=note>Ask {label} about your week, a class or a deadline from here once it is "
                f"connected. <a href='/onboarding#step4'>Connect {app}</a>.</p>")
    else:
        body = (f"<form class=chat data-agent={agent}>"
                f"<input type=text name=q autocomplete=off placeholder='Ask {label} about your week, a class, a deadline&hellip;' "
                f"aria-label='Ask {label}'><button type=submit>Ask {label}</button></form>")
    # The dolphin for the Ask window's header, which claude-ask.js builds (Ari, 2026-10-14).
    return f"<div class=askbox id=askbox hidden>{body}<template id=finnsvg>{finn.avatar()}</template></div>"


def _weekend(view: View, names: dict[str, str], tint: dict[str, str]) -> str:
    """Saturday and Sunday: a pointer, not the questions, as the first card
    on Today in Next's place (Ari, 2026-10-03). One row per course with the
    week's chapters and how many questions they carry, and a link into the
    Review tab filtered to that course. Ari, 2026-09-13: the flat list of
    every question of the week ran to hundreds of items on the front page."""
    codes = [bare_code(c["code"] or "").upper() for c in view.courses]
    slot = {code: k for k, code in enumerate(codes, 1)}
    per: dict[str, dict] = {}
    for q in view.weekend_quizzes:
        code, sep, chapter = q["title"].partition(": ")
        code = bare_code(code).upper() if sep else ""
        d = per.setdefault(code, {"chapters": [], "n": 0})
        # A chapter written from the student's recording says so and goes first (Ari, 2026-09-17).
        if q.get("from_lecture"):
            chapter += " (from your recording)"
        if chapter and chapter not in d["chapters"]:
            d["chapters"].insert(0, chapter) if q.get("from_lecture") else d["chapters"].append(chapter)
        d["n"] += 1
    many = lambda n: f"{n} question{'' if n == 1 else 's'}"   # noqa: E731
    rows = []
    # The flashcards left this pointer for Review's own folder (decision 2026-09-17).
    for code, d in sorted(per.items(), key=lambda kv: -kv[1]["n"]):
        # The Quizzes folder, then the course: the script checks both controls.
        rail = f" data-rail='clf-quizzes cl-{slot[code]}'" if code in slot else " data-rail='clf-quizzes cl-all'"
        rows.append(f"<li><span class='cname {tint.get(code, '')}'>{esc(names.get(code, code))}</span>"
                    f"<span class=what>{esc(', '.join(d['chapters']) + ' · ' + many(d['n']))}</span>"
                    f"<label class=golab for=pg-classes{rail}>Review</label></li>")
    total = sum(d["n"] for d in per.values())
    return (f"<div class='tcard tweek'><p class=tk>Weekend review</p><h2>{many(total)} from this week</h2>"
            f"<ul class=twk>{''.join(rows)}</ul></div>")


def _campus(ts: datetime, tz: ZoneInfo) -> datetime:
    """An instant on the campus's clock; a naive one is that clock already."""
    return ts.astimezone(tz) if ts.tzinfo else ts


def _term(today: date) -> str:
    return f"{'Fall' if today.month >= 8 else 'Summer' if today.month >= 6 else 'Spring'} {today.year}"


def _item_row(it: dict, names: dict[str, str], tint: dict[str, str]) -> str:
    """A staged item as a row: course (with its dot), what was written, links."""
    code, sep, rest = it["title"].partition(": ")
    code = bare_code(code) if sep else ""
    return (f"<div class=row><span class='who cname {tint.get(code, '')}'>{esc(names.get(code.upper(), code))}</span>"
            f"<span class=what>{esc(rest if sep else it['title'])}</span>"
            f"<span class=where>{_links(it)}</span></div>")


# Blockquote and list containers, nested (`> - > ## QUIZ`), in one pass: every repeat must eat a
# list marker, so the match is linear where stripping one container a pass was quadratic (security review).
_CONTAINER = re.compile(r"^(?:[ \t>]*(?:[-*+][ \t]+|\d+[.)][ \t]+))*[ \t>]*")
_UNDERLINE = re.compile(r"[ \t>]*(?:=+|-+)[ \t]*")     # a setext rule, read on the raw line: `- ` is one


def _core(ln: str) -> str:
    """A line with its blockquote and list containers stripped."""
    return _CONTAINER.sub("", ln, count=1).strip()


def _heading_at(lines: list[str], cores: list[str], i: int) -> bool:
    """Whether line `i` is a heading, `#` or underlined, at any indent and
    inside a blockquote or a list item (Codex passes I to L)."""
    if cores[i].startswith("#"):
        return True                  # a heading, however contained; an empty `##` too, and `#nospace` is
                                     # not one by the spec but a false "" is fine and a leaked answer is not
    return bool(cores[i] and i + 1 < len(lines)                # the text line of an underlined heading
                and (_UNDERLINE.fullmatch(lines[i + 1]) or re.fullmatch(r"=+|-+", cores[i + 1])))


def _excerpt(content: str, limit: int = 360) -> str:
    """The first paragraph of the notes proper: after the `## NOTES` heading
    and before the next heading, whatever form it takes: `#` headings at any
    indent, underlined (setext) headings, and either kind inside a
    blockquote or a list item (Codex passes I to L: a quiz's answers live in
    the section after, and must never reach the panel). Nothing to quote
    means an empty string."""
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    lines = content.split("\n")
    kinds, _ = _fenced(lines)
    at = next((i for i, ln in enumerate(lines) if kinds[i] == "text" and "## NOTES" in ln), None)   # never one in a fence
    if at is None:
        return _plain_excerpt(content, limit)
    lines = [lines[at].split("## NOTES", 1)[1]] + lines[at + 1:]
    cores = [_core(ln) for ln in lines]
    kept: list[str] = []
    for i, core in enumerate(cores):
        if _heading_at(lines, cores, i):
            break
        kept.append(core)
    text_ = ""
    for para in "\n".join(kept).split("\n\n"):
        words = [ln for ln in para.split("\n") if ln and not re.fullmatch(r"=+|-+|\*+", ln)]
        if words:
            text_ = re.sub(r"\s+", " ", re.sub(r"[*_`]+", "", " ".join(words)))
            break
    if not text_:
        return ""
    return text_ if len(text_) <= limit else text_[:limit].rsplit(" ", 1)[0] + "…"


_FENCE = re.compile(r"`{3,}|~{3,}")


def _fenced(lines: list[str]) -> tuple[list[str], list[str]]:
    """Each line's kind (text, code, or a fence's own marker, which reads as a
    blank line) and its text with its blockquote markers gone. Inside a fence
    nothing is a heading (Codex on PR 298). A fence belongs to the blockquote
    it opened in and ends with it; only its own marker closes it, so a code
    line `- ```` is code; and code keeps every character past that quote
    (Codex pass 2 on PR 307). A fence opened in a list item, on its marker's
    line or a continuation, ends with that item: at a line indented less than
    the item's text, unless that line is its closing marker. A fence's own
    indent is no container (a top-level fence never ends that way), and tabs
    count from the line's own start (Codex passes 3 to 5). A layout this misreads swallows the quiz,
    and the answer check then blanks the card rather than show an answer.
    An unclosed fence runs to the note's end (CommonMark)."""
    kinds, texts, fence, depth, column = [], [], "", 0, 0
    items: list[int] = []                    # the text columns of the list items still open
    for ln in lines:
        if fence:
            code = _unquote(ln, depth)
            if code is not None:
                closed = re.fullmatch(re.escape(fence[0]) + "{%d,}" % len(fence), code.strip())
                spaces = _unquote(ln.expandtabs(4), depth) or ""
                if closed or not code.strip() or len(spaces) - len(spaces.lstrip()) >= column:
                    kinds.append("fence" if closed else "code")
                    texts.append("" if closed else code)
                    fence = "" if closed else fence
                    continue
            fence = ""                       # its blockquote or list item ended, and the fence with it
        own = _unquote(ln.expandtabs(4), re.match(r"(?:[ \t]*>)*", ln).group().count(">")) or ""   # its indent kept
        if own.strip():
            indent = len(own) - len(own.lstrip())   # once: a copy an item was cubic (Codex pass 6)
            while items and indent < items[-1]:
                items.pop()                  # a line left of an item's text ends the item
            item = re.match(r" *(?:[-*+]|\d+[.)])(?: +|$)", own)
            if item:
                items.append(len(item.group()))
        opened = _FENCE.match(_core(ln))
        if opened:
            fence, depth = opened.group(), _CONTAINER.match(ln).group().count(">")
            column = items[-1] if items else 0
        kinds.append("fence" if opened else "text")
        texts.append("" if opened else re.sub(r"^[ \t]*(?:>[ \t]?)*", "", ln))
    return kinds, texts


def _unquote(ln: str, depth: int) -> str | None:
    """`ln` past `depth` blockquote markers (each with the spaces before it and
    one space or tab after), or None when it carries fewer. One walk along the
    line: a regex repeated `depth` times backtracked exponentially when a line
    fell one quote short (security review of a9ea131)."""
    i = 0
    for _ in range(depth):
        while i < len(ln) and ln[i] in " \t":
            i += 1
        if i == len(ln) or ln[i] != ">":
            return None
        i += 1
        if i < len(ln) and ln[i] in " \t":
            i += 1
    return ln[i:]


def _takeaway_at(lines: list[str], kinds: list[str]) -> int | None:
    """The line of the note's `## Takeaway` heading, never one inside a fence."""
    return next((i for i, ln in enumerate(lines)                   # the validator lets `##Takeaway` by
                 if kinds[i] == "text" and re.match(r"#{1,6}[ \t]*takeaway\b", _core(ln), re.I)), None)


def _plain_excerpt(content: str, limit: int) -> str:
    """Notes an agent wrote as plain Markdown, no `## NOTES` section: the
    first paragraph under `## Takeaway` when the note has one (NOTES_FORMAT
    asks for it first), else the first real paragraph after the title. A
    source line ("from the lecture recording"), a section title in capitals,
    a title block set in bold instead of `#` (Ari's POL-1101 panel,
    2026-09-16) and anything under a later heading are not it."""
    lines = content.split("\n")
    kinds, _ = _fenced(lines)
    start = _takeaway_at(lines, kinds)
    first = start + 1 if start is not None else int(content.lstrip().startswith("#"))   # a bare title has no body
    body = "\n".join(lines[i] if kinds[i] == "text" else "" for i in range(first, len(lines)))   # code is not prose
    for para in re.split(r"\n\s*\n", body):
        lines = [ln.strip() for ln in para.split("\n") if ln.strip()]
        if lines and all(re.fullmatch(r"(\*\*|__)(.+?)\1", ln) for ln in lines):
            continue                     # every line bold: a title block, whatever it says
        if any(re.match(r"(Week of \d{1,2} \w+ \d{4}|For the class of \w+day \d)", ln) for ln in lines):
            continue                     # the local build's title block: course, week, chapter
        caps = lines and lines[0] == lines[0].upper() and re.search(r"[A-Z]", lines[0])
        if caps and "POLICY" in lines[0]:
            continue                     # the AI-policy block agents put first in notes written before 2026-10-13
        if caps and len(lines) > 1:
            para = "\n".join(lines[1:])    # a section title in capitals, then its prose
        text_ = re.sub(r"\s+", " ", re.sub(r"[*_`]+", "", para)).strip()
        if not text_:
            continue
        if text_.startswith("#"):
            break
        if len(text_) < 80 or text_ == text_.upper() or "from the lecture recording" in text_:
            continue
        return text_ if len(text_) <= limit else text_[:limit].rsplit(" ", 1)[0] + "…"
    return ""


def _takeaway(content: str) -> str:
    """The note's whole `## Takeaway` section, for the next class's card
    (Ari, 2026-10-19): every paragraph up to the next heading, uncut,
    emphasis gone, a list item its own paragraph, paragraphs joined by a
    blank line. No Takeaway, or an empty one, is an empty string."""
    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    cores = [_core(ln) for ln in lines]
    kinds, texts = _fenced(lines)
    start = _takeaway_at(lines, kinds)
    if start is None:
        return ""
    kept = []
    for i in range(start + 1, len(lines)):
        if kinds[i] == "text" and _heading_at(lines, cores, i):
            break                    # the next heading, however contained (a rule after a blank line is not one)
        kept.append(texts[i])        # quote markers gone, so a bare `>` line breaks a paragraph (Codex on PR 298)
    body = "\n".join(kept)
    item = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
    paras = []
    for para in re.split(r"\n\s*\n", body):
        for part in re.split(r"\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])", para):
            text_ = re.sub(r"\s+", " ", re.sub(r"[*_`]+", "", item.sub("", part))).strip()
            if text_ and not re.fullmatch(r"[-=* ]+", text_):        # a rule is not a paragraph
                paras.append(text_)
    # A closing remark on how the note was dated is not the takeaway (Ari's economics card, 2026-10-20).
    # The brief sends it to `## About this note`; notes stored before that lose it here. Last sentence only.
    if paras:
        *rest, last = re.split(r"(?<=[.!?])\s+", paras[-1])
        if _DATING.search(last):
            paras[-1] = " ".join(rest)
            paras = [p for p in paras if p]
    return "\n\n".join(paras)


_DATING = re.compile(r"\b(?:week|dates?|dated|dating)\b[^.]{0,80}?\b(?:inferred|guessed|estimated|assumed)\b"
                     r"|\b(?:inferred|guessed|estimated) from (?:the )?(?:syllabus|schedule|course)"
                     r"|\bmarked tentative\b|\bper-week dates\b", re.I)


def _canon(value: object) -> str:
    """Text as a reader would recognise it, for comparing a quiz answer with
    the panel: HTML entities decoded, Unicode composed (NFKC), invisible
    characters and soft hyphens gone, emphasis markers gone, whitespace
    collapsed, case folded (Codex pass Q)."""
    import html as _html
    import unicodedata
    t = _html.unescape(str(value))
    t = re.sub(r"[\u200b-\u200f\u2060\ufeff\u00ad]", "", t)          # invisibles first, so what they
    t = re.sub(r"[*_`~]+", "", t)                                       # separated can compose below
    # Every dash-like character (Unicode category Pd, including the hyphen
    # and non-breaking hyphen U+2010/U+2011) is an ASCII hyphen; every
    # typographic quote is its ASCII quote; NBSP is a space (Codex pass S).
    t = "".join("-" if unicodedata.category(ch) == "Pd" or ch in "\u2212\u2796\u02d7" else "'" if ch in "\u2018\u2019\u201a\u201b\u2032"
                else '"' if ch in "\u201c\u201d\u201e\u201f\u00ab\u00bb\u2033" else " " if ch == "\u00a0" else ch
                for ch in t)
    t = unicodedata.normalize("NFKC", t).casefold()
    t = unicodedata.normalize("NFKC", t)                                # casefold can decompose (ẞ, İ)
    return re.sub(r"\s+", " ", t).strip()


# The longest takeaway the next class's card shows. NFKC is quadratic on a run of
# mixed combining marks (Codex on PR 298: ~8.5 s for 200k characters per load);
# 4,000 takes ~4 ms and keeps every real takeaway whole.
EXCERPT_CAP = 4000


def _next_note(engine: Engine, sid: uuid.UUID, view: View, now: datetime, past: list[CalendarEvent] | None = None) -> dict | None:
    """What the local build shows under Today (2026-09-02, retracted twice
    into a fold and put back as a plain block): the takeaway of the next
    class's most recent notes, or a plain statement that there are none."""
    # The next CLASS, not the next block: a study block, a flashcard review
    # or a deadline has no last session to recall.
    at = now.replace(tzinfo=None)
    coming = sorted((e for e in view.events if not e.all_day and e.start > at
                     and not e.summary.startswith(("Study", "Review:"))), key=lambda e: e.start)
    nxt = coming[0] if coming else None
    if nxt is None:
        return None
    code = _code_of(nxt.summary)
    if not code:
        return None
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            "SELECT DISTINCT ON (s.item_id) s.content, s.meta, s.created_at, w.title, w.brief "
            "FROM submissions s JOIN work_items w ON w.id = s.item_id "
            "WHERE w.student_id = :s AND w.kind = 'notes' AND w.title LIKE :p "
            "ORDER BY s.item_id, s.version DESC"), {"s": sid, "p": f"{code}:%"}).all()
    # The page's own events start yesterday; the class before that is in the
    # term's (Ari, 2026-09-16: on Wednesday, Monday's class was never found).
    prev = previous_class(past if past is not None else view.events, now.replace(tzinfo=None), course_key(nxt))
    row = _last_covered(rows, prev.start.date() if prev else now.date(), now.date())
    # An imported note carries the local build's own summary; that is the excerpt.
    # Otherwise the whole Takeaway, and a note without one its first paragraph, uncut (Ari, 2026-10-19).
    excerpt = (str(_json(row.meta).get("summary") or "").strip() or _takeaway(row.content)
               or _excerpt(row.content, len(row.content))) if row else ""
    if len(excerpt) > EXCERPT_CAP:   # the card and the answer check below read the same bounded text
        excerpt = excerpt[:EXCERPT_CAP].rsplit(" ", 1)[0].rstrip() + "…"
    if row and excerpt:
        # Whatever the Markdown did, the quiz's stored answers are known
        # (submission meta): an excerpt carrying one is not shown at all.
        meta = _json(row.meta)
        # Both sides are reduced to what a reader sees (Codex passes P, Q).
        answers = [_canon(str(q.get("answer", ""))[:EXCERPT_CAP]) for q in (meta.get("quiz") or []) if isinstance(q, dict)]
        low = _canon(excerpt)
        if any(a and re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", low) for a in answers):
            excerpt = ""
    return {"code": code, "excerpt": excerpt, "title": row.title if row else "",
            "when": f"{prev.start:%A %d %b} · {prev.start:%H:%M}–{prev.end:%H:%M}" if prev else "",
            "where": short_room(prev.location) if prev and prev.location else ""}


def _last_covered(rows: list, cutoff: date, today: date):
    """The note that best describes the class just held: the local build's
    last_covered() (notes.py) over the hosted rows. A note whose lecture
    date is after the cutoff (the last finished class) has not happened
    yet and is never quoted, whenever it was written (Ari's panel,
    2026-09-16: "Week of 21 December" over the class of 14 September).
    Ranked by the lecture's own date, a recording ahead of slides on the
    same date; a recording of the last seven days outranks the lot (Ari,
    2026-09-15: what the lecturer said is the summary)."""
    def lecture_date(row) -> date | None:
        meta = _json(row.meta)
        brief = _json(row.brief)
        label = meta.get("chapter") or row.title.partition(": ")[2]
        m = re.match(r"Lecture of (\d{1,2} \w+ \d{4})", label)
        if m:
            try:
                return datetime.strptime(m.group(1), "%d %B %Y").date()
            except ValueError:
                pass
        m = re.match(r"Week of (\d{4}-\d{2}-\d{2})", label)
        if m:
            try:
                return date.fromisoformat(m.group(1))
            except ValueError:
                pass
        # An imported note (import_local): its week is in meta, and on rows
        # imported before that was written, in the stamp, which the import
        # set to the week's Monday.
        if meta.get("week"):
            try:
                return date.fromisoformat(str(meta["week"])[:10])
            except ValueError:
                pass
        if brief.get("imported_from"):
            return row.created_at.date()
        posted = sorted(str(x.get("posted_on") or "")[:10] for x in (brief.get("materials") or [])
                        if isinstance(x, dict) and x.get("posted_on"))
        if posted:
            try:
                return date.fromisoformat(posted[-1])
            except ValueError:
                pass
        return None

    def rank(row):
        when = lecture_date(row) or row.created_at.date()
        return (live(row) and when >= today - timedelta(days=7), when, live(row), row.created_at)

    def live(row) -> bool:
        return bool(_json(row.meta).get("from_lecture") or _json(row.brief).get("from_lecture"))

    # A recording is dated by the day it was posted, which can be after the
    # class it records: it fits until today. Reading notes fit until the
    # last class held.
    fit = [r for r in rows if (lecture_date(r) or cutoff) <= (today if live(r) else cutoff)]
    return sorted(fit, key=rank)[-1] if fit else None


def _json(value) -> dict:
    if isinstance(value, dict):
        return value
    return json.loads(value) if value else {}


def _code_of(summary_or_code: str) -> str:
    return summary_or_code.split(" — ")[0].partition(" (")[0].strip()


def _tints(view: View) -> dict[str, str]:
    """Course code -> the colour class the stylesheet gives it: the local
    build's tint_of(), as a class rather than an inline style, which the
    Content-Security-Policy would block. Hashed from the code, so a course
    keeps its colour when another is added or dropped (Codex pass I)."""
    import hashlib
    return {code: f"ci-{int(hashlib.sha256(code.encode()).hexdigest(), 16) % 8 + 1}"
            for code in {bare_code(c["code"] or "") for c in view.courses if c["code"]}}


def _name(e: CalendarEvent, names: dict[str, str], tint: dict[str, str]) -> str:
    code = _code_of(e.summary)
    return f"<span class='cname {tint.get(code, '')}'>{esc(names.get(code.upper(), code))}</span>"


def _tier(due: date, today: date) -> str:
    t = due_tier(due, today)
    return {"now": "urgent"}.get(t, t) if t else ""


def _due_row(e: CalendarEvent, today: date, names: dict[str, str], tint: dict[str, str]) -> str:
    title = e.summary.split(" — ", 1)[1] if " — " in e.summary else e.summary
    return (f"<div class='crow drow due-{_tier(e.start.date(), today)}'><span class=when>due {e.start:%H:%M}</span>"
            f"<span class=what>{_name(e, names, tint)} · {esc(title)}</span><span class=where></span></div>")


def _own_row(e: CalendarEvent) -> str:
    where = e.location or ""
    if where.startswith(("https://", "http://")):
        where = f"<a href='{esc(where)}' target=_blank rel='noopener noreferrer'>Join</a>"
    else:
        where = esc(where[:40])
    return (f"<div class='crow own'><span class=when>{e.start:%H:%M}–{e.end:%H:%M}</span>"
            f"<span class=what>{esc(e.summary)}</span><span class=where>{where}</span></div>")


def _class_row(e: CalendarEvent, names: dict[str, str], tint: dict[str, str]) -> str:
    return (f"<div class=crow><span class=when>{e.start:%H:%M}–{e.end:%H:%M}</span>"
            f"<span class=what>{_name(e, names, tint)}</span>"
            f"<span class=where>{esc(short_room(e.location)) if e.location else ''}</span></div>")






def _drive_link(url: str | None, label: str) -> list[str]:
    return [f"<a href='{esc(url)}' target=_blank rel='noopener noreferrer'>{label}</a>"] if url else []


def _doc_link(meta: dict | None) -> list[str]:
    """The Google Doc the mirror made, first among a thing's links: it is
    where a connected student actually reads and edits."""
    url = (meta or {}).get("doc_url")
    return [f"<a href='{esc(url)}' target=_blank rel='noopener noreferrer'>Doc</a>"] if url else []


def _links(it: dict) -> str:
    from studybuddy_server.documents import formats_for
    if it["sub_kind"] == "mock_exam":
        return "".join(_doc_link(it["meta"]) + [f"<a href='/exam/{it['submission_id']}'>paper</a>",
                                                f"<a href='/work/{it['submission_id']}.pdf'>PDF</a>"])
    # Buttons side by side, no dots between (Ari, 2026-09-29).
    return "".join(_doc_link(it["meta"]) + [f"<a href='/work/{it['submission_id']}/edit'>edit</a>"] + [
        f"<a href='/work/{it['submission_id']}.{f}'>{f.upper() if f != 'md' else 'text'}</a>"
        for f in formats_for(it["sub_kind"])])


def _draft_cell(it: dict | None) -> str:
    if it is None:
        return "<span class=dim>not staged</span>"
    if it["submission_id"]:
        return f"draft ready ({esc(it['sub_kind'])}): {_links(it)}"
    if it["status"] == "needs_you":
        return f"<span class=dim>waiting on you: {esc(it.get('needs_you') or 'your agent could not do this one')}</span>"
    return f"<span class=dim>{esc(it['status'])}</span>"


AGENTS = {"claude": "Claude", "chatgpt": "ChatGPT"}


def _agent_prompt(title: str, course: str, url: str) -> str:
    return (f'Using the StudyBuddy connector, draft "{title}" for {course}. The assignment is on Canvas at {url}. '
            "Call list_work, then get_item for it, write the draft as its brief says, and submit it with "
            "submit_draft. It is a private draft for my own review.")


def _agent_link(title: str, course: str, url: str) -> str:
    """A Claude chat opened with the assignment in the prompt box. Nothing is
    sent; the student presses enter."""
    from urllib.parse import quote
    return "https://claude.ai/new?q=" + quote(_agent_prompt(title, course, url), safe="")


def _agent_start(agent: str, title: str, course: str, url: str) -> str:
    """"start with <agent>", by the student's preference: a chat opened
    with the prompt, Claude's unless they chose ChatGPT."""
    from urllib.parse import quote
    agent = "chatgpt" if agent == "chatgpt" else "claude"
    base = "https://chatgpt.com/?q=" if agent == "chatgpt" else "https://claude.ai/new?q="
    href = base + quote(_agent_prompt(title, course, url), safe="")
    # The agent's name alone keeps the row on one line (Assignments redesign, 2026-09-30).
    return (f"<a href='{esc(href)}' target=_blank rel='noopener noreferrer' aria-label='Start with {AGENTS[agent]}'>"
            f"{AGENTS[agent]}</a>")


def _due_state(it: dict | None, a: dict | None) -> str:
    """The line under a deadline's title: why there is or is not a draft."""
    if it and it["submission_id"]:
        return ""                                        # the links say it
    if it and it["status"] == "needs_you":
        # The agent read it and said why it could not do it (decision
        # 2026-09-16): a Bloomberg login, a certificate to earn, a topic to pick.
        return f"<div class=needs>Waiting on you: {esc(it.get('needs_you') or 'your agent could not do this one')}.</div>"
    if it:
        return "<div class=needs>Staged for the night: your agent drafts it after StudyBuddy's run.</div>"
    if a and (a.get("submission_types") in (["none"], ["on_paper"]) or not a.get("points_possible")):
        return "<div class=needs>Not drafted: not graded, nothing to hand in.</div>"
    if a and (a.get("submission") or {}).get("workflow_state") in ("submitted", "graded"):
        return "<div class=needs>Handed in already.</div>"
    return "<div class=needs>Not staged yet: the night after Canvas posts it.</div>"


def _due_status(it: dict | None, a: dict | None, agent: str = naming.DEFAULT) -> tuple[str, str, str]:
    """A deadline's draft state for the Assignments list (decision
    2026-09-30, Assignments as a dated list): a short label, the sentence
    behind it (shown on hover), and its kind for the stylesheet: ready,
    staged or open. The tabs that filtered by it went the same day."""
    mine = only_you(a) if a else []
    if it and it["submission_id"] and it.get("task") == "prep":
        if it.get("publisher_answer") == "allow":     # the student let the agent in (decision 2026-11-03)
            mine = [{"what": f"If {agent} entered answers in {it['tool']}, check them and press Submit yourself."}]
        return (f"{CHECK_ICON}Prep ready", f"{agent} wrote a prep sheet. {' '.join(m['what'] for m in mine)}",
                "ready")
    if it and it["submission_id"]:
        return f"{CHECK_ICON}Draft ready", f"{agent} wrote a draft. Read it and make it yours.", "ready"
    if it and it["status"] == "needs_you":
        return "Waiting on you", f"Waiting on you: {it.get('needs_you') or agent + ' could not do this one'}.", "open"
    if it:
        return "Staged tonight", f"Staged for the night: {agent} drafts it after StudyBuddy's run.", "staged"
    if a and (a.get("submission_types") in (["none"], ["on_paper"]) or not a.get("points_possible")):
        return "Nothing to hand in", "Not drafted: not graded, nothing to hand in.", "open"
    if a and (a.get("submission") or {}).get("workflow_state") in ("submitted", "graded"):
        return "Handed in", "Handed in already.", "open"
    if mine:
        return "Only you", f"Only you can do this. {' '.join(m['what'] for m in mine)}", "open"
    return "Not staged yet", "Not staged yet: the night after Canvas posts it.", "open"


def _due_list(view: View, today: date, names: dict[str, str], slot: dict[str, int],
              tint: dict[str, str]) -> tuple[str, dict[str, int], str]:
    """A class's Assignments tab (decision 2026-09-29): every deadline with
    its countdown, the state of its draft, the course, the due time and
    points, the Canvas page and a chat that starts the draft. Returns the
    list, the count per course and the line that says where things stand."""
    by_url = {it["canvas_url"]: it for it in view.items if it["kind"] == "homework" and it["canvas_url"]}
    counts: dict[str, int] = {}
    soon: list[str] = []          # due within the week: the countdown's window
    rest: list[str] = []          # later: one compact line each
    drafts = 0
    for e in upcoming_deadlines(view.events, today, limit=30):
        due = e.start.date()
        tier = _tier(due, today)
        url = next((part for part in (e.description or "").split() if part.startswith("http")), None)
        code = _code_of(e.summary).upper()
        counts[code] = counts.get(code, 0) + 1
        title = e.summary.split(" — ", 1)[1] if " — " in e.summary else e.summary
        it, a = by_url.get(url), view.assignments.get(url) if url else None
        # The due time and points are tags beside the title (Ari, 2026-09-29).
        facts = []
        if a and a.get("due_at"):
            try:
                facts.append(f"{_campus(datetime.fromisoformat(a['due_at'].replace('Z', '+00:00')), view.tz):%H:%M}")
            except ValueError:
                pass
        if a and a.get("points_possible") is not None:
            facts.append(f"{a['points_possible']:g} pts")
        # Three links, no more (Ari, 2026-09-13): the Doc, the Canvas page, and the student's agent.
        # A draft with no Doc is read in StudyBuddy instead (2026-09-23): "Draft ready" with nothing to open was the bug.
        links = ((_doc_link(it["meta"]) or [f"<a href='/work/{it['submission_id']}'>Read</a>"])
                 if it and it["submission_id"] else [])
        if url:
            links += _canvas_links(url, a)
            links.append(_agent_start(_agent(view)[0], title, names.get(code, code), url))
        if it and it["submission_id"]:
            drafts += 1
        label, why, st = _due_status(it, a, naming.of(view.prefs))
        k = slot.get(code, 0)
        # One line (decision 2026-09-30, Assignments as a dated list): the date
        # in its deadline colour with the countdown under it, the title with its
        # class, due time and points, the draft's state, then the buttons.
        (soon if tier else rest).append(
            f"<div class='row k{k} {tint.get(code, '')}{f' soon due-{tier}' if tier else ' later'}'>"
            f"<div class=when>{e.start:%a %-d %b}" + (f"<span class=cd>{CLOCK_ICON}{esc(due_countdown(due, today))}</span>" if tier else "")
            + f"</div><div class=what><span class='cname title'>{esc(title)}</span><span class=meta>"
            + f"<span class=who>{esc(names.get(code, code))}</span>"
            + "".join(f"<span class=tag>{esc(f)}</span>" for f in facts)
            + f"</span></div><span class='state st-{'needs' if label == 'Waiting on you' else st}' title='{esc(why)}'>{label}</span>"
            + f"<div class=where>{''.join(links)}</div></div>")
    rows = soon + rest
    # One line that says where things stand (redesign 2026-09-25); the list
    # in two groups, the week's with its countdowns, the rest compact.
    said = f"{len(rows)} open. {len(soon)} due in the next 7 days" if rows else "Nothing open"
    if drafts:
        said += f", {drafts} draft{'' if drafts == 1 else 's'} ready"

    def group(cls: str, title: str, items: list[str]) -> str:
        return (f"<div class='grp {cls}'><h2 class=grph>{title}<span>{len(items)}</span></h2>{''.join(items)}</div>"
                if items else "")

    # No title in sight and no filter (Ari, 2026-09-30: with so few, each row saying its own
    # state is enough). The heading stays for a screen reader; the stylesheet hides it.
    return ("<div class='list f-assignments' id=due><div class=ahead><h2>Assignments</h2></div>"
            + group("soon", "Next 7 days", soon) + group("later", "Later", rest)
            + "<p class='note emptynote'>Nothing due in the next while.</p></div>", counts, said + ".")


def _week_span(monday: date) -> str:
    """The school week a summary covers, for the row's date column (decision 2026-10-03): Mon to Fri."""
    friday = monday + timedelta(days=4)
    return f"{monday:%-d}–{friday:%-d %b}" if monday.month == friday.month else f"{monday:%-d %b}–{friday:%-d %b}"


def _week_row(slot: dict[str, int], tint: dict[str, str], code: str, when: str, number: str = "", mark: str = "") -> str:
    """The opening of a row: its class slot for the rail, its tint, and the
    left column (the week, then a dim week number when the term start is known).
    `mark` is one more class for the stylesheet, a deck's "due"."""
    return (f"<article class='wk{' ' + mark if mark else ''} k{slot.get(code, 0)} {tint.get(code, '')}'><div class=wkwhen>{esc(when)}"
            + (f"<span class=dim>{esc(number)}</span>" if number else "") + "</div><div class=wkbody>")


def _by_week(rows: list[tuple[date, bool, str, str]], one: str, many: str) -> str:
    """Rows under a heading per week, in the order given (redesign
    2026-09-25): "This week" or "Week of 14 Sep", then the week's number
    when the term start is known and how many. A week not current is
    `.older`, which Notes shows without its excerpts. `rows` holds
    (monday, current, week number, row html)."""
    order: list[tuple[date, bool, str]] = []
    by: dict[date, list[str]] = {}
    for monday, current, number, row in rows:
        if monday not in by:
            by[monday] = []
            order.append((monday, current, number))
        by[monday].append(row)
    out = []
    for monday, current, number in order:
        n = len(by[monday])
        note = " · ".join(x for x in (number, f"{n} {one if n == 1 else many}") if x)
        out.append(f"<div class='grp{'' if current else ' older'}'><h2 class=grph>"
                   f"{'This week' if current else f'Week of {monday:%-d %b}'}<span>{esc(note)}</span></h2>{''.join(by[monday])}</div>")
    return "".join(out)


def _week_number(ch) -> str:
    """"Week 4" from a chapter's or a group's title; empty when the term start is unknown."""
    title = getattr(ch, "week", None) or getattr(ch, "title", "") or ""
    return title.replace("Lectures of ", "").capitalize() if title and "week of" not in title else ""


def _review_lists(view: View, today: date, names: dict[str, str], slot: dict[str, int],
                  tint: dict[str, str]) -> tuple[dict[str, str], dict[str, dict[str, int]], str]:
    """A class's Flashcards, Quizzes and Mock exams tabs (decision
    2026-09-29; Review's three folders of 2026-09-17): the mock papers under
    their exams, dated, the next one with its countdown; every chapter's quiz
    by week, this week's first; the cards due today with the Anki export."""
    exams: dict[str, int] = {}
    quizzes: dict[str, int] = {}
    cards: dict[str, int] = {}
    exam_rows, quiz_rows, card_rows = [], [], []
    for it in view.items:
        if it["sub_kind"] != "mock_exam" or not it["submission_id"]:
            continue
        code, sep, rest = it["title"].partition(": ")
        code = bare_code(code).upper() if sep else ""
        exams[code] = exams.get(code, 0) + 1
        exam = it["exam"] or {}
        when = ""
        if exam.get("date"):
            try:
                when = f"{date.fromisoformat(exam['date']):%a %-d %b}"
            except ValueError:
                pass
        exam_rows.append(((date.fromisoformat(exam["date"]) if when else None), code, when, it, rest if sep else it["title"]))
    # Every chapter's quiz, newest first, under its week's heading (redesign
    # 2026-09-25); nothing disappears on Monday (Ari, 2026-09-17).
    for ch in view.chapters:
        if not ch.quiz:
            continue
        quizzes[ch.code] = quizzes.get(ch.code, 0) + 1
        # Fetched when it opens, as the notes are (audit 2026-10-04: every quiz was most of the page).
        qs = (f" data-src='/chapter/{ch.submission_id}/quiz'><p class=dim>Loading the quiz…</p>" if ch.submission_id
              else ">" + "".join(_quiz_question(q, n) for n, q in enumerate(ch.quiz, 1)))
        quiz_rows.append((ch.monday, ch.current, _week_number(ch), _week_row(slot, tint, ch.code, f"{_campus(ch.first_at, view.tz):%a %-d %b}")
                         + f"<h3 class=ntitle>{esc(ch.label)}</h3><span class='cname ncourse'>{esc(ch.name)}</span>"
                         f"<details class=rdr><summary><span class=rd>Show quiz · {len(ch.quiz)}</span><span class=cl>Hide quiz</span></summary>"
                         f"<div class=qs{qs}</div></details></div></article>"))
    from studybuddy_server import srs
    # Every deck, the ones with cards due first; a deck done for the day stays, and can be
    # gone through again (Ari, 2026-09-30: cards should not disappear when done).
    for item, code, lecture, total, n in view.decks:
        if n:
            cards[code] = cards.get(code, 0) + n
        back = f"&amp;back={esc(code)}" if code else ""          # so Back returns to this class's decks
        now_ = f"<a href='/review?item={item}{back}'>Review now ›</a>" if n else ""
        whole = "" if n == total else (f"<a href='/review?item={item}&amp;again=1{back}'>"
                                       + (f"All {total} ›" if n else "Go through ›") + "</a>")
        # The when is the deck's state (decision 2026-09-30, a class's tabs as dated lists): due or not.
        card_rows.append(_week_row(slot, tint, code, "Due today" if n else "Not due", mark="due" if n else "")
                         + f"<h3 class=ntitle>{esc(lecture)}</h3><span class='cname ncourse'>{esc(names.get(code, code) or 'Mock paper misses')}</span>"
                         f"<span class=blurb>{srs.cards_word(total)} · {f'{n} due' if n else 'none due today'}</span>"
                         f"<div class=nlinks>{now_}{whole}</div></div></article>")
    # The exams soonest first, the next one ahead of today set larger with
    # its countdown (redesign 2026-09-25); undated papers after them.
    exam_rows.sort(key=lambda r: (r[0] is None, r[0] or today))
    upcoming = next((r for r in exam_rows if r[0] and r[0] >= today), None)
    exam_html = []
    for day, code, when, it, paper in exam_rows:
        exam = it["exam"] or {}
        nxt = upcoming is not None and it is upcoming[3]
        row = _week_row(slot, tint, code, when)
        if nxt:
            row = row.replace("<article class='wk ", f"<article class='wk next due-{_tier(day, today) or 'later'} ", 1).replace(
                "</div><div class=wkbody>", f"<span class=cd>{CLOCK_ICON}{esc(due_countdown(day, today))}</span></div><div class=wkbody>", 1)
        exam_html.append(row + f"<h3 class=ntitle>{esc(exam.get('title') or paper)}</h3>"
                         f"<span class='cname ncourse'>{esc(names.get(code, code))}</span>"
                         f"<span class=blurb>Mock paper: {esc(paper)}</span>"
                         f"<div class=nlinks>{_links(it)}</div></div></article>")
    # The title in the serif and one line of what matters this week.
    said = []
    if upcoming is not None:
        title = (upcoming[3]["exam"] or {}).get("title") or upcoming[4]
        said.append(f"{title} is {due_countdown(upcoming[0], today)}, and its mock paper is ready")
    due_cards = sum(cards.values())
    if due_cards:
        said.append(f"{srs.cards_word(due_cards)} due today")
    week_quizzes = sum(1 for ch in view.chapters if ch.quiz and ch.current)
    if week_quizzes:
        said.append(f"{week_quizzes} quiz{'' if week_quizzes == 1 else 'zes'} from this week")
    cap = lambda t: t[:1].upper() + t[1:]  # noqa: E731
    line = (cap(said[0]) + "." + (" " + cap(", ".join(said[1:])) + "." if len(said) > 1 else "")
            if said else "Nothing to review yet.")
    lists = {
        "exams": f"<div class='list f-exams'>{''.join(exam_html)}<p class='note emptynote'>No mock papers yet. One is staged "
                 "a week before each exam.</p></div>",
        "quizzes": f"<div class='list f-quizzes'>{_by_week(quiz_rows, 'quiz', 'quizzes')}<p class='note emptynote'>No quizzes yet. "
                   "Each chapter's quiz appears here the week it is taught.</p></div>",
        "cards": f"<div class='list f-cards'>{''.join(card_rows)}<p class='note emptynote'>No cards yet. "
                 "Each chapter's quiz becomes its cards the night it is written.</p>"
                 + (f"<p class='note ankinote'><a href='/review/anki.txt'>Anki export</a> of every card, for the Anki app.</p>"
                    if card_rows and not view.in_claude else "") + "</div>"}     # a site download (audit 2026-10-04)
    return lists, {"exams": exams, "quizzes": quizzes, "cards": cards}, line


CHEVRON_ICON = _state_icon("<path d='m6 9 6 6 6-6'/>")
# The Transcribed tag's microphone, on a note written from the student's recording (Ari, 2026-10-01).
MIC_ICON = _state_icon("<rect x='9' y='3' width='6' height='11' rx='3'/><path d='M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21'/>")


def _quiz_question(q: dict, n: int) -> str:
    """One quiz question for the Quizzes tab and the reader's self-test
    alike (redesign 2026-09-30): its number, the question, a multiple-choice
    question's options lettered under it as on its flashcard, and the answer
    behind a Show answer button. The button is the summary of a <details>,
    so it opens by keyboard and without script."""
    choices = [str(c).strip() for c in (q.get("choices") or []) if str(c).strip()]
    return (f"<div class=q><span class=qn>{n}</span><div class=qq>{esc(q.get('question', ''))}</div>"
            + ("<ol class=qcs>" + "".join(f"<li><b>{chr(65 + i)}</b><span>{esc(c)}</span></li>" for i, c in enumerate(choices)) + "</ol>"
               if choices else "")
            + f"<details class=qr><summary><span class=sa>Show answer</span><span class=ha>Hide answer</span>{CHEVRON_ICON}</summary>"
            f"<div class=qa><span class=qal>Answer</span>{esc(q.get('answer') or 'No answer written for this one.')}</div></details></div>")


def _reader(src: str, what: str = "notes") -> str:
    """Notes read in place, a chapter's or a week's: a control whose body
    the page fetches from `src` the first time it opens. Every chapter's
    notes in every dashboard response was Codex's payload finding (2026-09-13)."""
    return (f"<details class=rdr><summary><span class=rd>Read {what}</span><span class=cl>Close {what}</span></summary>"
            f"<div class=nbody data-src='{src}'><p class=dim>Loading the notes…</p></div></details>")


def _diagrams(row: dict) -> tuple[tuple[str, ...], set[str]]:
    """A note's own diagrams (its meta's) and the hash of every diagram its reader shows."""
    mermaid = tuple(m for m in ((row["meta"] or {}).get("mermaid") or []) if isinstance(m, str) and m.strip())
    return mermaid, {documents.source_hash(m) for m in list(mermaid) + documents.mermaid_sources(row["content"])}


def _drawn(engine: Engine, sid: uuid.UUID, hashes: set[str]) -> dict[str, tuple[int, int]]:
    """The size of each of these diagrams that has been drawn, in one read."""
    if not hashes:
        return {}
    from studybuddy import mermaid as mm
    with student_scope(engine, sid) as c:
        return {h: mm.fit(mm.png_size(bytes(head))) for h, head in c.execute(text(
            "SELECT source_hash, substring(png from 1 for 24) FROM diagram_cache WHERE source_hash = ANY(:h)"),
            {"h": list(hashes)}).all()}


def _share_row(submission_id: uuid.UUID) -> str:
    """Above a chapter's notes, in its reader and its week's alike: share it with the class (decision 2026-10-06)."""
    return f"<p class=sharerow><a href='/chapter/{submission_id}/share'>Share with class</a></p>"


def week_html(engine: Engine, sid: uuid.UUID, code: str, monday: date) -> str | None:
    """The reader's body for one course's week (Ari, 2026-10-01: a week
    summary opens in place, as a chapter does): each chapter under its own
    heading, as its own reader shows it. None when that week has no notes."""
    rows = weekly.week_rows(engine, sid, code, monday)
    if not rows:
        return None
    found = [_diagrams(row) for row in rows]
    sizes = _drawn(engine, sid, set().union(*(hashes for _, hashes in found)))
    return "".join(
        f"<h2>{esc(weekly._shown(weekly._label(row)))}</h2>" + _share_row(row["id"])
        + _reader_body(weekly._label(row), row["content"], mermaid, json.dumps(list((row["meta"] or {}).get("quiz") or [])),
                       tuple(sorted((h, sizes[h]) for h in hashes if h in sizes)))
        for row, (mermaid, hashes) in zip(rows, found))


def chapter_html(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> str | None:
    """The reader's body for one notes submission: the concept diagram
    first, then the prose, then the quiz as a self-test with the answers
    behind each question. A diagram is an image the page fetches, never
    bytes in the fragment; one not drawn yet says so. None when the
    submission is not this student's, or is not notes."""
    row = documents._load(engine, sid, submission_id)
    if row is None or row["kind"] != "notes":
        return None
    meta = row["meta"] or {}
    mermaid, hashes = _diagrams(row)
    drawn = tuple(sorted(_drawn(engine, sid, hashes).items()))
    label = meta.get("chapter") or row["title"].partition(": ")[2] or row["title"]
    return _share_row(submission_id) + _reader_body(label, row["content"], mermaid, json.dumps(list(meta.get("quiz") or [])), drawn)


def quiz_html(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> str | None:
    """One chapter's quiz for the Quizzes tab, fetched when it opens. None as chapter_html."""
    row = documents._load(engine, sid, submission_id)
    if row is None or row["kind"] != "notes":
        return None
    return "".join(_quiz_question(q, n) for n, q in enumerate((row["meta"] or {}).get("quiz") or [], 1))


@functools.lru_cache(maxsize=1024)
def _reader_body(label: str, content: str, mermaid: tuple[str, ...], quiz_json: str,
                 drawn: tuple[tuple[str, tuple[int, int]], ...], keep_undrawn: bool = False) -> str:
    """Markdown to sanitised HTML once per chapter version, not once per
    page load: every chapter's reader is in the document, and a term of
    them rendered on each request was Codex's cost finding (2026-09-13)."""
    sizes = dict(drawn)
    body = re.sub(r"\A\s*# [^\n]*\n", "", content)      # the row already carries the title
    if mermaid:
        body = "\n\n".join(f"```mermaid\n{m.strip()}\n```" for m in mermaid) + "\n\n" + body

    def picture(m: re.Match) -> str:
        h = documents.source_hash(m.group(1))
        if h not in sizes:
            return m.group(0) if keep_undrawn else "*Diagram not drawn yet; refresh in a minute.*"
        w, hgt = sizes[h]
        return f'\n<img src="/diagram/{h}.png" alt="diagram" width="{w}" height="{hgt}">\n'
    body = documents.mermaid_sub(picture, body)
    inner = documents.to_html(documents.Doc(label, body), heading=False)
    inner = inner.replace('<img src="/diagram/', '<img loading="lazy" src="/diagram/')
    quiz = json.loads(quiz_json)
    if quiz:
        cards = "".join(_quiz_question(q, n) for n, q in enumerate(quiz, 1))
        inner += f"<div class=selftest><span class=tkl>Self-test · {len(quiz)} question(s)</span>{cards}</div>"
    return inner


def _notes_lists(view: View, today: date, names: dict[str, str], slot: dict[str, int],
                 tint: dict[str, str]) -> tuple[dict[str, str], dict[str, dict[str, int]], str]:
    """A class's Lecture notes and Week summaries tabs: every chapter
    written, newest first, with its week, its course, the first paragraph,
    its Doc and quiz Doc, and the notes readable in place; a control flips
    the order, and each course offers all its lectures as one document."""
    counts: dict[str, int] = {}
    weeks: dict[str, int] = {}
    rows = []
    fresh = 0
    for ch in view.chapters:
        counts[ch.code] = counts.get(ch.code, 0) + 1
        # The day it was written; the week is the heading above it (redesign 2026-09-25).
        written = _campus(ch.first_at, view.tz)
        new = written.date() >= today - timedelta(days=1)
        fresh += new
        when = f"{written:%a %-d %b}"
        excerpt = _excerpt(ch.content)
        # Three links, no more (Ari, 2026-09-13): the Doc, the quiz Doc, and the notes read in place.
        # The PDF and DOCX routes stay for the connector and the Docs; the row does not carry them.
        # No Doc, no way to edit (2026-09-23): the notes' own editor stands in for it.
        links = (_doc_link({"doc_url": ch.doc_url}) if ch.doc_url or not ch.submission_id
                 else [f"<a href='/work/{ch.submission_id}/edit'>Edit</a>"]) + (
            [f"<a href='{esc(ch.quiz_doc_url)}' target=_blank rel='noopener noreferrer'>Quiz</a>"] if ch.quiz_doc_url else [])
        start = _week_row(slot, tint, ch.code, when)
        if new:
            start = start.replace("</div><div class=wkbody>", "<span class=fresh>New</span></div><div class=wkbody>", 1)
        rows.append((ch.monday, ch.current, _week_number(ch), start
                    # A recorded lecture's title carries the Transcribed tag (decision 2026-10-01); the title
                    # is a span of its own there, so a long one is cut short before the tag is.
                    + (f"<h3 class=ntitle><span class=ttx>{esc(ch.label)}</span> <span class=rec>{MIC_ICON}Transcribed</span></h3>"
                       if ch.from_lecture else f"<h3 class=ntitle>{esc(ch.label)}</h3>")
                    + f"<span class='cname ncourse'>{esc(ch.name)}</span>"
                    + (f"<p class=blurb>{esc(excerpt)}</p>" if excerpt else "")
                    + f"<div class=nlinks>{''.join(links)}{_reader(f'/chapter/{ch.submission_id}')}</div></div></article>"))
    # The second folder (decision 2026-09-17): the lectures of each week
    # as one document per course, newest first; they sat on Review before.
    week_rows = []
    for g in view.week_docs:
        weeks[g.code] = weeks.get(g.code, 0) + 1
        link = f"/week/{esc(g.code)}/{g.monday.isoformat()}"
        week_rows.append((g.monday, g.current, _week_number(g), _week_row(slot, tint, g.code, _week_span(g.monday))
                         + f"<h3 class=ntitle>{esc(g.title)}</h3><span class='cname ncourse'>{esc(g.name)}</span>"
                         f"<p class=blurb>{esc('; '.join(g.titles))}</p>"
                         # No downloads, as on the chapter rows (Ari, 2026-09-13; the PDF and DOCX routes stay), and
                         # read in place as they are (Ari, 2026-10-01): the link opened a page in the machine's palette.
                         f"<div class=nlinks>{_reader(link, 'the week')}</div></div></article>"))
    # Where the work is (Ari, 2026-09-17): this term's folder in the student's own Drive, once the mirror has filed something.
    in_drive = "".join(" · " + a for a in _drive_link(view.drive_folders.get("term") or view.drive_folders.get("root"), "Open in Drive"))
    said = (f"{len(rows)} chapter{'' if len(rows) == 1 else 's'} this term" if rows else "No chapters yet")
    line = said + (f", {fresh} new since yesterday" if fresh else "") + f".{in_drive}"
    # One row per course, shown when that course is picked, once the mirror has made its Doc: every chapter in one.
    whole = "".join(
        f"<article class='wk coursedoc k{k} {tint.get(code, '')}'><div class=wkwhen>All lectures</div><div class=wkbody>"
        f"<h3 class=ntitle>{esc(names.get(code, code))}, every chapter in one document</h3>"
        f"<div class=nlinks>{''.join(_doc_link({'doc_url': view.course_docs.get(code)}) + _drive_link(view.drive_folders.get(code), 'Drive'))}"
        "</div></div></article>"
        for code, k in slot.items() if counts.get(code) and view.course_docs.get(code))
    lists = {
        "lectures": f"<div class='list f-lectures'>{whole}{_by_week(rows, 'chapter', 'chapters')}<p class='note emptynote'>No notes yet. "
                    "They appear the week after a class's first slides are posted: notes, a quiz and a concept diagram, "
                    "written overnight.</p></div>",
        "weeks": f"<div class='list f-weeks'>{_by_week(week_rows, 'summary', 'summaries')}<p class='note emptynote'>No week summaries "
                 "yet. One gathers each class's lectures of a week once that week has been taught.</p></div>"}
    return lists, {"lectures": counts, "weeks": weeks}, line


def _tab_classes(view: View, today: date, names: dict[str, str], open_: str) -> str:
    """Everything about a class on one page (decision 2026-09-29): six tabs,
    Assignments first, over one list filtered by the class picked in the
    nav. The class and tab radios sit before the nav in the document (see
    render), so the nav can mark the class and the stylesheet can filter
    every tab with the one set of radios."""
    tint = {k.upper(): v for k, v in _tints(view).items()}
    slot = _slots(view)
    # Each list also returns a line that says where things stand; the page no
    # longer shows it (Ari, 2026-09-30: repetitive beside the tabs' counts).
    due, due_counts, _ = _due_list(view, today, names, slot, tint)
    notes, note_counts, _ = _notes_lists(view, today, names, slot, tint)
    review, review_counts, _ = _review_lists(view, today, names, slot, tint)
    counts = {"assignments": due_counts, **note_counts, **review_counts}
    ks = sorted(set(slot.values()))

    def by_class(label_for: str, by: dict[str, int]) -> str:
        per = {k: sum(n for code, n in by.items() if slot.get(code) == k) for k in ks}
        return (f"<span class='fcount kall'>{sum(by.values())}</span>"
                + "".join(f"<span class='fcount k{k}'>{per[k]}</span>" for k in ks))
    # A class's name; Assignments, with no class picked, heads its own list (_due_list).
    title = "".join(f"<span class='ph k{k}'>{esc(names.get(code, code))}</span>" for code, k in slot.items() if code)
    head = f"<div class=pagehead><h1>{title}</h1></div>"
    tabs = "".join(f"<label class=folder for='clf-{f}'><span class=fname>{name}</span>{by_class(f, counts[f])}</label>"
                   for f, name in FOLDERS)
    sort = "<label class=sortbtn for=cl-sort></label>"
    # On a phone the six tabs do not fit a pill bar (Ari, 2026-09-30): one control names the open
    # tab and opens the list of them. A checkbox the stylesheet reads, as the class menu is.
    cur = ("<input type=checkbox id=fmenu class=openin><label class=fcur for=fmenu>"
           + "".join(f"<span class='fn fn-{f}'>{name}{by_class(f, counts[f])}</span>" for f, name in FOLDERS)
           + f"{CHEVRON_ICON}</label>")
    return (f"<section data-page=classes>{head}<div class=folders>{cur}<div class=ftabs>{tabs}</div>{sort}</div>"
            f"<div class=railed id=cl>{due}<div id=nt>{notes['lectures']}{notes['weeks']}</div>"
            f"<div id=rv>{review['cards']}{review['quizzes']}{review['exams']}</div></div></section>")


def _slots(view: View) -> dict[str, int]:
    """Course code -> its slot k: the class radio `cl-k` and the row class
    `k<k>`. A repeated code keeps its last slot, so the rows and the nav
    agree (Codex, 2026-09-29)."""
    return {code: k for k, code in enumerate((bare_code(c["code"] or "").upper() for c in view.courses), 1)}


def _gpa(v: float | None) -> str:
    return "—" if v is None else f"{v:.2f}"


def _tone(figure: str) -> str:
    """The grade's colour class from its letter: A and B in the clear tone,
    D and F in red, C and no letter in ink."""
    letter = figure.rsplit(" ", 1)[-1].rstrip("+-") if "%" in figure else ""
    return " high" if letter in ("A", "B") else " low" if letter in ("D", "F") else ""


def _grade_cell(r: status.Row) -> str:
    """The letter large and the score under it (redesign 2026-09-25); the
    figure as words when there is no score or no letter."""
    tone = _tone(r.figure)
    if r.percent is not None and r.letter:
        return f"<div class='g{'' if r.counted else ' none'}{tone}'><b>{esc(r.letter)}</b><span>{r.percent:.1f}%</span></div>"
    return f"<div class='g{'' if r.counted else ' none'}{tone}'>{esc(r.figure)}</div>"


def _col(v: float) -> int:
    """A score's column in the bar: fifty columns, 50% to 100%, clamped."""
    return max(1, min(50, int(round(v)) - 49))


def _grade_bar(r: status.Row) -> str:
    """Where the score sits between 50% and 100%, with a mark at its
    letter's floor and at the next letter's (redesign 2026-09-25). Only the
    thresholds the scale already has: nothing here forecasts a grade. Laid
    out by class (.e<n> the fill, .t<n> a mark) because the CSP allows no
    inline style; hidden from screen readers, which have the figure."""
    if r.percent is None:
        return "<div class='gbar empty' aria-hidden=true></div>"
    # The letter's own floor is a quiet line; only the next letter is named,
    # since two floors a few points apart would print over each other.
    ticks = (f"<span class='tk at t{_col(r.floor)}'></span>" if r.letter and r.floor is not None and r.floor >= 50 else "")
    if r.step and r.step[1] >= 50:
        ticks += f"<span class='tk t{_col(r.step[1])}'>{esc(r.step[0])}</span>"
    tone = _tone(r.figure) if r.counted else " none"
    return (f"<div class='gbar{tone}' aria-hidden=true>"
            f"<span class='fill e{_col(r.percent)}'></span>{ticks}</div>")


def _absence_dots(r: status.Row) -> str:
    """One dot per absence the syllabus allows, the estimate used filled
    (redesign 2026-09-25). Only when both are known and the allowance is
    small enough to count at a glance; the words beside it say the same."""
    if r.allowed is None or r.missed is None or not 0 < r.allowed <= 12:
        return ""
    used = min(r.missed, r.allowed)
    return ("<span class=dots aria-hidden=true>" + "<i class=u></i>" * used + "<i></i>" * (r.allowed - used)
            + ("<b>+" + str(r.missed - r.allowed) + "</b>" if r.missed > r.allowed else "") + "</span>")


def _tab_status(view: View) -> str:
    card = view.card
    if card is None:
        return "<section data-page=status><div class=shead><h2>Status</h2></div><p class=note>No data yet.</p></section>"
    scored = sum(1 for r in card.rows if r.counted)
    if card.term_gpa is None:
        head = "<h1>No term GPA yet.</h1>"
        facts = ["No class counts toward it so far: a class counts once it has a Canvas score, "
                 "a grading scale and known credits."]
    else:
        head = f"<h1>The term sits at <b>{_gpa(card.term_gpa)}</b> if it ended today.</h1>"   # the serif, since 2026-09-25
        facts = [f"{scored} of {len(card.rows)} classes count toward it, {card.term_credits:g} credits between them."]
        if card.cumulative_pace is not None:
            facts.append(f"At this pace your cumulative lands at {_gpa(card.cumulative_pace)}")
            if card.max_cumulative is not None:
                facts[-1] += f", and {_gpa(card.max_cumulative)} is the most this term can reach."
            else:
                facts[-1] += "."
    notes = f"<p class=notes>{esc(' '.join(card.notes))}</p>" if card.notes else ""
    rows = "".join(
        f"<div class=srow><div><span class=n>{esc(r.name)}</span> <span class=dim>{esc(r.code)}</span>"
        # Every teacher Canvas lists (a coordinator often comes first), linked when the syllabus gives the address.
        + (f"<span class=prof>" + " · ".join(
            f"<a href='mailto:{esc(email)}' title='{esc(email)}'>{esc(name)}</a>" if email else esc(name)
            for name, email in r.instructors) + "</span>" if r.instructors else "") + "</div>"
        + _grade_cell(r) + _grade_bar(r)
        + f"<div class=w>{esc(r.need)}" + (f" · {esc('; '.join(r.why))}" if r.why else "") + "</div>"
        f"<div class=a><span class='att {r.tone}'>{CHECK_ICON if r.tone == 'clear' else WARN_ICON if r.tone == 'brass' else ''}"
        f"{esc(r.attendance)}</span>{_absence_dots(r)}"
        f"<span class=dim>{esc(r.attendance_detail)}</span></div></div>"
        for r in card.rows)
    return (f"<section class=gpa data-page=status>{head}<p>{esc(' '.join(facts))}</p>{notes}"
            "<div class=grades><div class=ghead><div>Class</div><div class=r>Grade</div><div>Where it stands</div>"
            f"<div>How it is weighed</div><div>Attendance</div></div>{rows}</div></section>")


# The zones Settings offers for the night (decision 2026-09-17): a short
# list a student can read, never a free-text zone that could break the
# enqueue for everyone. '' means the university's.
ZONES = {"America/New_York": "New York", "America/Chicago": "Chicago", "America/Denver": "Denver",
         "America/Phoenix": "Phoenix", "America/Los_Angeles": "Los Angeles", "America/Anchorage": "Anchorage",
         "Pacific/Honolulu": "Honolulu", "Asia/Jerusalem": "Jerusalem", "Europe/London": "London"}
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def zone_words(tz: str) -> str:
    """'America/New_York' -> 'New York' (the same rule as mcp.zone_words; a lazy twin, mcp imports app)."""
    return tz.rsplit("/", 1)[-1].replace("_", " ")


def _run_clock(view: View) -> tuple[int, str]:
    """(hour, zone) of this student's night: their choice, else 02:00 in
    the university's zone."""
    hour = int(view.prefs.get("run_hour", 2) or 0)
    zone = view.prefs.get("run_tz") or view.student.get("timezone") or "America/New_York"
    return hour, zone


def _section(key: str, title: str, body: str, extra: str = "", sub: str = "") -> str:
    """One Settings group (decision 2026-09-29): a heading on a rule, the body under it."""
    # The back link is the phone's way to the category list (iPhone Settings); hidden on a wide screen.
    # A link, not a label for st-home: with a category open the list and its radios are display:none,
    # so only a real link reaches the list again by keyboard (Codex, 2026-09-29).
    return (f"<section data-page=settings class='ph-no-capture{extra}' id={key}><div class=shead>"
            f"<a href='/?tab=settings' class=stback>&lsaquo; Settings</a><h2>{title}</h2>"
            + (f"<span>{sub}</span>" if sub else "") + f"</div>{body}</section>")


def _tab_earn(view: View) -> str:
    """Earn (decision 2026-09-30): the referral link, the reward, the payout
    handle and each friend masked, on a tab of their own instead of under the
    plan in Settings. Empty with billing off, where there is no code to
    share. `setup` and ph-no-capture as the Subscription group has them: the
    copy button's rules, and the payout handle is on the page."""
    v = view.setup
    if v is None or v.plan is None or not (v.referrals or v.creator):     # off, a creator's only (decision 2026-11-21)
        return ""
    return ("<section data-page=earn class='ph-no-capture setup' id=earn><div class=pagehead><h1>Earn</h1></div>"
            + f"<div class=earn>{onboarding.referrals_block(v)}</div></section>")


# What the student asks their agent for the shortcut's token: the page in Claude cannot send the
# site's New token form (audit 2026-10-04), so the agent makes it with studybuddy_write "helper_token".
TOKEN_ASK = "Make me a Send to StudyBuddy token."


def _account_keys(view: View) -> tuple[str, ...]:
    """The accounts on Connections: Google's three for everyone, Careers' own for a student Careers is open to."""
    from studybuddy_server import accounts
    return accounts.SCHOOL + (tuple(k for k in accounts.CAREERS if k not in accounts.SCHOOL)
                              if view.prefs.get("careers_granted") else ())


def _unlinked(view: View) -> int:
    """How many accounts the agent said it cannot use, plus StudyBuddy itself when no agent holds it: the tab's badge."""
    from studybuddy_server import accounts
    said = accounts.rows(view.prefs, _account_keys(view), _agent(view)[0], view.tz)
    return sum(a.tone == "check" for a in said) + (0 if view.student.get("connected") else 1)


def _tab_connections(view: View, csrf: str) -> str:
    """Connections (decision 2026-11-03): every account the student's agent uses, in its own tab, because Settings
    hid them (Ari, 2026-11-03). StudyBuddy first, the one StudyBuddy can see; then each account as the agent last reported it
    (accounts.rows, the Careers tab's rows too); LinkedIn last, for a student Careers is open to. Read from the view
    alone: no query of its own."""
    from studybuddy_server import accounts
    app, label = _agent(view)
    hidden = f"<input type=hidden name=csrf value='{csrf}'>"

    def row(key: str, name: str, tone: str, words: str, body: str) -> str:
        return (f"<li class='conn acct {tone}' id=acct-{key}><h3>{esc(name)} <span class=astate>{esc(words)}</span>"
                f"</h3><div class=body>{body}</div></li>")
    agents = " and ".join(AGENTS.get(a, a.title()) for a in sorted(view.student.get("agents") or ())) or label
    if view.student.get("connected"):
        # In Claude the page is the connector: a Disconnect there would end the page it is pressed on.
        off = ("" if view.in_claude else
               f"<form method=post action='/connector/revoke' class='inline quiet'>{hidden}<input type=hidden name=back value=connections>"
               "<button>Disconnect</button></form>")
        studybuddy = row("studybuddy", "StudyBuddy", "ready", "Connected",
                    f"<p>{esc(agents)} can read your classes and file {_named(view)}'s work here.</p>{off}")
    else:
        studybuddy = row("studybuddy", "StudyBuddy", "check", "Not connected",
                    f"<p>Add StudyBuddy to {esc(label)} so {_named(view)} can do your work.</p>"
                    "<p class=cact><a class=cgo href='/onboarding#step4'>Add StudyBuddy</a></p>")
    rows = [studybuddy] + [row(a.key, a.name, a.tone, a.words, f"<p>{esc(a.use)}</p><p class=dim>{esc(a.stat)}</p>"
                          f"<p class=dim>{esc(a.note)}</p>{a.action}")
                      for a in accounts.rows(view.prefs, _account_keys(view), app, view.tz,
                                                   careers=bool(view.prefs.get("careers_granted")))]
    if view.prefs.get("careers_granted"):
        url, people, at = view.prefs.get("linkedin_url"), view.prefs.get("linkedin_people"), view.prefs.get("linkedin_uploaded")
        export = (f"{people} connection{'' if people == 1 else 's'} uploaded {_campus(at, view.tz):%-d %b}." if at
                  else "No export uploaded yet.")
        rows.append(row("linkedin", "LinkedIn", "ready" if at else "new", "Uploaded" if at else "No export",
            "<p>Who you know at each company, so your agent writes to them first, and your profile link for your "
            "messages.</p>"
            f"<p class=dim>{esc(export)} LinkedIn has no connector: StudyBuddy never opens LinkedIn and keeps no LinkedIn "
            "login. In LinkedIn: Settings, Data privacy, Download your data (the larger archive), then hand "
            "Connections.csv from the zip to your agent.</p>"
            f"<form method=post action='/connections/linkedin' class=settings>{hidden}"
            f"<label>Your profile link <input name=linkedin_url type=url value='{esc(url or '')}' "
            "placeholder='https://www.linkedin.com/in/yourname' maxlength=200 autocomplete=off "
            "pattern='(https?://)?(www\\.)?linkedin\\.com/in/([A-Za-z0-9_\\-]|%[89A-Fa-f][0-9A-Fa-f]){3,100}/?' "
            "title='Your profile link, like https://www.linkedin.com/in/yourname'></label>"
            "<button>Save</button></form>"))
    return (f"<section data-page=connections id=connections class='setup conns'><div class=shead><h2>Connections</h2>"
            f"<span>Each is your own account, connected in your own {esc(label)}. StudyBuddy holds no key to any of them, "
            f"and knows only what {_named(view)} last said it can use.</span></div>"
            f"<ul class=steps>{''.join(rows)}</ul></section>")


def _tab_tips(view: View) -> str:
    """Tips (Ari, 2026-10-12): how to send a lecture's transcript with the Send to StudyBuddy shortcut,
    and how to set the agent to run every night. Read from the view alone: no query of its own."""
    from studybuddy_server import mcp, tools            # mcp imports app; app imports this
    name, app = _named(view), _agent(view)[1]
    copy = lambda words, label: f"<button type=button class=ask data-copies='{esc(words)}'>{label}</button>"  # noqa: E731
    shortcut = (
        "<div class=tip><h2>Turn a lecture into notes</h2>"
        f"<p>Record the class on your iPhone, and Send to StudyBuddy files its transcript; {name} writes the notes "
        "and a quiz on its next run.</p><ol>"
        "<li>On your iPhone, download <a href='/helper/send-to-studybuddy.shortcut'>Send to StudyBuddy</a> and tap "
        "Add Shortcut.</li>"
        f"<li>It asks for a token. {copy(TOKEN_ASK, 'Copy the ask')}, paste it into a {esc(app)} chat, and "
        f"paste the token {name} gives you into the shortcut.</li>"
        "<li>In class, record in Voice Memos. Afterwards open the recording, tap the More button (…), "
        "then Copy Transcript.</li>"
        "<li>Run Send to StudyBuddy and pick the class.</li></ol>"
        f"<p class=dim>No iPhone? Paste the transcript into a {esc(app)} chat and {name} files it as notes.</p></div>")
    hour, zone = int(view.prefs.get("run_hour", 2) or 0), _night_zone(view)
    if _agent(view)[0] == "chatgpt":
        times = mcp.night_times(hour, zone, tools.CHATGPT_NIGHT_RUNS)
        steps = (f"<li>{copy(mcp.schedule_ask(times), 'Copy the ask')}.</li>"
                 "<li>Paste it into a new ChatGPT chat and send it.</li>"
                 "<li>ChatGPT sets up the tasks; they run every night without a press.</li>")
        plan = ""
    else:
        times = mcp.night_times(hour, zone, 1)
        steps = (f"<li>{copy(mcp.schedule_ask(times), 'Copy the ask')}.</li>"
                 "<li>Paste it into a new Claude chat and send it.</li>"
                 "<li>Claude sets up a scheduled task; it runs every night without a press.</li>")
        plan = f"<p class=dim>Claude's free plan has no scheduled tasks: on it, press Run {esc(naming.of(view.prefs))} now on Today instead.</p>"
    working = f"<p>It is working: {name} ran last night.</p>" if _scheduled(view) else ""
    night = (f"<div class=tip><h2>Have {name} work every night</h2>"
             f"<p>A scheduled task runs {name} at {esc(times[0])}, after StudyBuddy has fetched the day from Canvas, "
             f"so the work is ready by morning.</p>{working}<ol>{steps}</ol>{plan}</div>")
    # The bookmark of /open (2026-10-03), once a row in the rail's menu (Ari, 2026-10-12: one place for tips).
    goes = "a new ChatGPT chat that shows your StudyBuddy page" if _agent(view)[0] == "chatgpt" else "your latest StudyBuddy page"
    mark = (f"<div class=tip><h2>Save a shortcut to StudyBuddy</h2><p>One link that always opens {goes}.</p><ol>"
            f"<li>Open <a href='/open' target=_blank rel='noopener noreferrer'>{esc(tools.BASE_URL)}/open</a>.</li>"
            "<li>On a laptop, bookmark it (⌘D). On an iPhone, tap Share, then Add to Home Screen.</li></ol></div>")
    return ("<section data-page=tips class=setup id=tips><div class=pagehead><h1>Tips</h1></div>"
            + shortcut + night + mark + "</section>")


def _subscription(view: View) -> str:
    """The plan, first (decision 2026-09-29): the free week's end or the
    subscription, the Subscribe button, and a line that opens Earn.
    `setup` for the same reason as the connections: the copy button's rules."""
    body = onboarding.plan_block(view.setup) if view.setup is not None else ""
    if not body:
        return ""                    # billing off
    return _section("subscription", "Subscription", f"<div class=conns><div class=opt><div class=body>{body}</div></div></div>",
                    " setup")


def _shortcut(view: View) -> str:
    """Where the bookmark of /open goes (2026-10-03), so a link Claude swapped is seen. Agent path only."""
    from studybuddy_server import tools                  # tools imports this module
    p = view.prefs
    if not p.get("agent_path"):
        return ""
    url, mark = p.get("artifact_url"), f"<a href='/open'>{esc(tools.BASE_URL)}/open</a>"
    if agentpath.app(p.get("agent")) == "chatgpt":
        goes = "opens a new ChatGPT chat that asks for your StudyBuddy page"
    elif not url:
        goes = "opens StudyBuddy's own site until Claude publishes your StudyBuddy page"
    elif url == p.get("artifact_url_confirmed"):
        goes = f"opens your StudyBuddy page in Claude, {esc(url)}"
    else:
        goes = f"will open {esc(url)}, the link Claude saved last, once you open it from the shortcut"
    return (f"<p class='dim agentnote'>Your shortcut, {mark}, {goes}. Bookmark it, or on iPhone add it to "
            "your Home Screen.</p>")


def _agent_scope_items(v) -> list[str]:
    """One form per connected agent: what it may do (scopes.py), as a row
    of toggles the student sets. Enforcement is the server's — this form
    is only where the student's word is recorded. A pair with no record
    shows the default (read and events) ticked, which is what it holds.
    Several grants can share one client (a reconnect leaves a second
    family); the scopes are the pair's, so one form per client."""
    seen: dict[str, dict] = {}
    for g in v.grants or []:
        cid = g.get("client_id")
        if cid and cid not in seen:
            seen[cid] = g
    out = []
    for cid, g in seen.items():
        held = set(g["scopes"]) if g.get("scopes") is not None else set(scopes.DEFAULT)
        boxes = "".join(
            f"<label><input type=checkbox name=scope value='{name}'{' checked' if name in held else ''}> "
            f"<b>{esc(label)}</b> — {esc(what)}</label>"
            for name, (label, what) in scopes.LABELS.items())
        out.append(
            f"<li class=conn><h3>{esc((g.get('client_name') or '').strip() or 'Your agent')} — what it may do</h3>"
            f"<div class=body><form method=post action='/settings/scopes'>{v.hidden}"
            f"<input type=hidden name=client_id value='{esc(cid)}'>"
            f"<fieldset class=access>{boxes}</fieldset><button>Save</button></form>"
            "<p class='dim agentnote'>StudyBuddy refuses anything outside this list, whatever the agent is "
            "told to do. Disconnect, in the agent's row above, is the wider cut; this list is the finer one.</p>"
            "</div></li>")
    return out


def _connections(view: View, pick: str) -> str:
    """AI & connectors: which agent, then Canvas, the calendar feed, the
    agent, Google and recordings (Ari, 2026-09-19: "it should be integrated
    into the settings page").

    Every row is the setup page's own block, rendered by the same function
    (onboarding.*_block), so the two surfaces cannot drift into saying
    different things about one connection. The wizard numbers them and marks
    them done; here they are plain rows, because a student reading Settings
    has finished setup and a checklist would be noise.

    Each form carries back=settings and so returns here rather than throwing
    the student onto the wizard; it rides on Setup.hidden, which every block
    already interpolates, so no block needed changing to gain it.
    """
    agent = (f"<div class=settings><label>Your agent <select name=agent form=prefs>{pick}</select></label>"
             "<p class='dim agentnote'>Claude and ChatGPT open with your question typed in.</p>"
             # Its name (decision 2026-10-01): what StudyBuddy's pages say, and what whoami hands the agent.
             # Empty until the student names it, so a Save of anything else never stores the default as their choice.
             f"<label>Its name <input name=agent_name form=prefs value='{esc(view.prefs.get('agent_name') or '')}' "
             f"placeholder={naming.DEFAULT} maxlength={naming.LONGEST} autocomplete=off></label>"
             f"<p class='dim agentnote'>What StudyBuddy calls your agent, and what it signs its work with. Leave it empty for {naming.DEFAULT}.</p>"
             # The goal (decision 2026-10-04): the student's, improve until they pick another.
             + "<label>Your goal <select name=goal form=prefs>" + "".join(
                 f"<option value={g}{' selected' if g == (view.prefs.get('goal') or 'improve') else ''}>{label}</option>"
                 for g, label in GOALS.items()) + "</select></label>"
             f"<p class='dim agentnote'>What {esc(view.prefs.get('agent_name') or naming.DEFAULT)} works toward each night. "
             "Understand takes more of your time, for a deeper grasp of each chapter.</p>"
             + _instagram_field("form=prefs ", view.prefs.get("instagram")) +
             "<button form=prefs name=s value=connectors>Save</button></div>" + _shortcut(view))
    v = view.setup
    rows = []
    if v is not None:
        for state, title, body in (onboarding.canvas_block(v, run=False), onboarding.feed_block(v),
                                   onboarding.agent_block(v)):
            if state == "todo":
                continue                 # nothing to manage yet; the wizard asks for it
            rows.append(f"<li class=conn><h3>{esc(title)}</h3><div class=body>{body}</div></li>")
        rows.extend(_agent_scope_items(v))
        # No Recordings in Claude (audit 2026-10-04): its New token is a form the page cannot send,
        # and a transcript shared in the chat is filed as notes.
        for body in (onboarding.classes_block(v), onboarding.hidden_block(v), onboarding.google_block(v),
                     "" if view.in_claude else onboarding.recordings_block(v),
                     "" if view.in_claude else onboarding.extension_block(v)):
            if body:
                # The option bodies close their own wrapper and open .act; the
                # setup page's <li class=opt> shape is what they expect, so it is
                # what they get here too.
                rows.append(f"<li class=opt><div class=body>{body}</div></li>")
    # `setup` on the section, not as decoration: every rule for these blocks
    # in studybuddy.css is scoped `.setup <thing>`, so being inside a .setup is
    # what makes the copy buttons, the class list, the numbered how-tos and
    # the disclosure triangles look the way they do on the wizard. Without it
    # the rows came out as raw browser bullets.
    # The accounts the agent uses have their own tab (decision 2026-11-03): a student looking here is sent there.
    there = ("<p class='dim agentnote'>Gmail, Google Drive and your other accounts are on "
             "<label class=golab for=pg-connections>Connections</label>.</p>")
    return _section("connectors", "AI &amp; connectors", there + agent + f"<ul class=steps>{''.join(rows)}</ul>",
                    " setup conns")


def _tab_settings(view: View, csrf: str) -> str:
    """Six groups, the plan first and deleting last (decision 2026-09-29).
    The preferences are one form (#prefs) whose fields sit in three groups,
    each with its own Save: every Save sends every field, so saving one group
    never resets another's."""
    p = view.prefs
    job = view.run_now
    hour, zone = _run_clock(view)
    days = str(p.get("run_days") or "1111111")
    if job is None:
        ran, press = "", "<button>Refresh from Canvas</button>"
    else:
        press = "<button disabled>Refresh from Canvas</button>"
        at = job["updated_at"].astimezone(ZoneInfo(zone)) if job.get("updated_at") else None
        when = f" at {at:%H:%M}" if at else ""
        ran = {"queued": "Queued: it starts within a minute and takes a few.",
               "running": "Going now: Canvas, deadlines and the calendar.",
               "failed": f"Today's refresh failed{when}. If tonight's fails too, reconnect Canvas on the setup page."
               }.get(job["status"], f"Refreshed today{when}.")
        ran = f"<p class=dim>{esc(ran)} One extra refresh a day: the next is tonight at {hour:02d}:00.</p>"
    uni = zone_words(view.student.get("timezone") or "America/New_York")
    zones = f"<option value=''{'' if p.get('run_tz') else ' selected'}>University's ({esc(uni)})</option>" + "".join(
        f"<option value='{z}'{' selected' if p.get('run_tz') == z else ''}>{n}</option>" for z, n in ZONES.items())
    hours = "".join(f"<option value='{h}'{' selected' if h == hour else ''}>{h:02d}:00</option>" for h in range(24))
    checks = "".join(f"<label><input type=checkbox name=day{i} value=1 form=prefs{' checked' if days[i] == '1' else ''}> {d}</label>"
                     for i, d in enumerate(DAYS))
    nights = ("<p class='dim agentnote'>StudyBuddy will not run: no night is chosen.</p>" if days == "0000000" else "")

    def opt(name, value, label):
        return f"<option value='{value}'{' selected' if p.get(name) == value else ''}>{label}</option>"
    def save(group: str) -> str:
        # The button's own name and value ride with the form: the redirect opens the tab it was pressed on.
        return f"<button form=prefs name=s value={group}>Save</button>"
    prefs = (f"<form id=prefs method=post action='/settings' class=settings hidden><input type=hidden name=csrf value='{csrf}'>"
             "<input type=hidden name=nights value=1></form>")
    schedule = (f"<div class=settings>"
                f"<label>Time zone <select name=run_tz form=prefs>{zones}</select></label>"
                f"<label>StudyBuddy reads Canvas at <select name=run_hour form=prefs>{hours}</select></label>"
                f"<div class=days><span>Nights</span><span>{checks}</span></div>{nights}"
                f"<label>Study time <select name=study_window form=prefs>{opt('study_window','morning','Morning')}"
                f"{opt('study_window','afternoon','Afternoon')}{opt('study_window','evening','Evening')}</select></label>"
                f"<label class=switch>Study on Shabbat <input type=checkbox role=switch name=study_on_shabbat value=1 "
                f"form=prefs{' checked' if p.get('study_on_shabbat') else ''}></label>{save('schedule')}</div>"
                f"<form method=post action='/onboarding/run' class=inline><input type=hidden name=csrf value='{csrf}'>"
                f"<input type=hidden name=back value=dashboard>{press}</form>{ran}"
                f"<p class=dim>StudyBuddy reads Canvas at {hour:02d}:00 {esc(zone_words(zone))} time on the nights you chose; "
                f"{_named(view)} drafts after. Refresh reads Canvas once more today.</p>")
    # The theme as a segmented control of three radios, as Claude's settings draw it (Ari, 2026-09-29).
    icons = {"system": "<rect x='3' y='4' width='18' height='12' rx='2'/><path d='M8 20h8M12 16v4'/>",
             "light": "<circle cx='12' cy='12' r='4'/><path d='M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4"
                      "M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4'/>",
             "dark": "<path d='M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z'/>"}
    chosen = p.get("theme", "system")
    seg = "".join(f"<label title={name}><input type=radio name=theme value={v} form=prefs"
                  f"{' checked' if chosen == v else ''} aria-label={name}><svg viewBox='0 0 24 24' fill=none "
                  f"stroke=currentColor stroke-width=1.7 aria-hidden=true>{icons[v]}</svg></label>"
                  for v, name in (("system", "System"), ("light", "Light"), ("dark", "Dark")))
    look = (f"<div class=settings><div class=segrow><span>Theme</span>"
            f"<span class=seg role=radiogroup aria-label=Theme>{seg}</span></div>"
            f"<label>Text size <input type=range name=text_size min=-3 max=3 form=prefs value='{int(p.get('text_size', 0))}'>"
            f"</label>{save('appearance')}</div>")
    drive = "".join(f"<p>Everything StudyBuddy writes is in {a}.</p>" for a in _drive_link(view.drive_folders.get("root"),
                                                                                     "your Drive's StudyBuddy folder"))
    # Two presses, no typed email (Ari, 2026-09-29): the first opens the warning,
    # only the second posts, and the server takes nothing but confirm=yes.
    no = view.student.get("member_no")
    # The total shows here only, never on the card (plan 2026-10-03).
    member = (f"<p class=account>Member #{int(no)} · {int(view.student.get('members') or no)} members so far. "
              "<a href='/member/card'>Your card</a></p>" if no else "")
    # In Claude the zip opens on StudyBuddy's site, and Replay setup would only open Today (audit 2026-10-04).
    site = " It opens on StudyBuddy's site, signed in." if view.in_claude else ""
    account = (member + drive + f"<p class=account><a href='/settings/export'>Download everything StudyBuddy holds on you</a> as a zip.{site}</p>"
               f"<form method=post action='/settings/forget-chats' class='inline quiet account'>"
               f"<input type=hidden name=csrf value='{csrf}'>Your chats in the Ask window are kept 30 days. "
               "<button>Forget my chats</button></form>"
               # What the student's agents remember (decisions 2026-10-26): its own page, to change or delete a line.
               + f"<p class=account><a href='/memory'>What your agents remember</a>: what they saved about you, to "
               f"change or delete.{site}</p>"
               + ("" if view.in_claude else "<p class=account><a href='/onboarding?replay=1'>Replay setup</a>: every step again, as it stands.</p>")
               + f"<form method=post action='/auth/signout' class=inline><input type=hidden name=csrf value='{csrf}'>"
               "<button>Sign out</button></form>"
               "<details class=delacct><summary class=btn>Delete my account</summary>"
               "<p>This is permanent: every grant to StudyBuddy is revoked, the Canvas token destroyed, and your coursework, "
               "grades and preferences removed. Course data stays pooled.</p>"
               f"<form method=post action='/settings/delete' class=inline><input type=hidden name=csrf value='{csrf}'>"
               "<input type=hidden name=confirm value=yes><button>Yes, delete my account</button></form> "
               "<a href='/?tab=settings&amp;s=account'>Cancel</a></details>")
    # Claude first: with no saved pick the browser sends the first option, and the column defaults to claude.
    agents = opt("agent", "claude", "Claude") + opt("agent", "chatgpt", "ChatGPT") + opt("agent", "muse", "Muse")
    groups = [("subscription", "Subscription", _subscription(view)),
              ("connectors", "AI &amp; connectors", _connections(view, agents)),
              ("schedule", "Schedule", _section("schedule", "Schedule", schedule)),
              ("syllabi", "Classes", _section("syllabi", "Classes", _syllabus(view, csrf),
                                              sub="syllabi, as read by StudyBuddy")),
              ("appearance", "Appearance &amp; display", _section("appearance", "Appearance &amp; display", look)),
              ("account", "Account", _section("account", "Account", account))]
    groups = [g for g in groups if g[2]]           # no Subscription with billing off
    # One category at a time, System Settings' way (Ari, 2026-09-29): the list on the
    # left, the category on the right; on a phone the list first, then the category
    # with a back link. Radios the stylesheet reads with :has(), as the dashboard's own
    # pages are, so switching costs no request and needs no script. st-home is "none
    # picked": the list on a phone, the first category on a wide screen. ?s= opens one.
    shown = view.settings_tab if view.settings_tab in {k for k, _, _ in groups} else "home"
    # st-home has no label to show, so it is no tab stop: Tab lands on the first category.
    bar = (f"<input type=radio name=st id=st-home class=stin tabindex=-1{' checked' if shown == 'home' else ''}>"
           + "".join(f"<input type=radio name=st id=st-{k} class=stin{' checked' if k == shown else ''}>"
                     f"<label for=st-{k}>{SETTINGS_ICONS[k]}<span>{label}</span></label>" for k, label, _ in groups))
    return (prefs + f"<section data-page=settings class='ph-no-capture stabs' aria-label='Settings categories'>"
            f"<h2 class=sttitle>Settings</h2><div class=stabbar>{bar}</div></section>"
            + "".join(body for _, _, body in groups))


def _upload_form(view: View, code: str, csrf: str) -> str:
    """Give a course a syllabus it never posted (2026-09-15). The material
    reaches the next run, which is queued on the spot, so the page says what
    is happening rather than going quiet."""
    if code in view.uploaded:
        return ("<p class=dim>Reading your syllabus. It appears here when the run finishes, "
                "in a few minutes.</p>")
    upload = (f"<form method=post action='/settings/syllabus' enctype=multipart/form-data class=upl>"
              f"<input type=hidden name=csrf value='{csrf}'><input type=hidden name=code value='{esc(code)}'>"
              "<input type=file name=file accept='.pdf,.docx,.txt,.md' aria-label='Syllabus file' required>"
              "<button>Upload the syllabus</button></form>")
    # The way out for a class that publishes none, so Today stops naming it.
    course = next((c for c in view.courses if bare_code(c["code"] or "").upper() == code), {})
    if course.get("no_syllabus"):
        way_out = (f"<form method=post action='/settings/no-syllabus' class='inline quiet'>"
                   f"<input type=hidden name=csrf value='{csrf}'><input type=hidden name=code value='{esc(code)}'>"
                   "<input type=hidden name=undo value=1><span class=dim>You said this class has no syllabus.</span> "
                   "<button>Undo</button></form>")
    else:
        way_out = (f"<form method=post action='/settings/no-syllabus' class='inline quiet'>"
                   f"<input type=hidden name=csrf value='{csrf}'><input type=hidden name=code value='{esc(code)}'>"
                   "<button>This class has no syllabus</button></form>")
    return upload + way_out


def _line_icon(body: str) -> str:
    """The Upload page's own marks: a file's kind, the drop arrow, the x. Lighter than a state's."""
    return ("<svg viewBox='0 0 24 24' fill=none stroke=currentColor stroke-width=1.7 "
            "stroke-linecap=round stroke-linejoin=round aria-hidden=true>" + body + "</svg>")


UP_ICON = _line_icon("<path d='M12 15V4.5'/><path d='m7.5 9 4.5-4.5L16.5 9'/>"
                      "<path d='M4.5 15v3.5A1.5 1.5 0 0 0 6 20h12a1.5 1.5 0 0 0 1.5-1.5V15'/>")
CROSS_ICON = _line_icon("<path d='M6 6l12 12M18 6 6 18'/>")
NO_ICON = _line_icon("<circle cx='12' cy='12' r='8.5'/><path d='M8.5 8.5l7 7'/>")
KIND_ICONS = {"lecture": _line_icon("<rect x='9' y='3.5' width='6' height='11' rx='3'/>"
                                     "<path d='M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5'/>"),
              "syllabus": _line_icon("<path d='M6 3h9l4 4v14H6z'/><path d='M14 3v5h5'/>"),
              "material": _line_icon("<rect x='3.5' y='5' width='17' height='11.5' rx='1.5'/><path d='M12 16.5V20M8.5 20h7'/>"),
              "assignment": _line_icon("<path d='M6 3h9l4 4v14H6z'/><path d='M9.5 13.5l2 2 3.5-4'/>"),
              "starter": _line_icon("<path d='M8.5 8 4.5 12l4 4M15.5 8l4 4-4 4'/>")}
UPLOADED = {
    "moved": "Moved. Its notes are written again on {agent}'s next run.",
    "removed": "Removed, with what was written from it. A Google Doc already made stays in your Drive.",
    "same": "Nothing changed.",
    "big": "That was more than StudyBuddy takes at once: 25 MB of files, and a paste no longer than one lecture.",
    "busy": "Another large upload is being read. Try again in a moment.",
    "0": "Nothing was filed. Each file says why.",
}


def _upload_class(name: str, codes: list[str], names: dict[str, str], tint: dict[str, str], picked: str) -> str:
    """The class control: every class an option carrying its tint, so the
    stylesheet colours the dot for whichever is picked; none picked is the
    brass "Which class?"."""
    options = f"<option value=''{'' if picked in codes else ' selected'}>Which class?</option>" + "".join(
        f"<option value='{esc(code)}' class='{tint.get(code, '')}'{' selected' if code == picked else ''}>"
        f"{esc(names.get(code, code))}</option>" for code in codes)
    return f"<span class='chip upcls'><select name={name} aria-label=Class required>{options}</select></span>"


def _tab_upload(view: View, now: datetime, names: dict[str, str], csrf: str) -> str:
    """The Upload page (decision 2026-09-30): one sheet to drop files on or
    paste a transcript into; then StudyBuddy's guess of each file's kind, class
    and day for the student to check, and nothing filed before that; then
    everything uploaded so far with what became of it, each lecture with a
    Change that moves or removes it. It works with script off: two form
    posts, the controls native, the filters radios."""
    hidden = f"<input type=hidden name=csrf value='{esc(csrf)}'>"
    codes = sorted({bare_code(c["code"] or "").upper() for c in view.courses if c.get("code")})
    tint = {k.upper(): v for k, v in _tints(view).items()}
    slot = _slots(view)
    today = now.date()

    def code_of(row: dict) -> str:
        return bare_code(row["code"] or "").upper()
    held = [r for r in view.uploads if r["state"] in ("pending", "refused")]
    filed = [r for r in view.uploads if r["state"] == "filed"]
    # ?up= is the student's to type: a count is a few plain digits, anything else a known key or nothing.
    count = view.upload_said if re.fullmatch(r"[1-9][0-9]{0,2}", view.upload_said, re.ASCII) else ""
    said = UPLOADED.get(view.upload_said, "").format(agent=naming.of(view.prefs)) or upload.REFUSED.get(view.upload_said) or (
        f"Filed {count}. Each one says below what happens next." if count else "")
    news = (f"<p class='upsaid{' ok' if count else ''}' role=status>"
            f"{CHECK_ICON if count else ''}<span>{esc(said)}</span></p>") if said else ""
    # Enter in a field presses a form's first submit button. That must be the
    # one that files or saves, never an x or Remove (review, 2026-09-30).
    enter = "<button class=updef tabindex=-1 aria-hidden=true></button>"
    drop = (f"<form class=upform method=post action='/upload' enctype=multipart/form-data>{hidden}<div class=uptwo>"
            f"<div class=updrop><span class=upico>{UP_ICON}</span>"
            "<h2><span class=wide>Drop files here</span><span class=narrow>Add files</span></h2>"
            "<p>Lecture transcripts, syllabi, slides, readings and assignments, with any starter code. PDF, Word, PowerPoint, "
            "Excel, text, Zoom captions, or a zip of code.</p>"
            "<div class=upbtns><input type=file id=upfile name=file multiple "
            "accept='.pdf,.docx,.pptx,.xlsx,.txt,.md,.vtt,.srt,.zip,.py,.java,.c,.cpp,.js,.ts' aria-label='Files to upload'>"
            "<label class='upbtn pri uppick' for=upfile>Choose files</label>"
            "<button class='upbtn pri upsend'>Upload</button></div></div>"
            "<div class=uppaste><label for=uptext>Or paste a transcript</label>"
            "<textarea id=uptext name=text rows=4 aria-describedby=uphelp></textarea>"
            "<div class=upbtns><span class=uphelp id=uphelp>Copied from Voice Memos, Zoom or Otter.</span>"
            "<button class=upbtn>Continue</button></div></div></div></form>")
    if not codes:
        sheet = "<p class=upnone>Your classes appear here once Canvas has been read. Then you can upload.</p>"
    elif held:
        rows = []
        for r in reversed(held):                                  # in the order they were added
            name = esc(r["filename"])
            out = (f"<button class=upx name=drop value='{r['id']}' formnovalidate "
                   f"aria-label='Leave {name} out'>{CROSS_ICON}</button>")
            if r["state"] == "refused":
                rows.append(f"<li class='uprow no'><span class=kico>{NO_ICON}</span><span class=upname><b>{name}</b></span>"
                            f"<span class=upguess>{esc(r['why'])}</span>{out}</li>")
                continue
            code, day = code_of(r), r["day"] or today
            kinds = "".join(f"<option value={k}{' selected' if k == r['kind'] else ''}>{label}</option>"
                            for k, label in upload.KINDS.items())
            due = r["kind"] == "assignment"
            words = " · ".join(x for x in (upload.SHORT[r["kind"]], names.get(code, "") if code in codes else "Which class?",
                                           f"{day.day} {day:%b}" if r["kind"] == "lecture" else
                                           (f"Due {day.day} {day:%b}" if r["day"] else "Due when?") if due else "") if x)
            rows.append(
                f"<li class='uprow{' bad' if r['why'] in upload.REFUSED.values() else ''}'>"
                f"<span class=kico>{KIND_ICONS[r['kind']]}</span>"
                f"<span class=upname><b>{name}</b><span>{esc(r['why'])}</span></span>"
                f"<input type=checkbox class=upmore id=um-{r['id']}{'' if code in codes else ' checked'} "
                f"aria-label='Change the guess for {name}'>"
                f"<label class=upsum for=um-{r['id']}><span>{esc(words)}</span></label>"
                f"<span class=upguess><span class=chip><select name=kind-{r['id']} aria-label=Kind>{kinds}</select></span>"
                + _upload_class(f"course-{r['id']}", codes, names, tint, code)
                # An assignment's date is when it is due: never today by default, so the student picks it.
                + ("" if r["kind"] == "starter" else       # starter code goes by its assignment's date
                   f"<span class='chip upwhen'><input type=date name=day-{r['id']} "
                   f"value='{'' if due and not r['day'] else f'{day:%Y-%m-%d}'}' aria-label=Date></span>")
                + f"</span>{out}</li>")
        ready = sum(1 for r in held if r["state"] == "pending")
        if ready:
            sheet = (f"<form class=upcheck method=post action='/upload/file'>{hidden}{enter}<h2>Is this right?</h2>"
                     "<p class=dim>StudyBuddy's guess for each file. Change anything that is off, then file them.</p>"
                     f"<ul class=uprows>{''.join(rows)}</ul><div class=upfoot>"
                     f"<p>Notes, quizzes and drafts come after {_named(view)}'s next run.</p>"
                     f"<button class='upbtn pri'>File {ready}</button></div></form>"
                     f"<details class=upadd><summary>Add more</summary>{drop}</details>")
        else:
            # Only what StudyBuddy would not take is left: each says why once, above the way in.
            sheet = (f"<form class='upcheck upleft' method=post action='/upload/file'>{hidden}{enter}"
                     f"<ul class=uprows>{''.join(rows)}</ul></form>{drop}")
    else:
        sheet = drop
    # Uploaded: the Inbox's dense list, one line each.
    groups: dict[str, list[str]] = {}
    for r in filed:
        code, at = code_of(r), _campus(r["created_at"], view.tz)
        when = f"{at:%-I:%M} {at:%p}".lower() if at.date() >= today else f"{at.day} {at:%b}"
        who = (f"<span class=who><b>{upload.SHORT[r['kind']]}</b>"
               f"<span class='cname {tint.get(code, '')}'>{esc(names.get(code, code))}</span></span>")
        if r["kind"] in ("lecture", "material"):
            # A lecture has a class and a day; a deck or a reading has a class and no day.
            lecture = r["kind"] == "lecture"
            title = f"Lecture of {r['day'].day} {r['day']:%b}" if lecture else upload.title(r["filename"])
            state = (f"<label class='st ok golab' for=pg-classes data-rail='clf-lectures cl-{slot.get(code, 'all')}'>"
                     f"{CHECK_ICON}Notes and quiz ready</label>" if r["note"] else
                     f"<span class=st>{CLOCK_ICON}Waiting for {_named(view)}'s next run</span>")
            edit = (f"<input type=checkbox class=upin id=uc-{r['id']} aria-label='Change {esc(title)}'>"
                    f"<span class=where><label class=upchg for=uc-{r['id']}>Change</label></span>"
                    f"<form class=upedit method=post action='/upload/change'>{hidden}"
                    f"<input type=hidden name=id value='{r['id']}'><input type=hidden name=src value={r['src']}>{enter}"
                    + _upload_class("course", codes, names, tint, code)
                    + (f"<span class=chip><input type=date name=day value='{r['day']:%Y-%m-%d}' aria-label=Date required></span>"
                       if lecture else "")
                    + "<span class=upnote>Moving it writes its notes again on the next run.</span>"
                    "<details class=uprm><summary>Remove</summary><span>This deletes the upload and the notes "
                    "written from it. A Google Doc already made stays in your Drive.</span><button class=upbtn name=remove value=1 formnovalidate>Remove it</button></details>"
                    "<button class='upbtn pri'>Save</button></form>")
        elif r["kind"] == "assignment":
            # Its date is the due date; what became of it is the draft, read in StudyBuddy; Change only removes.
            title = upload.title(r["filename"])
            state = (f"<a class='st ok' href='/work/{r['note']}'>{CHECK_ICON}Draft ready</a>" if r["note"] else
                     f"<span class=st>{CLOCK_ICON}Due {r['day'].day} {r['day']:%b}. Waiting for {_named(view)}'s next run</span>")
            edit = (f"<input type=checkbox class=upin id=uc-{r['id']} aria-label='Change {esc(title)}'>"
                    f"<span class=where><label class=upchg for=uc-{r['id']}>Change</label></span>"
                    f"<form class=upedit method=post action='/upload/change'>{hidden}"
                    f"<input type=hidden name=id value='{r['id']}'><input type=hidden name=src value={r['src']}>"
                    "<details class=uprm><summary>Remove</summary><span>This takes it off your agent's list. A draft "
                    "already written stays in StudyBuddy.</span><button class=upbtn name=remove value=1 formnovalidate>Remove it</button>"
                    "</details></form>")
        else:
            title = r["filename"]
            read = any(c.get("extract") for c in view.courses if bare_code(c["code"] or "").upper() == code)
            state = (f"<span class='st ok'>{CHECK_ICON}Read. Meeting times are in Settings</span>" if read
                     else f"<span class=st>{CLOCK_ICON}Reading it now, a few minutes</span>")
            edit = "<span class=where></span>"
        row = (f"<div class=upitem data-k={r['kind']}><span class=kico>{KIND_ICONS[r['kind']]}</span>{who}"
               f"<span class=what><b>{esc(title)}</b>{state}</span><time>{esc(when)}</time>{edit}</div>")
        groups.setdefault("Today" if at.date() >= today else "Earlier", []).append(row)
    counts = {"all": len(filed), **{k: sum(1 for r in filed if r["kind"] == k)
                                    for k in ("lecture", "syllabus", "material", "assignment")}}
    radios = "".join(f"<input type=radio name=upf id=upf-{k} class=ibfin{' checked' if k == 'all' else ''}>" for k in counts)
    tabs = "".join(f"<label for=upf-{k}>{label} <b>{counts[k]}</b></label>"
                   for k, label in (("all", "All"), ("lecture", "Lectures"), ("syllabus", "Syllabi"), ("material", "Slides"),
                                    ("assignment", "Assignments")))
    body = "".join(f"<div class=upday><h3>{g}</h3>{''.join(rows)}</div>" for g, rows in groups.items()) or (
        "<p class=upempty>Nothing uploaded yet. What you file shows up here, with what became of it.</p>")
    return ("<section data-page=upload class=ph-no-capture id=upload><div class=pagehead><h1>Upload</h1>"
            "<p class=hi>Give StudyBuddy a lecture's transcript, a syllabus, slides, a reading or an assignment. It works out the class, "
            f"you check it, and {_named(view)} writes the notes or the draft.</p></div>"
            f"<div class=upsheet>{news}{sheet}</div>"
            f"<div class=uplist>{radios}<div class=shead><h2>Uploaded</h2><span>{len(filed)}</span>"
            f"<div class='ibf upf' role=group aria-label=Show>{tabs}</div></div><div class=upbody>{body}</div></div></section>")


def _syllabus(view: View, csrf: str = "") -> str:
    """What the syllabus reader found, per class: meeting times. Reference, so it lives under Settings; the extraction's
    own flags stay in the data, not on the page."""
    rows = []
    for c in view.courses:
        x = c.get("extract") or {}
        meetings = ", ".join(f"{'/'.join(m.get('days', []))} {m.get('start') or '?'}–{m.get('end') or '?'}"
                             + (f" {m['room']}" if m.get("room") else "") for m in x.get("meeting_times", []))
        # A syllabus StudyBuddy has found and nobody has read waits for the student's own agent (decision 2026-10-02).
        waiting = not x and c.get("syllabus_waiting")
        status = "" if x else (
            f"<span class=dim>{_named(view)} reads the syllabus on its next run</span>" if waiting else
            "<span class=dim>no readable syllabus, upload one</span>")
        rows.append(f"<article class=course><h3>{esc(display_name(c['name'], c['code'] or ''))}"
                    f"<span class=code>{esc(c['code'])}</span></h3><div>"
                    f"<p>{esc(meetings) or '<span class=dim>no meeting times</span>'}</p>"
                    + (f"<p>{status}</p>" if status else "")
                    # Whose reading this is (decision 2026-10-02): the student's own agent's, and how to undo it.
                    + (f"<p class=dim>{_named(view)} read it for you on {_campus(c['read_at'], view.tz):%-d %B}. If it looks wrong, "
                       f"ask {_named(view)} to put the last reading back.</p>" if c.get("own_reading") and c.get("read_at") else "")
                    + ("" if x or waiting else _upload_form(view, bare_code(c["code"] or "").upper(), csrf))
                    + "</div></article>")
    return "".join(rows) or "<p class=dim>Your classes appear here once Canvas has been read.</p>"


def _replay(view: View) -> str:
    """The recorder's two tags, on the dashboard alone and only when it is
    switched on; the student is their id, never their email."""
    if not view.replay:
        return ""
    key, host = view.replay
    return (f"<script defer src='{assets.url('posthog.js')}'></script>"
            f"<script defer src='{assets.url('replay.js')}' data-key='{esc(key)}' data-host='{esc(host)}' "
            f"data-id='{esc(str(view.student['id']))}'></script>")


def _say_button() -> str:
    """The rail's Feedback button, above Settings (Ari, 2026-09-28: the
    footer line was too small to find); on a phone, in the three-line menu."""
    return f"<label class='pgbtn saybtn' for=say>{SAY_ICON}<span>Feedback</span></label>"


def _say_toggle(view: View) -> str:
    return f"<input type=checkbox id=say class='sayin openin'{' checked' if view.said else ''}>"


def _say(view: View, tab: str, csrf: str) -> str:
    """The student's word to Ari (pulse.py): a box beside the rail, like the
    ask box, closed until the Feedback button opens it; a plain form post,
    and the box open on the page that follows, thanking once. A checkbox
    holds it open, so it works without the script; it sits before the rail
    with the page radios (_say_toggle), so the button can show its focus."""
    if view.said:
        body = "<p>Thanks, that reached Ari.</p>"
    else:
        body = ("<form method=post action='/feedback'>"
                f"<input type=hidden name=csrf value='{csrf}'><input type=hidden name=tab value='{tab}'>"
                "<span class=saypick><label><input type=radio name=verdict value=good> Works well</label>"
                "<label><input type=radio name=verdict value=better> Could be better</label></span>"
                "<textarea name=body rows=5 maxlength=2000 aria-label='What happened, or what you expected'"
                " placeholder='What happened, or what you expected. Ari reads every one.'></textarea>"
                "<small>It goes to Ari's issue tracker, Plane, under your StudyBuddy number, never your name or email.</small>"
                "<button>Send</button></form>")
    return (f"<section class='askbox saybox' aria-label=Feedback><p class=sayhead>Something off? Tell me.</p>{body}</section>")

def render(view: View, now: datetime, tab: str, csrf: str, cl: str = "", only_today: bool = False) -> str:
    """`only_today` draws Today's body alone, for studybuddy_read's dashboard (plan 2026-10-02)."""
    folder = DEEP.get(tab, "assignments")
    earn = _tab_earn(view)
    # No Earn with billing off; no Upload in the student's own Claude or ChatGPT, where a file goes into a chat (2026-10-04).
    tabs = tuple(t for t in TABS if (t != "earn" or earn) and not (t == "upload" and view.in_claude))
    tab = "classes" if tab in DEEP else tab if tab in tabs else "now"
    names = _course_names(view)
    today = now.date()
    # Every tab in the one document, switched in the browser by a radio
    # button the stylesheet reads, the local build's way: a click costs
    # nothing, and ?tab= still deep-links (Ari, 2026-09-13: the latency).
    notices = _notices(view, today, names)
    body = "".join(f() for f in (
        lambda: _tab_now(view, now, names, csrf),
        lambda: _tab_classes(view, today, names, folder),
        lambda: _tab_inbox(view, notices, csrf, names, now),
        lambda: "" if view.in_claude else _tab_upload(view, now, names, csrf),
        lambda: _tab_connections(view, csrf),
        lambda: earn,
        lambda: "" if "status" in SHELVED else _tab_status(view),
        lambda: _tab_tips(view),
        lambda: _tab_settings(view, csrf),
    )[:1 if only_today else None])
    theme = view.prefs.get("theme", "system")
    size = max(-3, min(3, int(view.prefs.get("text_size", 0))))
    labels = {"now": "Today", "inbox": "Inbox", "upload": "Upload", "connections": "Connections", "earn": "Earn", "status": "Status",
              "tips": "Tips", "settings": "Settings"}
    pages = "".join(f"<input type=radio name=pg id=pg-{t} class=pgin{' checked' if t == tab else ''}>" for t in tabs)
    # The class page's tab and class radios sit with the page radios, before
    # the nav, so the nav can mark the class picked (decision 2026-09-29).
    slot = _slots(view)
    pages += "".join(f"<input type=radio name=clf id=clf-{f} class=foldin{' checked' if f == folder else ''}>" for f, _ in FOLDERS)
    # Assignments is the only list across every class (Ari, 2026-09-29); a
    # link to another tab with no class named opens the first class.
    ks = sorted(set(slot.values()))
    # `cl` names the class in the address (the way back from the flashcards, 2026-09-30).
    start = slot.get(bare_code(cl).upper()) or (ks[0] if folder != "assignments" and ks else "all")
    pages += (f"<input type=radio name=cl id=cl-all class=railin{' checked' if start == 'all' else ''}>"
              # data-code lets StudyBuddy for Mac pick a class in place from its own link (?tab=due&cl=CODE).
              + "".join(f"<input type=radio name=cl id=cl-{k} class=railin{' checked' if k == start else ''} data-code='{esc(code)}'>"
                        for k, code in sorted({k: code for code, k in slot.items()}.items()))
              + "<input type=checkbox id=cl-sort class=sortin>")
    unread = _inbox_count(view, notices)
    unlinked = _unlinked(view)

    def btn(t: str) -> str:
        # The Inbox carries its count: every line there not yet Done (decision 2026-09-30, one Inbox).
        badge = f"<b class=badge aria-label='{unread} to read'>{unread}</b>" if t == "inbox" and unread else ""
        # Connections carries what the agent said it cannot use (decision 2026-11-03).
        if t == "connections" and unlinked:
            badge = f"<b class=badge aria-label='{unlinked} not connected'>{unlinked}</b>"
        return (f"<label class=pgbtn for=pg-{t}{' aria-current=page' if t == tab else ''}>"
                f"{ICONS[t]}<span>{labels[t]}</span>{badge}</label>")
    # The nav (decision 2026-09-29, classes hold everything): Today, then
    # Assignments across every class and each class; Feedback and Settings at the
    # foot. A class opens its Assignments. The nav is a rail down the left
    # of a desktop screen, the brand at its top (Ari, 2026-09-16); on a
    # phone it is the bottom bar, where one Classes icon opens a panel of
    # the classes instead (Ari, 2026-09-29), and Settings is a menu behind the
    # three-line button. The rail is a SIBLING of the
    # radios: every highlight rule reaches it with `~`, which only sees
    # later siblings.
    tint = {k.upper(): v for k, v in _tints(view).items()}

    # What is due in the next 7 days, the count at the head of the Assignments list (Ari, 2026-09-30).
    due_week = sum(1 for e in upcoming_deadlines(view.events, today, limit=30) if _tier(e.start.date(), today))

    def cls(k: str, icon: str, short: str, full: str) -> str:
        current = " aria-current=page" if tab == "classes" and k == str(start) else ""
        badge = f"<b class=badge aria-label='{due_week} due this week'>{due_week}</b>" if k == "all" and due_week else ""
        return (f"<label class='pgbtn rcl k{k}' for=pg-classes data-rail='clf-assignments cl-{k}'{current}>"
                f"{icon}<span class=cn aria-hidden=true>{esc(short)}</span><span class=cfull>{esc(full)}</span>{badge}</label>")
    # The short name is the subject, or the course number when two classes
    # share a subject (in-house review: PHY-1021 and PHY-2010 both read PHY).
    short = _short(slot)
    # A class unticked under Make notes for has nothing to read, so it is not listed (Ari, 2026-10-14);
    # its deadlines stay on Today and under Assignments (plan 2026-10-08). Notes the student filed for it
    # themselves are something to read, so it stays (COAST-100).
    listed = ({bare_code(c["code"] or "").upper() for c in view.courses if c.get("finn_on", True)}
              | {ch.code for ch in view.chapters})
    # The classes fold under their head in the sidebar (decision 2026-10-01): a box of its own,
    # not an `openin`, which a click anywhere else would shut. Open on load.
    classes = (f"<input type=checkbox id=clfold class=rclin checked><label class=rclsh for=clfold>Classes{CHEVRON_ICON}</label>"
               "<div class=rclpanel><div class=rclinner>" + "".join(
        cls(str(k), f"<span class='cdot {tint.get(code, '')}' aria-hidden=true></span>",
            short[code], names.get(code, code))
        for code, k in slot.items() if code in listed) + "</div></div>")
    pick = " aria-current=page" if tab == "classes" and start != "all" else ""
    phone = (f"<label class='pgbtn clsbtn' for=clmenu{pick}>"
             f"{ICONS['classes']}<span>Classes</span></label>")
    # The phone's Classes icon grows this panel of the classes above the pill
    # (Ari, 2026-09-29, after rit3zh's tab bar); last in the bar so it closes
    # every other nav div first. Hidden on a desktop, where the rail lists them.
    panel = ("<input type=checkbox id=clmenu class='menuin openin'><div class=clpanel><p class=clph>Classes</p>"
             + "".join(f"<label class='clrow k{k}' for=pg-classes data-rail='clf-assignments cl-{k}'>"
                       f"<span class='cname {tint.get(code, '')}'>{esc(names.get(code, code))}</span></label>"
                       for code, k in slot.items() if code in listed) + "</div>")
    # Earn is in the menu above Settings (Ari, 2026-10-02): the rail's foot on a desktop, the
    # phone's menu, where the bar has no room.
    # Careers is twice in the nav: in the rail under Upload, and in the phone's menu (plan 2026-10-01).
    careers = f"<a class=pgbtn href='/careers'>{CAREERS_ICON}<span>Careers</span></a>" if view.admin else ""
    if not listed:                   # every class unticked: no Classes to open, on either screen (Codex P3)
        phone = classes = panel = ""
    nav = (btn("now") + cls("all", DUE_ICON, "Assignments", "Assignments") + btn("inbox") + ("" if view.in_claude else btn("upload")) + btn("connections") + careers
           + phone + classes
           + ("" if "status" in SHELVED else btn("status")) + panel)
    more = (f"{_ask_button(view)}<input type=checkbox id=menu class='menuin openin'><label class=menubtn for=menu aria-label=Menu></label>"
            f"<div class=menu>{_say_button()}{btn('connections')}{btn('earn') if earn else ''}{btn('tips')}{_offer(view)}{btn('settings')}"
            + (f"{careers}<a class=pgbtn href='/admin'>{ADMIN_ICON}<span>Admin</span></a>" if view.admin else "") + "</div>")
    run = view.last_run
    foot = []
    if run and run.get("finished_at"):
        foot.append(f"Rebuilt {_campus(run['finished_at'], view.tz):%H:%M}")
    foot.append(f"next run {_run_clock(view)[0]:02d}:00")
    return (f"<!doctype html><html lang=en{'' if theme == 'system' else f' data-theme={theme}'} data-type={size}>"
            f"<head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            f"<title>StudyBuddy</title>{assets.head()}{_replay(view)}</head><body data-stamp='{esc(view.stamp)}'><div class=wrap>{pages}{_say_toggle(view)}"
            f"<nav class=rail aria-label=Sections><a class=brand href='/'>StudyBuddy</a><div class=tabs>{nav}</div>{more}</nav>{_ask(view)}{_say(view, folder if tab == 'classes' else tab, csrf)}"
            f"<header class=top><div class=date>{esc(f'{today:%A} {today.day} {today:%B}')} · {_term(today)}</div></header>"
            f"{_ended(view, today)}<main class=cols>{body}</main><footer class=foot><span>{esc(' · '.join(foot))}</span>"
            f"<span class=footnav><form method=post action='/auth/signout' class=inline>"
            f"<input type=hidden name=csrf value='{csrf}'><button>Sign out</button></form></span></footer></div></body></html>")


def _short(slot: dict[str, int]) -> dict[str, str]:
    """A class's short name on the 80px rail: the subject, or the course number when two classes
    share a subject (in-house review: PHY-1021 and PHY-2010 both read PHY)."""
    subject = {code: (re.match(r"[A-Z]+", code) or [code])[0][:5] for code in slot if code}
    repeated = {x for x in subject.values() if list(subject.values()).count(x) > 1}
    return {code: (re.search(r"\d+", code) or [x])[0] if x in repeated else x for code, x in subject.items()}


def class_href(code: str) -> str:
    """A class's row in the rail, as the frame writes it and a page names itself current."""
    return f"/?tab=due&amp;cl={esc(quote(code, safe=''))}"


_FRAME = text(
    "SELECT (SELECT coalesce(jsonb_agg(jsonb_build_object('code', co.code, 'name', co.name) ORDER BY co.code), '[]') "
    " FROM enrolments e JOIN courses co ON co.id = e.course_id WHERE e.student_id = :s AND e.active AND NOT e.dropped "
    # Not a class unticked under Make notes for (Ari, 2026-10-14): a reader page's rail lists the classes as the dashboard's.
    " AND (e.finn_on OR EXISTS (SELECT 1 FROM work_items w JOIN submissions x ON x.item_id = w.id "
    "  WHERE w.student_id = :s AND w.course_id = co.id AND x.kind = 'notes'))) AS classes, "   # COAST-100
    " p.theme, p.text_size, jsonb_build_object('agent', p.agent, 'agent_path', p.agent_path, 'agent_name', p.agent_name) AS prefs, "
    " (SELECT count(*) > 0 FROM connector_tokens WHERE student_id = :s AND NOT revoked AND kind = 'refresh' "
    f"  AND expires_at > now() AND {AGENT_GRANT}) AS connected "
    "FROM (SELECT CAST(:s AS uuid) AS sid) x LEFT JOIN preferences p ON p.student_id = x.sid")


def frame(engine: Engine, sid: uuid.UUID) -> tuple[list[dict], dict, str, int]:
    """What `shell` needs for a reader page (Ari, 2026-10-07: drafts and notes wear the app), in one
    statement: the classes, what Ask needs, and the saved theme and text size."""
    with student_scope(engine, sid) as c:
        row = c.execute(_FRAME, {"s": sid}).one()
    theme = row.theme if row.theme in ("system", "light", "dark") else "system"
    return list(row.classes), {"prefs": row.prefs or {}, "connected": bool(row.connected)}, theme, max(-3, min(3, int(row.text_size or 0)))


def work_body(engine: Engine, sid: uuid.UUID, row: dict) -> str:
    """A piece of work read in its own page, as the Classes reader reads a chapter: its own
    heading dropped (the page carries the title), diagrams as pictures, a chapter's quiz as the self-test."""
    meta = row["meta"] or {}
    from studybuddy_server import documents
    if documents.is_tex(row):          # a LaTeX paper is read as the PDF it compiles to (Ari, 2026-11-17)
        return f"<p><a href='/work/{row['id']}.pdf'>Open the paper and its answer key as a PDF</a></p>"
    quiz = list(meta.get("quiz") or []) if row["kind"] == "notes" else []
    content = row["content"]
    if row["kind"] == "mock_exam" and meta.get("answer_key"):     # as documents.compose: the key is in meta (Codex, 2026-10-07)
        content += "\n\n## Answer key\n\n" + meta["answer_key"]
    mermaid, hashes = _diagrams({**row, "content": content})
    drawn = tuple(sorted(_drawn(engine, sid, hashes).items()))
    # Only notes are drawn ahead (documents.draw_notes): any other kind's undrawn diagram keeps its source.
    return _reader_body(row["title"], content, mermaid, json.dumps(quiz), drawn, keep_undrawn=row["kind"] != "notes")


def shell(title: str, here: str, body: str, courses: list[dict], now: datetime, csrf: str, theme: str = "system",
          size: int = 0, earn: bool = False, admin: bool = False, ask: dict | None = None) -> str:
    """A page of its own in the dashboard's frame (plan 2026-10-01, Careers as a list and a reading
    pane): the rail as links to the dashboard's tabs, since those tabs are not in this document, with
    `here` the address of the current row. `courses` is each class's code and name. No badge and no
    Feedback: each needs the dashboard's whole load, and this page is one query for its frame. Ask, and
    Cmd+K with it, when `ask` holds the preferences and whether an agent is connected (Ari, 2026-10-03:
    Finn could not be asked from Careers): the page reads both in a statement it already makes."""
    view = SimpleNamespace(courses=courses)       # the three helpers below read a view's courses and nothing else
    slot, names, tint = _slots(view), _course_names(view), {k.upper(): v for k, v in _tints(view).items()}
    short = _short(slot)
    today = now.date()

    def link(href: str, icon: str, label: str) -> str:
        return f"<a class=pgbtn href='{href}'{' aria-current=page' if href == here else ''}>{icon}<span>{label}</span></a>"

    def cls(k: str, href: str, icon: str, brief: str, full: str) -> str:
        return (f"<a class='pgbtn rcl k{k}' href='{href}'{' aria-current=page' if href == here else ''}>{icon}<span class=cn aria-hidden=true>{esc(brief)}</span>"
                f"<span class=cfull>{esc(full)}</span></a>")
    at = {code: class_href(code) for code in slot if code}
    classes = (f"<input type=checkbox id=clfold class=rclin checked><label class=rclsh for=clfold>Classes{CHEVRON_ICON}</label>"
               "<div class=rclpanel><div class=rclinner>" + "".join(
        cls(str(k), at[code], f"<span class='cdot {tint.get(code, '')}' aria-hidden=true></span>", short[code], names.get(code, code))
        for code, k in slot.items() if code) + "</div></div>")
    panel = ("<input type=checkbox id=clmenu class='menuin openin'><div class=clpanel><p class=clph>Classes</p>"
             + "".join(f"<a class='clrow k{k}' href='{at[code]}'><span class='cname {tint.get(code, '')}'>"
                       f"{esc(names.get(code, code))}</span></a>" for code, k in slot.items() if code) + "</div>")
    careers = link("/careers", CAREERS_ICON, "Careers") if admin else ""
    earns = link("/?tab=earn", ICONS["earn"], "Earn") if earn else ""
    nav = (link("/?tab=now", ICONS["now"], "Today") + cls("all", "/?tab=due", DUE_ICON, "Assignments", "Assignments")
           + link("/?tab=inbox", ICONS["inbox"], "Inbox") + link("/?tab=upload", ICONS["upload"], "Upload") + careers
           + (f"<label class='pgbtn clsbtn' for=clmenu>{ICONS['classes']}<span>Classes</span></label>" + classes + panel if at else ""))
    asks = SimpleNamespace(prefs=ask["prefs"], student={"connected": ask["connected"]}) if ask is not None else None
    more = ((_ask_button(asks) if asks else "")
            + "<input type=checkbox id=menu class='menuin openin'><label class=menubtn for=menu aria-label=Menu></label>"
            f"<div class=menu>{earns}{link('/?tab=tips', ICONS['tips'], 'Tips')}{link('/?tab=settings', ICONS['settings'], 'Settings')}{careers}"
            + (link("/admin", ADMIN_ICON, "Admin") if admin else "") + "</div>")
    return (f"<!doctype html><html lang=en{'' if theme == 'system' else f' data-theme={theme}'} data-type={size}>"
            f"<head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            f"<title>{esc(title)}</title>{assets.head()}</head><body><div class=wrap>"
            f"<nav class=rail aria-label=Sections><a class=brand href='/'>StudyBuddy</a><div class=tabs>{nav}</div>{more}</nav>"
            f"{_ask(asks) if asks else ''}<header class=top><div class=date>{esc(f'{today:%A} {today.day} {today:%B}')} · {_term(today)}</div></header>"
            f"<main class=cols>{body}</main><footer class=foot><span></span>"
            f"<span class=footnav><form method=post action='/auth/signout' class=inline>"
            f"<input type=hidden name=csrf value='{csrf}'><button>Sign out</button></form></span></footer></div></body></html>")


def save_agent(engine: Engine, sid: uuid.UUID, agent: str) -> None:
    """The setup page's menu: the agent alone, the other preferences kept. Muse too (decision 2026-11-22)."""
    if agent not in agentpath.APPS:
        agent = "claude"
    with student_scope(engine, sid) as c:
        c.execute(text(
            "INSERT INTO preferences (student_id, agent, agent_chosen_at) VALUES (:s, :a, now()) "
            "ON CONFLICT (student_id) DO UPDATE SET agent = EXCLUDED.agent, agent_chosen_at = now(), updated_at = now()"
        ), {"s": sid, "a": agent})


def _instagram_field(attrs: str, handle: str | None) -> str:
    """The student's Instagram handle (the follow gate): StudyBuddy is free for those who follow StudyBuddy's own.
    Nothing while StudyBuddy's handle is unset."""
    if not follow.STUDYBUDDY:
        return ""
    return (f"<label>Your Instagram <input name=instagram {attrs}value='{esc(handle or '')}' placeholder=yourhandle "
            "maxlength=60 pattern='@?[A-Za-z0-9._]{1,30}' autocomplete=off autocapitalize=off></label>"
            f"<p class='dim agentnote'>StudyBuddy is free for students who follow "
            f"<a href='https://www.instagram.com/{esc(follow.STUDYBUDDY)}/' target=_blank rel=noopener>@{esc(follow.STUDYBUDDY)}</a> "
            "on Instagram. We check this handle against our followers; if you don't follow, or unfollow later, you lose access.</p>")


GOALS = {"maintain": "Keep my grades", "improve": "Raise my grades", "understand": "Understand it deeply"}


def save_settings(engine: Engine, sid: uuid.UUID, form: dict) -> None:
    theme = form.get("theme") if form.get("theme") in ("system", "light", "dark") else "system"
    window = form.get("study_window") if form.get("study_window") in ("morning", "afternoon", "evening") else "evening"
    # Muse too (decision 2026-11-22): the chats setup offers, so a Settings save never resets a Muse pick.
    agent = form.get("agent") if form.get("agent") in agentpath.APPS else "claude"
    # The field travels with every Save; a save without it (an old form, a test's dict) keeps the name.
    named = "agent_name" in form
    # The goal (decision 2026-10-04): one of the three, or the stored one is kept. Only once setup
    # has written one: a NULL goal is what keeps setup open (onboarding.py), so a save cannot close it.
    goal = form.get("goal") if form.get("goal") in GOALS else None
    # The follow gate: checked before anything is written, so a bad handle saves nothing. Absent, it is kept.
    handled = "instagram" in form
    instagram = follow.clean(form.get("instagram")) if handled else None
    try:
        size = max(-3, min(3, int(form.get("text_size", 0))))
    except ValueError:
        size = 0
    # The night (decision 2026-09-17): a listed zone or the university's, an hour, the days.
    run_tz = form.get("run_tz") if form.get("run_tz") in ZONES else None
    try:
        run_hour = int(form.get("run_hour", 2))
    except ValueError:
        run_hour = 2
    run_hour = run_hour if 0 <= run_hour <= 23 else 2
    # The boxes travel with a marker: a save without them (an old form, a test's dict) keeps the days.
    run_days = ("".join("1" if form.get(f"day{i}") else "0" for i in range(7)) if form.get("nights")
                else str(form.get("run_days_keep") or "1111111"))
    with student_scope(engine, sid) as c:
        c.execute(text(
            "INSERT INTO preferences (student_id, theme, text_size, study_on_shabbat, study_window, agent, "
            "run_tz, run_hour, run_days, agent_name, instagram, agent_chosen_at) "
            "VALUES (:s, :t, :z, :sh, :w, :a, :rz, :rh, :rd, :an, :ig, CASE WHEN :picked THEN now() END) "
            "ON CONFLICT (student_id) DO UPDATE SET theme = EXCLUDED.theme, "
            "text_size = EXCLUDED.text_size, study_on_shabbat = EXCLUDED.study_on_shabbat, "
            "study_window = EXCLUDED.study_window, agent = EXCLUDED.agent, run_tz = EXCLUDED.run_tz, "
            # An app picked in Settings counts as chosen, once (Codex, 2026-10-11): step 2 then shows its steps.
            "agent_chosen_at = CASE WHEN :picked THEN COALESCE(preferences.agent_chosen_at, now()) "
            "ELSE preferences.agent_chosen_at END, "
            "run_hour = EXCLUDED.run_hour, run_days = EXCLUDED.run_days, "
            "agent_name = CASE WHEN :named THEN EXCLUDED.agent_name ELSE preferences.agent_name END, "
            "instagram = CASE WHEN :handled THEN EXCLUDED.instagram ELSE preferences.instagram END, "
            "goal = CASE WHEN preferences.goal IS NULL THEN NULL ELSE COALESCE(:g, preferences.goal) END, "
            "updated_at = now()"
        ), {"s": sid, "t": theme, "z": size, "sh": form.get("study_on_shabbat") == "1", "w": window, "a": agent,
            "rz": run_tz, "rh": run_hour, "rd": run_days, "an": naming.clean(form.get("agent_name")), "named": named,
            "ig": instagram, "handled": handled, "g": goal, "picked": form.get("agent") in agentpath.APPS})
