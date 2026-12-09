"""Class blocks from syllabus meeting times.

Meeting times are absent from the Canvas API (docs/api-findings.md §6) but ARE
present in 1 of 6 readable syllabi, so the calendar reads the syllabus first and
asks the user only for what is missing.
"""
from datetime import date

import pytest

from studybuddy.calendar_sync import class_events, to_ics
from studybuddy.extract.syllabus import MeetingTime, SyllabusExtract

# These fixtures use past terms on purpose; pin "today" inside them so the
# finished-course filter does not turn every geometry test into a date test.
PINNED_TODAY = date(2025, 9, 1)


def _extract(meetings, term_start="2025-08-26", term_end="2025-12-15"):
    return SyllabusExtract(
        course_name="Pre-Calculus", components=[{"name": "Final", "weight_pct": 100.0}], key_dates=[],
        meeting_times=meetings, term_start=term_start, term_end=term_end,
    )


def _mt(**kw):
    base = dict(days=["TU", "TH"], start="15:00", end="16:15", room="Furst F215")
    base.update(kw)
    return MeetingTime(**base)


def test_first_occurrence_lands_on_a_real_meeting_day():
    """term_start 2025-08-26 is a Tuesday, so a TU/TH class starts that day."""
    ev = class_events(_extract([_mt()]), "MAT-1160", today=PINNED_TODAY)[0]
    assert ev.start.strftime("%Y-%m-%d %H:%M") == "2025-08-26 15:00"


def test_first_occurrence_skips_forward_when_term_starts_off_cycle():
    """term_start Wednesday, class meets Mondays -> first block is the Monday
    AFTER, never a block on a day the class does not meet."""
    ev = class_events(_extract([_mt(days=["MO"])], term_start="2025-08-27"), "X", today=PINNED_TODAY)[0]
    assert ev.start.strftime("%A %Y-%m-%d") == "Monday 2025-09-01"


def test_recurrence_stops_at_term_end():
    ics = to_ics(class_events(_extract([_mt()]), "MAT-1160", today=PINNED_TODAY))
    assert "UNTIL=20251215" in ics
    assert "BYDAY=TU,TH" in ics


def test_incomplete_meeting_time_is_skipped_not_guessed():
    """MAT-1412 states lecture DAYS but no clock times. Inventing 9am would put
    a wrong block on the calendar, which is worse than no block."""
    assert class_events(_extract([_mt(start=None, end=None)]), "MAT-1412", today=PINNED_TODAY) == []


def test_missing_term_START_produces_no_events():
    """A missing term_end is now handled by a rolling horizon (see
    test_open_ended_term.py). A missing term_start still yields nothing --
    there is no anchor to schedule from."""
    assert class_events(_extract([_mt()], term_start=None), "X", today=PINNED_TODAY) == []


def test_room_becomes_the_event_location():
    assert class_events(_extract([_mt()]), "MAT-1160", today=PINNED_TODAY)[0].location == "Furst F215"


def test_separate_meeting_blocks_become_separate_events():
    """A lecture block and a recitation block are different times, not one rule."""
    e = _extract([_mt(days=["MO", "WE"], label="lecture"),
                  _mt(days=["FR"], start="10:00", end="11:00", label="recitation")])
    assert len(class_events(e, "X", today=PINNED_TODAY)) == 2


def test_ics_is_wellformed():
    ics = to_ics(class_events(_extract([_mt()]), "MAT-1160", today=PINNED_TODAY))
    assert ics.startswith("BEGIN:VCALENDAR") and ics.rstrip().endswith("END:VCALENDAR")
    assert ics.count("BEGIN:VEVENT") == 1
    assert "TZID=America/New_York" in ics


def test_event_uid_is_stable_for_idempotent_reimport():
    """Re-importing must update rather than duplicate."""
    a = class_events(_extract([_mt()]), "MAT-1160", today=PINNED_TODAY)[0].uid
    b = class_events(_extract([_mt()]), "MAT-1160", today=PINNED_TODAY)[0].uid
    assert a == b and "mat-1160" in a.lower()


def test_real_extract_produces_the_expected_block():
    from studybuddy.extract.syllabus import load_extract
    e = load_extract("MAT-1160")
    if e is None or not e.meeting_times:
        pytest.skip("MAT-1160 meeting times not present")
    events = class_events(e, "MAT-1160", today=PINNED_TODAY)
    assert len(events) == 1
    assert events[0].start.strftime("%H:%M") == "15:00"
    assert "F215" in (events[0].location or "")


def test_a_block_with_its_own_dates_recurs_only_inside_them():
    """A registrar block that runs for part of the term starts and stops on its own dates."""
    ics = to_ics(class_events(_extract([_mt(first_day="2025-10-20", last_day="2025-11-14")]),
                              "MAT-1160", today=PINNED_TODAY))
    assert "DTSTART:20251021T150000" in ics.replace(";TZID=America/New_York", "") or "20251021" in ics
    assert "UNTIL=20251114" in ics


