"""The GPA card and attendance rows: arithmetic on what exists, gaps said
out loud, ceilings not forecasts."""
import json
from datetime import datetime

import pytest
from sqlalchemy import text

from studybuddy_server import dashboard, status
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401 - the fixture

POINTS = {"A": 4.0, "A-": 3.667, "B+": 3.333, "B": 3.0, "F": 0.0}
SCALE = [("A", 93.0), ("A-", 90.0), ("B+", 87.0), ("B", 83.0), ("F", 0.0)]


def _c(code, pct, credits=3.0, **kw):
    base = dict(name=code, scale=None, max_absences=None, attendance_policy=None,
                roll_call=(None, None), held=0)
    return status.CourseInput(code=code, percent=pct, credits=credits, **{**base, **kw})


def test_term_pace_and_ceiling():
    card = status.build([_c("ECO", 91.0), _c("PHY", 95.0, credits=4.0)], POINTS, SCALE,
                        prior_gpa=3.5, prior_credits=30)
    assert card.term_gpa == pytest.approx((3 * 3.667 + 4 * 4.0) / 7)
    assert card.cumulative_pace == pytest.approx((3.5 * 30 + card.term_gpa * 7) / 37)
    assert card.max_cumulative == pytest.approx((3.5 * 30 + 4.0 * 7) / 37)
    eco, phy = card.rows
    assert eco.figure == "91.0% A-" and eco.need == "93% for A" and eco.why == ["default scale"]
    assert phy.need == "top of the scale"
    assert any("1 of 2 scored classes already at the top" in n for n in card.notes)


def test_gaps_are_said_not_filled():
    card = status.build([_c("POL", None), _c("HES", 88.0, credits=None),
                         _c("JTH", 85.0, scale=[("A", 80.0), ("F", 0.0)])], POINTS, SCALE, None, 0)
    pol, hes, jth = card.rows
    assert pol.figure == "no score yet" and not pol.counted
    assert "credits unknown, not counted" in hes.why and not hes.counted
    assert jth.figure == "85.0% A" and "Canvas grading standard" in jth.why and jth.counted
    assert card.term_gpa == 4.0 and card.prior_gpa is None
    assert any("No prior record" in n for n in card.notes)
    assert any("Not in the term GPA" in n and "POL, HES" in n for n in card.notes)


def test_graded_items_without_a_canvas_total_are_not_no_score():
    # Canvas publishes no overall for the class (totals off), but Exam 1 is
    # graded: the row shows StudyBuddy's figure from the items, and the term GPA
    # still counts Canvas's published scores only (2026-11-08).
    card = status.build([_c("POL", None, items_percent=94.0, graded_items=(("Exam 1", 47.0, 50.0),),
                            synced_at=datetime(2026, 11, 7, 3, 0))], POINTS, SCALE, None, 0)
    (pol,) = card.rows
    assert pol.figure == "94.0% A" and pol.from_items and pol.percent == 94.0
    assert not pol.counted and card.term_gpa is None
    assert pol.graded_items == (("Exam 1", 47.0, 50.0),)
    assert any("from the graded items" in w for w in pol.why)


def test_graded_items_with_no_computable_figure_still_say_so():
    card = status.build([_c("ECO", None, graded_items=(("Bonus", 5.0, 0.0),))], POINTS, SCALE, None, 0)
    (eco,) = card.rows
    assert eco.figure != "no score yet" and "no overall published" in eco.figure
    assert "1 graded in Canvas" in eco.need and not eco.counted


def test_nothing_graded_says_when_studybuddy_last_synced():
    card = status.build([_c("POL", None, synced_at=datetime(2026, 11, 7, 3, 0)), _c("NEW", None)],
                        POINTS, SCALE, None, 0)
    pol, new = card.rows
    assert pol.figure == "no score yet" and "last synced 7 Nov, 03:00" in pol.need
    assert "Canvas has no current score" not in pol.need and "Canvas has no current score" not in new.need
    assert new.need == "no score recorded; not synced yet"


