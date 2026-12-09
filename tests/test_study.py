"""Backward-planned study blocks.

Most of these pin refusals and constraints rather than happy paths, because the
ways this feature can be wrong are worse than it being absent: a plan built on
an invented weight, a night-before cram, or a study block on Yom Kippur.
"""
from datetime import date, datetime, timedelta

import pytest

from studybuddy.study import (
    Assessment, HOURS_PER_WEIGHT_POINT, INTERVALS, MAX_SESSION, MIN_SESSION,
    StudySession, plan, session_days, total_hours,
)

TODAY = date(2026, 10, 1)
EXAM = date(2026, 11, 1)


def _exam(weight=20.0, on=EXAM, course="POL-1301", title="Midterm"):
    return Assessment(course=course, title=title, on=on, weight_pct=weight)


def test_hours_come_from_the_grade_weight():
    assert total_hours(20.0) == round(20.0 * HOURS_PER_WEIGHT_POINT, 2)


@pytest.mark.parametrize("weight", [None, 0, -5])
def test_an_unknown_weight_is_refused_not_guessed(weight):
    """A plan built on an invented weight looks exactly as confident as one
    built on a real one."""
    assert total_hours(weight) is None
    assert plan(_exam(weight=weight), TODAY, blocked=set()) == []


def test_sessions_are_spread_not_stacked_the_night_before():
    sessions = plan(_exam(), TODAY, blocked=set())
    assert len(sessions) == len(INTERVALS)
    assert sorted(s.days_before for s in sessions) == sorted(INTERVALS)


def test_no_session_is_ever_placed_on_an_observance_day():
    """data/yu-no-class-days.json is mostly Yom Kippur, Sukkot and the fasts.
    A study block there is not a scheduling bug, it is an offensive one."""
    blocked = {(EXAM - timedelta(days=g)).isoformat() for g in INTERVALS}
    for s in plan(_exam(), TODAY, blocked=blocked):
        assert s.start.date().isoformat() not in blocked


def test_a_blocked_day_shifts_earlier_not_later():
    """Later would eat the days nearest the exam."""
    clash = (EXAM - timedelta(days=7)).isoformat()
    days = session_days(EXAM, TODAY, blocked={clash})
    moved = [d for d, before in days if before == 8]
    assert moved, "the 7-day session should have moved to 8 days before"


def test_intervals_already_past_are_dropped():
    """Planning a session for last Tuesday helps nobody."""
    soon = TODAY + timedelta(days=2)
    days = session_days(soon, TODAY, blocked=set())
    assert all(d >= TODAY for d, _ in days)
    assert all(before <= 2 for _, before in days)


def test_an_assessment_today_or_in_the_past_is_not_planned():
    assert plan(_exam(on=TODAY), TODAY, blocked=set()) == []
    assert plan(_exam(on=TODAY - timedelta(days=1)), TODAY, blocked=set()) == []


def test_a_session_is_never_absurdly_short_or_long():
    for weight in (1.0, 60.0):
        for s in plan(_exam(weight=weight), TODAY, blocked=set()):
            assert MIN_SESSION <= (s.end - s.start) <= MAX_SESSION


def test_a_heavier_assessment_gets_more_total_time():
    light = plan(_exam(weight=10.0), TODAY, blocked=set())
    heavy = plan(_exam(weight=50.0), TODAY, blocked=set())
    assert sum((s.end - s.start).total_seconds() for s in heavy) > \
           sum((s.end - s.start).total_seconds() for s in light)


def test_two_sessions_never_land_on_the_same_day():
    """Shifting off a blocked day must not collide with another session."""
    blocked = {(EXAM - timedelta(days=3)).isoformat()}
    days = session_days(EXAM, TODAY, blocked=blocked)
    assert len({d for d, _ in days}) == len(days)


def test_the_summary_names_the_course_and_the_assessment():
    s = plan(_exam(), TODAY, blocked=set())[0]
    assert s.summary == "Study: POL-1301 — Midterm"


