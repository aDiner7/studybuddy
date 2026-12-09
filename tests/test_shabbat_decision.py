"""The Shabbat decision: saved where the planner reads it, and honoured.

REBUILT 2026-09-02 as a command. The checkbox on the page could neither keep
the decision (every client-side store is refused on the origin Ari reads the
page from) nor act on it (it never reached the planner). A decision that has
to change what gets scheduled has to land in the file the scheduler reads.
"""
import json
import pathlib
import sys
from datetime import date, datetime

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import study_plan  # noqa: E402


def _prefs_file(tmp_path, **overrides):
    body = {"_comment": ["written for a human"], "study_on_shabbat": False,
            "evening_start_hour": 20, "latest_start_hour": 23,
            "hours_per_weight_point": 0.15}
    body.update(overrides)
    path = tmp_path / "study-preferences.json"
    path.write_text(json.dumps(body, indent=2))
    return path


def test_the_decision_is_written_to_the_preferences_file(tmp_path):
    path = _prefs_file(tmp_path)
    study_plan.set_shabbat(True, path)
    assert json.loads(path.read_text())["study_on_shabbat"] is True
    study_plan.set_shabbat(False, path)
    assert json.loads(path.read_text())["study_on_shabbat"] is False


def test_saving_the_decision_keeps_everything_else_in_the_file(tmp_path):
    """The file carries a comment block for a human and three other tunables.
    A save that dropped them to set one flag is damage noticed a month later."""
    path = _prefs_file(tmp_path, evening_start_hour=21)
    study_plan.set_shabbat(True, path)
    after = json.loads(path.read_text())
    assert after["_comment"] == ["written for a human"]
    assert after["evening_start_hour"] == 21
    assert after["hours_per_weight_point"] == 0.15


def test_a_missing_or_broken_file_is_created_rather_than_crashed_on(tmp_path):
    path = tmp_path / "study-preferences.json"
    assert study_plan.set_shabbat(True, path)["study_on_shabbat"] is True
    path.write_text("not json")
    assert study_plan.set_shabbat(False, path)["study_on_shabbat"] is False


def test_the_planner_reads_the_saved_decision_back(tmp_path, monkeypatch):
    """The whole point: preferences() is what plan() is called with."""
    path = _prefs_file(tmp_path)
    monkeypatch.setattr(study_plan, "PREFS", path)
    assert study_plan.preferences()["study_on_shabbat"] is False
    study_plan.set_shabbat(True, path)
    assert study_plan.preferences()["study_on_shabbat"] is True


@pytest.mark.parametrize("argv, expected", [
    (["study_plan.py"], None),
    (["study_plan.py", "--write"], None),
    (["study_plan.py", "--shabbat", "on"], True),
    (["study_plan.py", "--shabbat", "ON"], True),
    (["study_plan.py", "--shabbat", "off"], False),
    (["study_plan.py", "--write", "--shabbat", "off"], False),
])
def test_the_flag_parses(argv, expected):
    assert study_plan.shabbat_flag(argv) is expected


@pytest.mark.parametrize("argv", [
    ["study_plan.py", "--shabbat"],
    ["study_plan.py", "--shabbat", "yes please"],
    ["study_plan.py", "--shabbat", "--write"],
])
def test_an_unclear_decision_is_refused_not_guessed(argv):
    """A guessed "off" would silently clear a decision Ari thought he had just
    made -- the failure mode the checkbox had, back in a new shape."""
    with pytest.raises(ValueError):
        study_plan.shabbat_flag(argv)


def test_the_saved_decision_changes_where_blocks_land(tmp_path, monkeypatch):
    """End to end through the planner: the same assessment, planned after
    each decision, uses the Friday only when the decision allows it."""
    from studybuddy.study import Assessment, plan

    path = _prefs_file(tmp_path)
    monkeypatch.setattr(study_plan, "PREFS", path)
    # A Saturday assessment; the 1-day-before slot is Friday night.
    exam = Assessment(course="ECO-1010", title="Exam", on=date(2026, 9, 19),
                      weight_pct=30)

    def evenings(allowed):
        study_plan.set_shabbat(allowed, path)
        prefs = study_plan.preferences()
        return {s.start.date().weekday()
                for s in plan(exam, date(2026, 9, 1), set(), busy=[],
                              start_hour=prefs["evening_start_hour"],
                              latest=prefs["latest_start_hour"],
                              per_point=prefs["hours_per_weight_point"],
                              study_on_shabbat=prefs["study_on_shabbat"])}

    assert 4 in evenings(True), "with the decision ON the Friday is used"
    assert 4 not in evenings(False), "with the decision OFF the Friday is left alone"


