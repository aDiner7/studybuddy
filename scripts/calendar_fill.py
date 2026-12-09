"""Class blocks -> .ics file, or straight into Google Calendar.

    PYTHONPATH=src python scripts/calendar_fill.py            # .ics only
    PYTHONPATH=src python scripts/calendar_fill.py --google   # write to Google
    PYTHONPATH=src python scripts/calendar_fill.py --google --dry-run  # report, write nothing
    PYTHONPATH=src python scripts/calendar_fill.py --google --prune [--dry-run]

`--prune` removes this agent's own class blocks, from today on, that the
extracts no longer produce: a cancelled date, a course that was dropped.
The scheduled run passes it; past events are never touched.

--google needs an OAuth client at GOOGLE_CREDENTIALS_PATH. The first run opens a
browser once and caches the grant in GOOGLE_TOKEN_PATH (gitignored). Events go to
GOOGLE_CALENDAR_ID, which defaults to `primary`.

Writes are idempotent: each event carries a canvas_agent_uid, so re-running
updates in place rather than double-booking the semester. Nothing is ever
deleted.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from studybuddy.calendar_sync import (
    class_events, google_service, prune_orphans,
    sync_events, to_ics,
)
from studybuddy.config import Settings
from studybuddy.calendar_sync import TZID, is_finished, prunable_uid_prefixes
from studybuddy.deadlines import deadline_events
from studybuddy.extract.syllabus import EXTRACT_DIR, load_extract, review_flags

OUT = Path(__file__).resolve().parents[1] / "data" / "cache" / "class-blocks.ics"


def main() -> None:
    events, incomplete = [], []
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        code = path.stem
        extract = load_extract(code)
        if extract is None:
            continue
        found = class_events(extract, code)
        events.extend(found)
        if not found:
            reasons = [f for f in review_flags(extract) if "meeting time" in f]
            if is_finished(extract):
                reasons = [f"term ended {extract.term_end} -- finished course"]
            elif not extract.meeting_times:
                reasons = ["no meeting times in the syllabus"]
            elif not (extract.term_start and extract.term_end):
                reasons = ["no term start/end dates"]
            incomplete.append((code, reasons))

    # Deadlines from Canvas, for the CURRENT term only. Class blocks come from
    # the registrar; due dates only ever exist in Canvas.
    deadlines = []
    if "--no-deadlines" not in sys.argv:
        try:
            from studybuddy.canvas_client import (
                CanvasClient, CanvasError, CanvasPermissionError,
            )
            client = CanvasClient()
            for course in client.active_courses():
                try:
                    found = deadline_events(client.assignments(course["id"]),
                                            course.get("course_code") or "?")
                except (CanvasError, CanvasPermissionError) as exc:
                    print(f"    {course.get('course_code')}: assignments unavailable "
                          f"-- {str(exc)[:50]}")
                    continue
                deadlines.extend(found)
            print(f"{len(deadlines)} deadline(s) from Canvas")
            for event in deadlines:
                print(f"    {event.start:%Y-%m-%d}  {event.summary[:60]}")
        except Exception as exc:                     # never let this break the fill
            print(f"deadline sweep skipped: {type(exc).__name__}: {exc}")
    events.extend(deadlines)

    if not events:
        print("No complete meeting times in any extract -- nothing to write.", file=sys.stderr)
    else:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(to_ics(events))
        print(f"{len(events)} class block(s) -> {OUT}")
        for event in events:
            print(f"    {event.summary}  {event.start:%a %H:%M}-{event.end:%H:%M}  @ {event.location or '-'}")

    if incomplete:
        print("\nCourses with no calendar block, and what each needs:")
        for code, reasons in incomplete:
            print(f"    {code}: {reasons[0] if reasons else 'unknown'}")

    # A run with NO events still prunes: a student who dropped their last
    # course is exactly the run with nothing to write and blocks to remove.
    if "--google" in sys.argv and (events or "--prune" in sys.argv):
        Settings.load()          # loads .env; also fails loudly on a broken config
        try:
            service = google_service(
                os.getenv("GOOGLE_CREDENTIALS_PATH", "./credentials.json"),
                os.getenv("GOOGLE_TOKEN_PATH", "./token.json"),
            )
        except FileNotFoundError as exc:
            raise SystemExit(f"\n{exc}")

        calendar_id = os.getenv("GOOGLE_CALENDAR_ID", "primary").strip() or "primary"

        dry_run = "--dry-run" in sys.argv
        counts = sync_events(service, calendar_id, events, dry_run=dry_run)
        if "--prune" in sys.argv:
            # Only removes events this agent created that the current extracts
            # no longer produce -- see prune_orphans().
            #
            # SCOPED TO CLASS BLOCKS. This once passed no prefix while handing
            # over only the class-block uids, so prune_orphans could see no
            # reason to keep a study block or a Canvas deadline: on the real
            # calendar that put 11 study blocks and the ECO homework deadline
            # up for deletion alongside the 2 genuinely cancelled classes.
            # Each family is pruned by the producer that owns it -- study
            # blocks by study_plan.py, which passes STUDY_UID_PREFIX.
            #
            # FROM TODAY ON, and only under archived courses and the live
            # blocks that produced events this run -- see
            # prunable_uid_prefixes(). A dropped course's past classes
            # happened, and a live block whose extract is temporarily
            # incomplete must not lose its term.
            class_uids = {e.uid for e in events if not e.all_day}
            prefixes = prunable_uid_prefixes(EXTRACT_DIR, class_uids)
            if not prefixes:
                # Nothing archived and no live block produced an event: there
                # is no family to prune under. prune_orphans() would also
                # refuse an empty tuple, but the Google listing is not free.
                print("    prune: no class-block family to prune under -- skipped")
            else:
                gone = prune_orphans(service, calendar_id, {e.uid for e in events},
                                     dry_run=dry_run,
                                     not_before=datetime.now(ZoneInfo(TZID)).date(),
                                     uid_prefix=prefixes)
                verb = "would remove" if dry_run else "removed"
                print(f"    prune: {verb} {gone} orphaned event(s)")
        if dry_run:
            print(f"\nGoogle Calendar '{calendar_id}': would insert "
                  f"{counts['inserted']}, would update {counts['updated']}, "
                  f"{counts['unchanged']} already right "
                  f"-- dry run, nothing was written")
        else:
            print(f"\nGoogle Calendar '{calendar_id}': "
                  f"{counts['inserted']} inserted, {counts['updated']} updated, "
                  f"{counts['unchanged']} unchanged")
        print("    Every event is tagged canvas_agent_uid, so re-runs update in place.")
    elif "--google" not in sys.argv and events:
        print("\nImport the .ics at calendar.google.com -> Settings -> Import & export,")
        print("or run again with --google to write directly.")


if __name__ == "__main__":
    main()
