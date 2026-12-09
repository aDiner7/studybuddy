"""Decision 2026-09-16: the funnel is one row per (student, milestone),
written once, private, and reachable from the billing role."""
import pytest
from sqlalchemy import Engine

from studybuddy_server import milestones


def test_a_milestone_is_recorded_once(app_engine: Engine, two_students) -> None:
    a, _ = two_students
    assert milestones.record(app_engine, a, "canvas_linked") is True
    assert milestones.record(app_engine, a, "canvas_linked") is False
    assert list(milestones.reached(app_engine, a)) == ["canvas_linked"]


def test_the_billing_role_can_record_paid(billing_engine: Engine, app_engine: Engine, two_students) -> None:
    a, _ = two_students
    assert milestones.record(billing_engine, a, "paid") is True
    assert "paid" in milestones.reached(app_engine, a)


def test_only_the_named_milestones_exist(app_engine: Engine, two_students) -> None:
    a, _ = two_students
    with pytest.raises(ValueError):
        milestones.record(app_engine, a, "made_up")


def test_one_students_milestones_are_invisible_to_another(app_engine: Engine, two_students) -> None:
    a, b = two_students
    milestones.record(app_engine, a, "signed_in")
    assert milestones.reached(app_engine, b) == {}


def test_the_app_role_cannot_record_for_another_student(app_engine: Engine, two_students) -> None:
    from sqlalchemy import text
    from studybuddy_server.db import student_scope
    a, b = two_students
    with student_scope(app_engine, a) as c:
        assert c.execute(text("SELECT record_milestone(:s, 'signed_in')"), {"s": b}).scalar() is None
    assert milestones.reached(app_engine, b) == {}