def test_the_settings_card_carries_the_button_not_the_command():
    """RETRACTED 2026-09-07: the panel no longer names `--shabbat`; the
    button on the Settings card is the way. See
    decisions/2026-09-07-preferences-live-in-a-settings-card.md."""
    import build_dashboard as bd
    assert "study_plan.py --shabbat" not in bd.study_panel([], date.today())
    assert "id=sbbtn" in bd.settings_panel()


# From the phone -------------------------------------------------------------
#
# The decision arrives as a text file in iCloud Drive, the channel the lecture
# recordings already use. The file is a MIRROR of the preferences: when they
# disagree, the phone just changed it.

@pytest.mark.parametrize("text, expected", [
    ("on\n", True),
    ("off\n", False),
    ("ON\n# applied 2026-09-02 18:00\n", True),
    ("\n\n  off  \n", False),
    ("# just a comment\nyes\n", True),
    ("on and also off\n", True),
    ("maybe\n", None),
    ("", None),
    ("# nothing decided\n", None),
])
def test_the_phone_file_is_read_as_a_decision(tmp_path, text, expected):
    path = tmp_path / "shabbat.txt"
    path.write_text(text)
    assert study_plan.phone_decision(path) is expected


def test_a_missing_phone_file_is_no_decision(tmp_path):
    assert study_plan.phone_decision(tmp_path / "shabbat.txt") is None


def test_the_mirror_is_written_when_the_file_disagrees(tmp_path):
    path = tmp_path / "StudyBuddy" / "shabbat.txt"       # folder does not exist yet
    assert study_plan.mirror_decision(True, path) is True
    assert study_plan.phone_decision(path) is True
    assert "# applied" in path.read_text()


def test_the_mirror_is_not_rewritten_when_it_already_agrees(tmp_path):
    """launchd fires on every change to the folder, including ours. An
    unconditional write would make each run trigger the next, forever."""
    path = tmp_path / "shabbat.txt"
    study_plan.mirror_decision(False, path)
    before = path.stat().st_mtime_ns
    assert study_plan.mirror_decision(False, path) is False
    assert path.stat().st_mtime_ns == before


def test_a_phone_decision_that_disagrees_is_a_new_decision(tmp_path, monkeypatch):
    """The whole path in one place: preferences say off, the phone says on,
    so the run treats it as a decision and saves it."""
    prefs = _prefs_file(tmp_path)
    phone = tmp_path / "shabbat.txt"
    phone.write_text("on\n")
    monkeypatch.setattr(study_plan, "PREFS", prefs)
    monkeypatch.setattr(study_plan, "PHONE_DECISION", phone)
    from_phone = study_plan.phone_decision(phone)
    assert from_phone is not study_plan.preferences()["study_on_shabbat"]
    study_plan.set_shabbat(from_phone, prefs)
    study_plan.mirror_decision(study_plan.preferences()["study_on_shabbat"], phone)
    assert study_plan.preferences()["study_on_shabbat"] is True
    assert study_plan.phone_decision(phone) is True
    assert "# applied" in phone.read_text(), "the phone should see it took"


def test_a_phone_file_that_agrees_is_not_a_decision(tmp_path, monkeypatch):
    """The mirror of an applied decision must not re-apply it -- otherwise a
    --shabbat off on the Mac would be undone by the file still saying on."""
    prefs = _prefs_file(tmp_path, study_on_shabbat=True)
    phone = tmp_path / "shabbat.txt"
    phone.write_text("on\n")
    monkeypatch.setattr(study_plan, "PREFS", prefs)
    assert study_plan.phone_decision(phone) is study_plan.preferences()["study_on_shabbat"]


def test_the_panel_no_longer_names_the_phone_path():
    """RETRACTED 2026-09-07, with the command above: the phone file still
    works, the page stops naming it."""
    import build_dashboard as bd
    html = bd.study_panel([], date.today())
    assert "shabbat.txt" not in html


def test_the_watcher_installer_points_at_the_phone_folder():
    """Since 2026-09-07 the plist is written by scripts/install_schedule.py;
    the .sh of the old name is a wrapper that hands the 'decision' job to it."""
    import sys
    scripts = pathlib.Path(__file__).resolve().parent.parent / "scripts"
    sys.path.insert(0, str(scripts))
    import install_schedule
    text = install_schedule.plists("decision", scripts.parent, {})["com.studybuddy.decision"]
    assert "WatchPaths" in text
    assert "com~apple~CloudDocs/StudyBuddy" in text
    assert "run-decision-watch.sh" in text
    assert "install_schedule.py\" decision" in (scripts / "install-decision-launchd.sh").read_text()
    watcher = scripts / "run-decision-watch.sh"
    assert "--only-if-decided" in watcher.read_text(), \
        "the watcher must not replan on every iCloud flicker"
