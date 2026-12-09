"""When in the day study is placed: morning, afternoon or evening.

Built 2026-09-06 the way the Shabbat decision is built. The planner has
always had a study-time preference -- two hand-edited hour keys in
data/study-preferences.json -- but nothing could change it from the board or
the command line, and the key names assumed the evening. `study_window`
names one of three presets; "evening" resolves to the two hour keys the file
already carries, so a file that never named a window plans exactly as before.
"""
import json
import pathlib
import sys
from datetime import date, time

import pytest

from studybuddy.study import (Assessment, STUDY_WINDOWS, deconflict, plan,
                         window_hours, window_name)

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import study_plan  # noqa: E402

TODAY = date(2026, 10, 1)
EXAM = date(2026, 11, 4)          # a Wednesday: no session lands on Shabbat


def _prefs_file(tmp_path, **overrides):
    body = {"_comment": ["written for a human"], "study_on_shabbat": False,
            "evening_start_hour": 20, "latest_start_hour": 23,
            "hours_per_weight_point": 0.15}
    body.update(overrides)
    path = tmp_path / "study-preferences.json"
    path.write_text(json.dumps(body, indent=2))
    return path


def _exam(weight=40.0):
    return Assessment(course="POL-1301", title="Midterm", on=EXAM, weight_pct=weight)


# The presets --------------------------------------------------------------

def test_the_three_windows_exist_and_evening_is_the_default():
    assert set(STUDY_WINDOWS) == {"morning", "afternoon", "evening"}
    assert window_hours({"evening_start_hour": 20, "latest_start_hour": 23}) == (20, 23)


def test_evening_takes_the_hours_the_file_already_had():
    prefs = {"study_window": "evening", "evening_start_hour": 21, "latest_start_hour": 22}
    assert window_hours(prefs) == (21, 22)


@pytest.mark.parametrize("name, start, latest", [("morning", 7, 12),
                                                  ("afternoon", 13, 18)])
def test_morning_and_afternoon_are_fixed_windows(name, start, latest):
    prefs = {"study_window": name, "evening_start_hour": 20, "latest_start_hour": 23}
    assert window_hours(prefs) == (start, latest)


@pytest.mark.parametrize("value", ["dawn", [], {}, 7, None])
def test_an_unknown_window_falls_back_to_evening_rather_than_crashing(value):
    prefs = {"study_window": value, "evening_start_hour": 20, "latest_start_hour": 23}
    assert window_hours(prefs) == (20, 23)
    assert window_name(prefs) == "evening"


# The planner honours it ---------------------------------------------------

def test_a_morning_window_places_every_block_in_the_morning():
    sessions = plan(_exam(), TODAY, set(), start_hour=7, latest=12)
    assert sessions
    for s in sessions:
        assert s.start.hour >= 7 and s.start.hour < 12, s.start


def test_deconflict_keeps_morning_blocks_in_the_morning():
    """deconflict() used to be called with the evening defaults by both the
    script and the board. Invisible while the file said 20 and 23; with a
    morning window it dragged every 07:00 block to 20:00."""
    a = plan(_exam(), TODAY, set(), start_hour=7, latest=12)
    b = plan(Assessment(course="ECO-1010", title="Quiz", on=EXAM, weight_pct=20.0),
             TODAY, set(), start_hour=7, latest=12)
    laid = deconflict(a + b, latest=12)
    assert laid
    for s in laid:
        assert 7 <= s.start.hour < 12, s.start


def test_deconflict_keeps_a_block_where_plan_moved_it_past_a_class():
    """plan() steps a block past a class; deconflict() snapped the day's
    first block back to the window's opening hour, onto the class."""
    from datetime import datetime, timedelta
    from types import SimpleNamespace
    busy = [SimpleNamespace(start=datetime.combine(TODAY + timedelta(days=n), time(7)),
                            end=datetime.combine(TODAY + timedelta(days=n), time(9)))
            for n in range((EXAM - TODAY).days + 1)]
    planned = plan(_exam(), TODAY, set(), start_hour=7, latest=12, busy=busy)
    assert planned and all(s.start.hour == 9 for s in planned), planned
    laid = deconflict(planned, latest=12)
    assert [s.start for s in laid] == [s.start for s in planned]


def test_a_pushed_block_is_moved_past_a_class_not_laid_on_it():
    """Two exams' blocks on one morning: the second is laid at the first's
    end. That end was never checked against the calendar, and morning is
    when the lectures are."""
    from datetime import datetime, timedelta
    from types import SimpleNamespace
    busy = [SimpleNamespace(start=datetime.combine(TODAY + timedelta(days=n), time(9)),
                            end=datetime.combine(TODAY + timedelta(days=n), time(10)))
            for n in range((EXAM - TODAY).days + 1)]
    a = plan(_exam(60.0), TODAY, set(), start_hour=7, latest=12, busy=busy)
    b = plan(Assessment(course="ECO-1010", title="Quiz", on=EXAM, weight_pct=40.0),
             TODAY, set(), start_hour=7, latest=12, busy=busy)
    laid = deconflict(a + b, latest=12, busy=busy)
    assert laid
    for s in laid:
        assert not any(s.start < c.end and s.end > c.start for c in busy), s


