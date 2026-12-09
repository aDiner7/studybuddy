"""Nightly job steps 2 and 3 (hosted-behavior §4): refetch Canvas, store
the raw payloads per student, upsert the pooled course rows, and report
what changed since last night.

The client is the library's `CanvasClient`, built from the student's
decrypted token and bound to the Canvas user id recorded at link time.
Linking already proved `/users/self`, so building the client does not ask
again. A client built for another account or school is refused before a
fetch.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text

from studybuddy.canvas_client import (CanvasClient, CanvasError, CanvasPermissionError,
                                 select_current_courses)
from studybuddy.config import Settings
from studybuddy.extract.syllabus import rank_syllabus_candidates, syllabus_candidates_from_modules
from studybuddy.watch import diff_state
from studybuddy_server import graded_work
from studybuddy_server.crypto import MasterKeys, decrypt, token_context
from studybuddy_server.textsafe import clean_json
from studybuddy_server.db import student_scope

WATCH_ENDPOINT = "watch_state"


class NotLinked(RuntimeError):
    """No Canvas token on the account."""


class WrongClient(RuntimeError):
    """The client was built for another student's Canvas account."""


@dataclass
class IngestReport:
    courses: int = 0
    snapshots: int = 0
    changes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)   # e.g. "files denied in X"


def client_for(engine: Engine, keys: MasterKeys, student_id: uuid.UUID) -> CanvasClient:
    with student_scope(engine, student_id) as c:
        row = c.execute(text(
            "SELECT sec.canvas_token, sec.canvas_user_id, u.canvas_origin "
            "FROM student_secrets sec JOIN students s ON s.id = sec.student_id "
            "JOIN universities u ON u.id = s.university_id WHERE sec.student_id = :s"
        ), {"s": student_id}).first()
    if row is None or row.canvas_token is None or row.canvas_user_id is None:
        raise NotLinked("no Canvas token on this account")
    settings = Settings(
        canvas_base_url=row.canvas_origin,
        canvas_token=decrypt(row.canvas_token, keys, token_context(student_id)).decode(),
        db_path=Path("/nonexistent"),          # the library's SQLite; unused here
        default_target_grade="A-",
        canvas_term_id=None,
        licence_canvas_id=str(row.canvas_user_id),
    )
    # canvas_user_id was proved when the token was stored. The self-hosted
    # licence check is the path that still calls /users/self on every client.
    return CanvasClient(settings, verify_identity=False)


def _upsert_course(c: Any, university_id: uuid.UUID, course: dict, rename: bool = True) -> uuid.UUID:
    """The pooled course row. A listing from the Canvas extension (`rename`
    false) came from the student's browser: it may add a course, never
    rename one their classmates share (decision 2026-10-12)."""
    term = course.get("term") or {}
    term_id = None
    if term.get("name"):
        term_id = c.execute(text(
            "INSERT INTO terms (university_id, name) VALUES (:u, :n) "
            "ON CONFLICT (university_id, name) DO UPDATE SET name = EXCLUDED.name RETURNING id"
        ), {"u": university_id, "n": term["name"]}).scalar_one()
    return c.execute(text(
        "INSERT INTO courses (university_id, term_id, canvas_course_id, code, name) "
        "VALUES (:u, :t, :cid, :code, :name) "
        "ON CONFLICT (university_id, canvas_course_id) DO UPDATE "
        + ("SET code = EXCLUDED.code, name = EXCLUDED.name, "
           "term_id = coalesce(EXCLUDED.term_id, courses.term_id) RETURNING id" if rename else
           "SET term_id = courses.term_id RETURNING id")
    ), {"u": university_id, "t": term_id, "cid": int(course["id"]),
        "code": course.get("course_code"), "name": course.get("name") or ""}).scalar_one()


def grading_scale(client: Any, canvas_course_id: str) -> list[list] | None:
    """The course's own grading standard as [letter, floor] pairs, highest
    first, or None when the course has none or the client cannot ask."""
    if not hasattr(client, "course_settings"):
        return None
    try:
        settings = client.course_settings(canvas_course_id)
        if not settings.get("grading_standard_enabled"):
            return None
        wanted = settings.get("grading_standard_id")
        for standard in client.paginate(f"/api/v1/courses/{canvas_course_id}/grading_standards"):
            if wanted is None or standard.get("id") == wanted:
                scheme = standard.get("grading_scheme") or []
                return sorted(([str(e["name"]), float(e["value"]) * 100] for e in scheme),
                              key=lambda pair: -pair[1])
    except (CanvasError, CanvasPermissionError):
        return None
    return None


