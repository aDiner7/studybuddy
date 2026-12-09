"""Install or remove StudyBuddy's scheduled jobs on this machine.

    python scripts/install_schedule.py daily              # 07:00 full sweep + 20:00 light sweep
    python scripts/install_schedule.py brief              # pre-class brief every 5 minutes
    python scripts/install_schedule.py drive-inbox        # poll the Drive recording inbox every 10 minutes
    python scripts/install_schedule.py decision           # (Mac only) iCloud phone-decision watcher
    python scripts/install_schedule.py <job> --remove

On a Mac this writes and loads launchd plists under ~/Library/LaunchAgents,
exactly as the four install-*-launchd.sh scripts did until 2026-09-07; those
remain as wrappers. On Windows it registers Task Scheduler tasks with
schtasks, running pythonw.exe so no console window flashes on each run.

The plists and the schtasks commands are built by pure functions so the
tests can read what would be installed without installing anything.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.platform import IS_MAC, IS_WINDOWS, venv_python  # noqa: E402

JOBS = ("daily", "brief", "drive-inbox", "decision")
ICLOUD_STUDYBUDDY = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "StudyBuddy"


def _windows_python(root: Path) -> Path:
    # pythonw: same interpreter, no console. Every job writes its own log.
    return venv_python(root).with_name("pythonw.exe")


def _plist(label: str, args: list[str], root: Path, log_stem: str, **trigger: str) -> str:
    argv = "".join(f"        <string>{escape(a)}</string>\n" for a in args)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n<dict>\n'
        f"    <key>Label</key><string>{label}</string>\n"
        f"    <key>ProgramArguments</key>\n    <array>\n{argv}    </array>\n"
        f"    <key>WorkingDirectory</key><string>{escape(str(root))}</string>\n"
        f"{trigger['xml']}"
        f"    <key>RunAtLoad</key><{trigger.get('run_at_load', 'false')}/>\n"
        f"    <key>StandardOutPath</key><string>{escape(str(root / 'data' / 'cache' / (log_stem + '.stdout.log')))}</string>\n"
        f"    <key>StandardErrorPath</key><string>{escape(str(root / 'data' / 'cache' / (log_stem + '.stderr.log')))}</string>\n"
        "    <key>ProcessType</key><string>Background</string>\n"
        "</dict>\n</plist>\n"
    )


def _daily_xml(hour: int) -> str:
    return ("    <key>StartCalendarInterval</key>\n"
            f"    <dict><key>Hour</key><integer>{hour}</integer><key>Minute</key><integer>0</integer></dict>\n")


def _interval_xml(seconds: int) -> str:
    return f"    <key>StartInterval</key><integer>{seconds}</integer>\n"


def plists(job: str, root: Path, env: dict[str, str]) -> dict[str, str]:
    """label -> plist XML, for a Mac."""
    py = str(venv_python(root))
    script = lambda name: str(root / "scripts" / name)  # noqa: E731
    if job == "daily":
        hour = int(env.get("CANVAS_AGENT_HOUR", "7"))
        eve = int(env.get("CANVAS_AGENT_EVENING_HOUR", "20"))
        return {
            "com.studybuddy.daily": _plist("com.studybuddy.daily", [py, script("sweep.py")], root,
                                      "launchd", xml=_daily_xml(hour)),
            "com.studybuddy.evening": _plist("com.studybuddy.evening", [py, script("sweep.py"), "--evening"],
                                        root, "launchd", xml=_daily_xml(eve)),
        }
    if job == "brief":
        every = int(env.get("CANVAS_BRIEF_INTERVAL", "300"))
        return {"com.studybuddy.brief": _plist("com.studybuddy.brief", [py, script("brief_tick.py")], root,
                                          "brief", xml=_interval_xml(every))}
    if job == "drive-inbox":
        every = int(env.get("CANVAS_AGENT_DRIVE_POLL_SECONDS", "600"))
        return {"com.studybuddy.drive-inbox": _plist("com.studybuddy.drive-inbox", [py, script("recording_tick.py")],
                                                root, "launchd", xml=_interval_xml(every))}
    if job == "decision":
        watch = ("    <key>WatchPaths</key>\n"
                 f"    <array><string>{escape(str(ICLOUD_STUDYBUDDY))}</string></array>\n")
        return {"com.studybuddy.decision": _plist("com.studybuddy.decision", [script("run-decision-watch.sh")],
                                             root, "decision-watch", xml=watch, run_at_load="true")}
    raise ValueError(job)


def schtasks_commands(job: str, root: Path, env: dict[str, str], remove: bool) -> list[list[str]]:
    """The schtasks invocations, for Windows. Empty when the job has no Windows form."""
    py = str(_windows_python(root))
    script = lambda name: str(root / "scripts" / name)  # noqa: E731
    tasks: list[tuple[str, list[str], list[str]]] = []      # name, argv, schedule flags
    if job == "daily":
        hour = int(env.get("CANVAS_AGENT_HOUR", "7"))
        eve = int(env.get("CANVAS_AGENT_EVENING_HOUR", "20"))
        tasks = [("StudyBuddy Daily", [py, script("sweep.py")], ["/SC", "DAILY", "/ST", f"{hour:02d}:00"]),
                 ("StudyBuddy Evening", [py, script("sweep.py"), "--light"], ["/SC", "DAILY", "/ST", f"{eve:02d}:00"])]
    elif job == "brief":
        minutes = max(1, int(env.get("CANVAS_BRIEF_INTERVAL", "300")) // 60)
        tasks = [("StudyBuddy Brief", [py, script("brief_tick.py")], ["/SC", "MINUTE", "/MO", str(minutes)])]
    elif job == "drive-inbox":
        minutes = max(1, int(env.get("CANVAS_AGENT_DRIVE_POLL_SECONDS", "600")) // 60)
        tasks = [("StudyBuddy Drive Inbox", [py, script("recording_tick.py")], ["/SC", "MINUTE", "/MO", str(minutes)])]
    elif job == "decision":
        return []                     # Mac only: an iCloud watcher
    else:
        raise ValueError(job)
    if remove:
        return [["schtasks", "/Delete", "/TN", name, "/F"] for name, _, _ in tasks]
    return [["schtasks", "/Create", "/TN", name, "/TR", " ".join(f'"{a}"' for a in argv),
             *flags, "/F"] for name, argv, flags in tasks]


def install_mac(job: str, remove: bool) -> int:
    agents = Path.home() / "Library" / "LaunchAgents"
    for label, xml in plists(job, ROOT, dict(os.environ)).items():
        plist = agents / f"{label}.plist"
        subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
        if remove:
            plist.unlink(missing_ok=True)
            print(f"removed {label}")
            continue
        if job == "decision":
            # The watched folder has to exist before launchd is pointed at it,
            # and its existing is also what makes it appear in the Files app.
            ICLOUD_STUDYBUDDY.mkdir(parents=True, exist_ok=True)
        agents.mkdir(parents=True, exist_ok=True)
        plist.write_text(xml)
        subprocess.run(["plutil", "-lint", str(plist)], check=True, capture_output=True)
        subprocess.run(["launchctl", "load", str(plist)], check=True)
        print(f"installed {label}")
        print(f"  test now:  launchctl start {label}")
    return 0


def install_windows(job: str, remove: bool) -> int:
    commands = schtasks_commands(job, ROOT, dict(os.environ), remove)
    if not commands:
        print(f"{job}: not available on Windows (it watches an iCloud Drive folder)")
        return 0
    for cmd in commands:
        done = subprocess.run(cmd, capture_output=True, text=True)
        if done.returncode != 0:
            print(f"schtasks failed: {done.stderr.strip() or done.stdout.strip()}")
            return 1
        verb = "removed" if remove else "installed"
        print(f"{verb} {cmd[3]}")
    if not remove:
        print("  see them in Task Scheduler, or: schtasks /Query /TN \"StudyBuddy Daily\"")
    return 0


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    remove = "--remove" in argv
    if len(args) != 1 or args[0] not in JOBS:
        print(__doc__)
        return 2
    job = args[0]
    if IS_MAC:
        return install_mac(job, remove)
    if IS_WINDOWS:
        return install_windows(job, remove)
    print("no scheduler backend for this platform: add a cron line that runs "
          f"{venv_python(ROOT)} {ROOT / 'scripts' / 'sweep.py'}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