def test_a_block_range_never_outruns_the_term():
    ics = to_ics(class_events(_extract([_mt(first_day="2025-08-26", last_day="2026-01-05")]),
                              "MAT-1160", today=PINNED_TODAY))
    assert "UNTIL=20251215" in ics


def test_a_carriage_return_cannot_smuggle_a_property_line():
    """A lone CR is a line end to some parsers. Model-extracted rooms and
    Canvas assignment names reach the escaper, so it must go."""
    from studybuddy.calendar_sync import _escape
    out = _escape("Room F401\r\nATTENDEE:mailto:x@y")
    assert "\r" not in out
    assert out == r"Room F401\nATTENDEE:mailto:x@y"


def test_the_feed_and_the_google_event_carry_the_campus_zone():
    """tasks/campus-timezone-plan.md: a 10:00 class in Los Angeles is 10:00 there, not 10:00 Eastern."""
    from datetime import date, datetime

    from studybuddy.calendar_sync import CalendarEvent, _until_for, to_google_event, to_ics
    la = "America/Los_Angeles"
    event = CalendarEvent(uid="u-1", summary="PHY", start=datetime(2026, 9, 14, 10, 0), end=datetime(2026, 9, 14, 11, 15))
    assert "DTSTART;TZID=America/New_York:20260914T100000" in to_ics([event])
    assert "DTSTART;TZID=America/Los_Angeles:20260914T100000" in to_ics([event], tzid=la)
    assert to_google_event(event, tzid=la)["start"] == {"dateTime": "2026-09-14T10:00:00", "timeZone": la}
    timed = {"start": {"dateTime": "2026-09-01T10:00:00-07:00"}}
    assert _until_for(timed, date(2026, 9, 20)) == "20260920T040000Z"            # Eastern midnight
    assert _until_for(timed, date(2026, 9, 20), tzid=la) == "20260920T070000Z"   # Pacific midnight


def test_a_weekly_block_expands_into_every_meeting_it_holds():
    """A recurring class is ONE event whose .start is the term's first
    meeting. Anything asking "is this hour free" must expand it first, or it
    sees one Tuesday in August and nothing after it."""
    from studybuddy.calendar_sync import occurrences
    block = class_events(_extract([_mt()]), "MAT-1160", today=PINNED_TODAY)[0]
    assert block.rrule and block.start.date() == date(2025, 8, 26)
    out = occurrences([block], date(2025, 9, 1), date(2025, 9, 14))
    assert [e.start.date() for e in out] == [
        date(2025, 9, 2), date(2025, 9, 4), date(2025, 9, 9), date(2025, 9, 11)]
    assert all(e.rrule is None for e in out), "an occurrence carries no rule"
    assert all((e.start.hour, e.end.hour) == (15, 16) for e in out)
    assert all(e.location == "Furst F215" for e in out)


def test_expansion_stops_at_the_rule_s_own_until():
    from studybuddy.calendar_sync import occurrences
    block = class_events(_extract([_mt(last_day="2025-09-09")]), "MAT-1160",
                         today=PINNED_TODAY)[0]
    out = occurrences([block], date(2025, 9, 1), date(2025, 12, 1))
    assert [e.start.date() for e in out] == [date(2025, 9, 2), date(2025, 9, 4),
                                             date(2025, 9, 9)]


def test_a_dated_block_passes_through_and_one_out_of_range_is_dropped():
    from studybuddy.calendar_sync import occurrences
    blocks = class_events(_extract([_mt(dates=["2025-09-03", "2025-10-20"])]),
                          "MAT-1160", today=PINNED_TODAY)
    out = occurrences(blocks, date(2025, 9, 1), date(2025, 9, 30))
    assert [e.start.date() for e in out] == [date(2025, 9, 3)]


def test_a_rule_in_an_unknown_shape_is_not_guessed_at():
    """Passed through as the single occurrence the caller already had, rather
    than expanded into meetings that may not exist."""
    from dataclasses import replace
    from studybuddy.calendar_sync import occurrences
    block = class_events(_extract([_mt()]), "MAT-1160", today=PINNED_TODAY)[0]
    odd = replace(block, rrule="FREQ=MONTHLY;BYMONTHDAY=3")
    assert occurrences([odd], date(2025, 8, 1), date(2025, 12, 1)) == [odd]


@pytest.mark.parametrize("rule", [
    "FREQ=WEEKLY;BYDAY=TU;INTERVAL=2;UNTIL=20261020T235959Z",   # a fortnightly lab
    "FREQ=WEEKLY;BYDAY=TU;COUNT=3",
    "FREQ=WEEKLY;BYDAY=TU;BYSETPOS=1",
])
def test_a_rule_carrying_parts_we_do_not_honour_is_refused(rule):
    """Reading BYDAY off a fortnightly rule marks the lab busy every week, and
    the planner then refuses Tuesdays it could have used. Refuse the whole
    rule rather than half-read it."""
    from studybuddy.calendar_sync import _weekly_rule
    assert _weekly_rule(rule) is None
