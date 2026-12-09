"""Canvas watch: what changed since the last run.

The daily job is only worth running if it can tell me something I did not
already know. Everything actionable currently requires a human to notice:
a professor publishes a syllabus, adds a course, or posts the first assignment.
"""
import pytest

from studybuddy.watch import diff_state


def _state(**courses):
    return {"term_id": "511", "courses": courses}


def _course(code="PHY-1021", syllabus=False, **assignments):
    return {"code": code, "name": code, "syllabus_readable": syllabus,
            "assignments": {k: v for k, v in assignments.items()}}


def _asn(name="HW1", due="2026-09-10T03:59:00Z", points=10):
    return {"name": name, "due_at": due, "points_possible": points}


# ---------------------------------------------------------------- baseline

def test_first_run_reports_a_baseline_not_a_flood():
    """With no prior state everything is 'new'. Saying so once is useful;
    listing 28 items as changes is noise that trains me to ignore the log."""
    lines = diff_state(None, _state(c1=_course(**{"a1": _asn()})))
    assert len(lines) == 1
    assert "baseline" in lines[0].lower()


def test_no_changes_reports_nothing():
    s = _state(c1=_course(**{"a1": _asn()}))
    assert diff_state(s, s) == []


# ------------------------------------------------------------------ courses

def test_new_course_is_reported():
    old = _state(c1=_course("PHY-1021"))
    new = _state(c1=_course("PHY-1021"), c2=_course("COM-1400"))
    assert any("COM-1400" in l and "new course" in l.lower() for l in diff_state(old, new))


def test_disappearing_course_is_reported_not_silently_dropped():
    """Could mean I was unenrolled, or that the term filter picked wrong. Both
    are worth knowing."""
    old = _state(c1=_course("PHY-1021"), c2=_course("COM-1400"))
    new = _state(c1=_course("PHY-1021"))
    assert any("COM-1400" in l for l in diff_state(old, new))


# ----------------------------------------------------------------- syllabus

def test_syllabus_becoming_readable_is_reported():
    """POL-1301's syllabus is locked in an unpublished module. The moment it
    unlocks is the moment extraction can happen -- that is the whole point."""
    old = _state(c1=_course("POL-1301", syllabus=False))
    new = _state(c1=_course("POL-1301", syllabus=True))
    lines = diff_state(old, new)
    assert any("POL-1301" in l and "syllabus" in l.lower() for l in lines)


def test_syllabus_becoming_unreadable_is_not_reported_as_good_news():
    old = _state(c1=_course("POL-1301", syllabus=True))
    new = _state(c1=_course("POL-1301", syllabus=False))
    assert not any("now readable" in l.lower() for l in diff_state(old, new))


# -------------------------------------------------------------- assignments

def test_new_assignment_is_reported_with_its_due_date():
    old = _state(c1=_course("PHY-1021"))
    new = _state(c1=_course("PHY-1021", **{"a1": _asn("Essay 1", "2026-10-01T03:59:00Z")}))
    line = next(l for l in diff_state(old, new) if "Essay 1" in l)
    assert "2026-10-01" in line


def test_changed_due_date_is_reported_with_both_dates():
    """A moved deadline is exactly the thing I would otherwise miss."""
    old = _state(c1=_course("PHY-1021", **{"a1": _asn("Essay 1", "2026-10-01T03:59:00Z")}))
    new = _state(c1=_course("PHY-1021", **{"a1": _asn("Essay 1", "2026-10-08T03:59:00Z")}))
    line = next(l for l in diff_state(old, new) if "Essay 1" in l)
    assert "2026-10-01" in line and "2026-10-08" in line


def test_undated_assignment_is_still_reported():
    old = _state(c1=_course("PHY-1021"))
    new = _state(c1=_course("PHY-1021", **{"a1": _asn("Reading", None)}))
    assert any("Reading" in l for l in diff_state(old, new))


def test_renamed_assignment_is_not_reported_as_a_due_date_change():
    old = _state(c1=_course("PHY-1021", **{"a1": _asn("Essay", "2026-10-01T03:59:00Z")}))
    new = _state(c1=_course("PHY-1021", **{"a1": _asn("Essay 1", "2026-10-01T03:59:00Z")}))
    assert not any("due" in l.lower() and "->" in l for l in diff_state(old, new))


def test_first_assignment_in_an_empty_course_is_called_out():
    """Canvas has 0 assignments for the whole term right now. The first one
    appearing is the signal that the deadline sweep finally has input."""
    old = _state(c1=_course("PHY-1021"))
    new = _state(c1=_course("PHY-1021", **{"a1": _asn()}))
    assert any("PHY-1021" in l for l in diff_state(old, new))