def test_everything_blocked_right_up_to_today_yields_no_plan():
    """Refusing beats inventing a slot that does not exist."""
    blocked = {(TODAY + timedelta(days=i)).isoformat() for i in range(0, 40)}
    assert plan(_exam(), TODAY, blocked=blocked) == []


def test_same_night_sessions_are_laid_end_to_end_not_stacked():
    """Two exams in one week both want 20:00. Overlapping blocks are visibly
    wrong, and a calendar Ari stops trusting stops being used."""
    from studybuddy.study import deconflict
    a = plan(_exam(weight=60.0, course="POL-2290", title="Final"), TODAY, set())
    b = plan(_exam(weight=35.0, course="MAT-1412", title="Midterm"), TODAY, set())
    laid = deconflict(a + b)
    for day in {s.start.date() for s in laid}:
        same = sorted((s for s in laid if s.start.date() == day), key=lambda s: s.start)
        for earlier, later in zip(same, same[1:]):
            assert earlier.end <= later.start, "sessions overlap"


def test_nothing_is_scheduled_absurdly_late():
    """A block at 1am will not happen; dropping it and saying so is honest."""
    from studybuddy.study import EVENING_LATEST, deconflict
    many = []
    for i in range(8):
        many += plan(_exam(weight=60.0, title=f"Exam {i}"), TODAY, set())
    for s in deconflict(many):
        assert s.start.hour < EVENING_LATEST


def test_sessions_that_do_not_fit_are_counted_not_hidden():
    from studybuddy.study import deconflict, dropped_for_space
    many = []
    for i in range(8):
        many += plan(_exam(weight=60.0, title=f"Exam {i}"), TODAY, set())
    laid = deconflict(many)
    assert dropped_for_space(many, laid) == len(many) - len(laid) >= 0


def test_deconflict_preserves_session_length():
    from studybuddy.study import deconflict
    original = plan(_exam(weight=60.0), TODAY, set())
    for before, after in zip(original, deconflict(original)):
        assert (after.end - after.start) == (before.end - before.start)


class _Busy:
    def __init__(self, start, end):
        self.start, self.end = start, end


def test_a_session_never_lands_on_a_class():
    """Class blocks come straight from calendar_sync, so this is the real
    timetable, not an approximation of it."""
    from datetime import datetime
    day = EXAM - timedelta(days=14)
    lecture = _Busy(datetime.combine(day, datetime.min.time()) + timedelta(hours=20),
                    datetime.combine(day, datetime.min.time()) + timedelta(hours=21))
    for s in plan(_exam(), TODAY, set(), busy=[lecture]):
        assert not (s.start < lecture.end and s.end > lecture.start)


def test_a_session_starts_after_a_clashing_class_rather_than_being_lost():
    from datetime import datetime
    day = EXAM - timedelta(days=14)
    base = datetime.combine(day, datetime.min.time())
    lecture = _Busy(base + timedelta(hours=20), base + timedelta(hours=21))
    same_day = [s for s in plan(_exam(), TODAY, set(), busy=[lecture])
                if s.start.date() == day]
    assert same_day and same_day[0].start >= lecture.end


def test_shabbat_is_skipped_when_the_option_is_off():
    """Ari's choice, not an assumption: default is that he does study."""
    from studybuddy.shabbat import overlaps_shabbat
    # An exam positioned so a session falls on a Friday night.
    exam = date(2026, 9, 18)
    sessions = plan(_exam(on=exam), date(2026, 9, 1), set(), study_on_shabbat=False)
    for s in sessions:
        assert not overlaps_shabbat(s.start, s.end)


def test_shabbat_is_allowed_when_the_option_is_on():
    on = plan(_exam(on=date(2026, 9, 18)), date(2026, 9, 1), set(), study_on_shabbat=True)
    off = plan(_exam(on=date(2026, 9, 18)), date(2026, 9, 1), set(), study_on_shabbat=False)
    assert len(on) >= len(off)


