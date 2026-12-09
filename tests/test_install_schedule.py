"""One installer, two schedulers: launchd plists on a Mac, schtasks on Windows."""
import plistlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import install_schedule as inst  # noqa: E402

ROOT = Path("/Users/someone/studybuddy") if sys.platform != "win32" else Path(r"C:\Users\someone\studybuddy")


def test_the_daily_plists_run_the_python_sweep_at_the_configured_hours():
    out = inst.plists("daily", ROOT, {"CANVAS_AGENT_HOUR": "6", "CANVAS_AGENT_EVENING_HOUR": "21"})
    assert set(out) == {"com.studybuddy.daily", "com.studybuddy.evening"}
    morning = plistlib.loads(out["com.studybuddy.daily"].encode())
    evening = plistlib.loads(out["com.studybuddy.evening"].encode())
    assert morning["ProgramArguments"][1].endswith("sweep.py")
    assert morning["ProgramArguments"][0].endswith(("python", "python.exe"))
    assert morning["StartCalendarInterval"] == {"Hour": 6, "Minute": 0}
    assert evening["ProgramArguments"][-1] == "--evening", "the installed 20:00 job still passes the old flag"
    assert evening["StartCalendarInterval"]["Hour"] == 21
    assert morning["WorkingDirectory"] == str(ROOT)


def test_interval_jobs_keep_their_intervals_and_labels():
    brief = plistlib.loads(inst.plists("brief", ROOT, {})["com.studybuddy.brief"].encode())
    assert brief["StartInterval"] == 300 and brief["ProgramArguments"][1].endswith("brief_tick.py")
    drive = plistlib.loads(inst.plists("drive-inbox", ROOT, {"CANVAS_AGENT_DRIVE_POLL_SECONDS": "60"})
                           ["com.studybuddy.drive-inbox"].encode())
    assert drive["StartInterval"] == 60 and drive["ProgramArguments"][1].endswith("recording_tick.py")


def test_the_decision_watcher_watches_icloud_and_has_no_windows_form():
    plist = plistlib.loads(inst.plists("decision", ROOT, {})["com.studybuddy.decision"].encode())
    assert plist["WatchPaths"][0].endswith("StudyBuddy") and plist["RunAtLoad"] is True
    assert inst.schtasks_commands("decision", ROOT, {}, remove=False) == []


def test_windows_tasks_are_schtasks_with_pythonw_and_quoted_paths():
    cmds = inst.schtasks_commands("daily", ROOT, {"CANVAS_AGENT_HOUR": "7"}, remove=False)
    assert [c[3] for c in cmds] == ["StudyBuddy Daily", "StudyBuddy Evening"]
    create = cmds[0]
    assert create[:3] == ["schtasks", "/Create", "/TN"]
    tr = create[create.index("/TR") + 1]
    assert tr.startswith('"') and "pythonw.exe" in tr and "sweep.py" in tr
    assert create[create.index("/ST") + 1] == "07:00" and "/F" in create
    assert cmds[1][create.index("/TR") + 1].endswith('"--light"')
    brief = inst.schtasks_commands("brief", ROOT, {"CANVAS_BRIEF_INTERVAL": "300"}, remove=False)[0]
    assert brief[brief.index("/MO") + 1] == "5" and brief[brief.index("/SC") + 1] == "MINUTE"


def test_remove_deletes_the_same_task_names():
    cmds = inst.schtasks_commands("daily", ROOT, {}, remove=True)
    assert cmds == [["schtasks", "/Delete", "/TN", "StudyBuddy Daily", "/F"],
                    ["schtasks", "/Delete", "/TN", "StudyBuddy Evening", "/F"]]


def test_nothing_schedules_a_deploy():
    # decisions/2026-11-01-the-ship-job-is-retired.md
    assert "ship" not in inst.JOBS
    with pytest.raises(ValueError):
        inst.plists("ship", ROOT, {})