def test_a_pushed_block_is_not_laid_into_shabbat():
    """Friday afternoon: the first block ends at 15:00, the second was laid
    from there and ran into candle lighting. The evening window never met
    this because 20:00 on a Friday is already Shabbat."""
    from studybuddy.shabbat import overlaps_shabbat
    exam = date(2026, 12, 12)                          # a Saturday
    a = plan(Assessment(course="POL-1301", title="Final", on=exam, weight_pct=40.0),
             date(2026, 11, 20), set(), start_hour=13, latest=18, study_on_shabbat=False)
    b = plan(Assessment(course="ECO-1010", title="Final", on=exam, weight_pct=40.0),
             date(2026, 11, 20), set(), start_hour=13, latest=18, study_on_shabbat=False)
    assert any(s.start.date() == date(2026, 12, 11) for s in a + b), "no Friday block to test"
    laid = deconflict(a + b, latest=18, study_on_shabbat=False)
    for s in laid:
        assert not overlaps_shabbat(s.start, s.end), s


def test_a_block_placed_early_keeps_its_slot_behind_a_later_one():
    """Sorted by lead time alone, a block plan() had placed at 07:00 was
    pushed to the end of a block placed at 10:00 and dropped, though its
    own slot was free."""
    from datetime import datetime, timedelta
    from studybuddy.study import StudySession
    day = TODAY + timedelta(days=3)
    late = StudySession(course="POL-1301", title="Midterm", days_before=5,
                        start=datetime.combine(day, time(10)),
                        end=datetime.combine(day, time(12)))
    early = StudySession(course="ECO-1010", title="Quiz", days_before=3,
                         start=datetime.combine(day, time(7)),
                         end=datetime.combine(day, time(7, 45)))
    laid = deconflict([late, early], latest=12)
    assert [(s.title, s.start.hour) for s in laid] == [("Quiz", 7), ("Midterm", 10)]


def test_the_evening_window_plans_exactly_as_before():
    before = plan(_exam(), TODAY, set())
    start, latest = window_hours({"evening_start_hour": 20, "latest_start_hour": 23})
    after = plan(_exam(), TODAY, set(), start_hour=start, latest=latest)
    assert before == after


# The command -------------------------------------------------------------

@pytest.mark.parametrize("argv, expected", [
    (["study_plan.py"], None),
    (["study_plan.py", "--shabbat", "on"], None),
    (["study_plan.py", "--window", "morning"], "morning"),
    (["study_plan.py", "--window", "Afternoon"], "afternoon"),
    (["study_plan.py", "--write", "--window", "evening"], "evening"),
])
def test_the_window_flag_parses(argv, expected):
    assert study_plan.window_flag(argv) == expected


@pytest.mark.parametrize("argv", [
    ["study_plan.py", "--window"],
    ["study_plan.py", "--window", "night"],
    ["study_plan.py", "--window", "--write"],
])
def test_an_unknown_window_is_refused_not_guessed(argv):
    with pytest.raises(ValueError):
        study_plan.window_flag(argv)


def test_the_window_is_written_and_read_back(tmp_path, monkeypatch):
    path = _prefs_file(tmp_path)
    monkeypatch.setattr(study_plan, "PREFS", path)
    assert study_plan.preferences()["study_window"] == "evening"
    study_plan.set_window("morning", path)
    assert study_plan.preferences()["study_window"] == "morning"


def test_saving_the_window_keeps_everything_else_in_the_file(tmp_path):
    path = _prefs_file(tmp_path, evening_start_hour=21, study_on_shabbat=True)
    study_plan.set_window("afternoon", path)
    after = json.loads(path.read_text())
    assert after["_comment"] == ["written for a human"]
    assert after["evening_start_hour"] == 21
    assert after["study_on_shabbat"] is True
    assert after["study_window"] == "afternoon"


def test_the_saved_window_changes_when_blocks_land(tmp_path, monkeypatch):
    path = _prefs_file(tmp_path)
    monkeypatch.setattr(study_plan, "PREFS", path)

    def hours(name):
        study_plan.set_window(name, path)
        prefs = study_plan.preferences()
        start, latest = window_hours(prefs)
        return {s.start.hour for s in plan(_exam(), TODAY, set(),
                                           start_hour=start, latest=latest)}

    assert hours("morning") <= set(range(7, 12))
    assert hours("evening") <= set(range(20, 23))


def test_the_settings_card_carries_the_window_control_not_the_command():
    """RETRACTED 2026-09-07: the panel no longer names `--window`; the
    control on the Settings card is the way. See
    decisions/2026-09-07-preferences-live-in-a-settings-card.md."""
    import build_dashboard as bd
    assert "study_plan.py --window" not in bd.study_panel([], date.today())
    assert "id=swctl" in bd.settings_panel()


def test_setting_the_window_rebuilds_the_board_when_there_is_something_to_plan(tmp_path, monkeypatch):
    """The nothing-to-plan branch rebuilt on --window; the normal branch was
    still gated on the Shabbat flag alone, so the page kept the old times."""
    import types
    path = _prefs_file(tmp_path)
    monkeypatch.setattr(study_plan, "PREFS", path)
    monkeypatch.setattr(study_plan, "ROOT", tmp_path)     # the save message is relative to it
    monkeypatch.setattr(study_plan, "PHONE_DECISION", tmp_path / "shabbat.txt")
    monkeypatch.setattr(study_plan, "blocked_days", lambda: set())
    monkeypatch.setattr(study_plan, "class_blocks", lambda: [])
    monkeypatch.setattr(study_plan, "assessments_from_syllabi", lambda: [_exam()])
    monkeypatch.setattr(study_plan, "assessments_from_canvas", lambda: [])
    monkeypatch.setattr(study_plan, "date", types.SimpleNamespace(today=lambda: TODAY))
    rebuilt = []
    monkeypatch.setitem(sys.modules, "build_dashboard",
                        types.SimpleNamespace(main=lambda: rebuilt.append(True)))
    monkeypatch.setattr(sys, "argv", ["study_plan.py", "--window", "morning"])
    assert study_plan.main() == 10
    assert rebuilt == [True]
    assert json.loads(path.read_text())["study_window"] == "morning"
