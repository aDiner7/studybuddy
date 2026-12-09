"""Data model behind the dashboard.

Rendering is dumb; the decisions live here, as pure functions over already-built
CalendarEvents so they are testable without network or files.

The distinction that matters throughout: a class block is a timed event, a
deadline is an all-day banner. Mixing them produces a schedule that claims you
are in class all day on the day an essay is due.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .calendar_sync import CalendarEvent


def _classes(events: list[CalendarEvent]) -> list[CalendarEvent]:
    return [e for e in events if not e.all_day]


def _lectures(events: list[CalendarEvent]) -> list[CalendarEvent]:
    """Class blocks only. A study session or a flashcard review ("Review:",
    srs) is timed like a class, but it is not the next class and has no
    last session to recall."""
    return [e for e in _classes(events) if not e.summary.startswith(("Study", "Review:"))]


def _deadlines(events: list[CalendarEvent]) -> list[CalendarEvent]:
    return [e for e in events if e.all_day]


def day_schedule(events: list[CalendarEvent], day: date) -> list[CalendarEvent]:
    """Class blocks on one day, earliest first."""
    return sorted((e for e in _classes(events) if e.start.date() == day),
                  key=lambda e: e.start)


def day_deadlines(events: list[CalendarEvent], day: date) -> list[CalendarEvent]:
    """Deadlines falling on one day.

    Sorted by title, not by time: an all-day event has no time to sort by, and
    the order two deadlines on one day appear in should at least be stable
    between builds rather than following whatever order Canvas answered in.

    Kept beside day_schedule() because the two are read together -- the week
    grid asks both what happens on a day and what is owed on it.
    """
    return sorted((e for e in _deadlines(events) if e.start.date() == day),
                  key=lambda e: e.summary)


def display_name(name: str | None, code: str) -> str:
    """`Prayer Seminar (JTH 1022)` -> `Prayer Seminar`; falls back to the code.

    The extracts carry the code inside the name, which is redundant wherever
    the code is already shown and noise where it is not. Ari asked to see
    "Prayer Seminar", not "JTH-1022" -- a code is what the registrar calls a
    course, not what a student calls it.

    Falls back to the CODE rather than to nothing: a nameless course must
    still be identifiable.
    """
    if not name:
        return code
    trimmed = re.sub(r"\s*\((?:[A-Za-z]{2,5}[\s-]?\d{3,4})\)\s*$", "", name.strip())
    return trimmed or code


def credit_summary(credits: dict, courses: list[str], past: int = 0) -> str:
    """`7 classes · 18 credits` -- or an honest note about what is unknown.

    Credits are not available from Canvas, so an unknown course is REPORTED as
    unknown rather than counted as zero. A total that silently omits six
    courses is worse than no total: it reads as authoritative and is wrong.

    `past` counts tabs shown for finished courses. The heading must describe
    the tab bar under it: counting 7 above 8 tabs is a discrepancy the reader
    has to resolve, and they cannot.
    """
    known = [credits.get(c) for c in courses if isinstance(credits.get(c), int)]
    unknown = len(courses) - len(known)
    classes = f"{len(courses)} class" + ("" if len(courses) == 1 else "es")
    tail = f", +{past} past" if past else ""
    if not courses:
        return "none yet"
    if unknown == 0:
        return f"{classes} · {sum(known)} credits{tail}"
    if not known:
        return f"{classes} · credits not set{tail}"
    return f"{classes} · {sum(known)}+ credits, {unknown} not set{tail}"


def short_room(location: str | None) -> str:
    """`Furst Hall F301` -> `F301`. Empty when there is no room.

    The last token is the room code, and its leading letter already names the
    building (Furst, Belfer, Glueck), so the short form stays unambiguous while
    fitting in a chip. Returning "" rather than a placeholder lets the caller
    omit the separator entirely -- a chip reading "JTH-1022 · " looks broken.
    """
    tail = (location or "").strip().split()
    return tail[-1] if tail else ""


def week_schedule(
    events: list[CalendarEvent], anchor: date, days: int = 7
) -> list[tuple[date, list[CalendarEvent]]]:
    """`anchor` and the following six days -- a ROLLING window, not Mon-Sun.

    Rolling because the page is read to decide what to do next. A Monday-start
    week spends its last days showing what has already happened: by Saturday a
    fixed week is six-sevenths history and one-seventh use. Starting at today
    means every row is something still ahead.

    Days with no classes are included with an empty list: a free Friday is
    information, and dropping it would silently reshape the view.
    """
    return [(anchor + timedelta(days=i), day_schedule(events, anchor + timedelta(days=i)))
            for i in range(days)]


def is_submitted(event: CalendarEvent) -> bool:
    """Whether the work behind a deadline is already handed in.

    deadline_events() writes `already submitted` into the description from
    the assignment's Canvas submission; the calendar carries no other trace
    of it. Mirrored in the dashboard's live script, which rebuilds Due next
    from the calendar and would otherwise put the handed-in row back.
    """
    return "already submitted" in (event.description or "")


def upcoming_deadlines(
    events: list[CalendarEvent], today: date, limit: int | None = 10
) -> list[CalendarEvent]:
    """Deadlines from today onward, soonest first. Today still counts.

    A submitted assignment is not owed, so it is not upcoming: the event stays
    on the calendar (it still happened) but leaves the list of what to do.
    """
    return sorted((e for e in _deadlines(events)
                   if e.start.date() >= today and not is_submitted(e)),
                  key=lambda e: e.start)[:limit]


# How close a deadline has to be before the page stops being calm about it.
# A week is the horizon Ari actually plans against: inside it the work has to
# be fitted around classes that are already scheduled, outside it there is
# still slack to move things.
URGENT_DAYS = 7


def is_due_soon(due: date, today: date, window: int = URGENT_DAYS) -> bool:
    """Whether a deadline falls inside the shouting window.

    Inclusive at both ends. Excluding the seventh day would mean a deadline
    turns red only once it is six days out, quietly losing a day of warning;
    anything already past is urgent too, because a slipped deadline must
    never render as the calm case.
    """
    return (due - today).days <= window


def due_tier(due: date, today: date) -> str | None:
    """How hot the red block is: `now` for today or overdue, `near` for one
    or two days out, `week` for three to seven, None outside the window.

    Ari, 2026-09-02: red today, less red over the next two days, a different
    colour again for the rest of the week -- a gradient from red to orange.
    Same window as is_due_soon(); this only grades what that admits.
    """
    if not is_due_soon(due, today):
        return None
    left = (due - today).days
    if left <= 0:
        return "now"
    if left <= 2:
        return "near"
    return "week"


def due_countdown(due: date | None, today: date) -> str:
    """`today` / `tomorrow` / `in 3 days` / `overdue`.

    This is the NON-COLOUR cue, and the reason it is never empty inside the
    window: a red block that carries no words fails anyone who cannot see the
    colour, and fails a printed page. "in 0 days" is not something anyone
    says, and "in 1 day" is a number to decode where "tomorrow" is read at a
    glance, so both are spelled out.
    """
    if due is None:
        return "no date"
    left = (due - today).days
    if left < 0:
        return "overdue"
    if left == 0:
        return "today"
    if left == 1:
        return "tomorrow"
    return f"in {left} days"


def next_up(events: list[CalendarEvent], now: datetime) -> CalendarEvent | None:
    """The next class that has not started yet, today or any later day."""
    later = sorted((e for e in _lectures(events) if e.start > now), key=lambda e: e.start)
    return later[0] if later else None


def course_key(event: CalendarEvent) -> str:
    """The bare course code behind an event title, qualifier dropped.

    `JTH-1101 (second block) — Survey...` -> `JTH-1101`. The two daily blocks
    of one course are the SAME subject, so the earlier block is a legitimate
    previous lecture for the later one.
    """
    return event.summary.split(" — ")[0].partition(" (")[0].strip()


def previous_class(events: list[CalendarEvent], now: datetime,
                   course: str | None = None) -> CalendarEvent | None:
    """The most recent FINISHED class, optionally of one specific course.

    Finished, not started: a class you are sitting in is not the one you want
    reminding of, and during a lecture the useful summary is still the one
    before it.

    `course` is the point of the whole thing. Walking into Prayer Seminar,
    the refresher worth having is the last PRAYER SEMINAR, not whatever
    happened to end most recently -- that was almost always a different
    subject, which is no preparation at all.
    """
    done = [e for e in _lectures(events) if e.end <= now]
    if course is not None:
        done = [e for e in done if course_key(e) == course]
    return max(done, key=lambda e: e.end) if done else None
