"""Say when the registrar snapshot is old enough that somebody should re-read Banner.

    PYTHONPATH=src python scripts/registrar_check.py [--max-age DAYS] [--roster-changed]

Exit 0 = the snapshot is current, 10 = re-read Banner, 1 = error.

The sweep cannot read Banner itself: the page sits behind the university's
CAS sign-on, whose session lives in the student's browser, and StudyBuddy code
never logs in or stores one (decision 2026-09-05, the agent reads the
registrar page). So this is the half the sweep CAN do -- notice that the
snapshot is stale, or that Canvas just showed an enrolment change Banner
has had for a day -- and the scheduled Claude session, which has the
browser tool, does the re-read. Same split as the notebook queue.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEDULE = ROOT / "data" / "registrar-schedule.json"
# The sweep's "Canvas moved" signal has to outlive the sweep: the session that
# can act on it runs hours later and does not read launchd's log. The file
# stands until registrar_import.py --apply answers it.
MARKER = ROOT / "data" / "cache" / "registrar" / "reread-requested"
RE_READ = "the scheduled Claude session re-reads Banner (canvas-homework-draft STEP 0b)"


def check(schedule: Path, today: date, max_age: int, roster_changed: bool,
          marker: Path | None = None) -> tuple[int, str]:
    if not schedule.exists():
        return 10, f"no registrar snapshot at {schedule.name} -- {RE_READ}"
    try:
        read_on = date.fromisoformat(json.loads(schedule.read_text())["read_on"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return 1, f"{schedule.name}: unreadable read_on ({exc})"
    age = (today - read_on).days
    if roster_changed and marker is not None:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{today.isoformat()}: enrolment changed on Canvas\n")
    if roster_changed or (marker is not None and marker.exists()):
        return 10, f"enrolment changed on Canvas; snapshot read {read_on} -- {RE_READ}"
    if age >= max_age:
        return 10, f"registrar snapshot read {read_on} ({age} day(s) old) -- {RE_READ}"
    return 0, f"registrar snapshot read {read_on} ({age} day(s) old) -- current"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--max-age", type=int, default=7, metavar="DAYS")
    ap.add_argument("--roster-changed", action="store_true",
                    help="Canvas enrolment changed this run; ask for a re-read regardless of age")
    args = ap.parse_args()
    code, msg = check(SCHEDULE, date.today(), args.max_age, args.roster_changed, MARKER)
    print(msg, file=sys.stderr if code == 1 else sys.stdout)
    return code


if __name__ == "__main__":
    sys.exit(main())
