"""Compare the live Google Calendar against what the extracts say it should be.

    PYTHONPATH=src python scripts/audit_calendar.py

Exit 0 when the calendar matches, 1 when it does not. Reports, per day:
  MISSING   -- a session the extracts expect that is not on the calendar
  EXTRA     -- a StudyBuddy event the extracts no longer produce (prune it)
  DUPLICATE -- the same session present more than once

This exists because two silent failures already happened: a uid shape change
left every Zman class doubled, and a schedule swap put a full day of six
classes on a day none of them meet. Both were invisible until swept for.
"""
from __future__ import annotations

import sys
from collections import Counter, defaultdict
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from studybuddy.calendar_sync import UID_PROPERTY, class_events, google_service
from studybuddy.config import Settings
from studybuddy.extract.syllabus import EXTRACT_DIR, load_extract
from studybuddy.roster import dropped_codes



def audit_window(extracts, today: date | None = None) -> tuple[str, str]:
    """The span of Google Calendar to sweep: a week before the earliest term
    start to two weeks after the latest term end, from the extracts rather
    than a hardcoded Fall 2026 pair, so a later term or another student's
    dates are audited without editing this file. With no dated extract the
    window brackets today by a semester, which audits nothing but also
    hides nothing."""
    today = today or date.today()
    starts = [date.fromisoformat(e.term_start) for e in extracts if e.term_start]
    ends = [date.fromisoformat(e.term_end) for e in extracts if e.term_end]
    lo = (min(starts) if starts else today) - timedelta(days=7)
    hi = (max(ends) if ends else today + timedelta(weeks=16)) + timedelta(days=14)
    tz = ZoneInfo("America/New_York")
    return (datetime.combine(lo, time.min, tz).isoformat(),
            datetime.combine(hi, time.min, tz).isoformat())


def is_class_block(uid: str) -> bool:
    """Is this uid one of the class sessions the extracts produce?

    Class blocks are the only family whose uid carries `-block`; the course
    code sits in front of it (`canvas-agent-eco-1010-block0-2026-09-09@...`),
    which is why no single prefix identifies them. Matching the SHAPE rather
    than a list of course codes also keeps a block whose course has since been
    removed from the extracts inside the audit -- that event is a genuine
    orphan and reporting it is the whole point.
    """
    return "-block" in (uid or "")


_DATED_BLOCK = re.compile(r"^canvas-agent-(.+)-block\d+-(\d{4}-\d{2}-\d{2})@")


def is_kept_history(uid: str, dropped: set[str], today: date) -> bool:
    """A past session of a dropped course, kept on the calendar on purpose.

    The prune leaves a dropped course's earlier classes alone -- they
    happened -- so the two JUD-2640 sessions before the 2026-09-05 drop
    would otherwise read EXTRA at every audit for the rest of the term, and
    an audit that cries wolf gets ignored. A future session of a dropped
    course is still a genuine orphan and is still reported.
    """
    found = _DATED_BLOCK.match(uid or "")
    if not found:
        return False
    return (found.group(1).upper() in dropped
            and date.fromisoformat(found.group(2)) < today)


def _uid(event: dict) -> str:
    return event.get("extendedProperties", {}).get("private", {}).get(UID_PROPERTY, "")


def main() -> int:
    Settings.load()
    expected = {}
    extracts = []
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        extract = load_extract(path.stem)
        if extract is None:
            continue
        extracts.append(extract)
        for event in class_events(extract, path.stem):
            expected[event.uid] = event
    window = audit_window(extracts)

    svc = google_service("./credentials.json", "./token.json")
    live, token = [], None
    while True:
        resp = svc.events().list(calendarId="primary", timeMin=window[0], timeMax=window[1],
                                 singleEvents=True, orderBy="startTime",
                                 maxResults=2500, pageToken=token).execute()
        live += resp.get("items", [])
        token = resp.get("nextPageToken")
        if not token:
            break
    ours = [e for e in live
            if e.get("extendedProperties", {}).get("private", {}).get(UID_PROPERTY)]
    # Only CLASS SESSIONS are audited against the extracts, which is all
    # `expected` holds. Every other family this tool writes belongs to another
    # stage and another source, so counting them here reports each one as
    # EXTRA -- the first Canvas homework of the term made the audit cry wolf,
    # and an audit that cries wolf gets ignored exactly when it matters.
    #
    # Stated as WHAT IS AUDITED, not what is skipped. The skip list named the
    # deadline and study families, which was right until a third appeared:
    # 52 soccer events turned the audit red for two sweeps after six clean
    # ones. An allowlist does not need editing when the next writer arrives.
    ours, other = ([e for e in ours if is_class_block(_uid(e))],
                   [e for e in ours if not is_class_block(_uid(e))])

    seen = Counter(e["extendedProperties"]["private"][UID_PROPERTY] for e in ours)
    dropped, today = dropped_codes(EXTRACT_DIR), date.today()
    problems = defaultdict(list)
    for uid in expected:
        if seen[uid] == 0:
            problems["MISSING"].append(uid)
    for uid, n in seen.items():
        if uid not in expected:
            if not is_kept_history(uid, dropped, today):
                problems["EXTRA"].append(uid)
        elif n > 1:
            problems["DUPLICATE"].append(f"{uid} x{n}")

    print(f"expected {len(expected)} sessions | calendar has {len(ours)} "
          f"class events ({len(other)} deadline/study events not audited)")
    for kind in ("MISSING", "EXTRA", "DUPLICATE"):
        rows = sorted(problems[kind])
        print(f"{kind:<10} {len(rows)}")
        for r in rows[:15]:
            print(f"    {r}")
        if len(rows) > 15:
            print(f"    ... and {len(rows)-15} more")
    return 1 if any(problems.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