def _snapshot(c: Any, student_id: uuid.UUID, endpoint: str, obj: dict,
              canvas_course_id: int | None = None) -> None:
    """Store one Canvas object. The course is the one whose endpoint was
    fetched, stored in its own column; the payload is never read for it."""
    c.execute(text(
        "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, "
        "updated_at, payload, fetched_at) VALUES (:s, :e, :cid, :course, :upd, :p, now()) "
        "ON CONFLICT (student_id, endpoint, canvas_id) DO UPDATE "
        "SET course_canvas_id = EXCLUDED.course_canvas_id, updated_at = EXCLUDED.updated_at, "
        "payload = EXCLUDED.payload, fetched_at = now()"
    ), {"s": student_id, "e": endpoint, "cid": int(obj["id"]), "course": canvas_course_id,
        "upd": obj.get("updated_at"), "p": json.dumps(clean_json(obj))})


def _reconcile(c: Any, student_id: uuid.UUID, endpoint: str, canvas_course_id: int,
               keep: list[int]) -> None:
    """Drop this course's rows of one endpoint that the fetch did not return."""
    c.execute(text(
        "DELETE FROM canvas_snapshots WHERE student_id = :s AND endpoint = :e "
        "AND course_canvas_id = :c AND NOT (canvas_id = ANY(:keep))"
    ), {"s": student_id, "e": endpoint, "c": canvas_course_id, "keep": keep})


