"""The pre-class brief.

The load-bearing decision is when NOT to send. Google Calendar already tells
Ari the time and room; a brief that repeats it is noise, and a channel that
cries wolf gets muted -- taking the useful briefs with it. So most of these
tests pin refusals.
"""
from datetime import datetime, timedelta

from studybuddy.brief import (
    LEAD_TIME, WINDOW, compose, last_lecture, upcoming_session,
)
from studybuddy.calendar_sync import CalendarEvent
from studybuddy.notes import Note


def _session(code="PHY-1021", start=datetime(2026, 9, 2, 16, 30), minutes=75,
             location="Belfer Hall B203"):
    return CalendarEvent(uid=f"u-{code}", summary=f"{code} — The Physical Universe",
                         start=start, end=start + timedelta(minutes=minutes),
                         location=location)


# Default week is the week BEFORE the session's own (Wed 2 Sep -> Mon 31 Aug),
# because a note filed under the session's own week is not "last time".
def _note(course="PHY-1021", week="2026-08-24", summary="Quantification and data.",
          title="Quantification"):
    return Note(course=course, week=week, title=title, kind="notes", body="b",
                summary=summary)


NOW = datetime(2026, 9, 2, 16, 15)          # 15 minutes before the class


def test_the_next_class_is_found_at_the_lead_time():
    assert upcoming_session([_session()], NOW) is not None


def test_a_poll_landing_slightly_early_or_late_still_catches_it():
    """The job polls on a schedule; it will never run at the exact minute."""
    for drift in (-WINDOW, timedelta(0), WINDOW):
        assert upcoming_session([_session()], NOW + drift) is not None


def test_a_class_far_away_is_not_upcoming():
    assert upcoming_session([_session()], NOW - timedelta(hours=2)) is None


def test_a_class_already_started_is_not_upcoming():
    assert upcoming_session([_session()], datetime(2026, 9, 2, 16, 35)) is None


def test_all_day_events_are_never_a_class():
    banner = CalendarEvent(uid="d", summary="PHY-1021 — Essay due",
                           start=datetime(2026, 9, 2, 0, 0),
                           end=datetime(2026, 9, 3, 0, 0), all_day=True)
    assert upcoming_session([banner], NOW) is None


def test_nothing_is_sent_when_there_is_nothing_to_say():
    """The common early-term case. Silence beats repeating the calendar."""
    assert compose(_session(), notes=[]) is None


def test_a_brief_is_sent_when_there_is_a_previous_lecture():
    brief = compose(_session(), notes=[_note()])
    assert brief is not None
    assert brief.last_covered == "Quantification and data."
    assert "Last time: Quantification and data." in brief.body()


def test_a_brief_is_sent_for_new_material_even_with_no_previous_lecture():
    brief = compose(_session(), notes=[], new_material=["03-Arrays.pdf"])
    assert brief is not None
    assert "New material posted: 03-Arrays.pdf" in brief.body()


def test_this_weeks_own_note_is_not_treated_as_last_time():
    """A note for today's lecture has not happened yet -- 'where you left off'
    means the PREVIOUS week."""
    this_week = _note(week="2026-08-31")          # Mon of the session's own week
    assert last_lecture([this_week], "PHY-1021", datetime(2026, 9, 2, 16, 30)) is None


def test_the_most_recent_earlier_lecture_wins():
    older = _note(week="2026-08-17", summary="Older.")
    newer = _note(week="2026-08-24", summary="Newer.")
    found = last_lecture([older, newer], "PHY-1021", datetime(2026, 9, 2, 16, 30))
    assert found.summary == "Newer."


def test_another_courses_notes_are_never_used():
    other = _note(course="POL-1301", week="2026-08-24", summary="Not this one.")
    assert last_lecture([other], "PHY-1021", datetime(2026, 9, 2, 16, 30)) is None


def test_the_headline_counts_down_from_the_moment_it_is_rendered():
    """A Brief built at one moment and shown at another must not claim a stale
    countdown, so the minutes are computed from `now`, not stored."""
    brief = compose(_session(), notes=[_note()])
    assert brief.headline(NOW).startswith("PHY-1021 in 15 min")
    assert brief.headline(NOW + timedelta(minutes=10)).startswith("PHY-1021 in 5 min")


def test_a_missing_room_says_so_rather_than_rendering_blank():
    brief = compose(_session(location=None), notes=[_note()])
    assert "room not set" in brief.headline(NOW)
