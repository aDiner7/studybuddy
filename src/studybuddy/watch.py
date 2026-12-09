"""What changed in Canvas since the last run.

The daily job is only worth running if it can tell me something I did not
already know. Right now every actionable event requires a human to notice:
a professor publishes a syllabus, a course appears, the first assignment is
posted. This module notices instead.

State is a snapshot in data/cache/watch-state.json (gitignored -- it contains
course and assignment data). The diff is a pure function over two snapshots so
the interesting logic is testable without touching the network.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

STATE_FILE = Path(__file__).resolve().parents[2] / "data" / "cache" / "watch-state.json"


def build_state(client: Any) -> dict:
    """Snapshot the current term: courses, syllabus readability, assignments."""
    from .extract.syllabus import rank_syllabus_candidates, syllabus_candidates_from_modules
    from .canvas_client import CanvasError, CanvasPermissionError

    courses: dict[str, dict] = {}
    active = client.active_courses()
    term_id = str((active[0].get("term") or {}).get("id")) if active else None

    for course in active:
        cid = str(course["id"])
        try:
            found = rank_syllabus_candidates(client.files(cid))
        except (CanvasError, CanvasPermissionError):
            found = []
        if not found:
            found = syllabus_candidates_from_modules(client, cid)

        try:
            assignments = client.assignments(cid)
        except (CanvasError, CanvasPermissionError):
            assignments = []

        courses[cid] = {
            "code": course.get("course_code"),
            "name": course.get("name"),
            "syllabus_readable": bool(found),
            "assignments": {
                str(a["id"]): {
                    "name": a.get("name"),
                    "due_at": a.get("due_at"),
                    "points_possible": a.get("points_possible"),
                }
                for a in assignments
            },
        }
    return {"term_id": term_id, "courses": courses}


def _due(value: str | None) -> str:
    return value[:10] if value else "no due date"


def diff_state(old: dict | None, new: dict) -> list[str]:
    """Human-readable changes. Empty means nothing happened.

    A first run reports a one-line baseline rather than declaring every existing
    course and assignment "new" -- a log that cries wolf on day one is a log I
    stop reading.
    """
    if old is None:
        courses = new.get("courses", {})
        total = sum(len(c.get("assignments", {})) for c in courses.values())
        return [
            f"Baseline recorded: {len(courses)} course(s), {total} assignment(s). "
            "Future runs report only what changes."
        ]

    lines: list[str] = []
    old_courses, new_courses = old.get("courses", {}), new.get("courses", {})

    for cid, course in new_courses.items():
        if cid not in old_courses:
            lines.append(f"NEW COURSE: {course['code']} — {course['name']}")

    for cid, course in old_courses.items():
        if cid not in new_courses:
            lines.append(
                f"COURSE GONE: {course['code']} — unenrolled, or the term filter "
                "picked a different term. Worth checking."
            )

    for cid, course in new_courses.items():
        previous = old_courses.get(cid)
        if previous is None:
            continue
        code = course["code"]

        if course["syllabus_readable"] and not previous["syllabus_readable"]:
            lines.append(
                f"SYLLABUS NOW READABLE: {code} — extraction can run "
                "(ask Claude Code; extraction is in-session by decision)."
            )

        old_asn, new_asn = previous.get("assignments", {}), course.get("assignments", {})
        for aid, assignment in new_asn.items():
            if aid not in old_asn:
                lines.append(
                    f"NEW ASSIGNMENT: {code} — {assignment['name']} "
                    f"(due {_due(assignment['due_at'])})"
                )
            elif old_asn[aid].get("due_at") != assignment.get("due_at"):
                lines.append(
                    f"DUE DATE CHANGED: {code} — {assignment['name']}: "
                    f"{_due(old_asn[aid].get('due_at'))} -> {_due(assignment['due_at'])}"
                )
        for aid, assignment in old_asn.items():
            if aid not in new_asn:
                lines.append(f"ASSIGNMENT REMOVED: {code} — {assignment['name']}")

    return lines


def load_state() -> dict | None:
    if not STATE_FILE.exists():
        return None
    return json.loads(STATE_FILE.read_text())


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True))