def ingest(engine: Engine, student_id: uuid.UUID, client: Any) -> IngestReport:
    """Refetch and store one student's Canvas. The client must be the one
    `client_for()` built for this student: its bound Canvas user id is
    checked against the account before anything is fetched, so a
    dispatcher that pairs the wrong two writes nothing."""
    report = IngestReport()
    with student_scope(engine, student_id) as c:
        row = c.execute(text(
            "SELECT s.university_id, sec.canvas_user_id, u.canvas_origin FROM students s "
            "LEFT JOIN student_secrets sec ON sec.student_id = s.id "
            "LEFT JOIN universities u ON u.id = s.university_id WHERE s.id = :s"
        ), {"s": student_id}).one()
        university_id = row.university_id
        cs = getattr(client, "settings", None)
        bound_user = getattr(cs, "licence_canvas_id", None)
        bound_origin = getattr(cs, "canvas_base_url", None)
        if (row.canvas_user_id is None or str(bound_user) != str(row.canvas_user_id)
                or bound_origin != row.canvas_origin):
            raise WrongClient(
                f"client is bound to {bound_origin!r} user {bound_user!r}; the account holds "
                f"{row.canvas_origin!r} user {row.canvas_user_id!r}")
        dropped = set(c.execute(text(
            "SELECT co.canvas_course_id FROM enrolments e JOIN courses co ON co.id = e.course_id "
            "WHERE e.student_id = :s AND e.dropped"), {"s": student_id}).scalars())
        old_state = c.execute(text(
            "SELECT payload FROM canvas_snapshots WHERE student_id = :s AND endpoint = :e"
        ), {"s": student_id, "e": WATCH_ENDPOINT}).scalar()

    listed = select_current_courses(client.all_enrolled_courses())
    courses = [co for co in listed if int(co["id"]) not in dropped]
    term_id = str((listed[0].get("term") or {}).get("id")) if listed else None
    state: dict = {"term_id": term_id, "courses": {}}

    for course in courses:
        cid = str(course["id"])
        try:
            files = client.files(cid)
        except (CanvasError, CanvasPermissionError):
            files = None
            report.notes.append(f"file listing restricted in {course.get('course_code')}; using modules")
        try:
            modules = client.modules(cid)
        except (CanvasError, CanvasPermissionError):
            # Refused: last night's modules stand, as files do (the Canvas extension's replay, 2026-10-12).
            modules = None
            report.notes.append(f"modules unavailable in {course.get('course_code')}")
        found = rank_syllabus_candidates(files) if files else []
        # `modules` was just fetched. Passing it avoids a second modules call
        # per course; a failed fetch (None) is not tried again.
        if not found and modules is not None:
            found = syllabus_candidates_from_modules(client, cid, modules)
        try:
            assignments = client.assignments(cid)
        except (CanvasError, CanvasPermissionError):
            assignments = None
            report.notes.append(f"assignments unavailable in {course.get('course_code')}")
        # The school record's rubric and comments (decision 2026-11-10). The extension's replay has no
        # such route, and a refusal costs this course its detail tonight, never its scores.
        details = None
        if assignments is not None and hasattr(client, "my_submissions"):
            try:
                details = client.my_submissions(cid)
            except (CanvasError, CanvasPermissionError):
                report.notes.append(f"rubric and comments unavailable in {course.get('course_code')}")
        try:
            groups = client.assignment_groups(cid)
        except (CanvasError, CanvasPermissionError):
            groups = None             # refused: last night's groups stand
            report.notes.append(f"assignment groups unavailable in {course.get('course_code')}")
        # Announcements (decision 2026-09-29, the Inbox): two weeks, one
        # course a call, since Canvas fails a many-course call whole when
        # one course is unreadable. A refusal keeps last night's rows.
        try:
            announcements = client.announcements([cid], start_date=(date.today() - timedelta(days=14)).isoformat())
        except (CanvasError, CanvasPermissionError):
            announcements = None
            report.notes.append(f"announcements unavailable in {course.get('course_code')}")

        scale = grading_scale(client, cid)
        with student_scope(engine, student_id) as c:
            course_row = _upsert_course(c, university_id, course, rename=not getattr(client, "private", False))
            private = getattr(client, "private", False)
            if scale is not None and not private:
                c.execute(text("UPDATE courses SET grading_scale = :g WHERE id = :c"),
                          {"g": json.dumps(scale), "c": course_row})
            # The row lock this takes is the one a hide waits on, so `dropped` here is the latest word: a class
            # hidden after the night read its dropped set gets no graded work written.
            hidden_now = c.execute(text(
                "INSERT INTO enrolments (student_id, course_id, active) VALUES (:s, :c, true) "
                "ON CONFLICT (student_id, course_id) DO UPDATE SET active = true RETURNING dropped"
            ), {"s": student_id, "c": course_row}).scalar_one()
            if not private:
                # Read with a token now: a scale the extension once kept for the student gives way to Canvas's own.
                c.execute(text("UPDATE enrolments SET grading_scale = NULL WHERE student_id = :s AND course_id = :c "
                               "AND grading_scale IS NOT NULL"), {"s": student_id, "c": course_row})
            if scale is not None and private:
                # The extension's reading is the student's own: kept on their enrolment, never the shared course.
                c.execute(text("UPDATE enrolments SET grading_scale = :g WHERE student_id = :s AND course_id = :c"),
                          {"g": json.dumps(scale), "s": student_id, "c": course_row})
            _snapshot(c, student_id, "courses", course)
            # None means the fetch failed: keep last night's rows. A list,
            # even an empty one, is authoritative, so objects Canvas no
            # longer returns for this course are removed.
            for endpoint, objs in (("assignments", assignments), ("assignment_groups", groups),
                                   ("files", files), ("modules", modules), ("announcements", announcements)):
                if objs is None:
                    continue
                for obj in objs:
                    _snapshot(c, student_id, endpoint, obj, int(cid))
                    report.snapshots += 1
                _reconcile(c, student_id, endpoint, int(cid), [int(o["id"]) for o in objs])
            if assignments is not None and not hidden_now:
                report.notes += graded_work.write(c, student_id, course_row, assignments, details)
        report.courses += 1
        if assignments is None:
            # The fetch failed: last night's baseline stands for this course,
            # or an outage would report every assignment removed tonight and
            # new again tomorrow.
            previous = ((old_state or {}).get("courses") or {}).get(cid) or {}
            assignment_state = previous.get("assignments", {})
        else:
            assignment_state = {
                str(a["id"]): {"name": a.get("name"), "due_at": a.get("due_at"),
                               "points_possible": a.get("points_possible")}
                for a in assignments
            }
        state["courses"][cid] = {
            "code": course.get("course_code"),
            "name": course.get("name"),
            "syllabus_readable": bool(found),
            "assignments": assignment_state,
        }

    report.changes = diff_state(old_state, state)
    with student_scope(engine, student_id) as c:
        # The course listing is authoritative: an enrolment it no longer
        # carries goes inactive and out of the feed, its rows kept. A class
        # the student hid is still listed, so it stays active (COAST-60).
        c.execute(text(
            "UPDATE enrolments e SET active = false FROM courses co "
            "WHERE co.id = e.course_id AND e.student_id = :s AND e.active "
            "AND NOT (co.canvas_course_id = ANY(:seen))"
        ), {"s": student_id, "seen": [int(co["id"]) for co in listed]})
        c.execute(text(
            "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, payload) "
            "VALUES (:s, :e, 0, :p) ON CONFLICT (student_id, endpoint, canvas_id) "
            "DO UPDATE SET payload = EXCLUDED.payload, fetched_at = now()"
        ), {"s": student_id, "e": WATCH_ENDPOINT, "p": json.dumps(state)})
    return report