def test_a_fully_booked_evening_drops_only_that_session():
    """One lost evening must not cost the whole plan."""
    from datetime import datetime
    day = EXAM - timedelta(days=14)
    base = datetime.combine(day, datetime.min.time())
    all_evening = _Busy(base + timedelta(hours=19), base + timedelta(hours=23, minutes=59))
    sessions = plan(_exam(), TODAY, set(), busy=[all_evening])
    assert sessions and all(s.start.date() != day for s in sessions)


def test_a_saturday_session_moves_past_nightfall_rather_than_being_lost():
    """Shabbat ends on Saturday evening, so the night is often still usable.
    Dropping it would cost the session nearest the exam."""
    from studybuddy.shabbat import overlaps_shabbat, shabbat_window
    exam = date(2026, 9, 6)                       # Sunday; 1-day session is Sat
    sessions = plan(_exam(on=exam, weight=60.0), date(2026, 8, 25), set(),
                    study_on_shabbat=False)
    saturday = [s for s in sessions if s.start.weekday() == 5]
    assert saturday, "the Saturday session should survive, moved later"
    _, ends = shabbat_window(date(2026, 9, 4))
    assert saturday[0].start >= ends
    assert not overlaps_shabbat(saturday[0].start, saturday[0].end)


def test_a_friday_night_session_cannot_be_moved_and_is_dropped():
    """Friday's window runs to Saturday night -- there is nowhere later to go."""
    from studybuddy.shabbat import overlaps_shabbat
    exam = date(2026, 9, 5)                       # Saturday; 1-day session is Fri
    for s in plan(_exam(on=exam, weight=60.0), date(2026, 8, 25), set(),
                  study_on_shabbat=False):
        assert not overlaps_shabbat(s.start, s.end)


def test_a_blocked_evening_moves_the_session_rather_than_dropping_it():
    """It used to vanish. Every Friday block disappeared once Shabbat was
    switched off -- the hours were lost, not rescheduled, which is the
    opposite of what a study plan is for."""
    from datetime import date, timedelta
    from studybuddy.study import Assessment, plan

    today = date(2026, 9, 1)
    exam = date(2026, 9, 19)                      # a Saturday
    got = plan(Assessment(course="POL-1101", title="Midterm", on=exam,
                          weight_pct=25.0),
               today, blocked=set(), study_on_shabbat=False)
    assert len(got) == 4, "a session was dropped instead of moved"
    assert not any(s.start.weekday() == 4 and s.start.hour >= 19 for s in got), \
        "a session was left inside the Friday-night window"


def test_the_same_plan_with_shabbat_allowed_uses_the_friday():
    from datetime import date
    from studybuddy.study import Assessment, plan

    got = plan(Assessment(course="POL-1101", title="Midterm",
                          on=date(2026, 9, 19), weight_pct=25.0),
               date(2026, 9, 1), blocked=set(), study_on_shabbat=True)
    assert any(s.start.weekday() == 4 for s in got)


def test_a_moved_session_never_lands_after_its_intended_day():
    """Later is closer to the assessment: it eats the lead time the spacing
    exists to create, and can run past the assessment entirely."""
    from datetime import date, timedelta
    from studybuddy.study import Assessment, plan

    exam = date(2026, 9, 19)
    got = plan(Assessment(course="POL-1101", title="Midterm", on=exam,
                          weight_pct=25.0),
               date(2026, 9, 1), blocked=set(), study_on_shabbat=False)
    for session in got:
        assert session.start.date() < exam


def test_two_sessions_never_land_on_the_same_evening():
    """Walking back to find room must not stack two blocks on one night."""
    from datetime import date
    from studybuddy.study import Assessment, plan

    got = plan(Assessment(course="POL-1101", title="Midterm",
                          on=date(2026, 9, 19), weight_pct=25.0),
               date(2026, 9, 1), blocked=set(), study_on_shabbat=False)
    days = [s.start.date() for s in got]
    assert len(days) == len(set(days))