def test_the_card_reads_graded_items_when_canvas_publishes_no_total(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        cid = c.execute(text("SELECT canvas_course_id FROM courses co JOIN enrolments e ON e.course_id = co.id "
                             "WHERE e.student_id = :s"), {"s": sid}).scalar_one()
        # The enrolment carries no computed_current_score: Canvas publishes
        # no total for this course. Its graded items are in the snapshot.
        c.execute(text("UPDATE canvas_snapshots SET payload = :p WHERE student_id = :s AND endpoint = 'courses'"),
                  {"s": sid, "p": json.dumps({"id": cid, "apply_assignment_group_weights": True, "enrollments": [{}]})})
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'assignment_groups', 9, :c, :p)"),
                  {"s": sid, "c": cid, "p": json.dumps({"id": 9, "name": "Homework", "group_weight": 100.0, "rules": None})})
        for aid, name, score, possible in ((51, "Problem set 2", 18.0, 20.0), (52, "Problem set 3", 10.0, 10.0)):
            c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                           "VALUES (:s, 'assignments', :a, :c, :p)"),
                      {"s": sid, "a": aid, "c": cid, "p": json.dumps(
                          {"id": aid, "name": name, "assignment_group_id": 9, "points_possible": possible,
                           "submission": {"score": score, "workflow_state": "graded"}})})
    view = dashboard.load(app_engine, sid, datetime(2026, 10, 5, 12, 0))
    row = view.card.rows[0]
    assert row.from_items and row.figure.startswith("93.3%")          # (18+10) / (20+10), the one weighted group
    assert {n: e for n, e, _ in row.graded_items} == {"Problem set 2": 18.0, "Problem set 3": 10.0}
    assert row.synced_at is not None and not row.counted


def test_attendance_from_roll_call_and_the_syllabus():
    card = status.build([
        _c("PHY", 90.0, max_absences=3, roll_call=(90.0, 100.0), held=10),
        _c("ECO", 90.0, attendance_policy="More than two absences will lower your grade.",
           roll_call=(100.0, 100.0), held=4),
        _c("POL", 90.0, held=5),
        _c("NEW", 90.0, held=0),
    ], POINTS, SCALE, None, 0)
    phy, eco, pol, new = card.rows
    assert phy.attendance == "2 left" and phy.tone == "clear" and "10 classes so far, 1 missed" in phy.attendance_detail
    assert "90% attendance" in phy.attendance_detail and "allows 3" in phy.attendance_detail
    assert eco.attendance == "2 left" and "none missed" in eco.attendance_detail
    assert pol.attendance == "not stated" and "no attendance record in Canvas" in pol.attendance_detail
    assert new.attendance_detail.startswith("no classes yet")


def test_the_status_tab_reads_credits_scale_and_roll_call(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO student_facts (student_id, timetable, prior_gpa, prior_credits) "
                       "VALUES (:s, :t, 3.6, 45)"),
                  {"s": sid, "t": json.dumps([{"course_code": "PHY-1021", "days": ["MO", "WE"], "start": "10:00",
                                                "end": "11:15", "credits": 4}])})
        cid = c.execute(text("SELECT canvas_course_id FROM courses co JOIN enrolments e ON e.course_id = co.id "
                             "WHERE e.student_id = :s"), {"s": sid}).scalar_one()
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'assignments', 77, :c, :p)"),
                  {"s": sid, "c": cid, "p": json.dumps({"id": 77, "name": "Roll Call Attendance",
                                                        "points_possible": 100, "submission": {"score": 80}})})
    with owner_engine.begin() as c:
        c.execute(text("UPDATE courses SET grading_scale = '[[\"A\", 90], [\"B\", 80], [\"F\", 0]]' "
                       "WHERE canvas_course_id = :c"), {"c": cid})
    now = datetime(2026, 10, 5, 12, 0)     # six weeks in: several Monday/Wednesday classes held
    view = dashboard.load(app_engine, sid, now)
    page = dashboard._tab_status(view)     # Status is shelved (2026-09-29), still tested
    row = view.card.rows[0]
    assert row.figure == "91.5% A" and "Canvas grading standard" in row.why and row.counted
    assert view.card.term_credits == 4.0 and view.card.prior_gpa == pytest.approx(3.6)
    assert view.card.max_cumulative == pytest.approx((3.6 * 45 + 4.0 * 4) / 49)
    assert row.attendance_detail.startswith(f"{row.attendance_detail.split()[0]} classes so far") and "missed" in row.attendance_detail
    assert int(row.attendance_detail.split()[0]) >= 4   # MO/WE from 26 Aug, minus the September holidays
    assert "if it ended today" in page and "4 credits between them" in page and "How it is weighed" in page
    assert "Roll Call" in page


def test_ingest_stores_the_canvas_grading_standard(owner_engine, app_engine):
    from studybuddy_server import ingest
    from tests.server.test_ingest import FakeCanvas, _linked_student
    import base64, os
    from studybuddy_server import crypto
    keys = crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode())

    class WithScale(FakeCanvas):
        def course_settings(self, cid):
            return {"grading_standard_enabled": cid == "101", "grading_standard_id": 7}

        def paginate(self, path, **params):
            return iter([{"id": 7, "grading_scheme": [{"name": "A", "value": 0.9}, {"name": "B", "value": 0.8},
                                                      {"name": "F", "value": 0.0}]}])
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, WithScale())
    with owner_engine.connect() as c:
        scales = dict(c.execute(text("SELECT canvas_course_id, grading_scale FROM courses "
                                     "WHERE canvas_course_id IN (101, 102)")).all())
    assert scales[101] == [["A", 90.0], ["B", 80.0], ["F", 0.0]] and scales[102] is None
