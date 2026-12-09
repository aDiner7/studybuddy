"""Match a lecture recording to the class it was recorded in.

A recording dropped in from the phone has no idea which course it belongs
to. But the tool already knows every class session for the term
with exact start, end and room -- 267 of them -- so a recording is placed by
WHEN it happened, which is close to deterministic: two courses almost never
overlap in a student's own timetable.

Time is the primary signal and the title is only a tie-breaker, deliberately.
A recording's title is whatever the phone or a calendar invite happened to
call it, and titles collide ("Lecture", "Class"); a start time inside a scheduled
block does not.

Nothing here touches audio. transcribe.py supplies the recording and its
start time; this decides where it belongs, offline and testably.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

# A recording rarely starts exactly on the hour, so allow starting a little
# early. There is deliberately NO tolerance past the END of a block: a recording
# that starts after a class has finished is the NEXT class, not that one.
#
# An earlier version allowed 30 minutes past the end. On the real timetable that
# made POL-1101 (15:00-16:15) a candidate for a 16:32 recording that plainly
# belonged to PHY-1021 (16:30-17:45), so a back-to-back day looked like a clash
# and every such lecture was refused.
EARLY_TOLERANCE = timedelta(minutes=15)


@dataclass(frozen=True)
class Recording:
    """One recording, reduced to what matching needs."""
    note_id: str
    title: str
    started_at: datetime
    text: str = ""


@dataclass(frozen=True)
class Match:
    recording: Recording
    course: str
    week: str          # ISO date of that session's Monday, matching notes/
    session_start: datetime
    reason: str        # why this course, so a wrong match is diagnosable


def week_of(moment: datetime | date) -> str:
    """ISO date of that week's Monday -- the key data/notes/ is filed under."""
    day = moment.date() if isinstance(moment, datetime) else moment
    return (day - timedelta(days=day.weekday())).isoformat()


def _overlaps(recording: Recording, start: datetime, end: datetime) -> bool:
    """Whether a recording plausibly belongs to a block running start..end.

    Starting late is fine and common -- the window runs to the block's end.
    Starting after the end is not: that is the next class.
    """
    return start - EARLY_TOLERANCE <= recording.started_at <= end


def match_recording(recording: Recording, sessions) -> Match | None:
    """Which course this recording belongs to, or None when it is not a class.

    `sessions` is any iterable of objects carrying `summary`, `start` and `end`
    -- the CalendarEvent shape calendar_sync already produces.

    Returns None rather than guessing. A recording filed under the wrong course
    puts one lecture's notes into another course's material, and nothing
    downstream would catch it.
    """
    candidates = [s for s in sessions
                  if not getattr(s, "all_day", False)
                  and _overlaps(recording, s.start, s.end)]
    if not candidates:
        return None

    if len(candidates) > 1:
        # Timetable clash. Fall back to the title, and only the title -- if it
        # does not name exactly one of them, refuse.
        named = [s for s in candidates
                 if _course_of(s).lower().replace("-", "") in
                 recording.title.lower().replace("-", "").replace(" ", "")]
        if len(named) != 1:
            return None
        chosen, reason = named[0], "overlapping blocks; title named the course"
    else:
        chosen, reason = candidates[0], "started inside this scheduled block"

    return Match(recording=recording, course=_course_of(chosen),
                 week=week_of(chosen.start), session_start=chosen.start,
                 reason=reason)


def _course_of(session) -> str:
    """Course code from a CalendarEvent summary ('COM-1320 — Data Structures')."""
    return str(getattr(session, "summary", "")).split(" — ")[0].strip()


def match_all(recordings, sessions) -> tuple[list[Match], list[Recording]]:
    """(matched, unmatched). Unmatched are RETURNED, not dropped.

    A recording that cannot be placed is usually a real meeting rather than a
    lecture -- but it might be a class whose schedule is missing, which is worth
    knowing rather than silently discarding.
    """
    matched, unmatched = [], []
    for recording in recordings:
        found = match_recording(recording, sessions)
        (matched if found else unmatched).append(found or recording)
    return matched, unmatched
