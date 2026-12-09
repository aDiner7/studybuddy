"""Regenerate class dates for every course that has no explicit list of its own.

    PYTHONPATH=src python scripts/regen_zman_dates.py

Rewrites `dates` on each meeting block as the weekly pattern MINUS the no-class
days in data/yu-no-class-days.json. Explicit dates rather than an RRULE with
exceptions, so a block can never land on a yom tov by construction and the
exclusions stay visible in the extract.

Every extract under data/extracts/ is a candidate, not a fixed list of the
author's courses: a second student's codes are unknown in advance. A block is
left alone when its dates came from somewhere more specific than this script
-- a syllabus that lists all 28 sessions, say -- which is recognised by the
absence of the `dates_generated` marker this script writes. A block with no
dates, or with the marker, is (re)generated.

UTS/JSS courses also skip `uts_only` days and stop earlier; the general term
runs later and meets during the UTS Chanukah break. Which courses are on the
UTS track comes from data/course-credits.json: the courses listed under
`groups.morning`.

Idempotent. Because sync_events() never deletes, dates that disappear are
reported so a stale calendar event is never silent.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from studybuddy.extract.syllabus import EXTRACT_DIR
from studybuddy.schedule import session_dates

ROOT = Path(__file__).resolve().parents[1]
CALENDAR_FILE = ROOT / "data" / "yu-no-class-days.json"
CREDITS_FILE = ROOT / "data" / "course-credits.json"


def uts_courses(credits_file: Path) -> set[str]:
    """Courses on the UTS/JSS track: `groups.morning.courses` in the credits file."""
    if not credits_file.exists():
        return set()
    groups = json.loads(credits_file.read_text()).get("groups") or {}
    return set((groups.get("morning") or {}).get("courses") or [])


def regenerate(extract: dict, start: date, last: date, skip: set[str],
               swaps: dict[str, str]) -> tuple[set[str], int]:
    """Rewrite generated blocks in place. Returns (dates removed, blocks left alone)."""
    removed: set[str] = set()
    left_alone = 0
    for block in extract["meeting_times"]:
        before = set(block.get("dates") or [])
        if before and not block.get("dates_generated"):
            left_alone += 1
            continue
        block["dates"] = session_dates(block["days"], start, last, skip, swaps)
        block["dates_generated"] = True
        removed |= before - set(block["dates"])
    return removed, left_alone


def run(extract_dir: Path, calendar_file: Path, credits_file: Path) -> list[str]:
    cal = json.loads(calendar_file.read_text())
    start = date.fromisoformat(cal["term_start"])
    universal = set(cal["all_schools"])
    uts_extra = set(cal["uts_only"])
    swaps = cal.get("schedule_swaps", {})
    uts = uts_courses(credits_file)

    lines: list[str] = []
    for path in sorted(extract_dir.glob("*.json")):
        code = path.stem
        if code in uts:
            skip, last = universal | uts_extra, cal["last_regular_class_day"]["uts"]
        else:
            skip, last = universal, cal["last_regular_class_day"]["general"]
        extract = json.loads(path.read_text())
        if not extract.get("meeting_times"):
            lines.append(f"{code}: no meeting times -- skipped")
            continue
        if not extract.get("term_start"):
            lines.append(f"{code}: no term dates -- skipped")
            continue
        if (extract.get("term_end") or "9999") < cal["term_start"]:
            lines.append(f"{code}: finished {extract['term_end']} -- skipped")
            continue
        removed, left_alone = regenerate(extract, start, date.fromisoformat(last),
                                         skip, swaps)
        path.write_text(json.dumps(extract, indent=2) + "\n")

        total = sum(len(b["dates"]) for b in extract["meeting_times"])
        track = "UTS" if code in uts else "general"
        lines.append(f"{code}: {total} sessions ({track}, through {last})")
        if left_alone:
            lines.append(f"    {left_alone} block(s) keep their own dates (from the syllabus)")
        for iso in sorted(removed):
            lines.append(f"    REMOVED {iso} -- run calendar_fill.py --google --prune to clear it")
    if not lines:
        lines.append("no extracts under data/extracts/ -- nothing to date")
    return lines


def main() -> None:
    for line in run(EXTRACT_DIR, CALENDAR_FILE, CREDITS_FILE):
        print(line)


if __name__ == "__main__":
    main()
