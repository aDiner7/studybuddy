"""The sweep's blind spot: it watched FILES and nothing else.

On 2 Sep a project proposal was posted to PHY-1021, due the next night, and
`weekly_prep.py` reported "no new lecture material" -- true, and useless. It
walks course files and module file items; the assignments endpoint was never
called, so no assignment could ever have been reported however urgent.

canvas_watch.py did see it. That is the second half of the failure: it ran at
16:05, wrote the id into watch-state.json, and printed the line into a launchd
log nobody reads. The event was consumed rather than delivered -- which is why
the sweep keeps its OWN seen-set below instead of sharing that state file.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from studybuddy.assignments import (Assignment, collect_assignments, due_label,
                               new_assignments)


def _raw(aid, name, due=None, points=100.0, published=True):
    return {"id": aid, "name": name, "due_at": due, "points_possible": points,
            "published": published, "submission_types": ["online_text_entry"],
            "html_url": f"https://yu.instructure.com/assignments/{aid}"}


class _Client:
    """Only the two calls the collector makes."""

    def __init__(self, by_course, fail=()):
        self._by_course = by_course
        self._fail = fail

    def assignments(self, course_id):
        if course_id in self._fail:
            from studybuddy.canvas_client import CanvasPermissionError
            raise CanvasPermissionError("no access")
        return self._by_course.get(course_id, [])


def _courses():
    return [{"id": 80290, "course_code": "PHY-1021-241"},
            {"id": 80291, "course_code": "JTH-1022-100"}]


def test_a_new_assignment_is_found(tmp_path):
    """The case that started this: posted today, seen nowhere before."""
    client = _Client({80290: [_raw(559828, "project proposal",
                                   "2026-09-04T03:59:59Z")]})
    found = new_assignments(collect_assignments(client, _courses()), seen=set())
    assert [a.name for a in found] == ["project proposal"]
    assert found[0].course_code == "PHY-1021-241"
    assert found[0].id == "559828"


def test_an_assignment_already_reported_is_not_reported_again(tmp_path):
    client = _Client({80290: [_raw(559828, "project proposal")]})
    found = new_assignments(collect_assignments(client, _courses()),
                            seen={"559828"})
    assert found == []


def test_an_unpublished_assignment_is_not_reported(tmp_path):
    """A draft the professor has not released is not work Ari can do, and
    reporting it burns the one thing this tool is protecting."""
    client = _Client({80290: [_raw(559828, "draft", published=False)]})
    assert new_assignments(collect_assignments(client, _courses()),
                           seen=set()) == []


def test_attendance_is_not_reported_as_work(tmp_path):
    """Roll Call Attendance is an assignment row Canvas creates for the
    attendance tool. It is not homework, it has no due date, and surfacing it
    every term start would train Ari to skim past this list."""
    client = _Client({80290: [_raw(557463, "Roll Call Attendance")]})
    assert new_assignments(collect_assignments(client, _courses()),
                           seen=set()) == []


def test_a_course_that_denies_assignments_does_not_sink_the_sweep(tmp_path):
    """Same rule as the file walk: one 403 course must not cost the others."""
    client = _Client({80291: [_raw(1, "essay one")]}, fail=(80290,))
    found = new_assignments(collect_assignments(client, _courses()), seen=set())
    assert [a.course_code for a in found] == ["JTH-1022-100"]


def test_the_soonest_deadline_is_reported_first(tmp_path):
    """The sweep's whole job is triage, so order is the message."""
    client = _Client({80290: [_raw(1, "later", "2026-09-30T03:59:59Z"),
                              _raw(2, "sooner", "2026-09-04T03:59:59Z")]})
    found = new_assignments(collect_assignments(client, _courses()), seen=set())
    assert [a.name for a in found] == ["sooner", "later"]


def test_an_assignment_with_no_due_date_sorts_last(tmp_path):
    """No deadline is not an urgent deadline. Sorting None first put an
    open-ended task above one due tomorrow."""
    client = _Client({80290: [_raw(1, "whenever", None),
                              _raw(2, "tomorrow", "2026-09-04T03:59:59Z")]})
    found = new_assignments(collect_assignments(client, _courses()), seen=set())
    assert [a.name for a in found] == ["tomorrow", "whenever"]


def test_due_label_counts_in_hours_when_it_is_that_close():
    """A date alone reads as "some time Thursday". Under two days the hours
    are the number that changes the decision.

    16:30 is New York time, the zone the calendar already pins. Stamping that
    clock onto the machine zone made the hour count 35 on UTC and 31 in
    Eastern, so the assertion only held on the author's laptop.
    """
    from zoneinfo import ZoneInfo
    from studybuddy.calendar_sync import TZID
    due = Assignment(id="1", course_code="PHY-1021-241", name="project proposal",
                     due_at="2026-09-04T03:59:59Z", points=100.0, url="",
                     submission_types=("external_tool",))
    now = datetime(2026, 9, 2, 16, 30, tzinfo=ZoneInfo(TZID))
    label = due_label(due, now)
    assert "31h" in label or "32h" in label, label


def test_due_label_says_so_when_the_deadline_has_passed():
    due = Assignment(id="1", course_code="PHY-1021-241", name="late one",
                     due_at="2026-09-01T03:59:59Z", points=100.0, url="",
                     submission_types=("online_text_entry",))
    now = datetime(2026, 9, 2, 16, 30).astimezone()
    assert "OVERDUE" in due_label(due, now)


def test_due_label_handles_no_due_date():
    due = Assignment(id="1", course_code="PHY-1021-241", name="open",
                     due_at=None, points=100.0, url="",
                     submission_types=("online_text_entry",))
    now = datetime(2026, 9, 2, 16, 30).astimezone()
    assert due_label(due, now) == "no due date"
