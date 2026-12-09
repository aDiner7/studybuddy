"""Finding newly posted assignments.

The companion to materials.py, and the answer to the same question asked about
a different Canvas object. The sweep walked FILES only: on 2 Sep a project
proposal was posted to PHY-1021 due the next night, and weekly_prep reported
"no new lecture material" -- correct about files, silent about the only thing
that mattered that day.

Like materials.py this module only FINDS. It does not draft, submit, or rank
anything; what it produces is a list to read.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

# Assignment rows Canvas creates for its own tooling rather than for work Ari
# does. Roll Call posts one per course at term start, worth 100 points and
# with no due date; reporting those every September would train him to skim
# past exactly the list that is supposed to be worth reading.
NOT_WORK = re.compile(r"roll call|attendance", re.IGNORECASE)


@dataclass(frozen=True)
class Assignment:
    id: str
    course_code: str
    name: str
    due_at: str | None
    points: float | None
    url: str
    submission_types: tuple[str, ...]


def is_work(raw: dict) -> bool:
    """Whether an assignment row is work rather than Canvas bookkeeping."""
    if not raw.get("published", True):
        return False                      # a draft is not work Ari can do
    return not NOT_WORK.search(raw.get("name") or "")


def collect_assignments(client, courses) -> dict[str, list[dict]]:
    """Every assignment reachable for each course.

    One course denying the endpoint must not cost the others, exactly as in
    materials.collect() -- a 403 on one course is normal here.
    """
    from .canvas_client import CanvasError, CanvasPermissionError

    by_course: dict[str, list[dict]] = {}
    for course in courses:
        code = course.get("course_code") or str(course["id"])
        try:
            by_course[code] = client.assignments(course["id"])
        except (CanvasError, CanvasPermissionError):
            by_course[code] = []
    return by_course


def _due_key(raw: dict) -> tuple[int, str]:
    """Sort key: soonest first, no-due-date last.

    None sorting first put an open-ended task above one due tomorrow, which
    inverts the only judgement this list is making.
    """
    due = raw.get("due_at")
    return (1, "") if not due else (0, due)


def new_assignments(by_course: dict[str, list[dict]],
                    seen: set[str]) -> list[Assignment]:
    """Assignments not reported before, soonest deadline first."""
    found: list[Assignment] = []
    for course_code, raw_list in by_course.items():
        for raw in raw_list:
            if not is_work(raw) or str(raw["id"]) in seen:
                continue
            found.append(Assignment(
                id=str(raw["id"]),
                course_code=course_code,
                name=raw.get("name") or "",
                due_at=raw.get("due_at"),
                points=raw.get("points_possible"),
                url=raw.get("html_url") or "",
                submission_types=tuple(raw.get("submission_types") or ()),
            ))
    found.sort(key=lambda a: _due_key({"due_at": a.due_at}))
    return found


def due_label(assignment: Assignment, now: datetime) -> str:
    """How long there is, in the unit that changes the decision.

    Under two days a date alone reads as "some time Thursday"; the hours are
    what tell Ari whether tonight is already committed. Past the deadline it
    says so outright rather than printing a negative interval.
    """
    if not assignment.due_at:
        return "no due date"
    due = datetime.fromisoformat(assignment.due_at.replace("Z", "+00:00"))
    local = due.astimezone()
    left = local - now
    if left.total_seconds() < 0:
        return f"OVERDUE since {local:%a %d %b %H:%M}"
    hours = left.total_seconds() / 3600
    if hours < 48:
        return f"due {local:%a %d %b %H:%M} ({hours:.0f}h)"
    return f"due {local:%a %d %b %H:%M} ({left.days}d)"