# ---- one deadline, two sources -----------------------------------------------
# A syllabus key_date and the Canvas assignment for it are the same deadline.
# Planned twice, it gets twice the study time, which is exactly the hour cost
# this tool exists to avoid. Canvas wins on a collision: it is the live
# source, and the syllabus date stays only as the fallback for what Canvas
# has not posted yet.

from studybuddy.study import merge_assessments


def test_a_syllabus_date_canvas_also_has_is_dropped():
    syllabus = [_exam(on=date(2026, 10, 13), course="FYWR-1020",
                      title="Personal Narrative Essay -- first draft due")]
    canvas = [_exam(on=date(2026, 10, 13), course="FYWR-1020",
                    title="The Personal Narrative Essay (first draft)")]
    got = merge_assessments(syllabus, canvas)
    assert [a.title for a in got] == ["The Personal Narrative Essay (first draft)"]


def test_a_syllabus_date_canvas_lacks_is_kept():
    syllabus = [_exam(on=date(2026, 12, 17), course="FYWR-1020", title="Rogerian first draft")]
    canvas = [_exam(on=date(2026, 10, 13), course="FYWR-1020", title="Personal Narrative")]
    assert [a.title for a in merge_assessments(syllabus, canvas)] == [
        "Personal Narrative", "Rogerian first draft"]


def test_two_syllabus_rows_on_one_day_both_survive_when_canvas_has_neither():
    """An exam and a project due the same day are two things to study for."""
    syllabus = [_exam(on=date(2026, 11, 5), course="POL-1301", title="Midterm"),
                _exam(on=date(2026, 11, 5), course="POL-1301", title="Policy brief")]
    assert [a.title for a in merge_assessments(syllabus, [])] == ["Midterm", "Policy brief"]


def test_canvas_claims_every_syllabus_row_on_that_day():
    syllabus = [_exam(on=date(2026, 10, 13), course="FYWR-1020", title="Draft due"),
                _exam(on=date(2026, 10, 13), course="FYWR-1020", title="Workshop")]
    canvas = [_exam(on=date(2026, 10, 13), course="FYWR-1020", title="The Personal Narrative Essay (first draft)")]
    assert [a.title for a in merge_assessments(syllabus, canvas)] == [
        "The Personal Narrative Essay (first draft)"]


def test_a_canvas_weight_is_never_overwritten_by_the_syllabus():
    syllabus = [_exam(on=date(2026, 10, 13), course="FYWR-1020", title="Essay", weight=20.0)]
    canvas = [_exam(on=date(2026, 10, 13), course="FYWR-1020", title="Essay draft", weight=5.0)]
    assert merge_assessments(syllabus, canvas)[0].weight_pct == 5.0


def test_the_same_date_in_another_course_is_not_a_collision():
    syllabus = [_exam(on=date(2026, 10, 13), course="ECO-1010", title="Exam 1")]
    canvas = [_exam(on=date(2026, 10, 13), course="FYWR-1020", title="Personal Narrative")]
    assert len(merge_assessments(syllabus, canvas)) == 2


def test_canvas_items_are_never_merged_with_each_other():
    """Two Canvas assignments due the same day are two assignments."""
    canvas = [_exam(on=date(2026, 9, 15), course="FYWR-1020", title="Weekly Writing #1"),
              _exam(on=date(2026, 9, 15), course="FYWR-1020", title="Reading due 09/15")]
    assert len(merge_assessments([], canvas)) == 2


