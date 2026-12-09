"""A short brief shortly before each class: where you left off, and what's next.

Both inputs already exist -- the calendar knows every class session with exact
time and room, and data/notes/ holds what each week covered. This joins them.

The deliberate restraint: it fires ONLY when there is something to say that
Google Calendar does not already say. A notification that repeats the time and
room is noise -- Calendar sends that itself, and a brief that cries wolf gets
muted, taking the useful ones with it. So a brief needs either a previous
lecture to recall or new material staged for today.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .notes import Note, last_covered

# How far ahead to look. The job polls; this is the window it fires in, not an
# exact moment, so a poll that lands a little early or late still catches it.
LEAD_TIME = timedelta(minutes=15)
WINDOW = timedelta(minutes=10)


@dataclass(frozen=True)
class Brief:
    course: str
    starts_at: datetime
    location: str
    last_covered: str      # "" when there is no previous lecture
    new_material: tuple[str, ...] = ()

    def headline(self, now: datetime) -> str:
        """Takes `now` rather than storing minutes-until: a Brief built at one
        moment and rendered at another must not claim a stale countdown."""
        minutes = max(0, round((self.starts_at - now).total_seconds() / 60))
        return (f"{self.course} in {minutes} min · "
                f"{self.location or 'room not set'}")

    def body(self) -> str:
        parts = []
        if self.last_covered:
            parts.append(f"Last time: {self.last_covered}")
        if self.new_material:
            parts.append("New material posted: " + ", ".join(self.new_material))
        return "\n".join(parts)


def _course_of(session) -> str:
    return str(getattr(session, "summary", "")).split(" — ")[0].strip()


def upcoming_session(sessions, now: datetime, lead: timedelta = LEAD_TIME,
                     window: timedelta = WINDOW):
    """The next class starting roughly `lead` from now, or None.

    A window rather than an instant: the job polls on a schedule and will never
    run at the exact minute a class is 15 minutes away.
    """
    target = now + lead
    for session in sorted((s for s in sessions if not getattr(s, "all_day", False)),
                          key=lambda s: s.start):
        if target - window <= session.start <= target + window:
            return session
    return None


def last_lecture(notes: list[Note], course: str, before: datetime) -> Note | None:
    """The most recent note for this course from BEFORE this session's week.

    Excludes the current week deliberately: the point is "where you left off",
    and a note written for today's lecture has not happened yet.

    The choice itself is notes.last_covered(), shared with the dashboard panel
    that answers the same question. Two copies of this rule is how the panel
    ended up showing a different lecture from the brief.
    """
    week_start = (before.date() - timedelta(days=before.weekday())).isoformat()
    return last_covered(notes, course, week_start, inclusive=False)


def compose(session, notes: list[Note], new_material=()) -> Brief | None:
    """A brief for this session, or None when there is nothing worth sending.

    Returning None is the common early-term case and is correct: silence beats
    a notification that only repeats what the calendar already said.
    """
    course = _course_of(session)
    previous = last_lecture(notes, course, session.start)
    material = tuple(new_material)
    if previous is None and not material:
        return None
    return Brief(
        course=course,
        starts_at=session.start,
        location=getattr(session, "location", "") or "",
        last_covered=(previous.summary or previous.title) if previous else "",
        new_material=material,
    )
