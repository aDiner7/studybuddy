"""The weekend review over the quizzes the weekly job already generates.

16-17 questions per course per week were being written and then never seen
again. Testing yourself once, the week you learned something, is close to
useless; the retention comes from being asked again once the week is over.

The rule is one sitting: everything taught Monday to Friday comes up for
review on Saturday and stays up through Sunday. Monday starts a new week and
the tab clears. This replaced the 3/10/30-day expanding schedule (decision
2026-09-05), which spread one week's quiz across a month of separate days.

Deliberately STATELESS. There is no "I got this right" store, because the
dashboard is a rendered page with nowhere to record an answer, and a tracker
whose state can only ever go stale is worse than an honest schedule. What is
due is a pure function of the week date and today's date, so it is identical
on the phone, in the terminal, and in a test.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .notes import Note, QuizItem, parse_quiz

SATURDAY = 5   # date.weekday()


@dataclass(frozen=True)
class Due:
    note: Note
    questions: list[QuizItem]

    @property
    def label(self) -> str:
        return "Weekend review"


def _week_date(note: Note) -> date | None:
    """The Monday of the note's week. `week` is meant to be a Monday already,
    but one hand-placed note carries a Tuesday, and a note that never comes
    up for review is worse than one bucketed a day off."""
    try:
        day = date.fromisoformat(note.week)
    except (ValueError, TypeError):
        return None
    return day - timedelta(days=day.weekday())


def _review_week(today: date) -> date | None:
    """The Monday of the week under review, if today is its weekend."""
    if today.weekday() < SATURDAY:
        return None
    return today - timedelta(days=today.weekday())


def due_reviews(notes: list[Note], today: date) -> list[Due]:
    """The week's reviews, if today is Saturday or Sunday; else nothing.

    Every note from the week that just ended is due together, so the tab is
    one sitting over the whole week rather than one course at a time.
    """
    week = _review_week(today)
    if week is None:
        return []
    due: list[Due] = []
    for note in notes:
        if _week_date(note) != week:
            continue
        questions = parse_quiz(note.body)
        if not questions:
            continue                      # nothing to ask; not a review
        due.append(Due(note, questions))
    return sorted(due, key=lambda d: d.note.course)


def upcoming_review(note: Note, today: date) -> int | None:
    """Days until this note's review Saturday: 0 over its weekend, None once
    that weekend has passed or the week is unreadable."""
    week = _week_date(note)
    if week is None:
        return None
    saturday = week + timedelta(days=SATURDAY)
    if today > saturday + timedelta(days=1):
        return None
    return max(0, (saturday - today).days)


# --- lectures of the week -------------------------------------------------

@dataclass(frozen=True)
class WeekGroup:
    """Every chapter one course taught in one week, in the order it was
    taught. The unit the "Lectures of the week" document is built from, and
    the row the Review tab keeps after the weekend has cleared the quizzes."""
    course: str
    week: str              # ISO Monday
    notes: list[Note]
    current: bool          # this week's group, still filling in


def week_groups(notes: list[Note], today: date) -> list[WeekGroup]:
    """One group per course per week already taught, newest week first
    within a course, courses in code order.

    A week that has not started is left out: readings dated months ahead are
    staged, not taught, and the Review tab lists what has happened. Stateless
    like the review: what is grouped is a function of the notes and today.
    """
    this_week = today - timedelta(days=today.weekday())
    buckets: dict[tuple[str, date], list[Note]] = {}
    for note in notes:
        week = _week_date(note)
        if week is None or week > this_week:
            continue
        buckets.setdefault((note.course, week), []).append(note)
    groups = []
    for (course, week), members in sorted(buckets.items(),
                                          key=lambda kv: (kv[0][0], -kv[0][1].toordinal())):
        ordered = sorted(members, key=lambda n: (n.posted, n.title))
        groups.append(WeekGroup(course, week.isoformat(), ordered, week == this_week))
    return groups


def week_number(week: str, term_start: str | None) -> int | None:
    """Week 1 is the week the term starts in; None when the start is unknown
    or the week is before it. Counted from the Monday of each, so a term
    that opens on a Wednesday still calls that week 1."""
    try:
        monday = date.fromisoformat(week)
        start = date.fromisoformat(term_start or "")
    except (ValueError, TypeError):
        return None
    monday -= timedelta(days=monday.weekday())
    start -= timedelta(days=start.weekday())
    if monday < start:
        return None
    return (monday - start).days // 7 + 1


def week_title(week: str, term_start: str | None) -> str:
    """`Lectures of week 3`, or `Lectures of the week of 14 Sep` when the
    term's start is not known. Ari asked for the number: it is how a
    syllabus and a professor refer to a week, and a date is not."""
    n = week_number(week, term_start)
    if n is not None:
        return f"Lectures of week {n}"
    try:
        return f"Lectures of the week of {date.fromisoformat(week):%-d %b}"
    except ValueError:
        return f"Lectures of the week of {week}"