def test_the_syllabus_weight_survives_when_canvas_has_none():
    """Canvas wins the row, but a weight the syllabus knew is not thrown away
    with it: an unknown weight refuses to plan, and the deadline is real."""
    syllabus = [_exam(on=date(2026, 10, 13), course="FYWR-1020", title="Personal Narrative Essay", weight=20.0)]
    canvas = [_exam(on=date(2026, 10, 13), course="FYWR-1020", title="The Personal Narrative Essay (first draft)", weight=None)]
    got = merge_assessments(syllabus, canvas)
    assert len(got) == 1 and got[0].weight_pct == 20.0


def test_an_ambiguous_syllabus_weight_is_not_carried():
    """Two syllabus rows, two weights, one unweighted Canvas row: which
    weight is a guess, and a guessed weight sizes the wrong assignment. Left
    unknown, which the planner refuses rather than invents."""
    syllabus = [_exam(on=date(2026, 11, 5), course="POL-1301", title="Midterm", weight=30.0),
                _exam(on=date(2026, 11, 5), course="POL-1301", title="Policy brief", weight=10.0)]
    canvas = [_exam(on=date(2026, 11, 5), course="POL-1301", title="Policy brief", weight=None)]
    got = merge_assessments(syllabus, canvas)
    assert [a.title for a in got] == ["Policy brief"] and got[0].weight_pct is None


def test_two_unweighted_canvas_rows_do_not_both_take_one_syllabus_weight():
    syllabus = [_exam(on=date(2026, 9, 15), course="FYWR-1020", title="Weekly Writing (1)", weight=15.0)]
    canvas = [_exam(on=date(2026, 9, 15), course="FYWR-1020", title="Weekly Writing #1", weight=None),
              _exam(on=date(2026, 9, 15), course="FYWR-1020", title="Reading due 09/15", weight=None)]
    got = merge_assessments(syllabus, canvas)
    assert [a.weight_pct for a in got] == [None, None]


def test_same_day_syllabus_rows_with_one_weight_between_them_still_carry_it():
    syllabus = [_exam(on=date(2026, 11, 5), course="POL-1301", title="Midterm", weight=30.0),
                _exam(on=date(2026, 11, 5), course="POL-1301", title="Midterm (room TBA)", weight=None)]
    canvas = [_exam(on=date(2026, 11, 5), course="POL-1301", title="Midterm exam", weight=None)]
    assert merge_assessments(syllabus, canvas)[0].weight_pct == 30.0


# ---- the Canvas side, end to end -----------------------------------------------
# Course code and date normalisation are what make the merge key match at all.

def test_canvas_rows_are_keyed_the_way_extracts_are(monkeypatch):
    import sys, pathlib as _pl
    sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "scripts"))
    import study_plan
    import studybuddy.canvas_client as cc

    class FakeClient:
        def active_courses(self):
            return [{"id": 80120, "course_code": "fywr-1020-361"}]

        def assignments(self, course_id):
            # 03:59Z on the 14th is 23:59 in New York on the 13th.
            return [{"name": "The Personal Narrative Essay (first draft)",
                     "due_at": "2026-10-14T03:59:00Z"},
                    {"name": "undated", "due_at": None}]

    monkeypatch.setattr(cc, "CanvasClient", FakeClient)
    monkeypatch.setattr(study_plan, "load_extract", lambda code: None)
    monkeypatch.setenv("TZ", "UTC")
    got = study_plan.assessments_from_canvas()
    assert [(a.course, a.on, a.weight_pct) for a in got] == [
        ("FYWR-1020", date(2026, 10, 13), None)]


def test_study_never_lands_on_a_later_meeting_of_a_weekly_class():
    """A class block is ONE recurring event, so read literally it blocked the
    term's first meeting and nothing after it -- and a morning plan was booked
    straight over every later lecture. Regression for 2026-09-19."""
    from studybuddy.calendar_sync import class_events
    from studybuddy.extract.syllabus import SyllabusExtract
    from studybuddy.study import deconflict

    extract = SyllabusExtract(
        course_name="Physics I", components=[{"name": "Final", "weight_pct": 70.0}], key_dates=[],
        meeting_times=[{"days": ["MO", "WE"], "start": "07:30", "end": "08:45"}],
        term_start="2026-08-26", term_end="2026-12-18")
    today, final = date(2026, 11, 20), date(2026, 12, 15)
    busy = [b for b in class_events(extract, "PHY", today) if not b.all_day]
    assert len(busy) == 1 and busy[0].rrule, "one recurring master, as always"

    sessions = deconflict(
        plan(_exam(weight=70.0, on=final, course="PHY", title="Final"), today, set(),
             start_hour=7, latest=12, busy=busy),
        latest=12, busy=busy)
    assert sessions
    for s in sessions:
        if s.start.weekday() in (0, 2):        # a Monday or Wednesday it meets
            klass_start = datetime.combine(s.start.date(), datetime.min.time()).replace(hour=7, minute=30)
            klass_end = klass_start + timedelta(minutes=75)
            assert not (s.start < klass_end and s.end > klass_start), \
                f"study block {s.start} overlaps the 07:30 class"


def test_a_plain_busy_object_without_a_rule_still_works():
    """`busy` is duck-typed; expanding must not demand a CalendarEvent."""
    from types import SimpleNamespace
    from studybuddy.study import busy_blocks
    block = SimpleNamespace(start=datetime(2026, 10, 5, 20, 0), end=datetime(2026, 10, 5, 21, 0))
    assert busy_blocks([block], date(2026, 10, 1), date(2026, 10, 31)) == [block]


def _ends_by_midnight(session) -> bool:
    """A block may end AT midnight -- that is the edge of its own evening --
    but never past it, which would file small-hours study under the day
    before."""
    from datetime import time as _time
    midnight = datetime.combine(session.start.date(), _time.min) + timedelta(days=1)
    return session.end <= midnight


def test_a_block_that_cannot_finish_before_midnight_is_dropped_not_spilled():
    """`latest` bounded only the START, so a two-hour block pushed to 22:30
    was placed 22:30-00:30 -- filed under the previous day, days_before still
    claiming the old gap -- and the search then carried on into the small
    hours with begins.hour back at 0. Every new test until this one used a
    roomy evening, which is why it survived. Regression for 2026-09-19."""
    from types import SimpleNamespace
    from studybuddy.study import deconflict, dropped_for_space
    evening = SimpleNamespace(start=datetime(2026, 10, 6, 20, 0),
                              end=datetime(2026, 10, 6, 22, 30))
    night = [StudySession("POL", "Final", datetime(2026, 10, 6, 20, 0),
                          datetime(2026, 10, 6, 22, 0), 7),
             StudySession("MAT", "Midterm", datetime(2026, 10, 6, 20, 0),
                          datetime(2026, 10, 6, 22, 0), 7)]
    kept = deconflict(night, latest=23, busy=[evening])
    assert all(_ends_by_midnight(k) for k in kept), "a block ran past midnight"
    assert all(k.start.hour < 23 for k in kept)
    assert dropped_for_space(night, kept) == len(night) - len(kept)


def test_a_crowded_evening_drops_blocks_rather_than_stacking_the_small_hours():
    """Three two-hour sessions cannot share one evening. What does not fit is
    dropped and counted, never pushed to 1am."""
    from studybuddy.study import deconflict, dropped_for_space
    night = [StudySession(f"C{i}", f"Exam {i}", datetime(2026, 10, 6, 20, 0),
                          datetime(2026, 10, 6, 22, 0), 7) for i in range(3)]
    kept = deconflict(night, latest=23)
    assert kept, "the evening is not wasted entirely"
    assert all(k.start.date() == date(2026, 10, 6) and _ends_by_midnight(k) for k in kept)
    same = sorted(kept, key=lambda s: s.start)
    for earlier, later in zip(same, same[1:]):
        assert earlier.end <= later.start
    assert dropped_for_space(night, kept) > 0, "three 2h blocks cannot all fit"
