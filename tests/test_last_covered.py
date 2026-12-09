"""Which lecture the "summary of last class" panel is describing.

Two bugs, both selection:

  - unbounded by date, so it took the newest note of the TERM. On 2 September
    POL-1101's panel showed the takeaway filed under 16 November.
  - a week holds more than one note, and the one Ari recorded himself lost to
    whichever sorted last. The recording IS the record of what was said.
"""
from datetime import date, datetime

import pytest

from studybuddy.brief import last_lecture
from studybuddy.notes import Note, from_recording, last_covered


def note(week, title, summary="Something.", source="Deck.pptx", course="POL-1101",
         kind="notes") -> Note:
    return Note(course=course, week=week, title=title, kind=kind,
                body=f"Source deck: {source}\n\n## NOTES\n\nBody.",
                summary=summary)


def test_a_future_lecture_is_never_the_previous_one():
    """The bug Ari saw: September's panel quoting November."""
    past = note("2026-08-31", "Sovereignty")
    future = note("2026-11-16", "Caro")
    assert last_covered([past, future], "POL-1101", "2026-08-31") is past


def test_the_recording_wins_its_week_over_the_slides():
    slides = note("2026-08-31", "Syllabus and Course Map")
    live = note("2026-08-31", "Sovereignty",
                source="New Recording 47.m4a (lecture, 31 Aug 15:01)")
    assert last_covered([slides, live], "POL-1101", "2026-08-31") is live
    assert last_covered([live, slides], "POL-1101", "2026-08-31") is live


def test_the_slides_stand_in_when_nothing_was_recorded():
    slides = note("2026-08-31", "Syllabus and Course Map")
    assert last_covered([slides], "POL-1101", "2026-08-31") is slides


def test_a_later_week_beats_an_older_recording():
    """Precedence is per lecture, not per term: last week's slides describe
    the last class, a recording from three weeks ago does not."""
    old_live = note("2026-08-24", "Constitution",
                    source="New Recording 12.m4a (lecture, 24 Aug 15:01)")
    recent = note("2026-08-31", "Sovereignty")
    assert last_covered([old_live, recent], "POL-1101", "2026-08-31") is recent


def test_the_most_recent_lecture_of_the_week_wins_not_the_first():
    """Ari, 2026-09-09: the panel showed the FIRST class of the week. Two
    recordings in one week tied on everything but title, and "Sovereignty"
    (31 Aug) sorts after "Legitimacy" (2 Sep). The lecture's own date is
    the rank; the title only breaks a real tie."""
    first = note("2026-08-31", "Sovereignty",
                 source="New Recording 47.m4a (lecture, 31 Aug 15:01)")
    latest = note("2026-08-31", "Legitimacy, Realism and the Exception",
                  source="New Recording 50.m4a (lecture, 2 Sep 15:00)")
    assert last_covered([first, latest], "POL-1101", "2026-09-07") is latest
    assert last_covered([latest, first], "POL-1101", "2026-09-07") is latest


def test_the_live_payload_is_ordered_the_same_way():
    """The browser takes the LAST entry that fits; the order it is given must
    be the rank last_covered() uses, or the two renderers disagree."""
    from studybuddy.notes import lecture_rank
    first = note("2026-08-31", "Sovereignty",
                 source="New Recording 47.m4a (lecture, 31 Aug 15:01)")
    latest = note("2026-08-31", "Legitimacy, Realism and the Exception",
                  source="New Recording 50.m4a (lecture, 2 Sep 15:00)")
    slides = note("2026-08-31", "Syllabus and Course Map")
    assert sorted([latest, first, slides], key=lecture_rank) == [slides, first, latest]


def test_two_notes_posted_the_same_day_in_different_weeks_do_not_tie():
    """Same title, same posted day, different filed weeks: the later week
    wins, in either input order, and it sorts last -- which is what the
    browser's payload walk takes."""
    from studybuddy.notes import lecture_rank
    older = note("2026-08-24", "Sovereignty", summary="Old.")
    newer = note("2026-08-31", "Sovereignty", summary="New.")
    older = Note(**{**older.__dict__, "posted": "2026-08-30"})
    newer = Note(**{**newer.__dict__, "posted": "2026-08-30"})
    assert last_covered([older, newer], "POL-1101", "2026-09-07") is newer
    assert last_covered([newer, older], "POL-1101", "2026-09-07") is newer
    assert sorted([newer, older], key=lecture_rank)[-1] is newer


def test_an_exact_tie_resolves_the_way_the_browser_resolves_it():
    """Two files nothing distinguishes: the loader does not forbid them.
    Python used to keep the FIRST of equal keys (max) while the browser
    keeps the LAST of the sorted payload. Both now take the last, from the
    same input order, so a duplicate cannot make the two renderers part."""
    from studybuddy.notes import lecture_rank
    first = note("2026-08-31", "Sovereignty", summary="First file.")
    second = note("2026-08-31", "Sovereignty", summary="Second file.")
    assert lecture_rank(first) == lecture_rank(second)
    assert last_covered([first, second], "POL-1101", "2026-09-07") is second
    assert sorted([first, second], key=lecture_rank)[-1] is second


def test_no_notes_at_all_is_not_an_error():
    assert last_covered([], "POL-1101", "2026-08-31") is None


def test_a_course_with_only_future_notes_has_nothing_to_show():
    assert last_covered([note("2026-11-16", "Caro")], "POL-1101",
                        "2026-08-31") is None


def test_another_subject_is_never_borrowed():
    other = note("2026-08-31", "Trade", course="ECO-1010")
    assert last_covered([other], "POL-1101", "2026-08-31") is None


def test_a_note_with_no_summary_is_skipped():
    """It renders as an empty panel, which reads as a broken feature rather
    than as "nothing was captured"."""
    empty = note("2026-08-31", "Sovereignty", summary="")
    older = note("2026-08-24", "Constitution")
    assert last_covered([empty, older], "POL-1101", "2026-08-31") is older


def test_a_quiz_is_not_a_lecture_summary():
    quiz = note("2026-08-31", "Sovereignty quiz", kind="quiz")
    assert last_covered([quiz], "POL-1101", "2026-08-31") is None


@pytest.mark.parametrize("source, expected", [
    ("New Recording 47.m4a (lecture, 31 Aug 15:01)", True),
    ("lecture.MP3", True),
    ("E Ch 2 Thinking Like an Economist.pptx", False),
    ("US.Constitution.pdf", False),
    ("", False),
])
def test_what_counts_as_a_recording(source, expected):
    assert from_recording(note("2026-08-31", "x", source=source)) is expected


def test_the_pre_class_brief_makes_the_same_choice():
    """The brief and the panel answer the same question. Two copies of the
    rule is how they came to disagree."""
    slides = note("2026-08-31", "Syllabus and Course Map")
    live = note("2026-08-31", "Sovereignty",
                source="New Recording 47.m4a (lecture, 31 Aug 15:01)")
    future = note("2026-11-16", "Caro")
    found = last_lecture([slides, live, future], "POL-1101",
                         datetime(2026, 9, 7, 15, 0))
    assert found is live


def test_the_brief_still_excludes_this_week():
    """A note for the class you are walking INTO is not where you left off."""
    today = note("2026-08-31", "Sovereignty")
    assert last_lecture([today], "POL-1101", datetime(2026, 9, 2, 15, 0)) is None


def _bd():
    import pathlib
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    import build_dashboard as bd
    return bd


def _session(code, day, hour):
    from studybuddy.calendar_sync import CalendarEvent
    start = datetime(2026, 9, day, hour)
    return CalendarEvent(uid=f"canvas-agent-{code}-{day}@x", summary=f"{code} — Course",
                         start=start, end=start.replace(hour=hour + 1),
                         location="Glueck Center G519")


def test_the_panel_is_a_plain_block_so_the_takeaway_is_actually_read():
    """RETRACTED 2026-09-02, twice: closed-by-default, then open-by-default
    but still a fold inside the blue card. Ari reported the summary "not
    showing up" while the right sentence sat one click away. A panel whose
    whole job is to show a sentence shows it, with no control at all."""
    bd = _bd()
    events = [_session("POL-1101", 1, 15), _session("POL-1101", 2, 15)]
    html = bd.previous_panel(events, datetime(2026, 9, 2, 14, 0),
                             [note("2026-08-31", "Sovereignty",
                                   summary="What we covered.")],
                             events[1])
    assert "<section data-page=now><h2 id=pvlabel>" in html
    assert "<details" not in html
    assert "What we covered." in html


def test_the_first_session_panel_is_a_plain_block_too():
    bd = _bd()
    upcoming = _session("POL-1101", 2, 15)
    html = bd.previous_panel([upcoming], datetime(2026, 9, 2, 14, 0), [], upcoming)
    assert "<section data-page=now><h2 id=pvlabel>" in html
    assert "<details" not in html
    assert "first session of this course" in html


def test_the_panel_does_not_say_the_course_name_twice():
    """The label names the course; the body used to name it again directly
    underneath. Invisible while the panel was shut, obvious once it opened."""
    bd = _bd()
    bd.NAMES["POL-1101"] = "Introduction to American Politics"
    events = [_session("POL-1101", 1, 15), _session("POL-1101", 2, 15)]
    html = bd.previous_panel(events, datetime(2026, 9, 2, 14, 0),
                             [note("2026-08-31", "Sovereignty")], events[1])
    assert html.count("Introduction to American Politics") == 1
    # The day and time stay: they are what tells two blocks of one course
    # apart now that the name is gone.
    assert "Tuesday 01 Sep" in html and "15:00" in html


# Saying where a note came from ---------------------------------------------

from studybuddy.notes import recorded_on, recording_tag  # noqa: E402


def test_a_recorded_lecture_says_so_with_its_date():
    live = note("2026-08-31", "Sovereignty",
                source="New Recording 47.m4a (lecture, 31 Aug 15:01)")
    assert recorded_on(live) == "2026-08-31"
    assert recording_tag(live) == "[from a recorded lecture — voice memo, 31 Aug]"


def test_a_note_off_a_slide_deck_carries_no_tag():
    """The mark means something only if it is absent from the other kind."""
    slides = note("2026-08-31", "Syllabus", source="POLI1101.Reyes.Fall.2026.pdf")
    assert recording_tag(slides) == ""
    assert recorded_on(slides) == ""


@pytest.mark.parametrize("source, expected", [
    ("New Recording 47.m4a (lecture, 31 Aug 15:01)", "2026-08-31"),
    ("2026-08-27T1630-lecture.m4a", "2026-08-27"),
    ("20260827 1630.m4a", "2026-08-27"),
    ("lecture 3 September.mp3", "2026-09-03"),
])
def test_the_date_is_read_from_however_the_source_was_written(source, expected):
    assert recorded_on(note("2026-08-31", "x", source=source)) == expected


def test_a_note_written_from_the_transcript_file_is_a_recording_too():
    """Ari, 2026-09-10: the War Powers note carried no "recorded lecture"
    label. The task had done as told and named the file it read -- the
    transcript, `2026-09-09-new-recording-56.txt` -- and the marker only
    knew the audio's name. A transcript IS the recording, written down; its
    date-prefixed name is one no slide deck ever has."""
    live = note("2026-09-07", "War Powers", source="2026-09-09-new-recording-56.txt")
    assert from_recording(live) is True
    assert recorded_on(live) == "2026-09-09"
    assert recording_tag(live) == "[from a recorded lecture — voice memo, 9 Sep]"
    # A reading that happens to be a .txt is still not a recording.
    assert from_recording(note("2026-09-07", "A Hanging", source="A Hanging.txt")) is False


def test_an_undatable_recording_still_says_it_was_recorded():
    """The date is the nice-to-have; the provenance is the point. A guess
    would be worse -- the note's week is a Monday that may hold two lectures,
    so falling back to it would confidently print the wrong day."""
    live = note("2026-08-31", "Sovereignty", source="lecture.m4a")
    assert recorded_on(live) == ""
    assert recording_tag(live) == "[from a recorded lecture — voice memo]"


def test_an_impossible_date_is_refused_rather_than_rounded():
    assert recorded_on(note("2026-08-31", "x", source="31 February.m4a")) == ""


def test_the_last_class_panel_shows_where_the_summary_came_from():
    bd = _bd()
    events = [_session("POL-1101", 1, 15), _session("POL-1101", 2, 15)]
    html = bd.previous_panel(events, datetime(2026, 9, 2, 14, 0),
                             [note("2026-08-31", "Sovereignty",
                                   source="Rec 47.m4a (lecture, 31 Aug 15:01)")],
                             events[1])
    assert "[from a recorded lecture — voice memo, 31 Aug]" in html


def test_the_panel_stays_quiet_for_a_note_off_the_slides():
    bd = _bd()
    events = [_session("POL-1101", 1, 15), _session("POL-1101", 2, 15)]
    html = bd.previous_panel(events, datetime(2026, 9, 2, 14, 0),
                             [note("2026-08-31", "Syllabus", source="deck.pdf")],
                             events[1])
    assert "voice memo" not in html


def test_the_google_doc_carries_the_same_line():
    """The Doc is where a note is actually read at length. A provenance mark
    on the board and not in the document is half a feature."""
    from studybuddy.note_doc import note_html
    live = note("2026-08-31", "Sovereignty",
                source="New Recording 47.m4a (lecture, 31 Aug 15:01)")
    assert "[from a recorded lecture — voice memo, 31 Aug]" in note_html(live)
    slides = note("2026-08-31", "Syllabus", source="deck.pdf")
    assert "voice memo" not in note_html(slides)


def test_the_week_grid_asks_for_deadlines_as_well_as_classes():
    """day_schedule() answers "what happens on this day"; day_deadlines()
    answers "what is owed on it". The grid needs both -- it had only the
    first, so a deadline showed in Due next and nowhere on the calendar."""
    from studybuddy.calendar_sync import CalendarEvent
    from studybuddy.dashboard import day_deadlines, day_schedule
    due = CalendarEvent(uid="canvas-agent-due-1@x",
                        summary="ECO-1010 — Homework 1",
                        start=datetime(2026, 9, 9), end=datetime(2026, 9, 10),
                        all_day=True, description="due 18:45")
    lecture = _session("POL-1101", 9, 15)
    events = [due, lecture]
    day = date(2026, 9, 9)
    assert day_schedule(events, day) == [lecture]
    assert day_deadlines(events, day) == [due]


def test_two_deadlines_on_one_day_keep_a_stable_order():
    """All-day events have no time to sort by, so without a key the row
    follows whatever order Canvas answered in and reshuffles between builds."""
    from studybuddy.calendar_sync import CalendarEvent
    from studybuddy.dashboard import day_deadlines

    def due(name):
        return CalendarEvent(uid=f"canvas-agent-due-{name}@x",
                             summary=f"ECO-1010 — {name}",
                             start=datetime(2026, 9, 9), end=datetime(2026, 9, 10),
                             all_day=True)
    b, a = due("Beta"), due("Alpha")
    assert [e.summary for e in day_deadlines([b, a], date(2026, 9, 9))] == \
        ["ECO-1010 — Alpha", "ECO-1010 — Beta"]


@pytest.mark.parametrize("description, expected", [
    ("due 23:59; 100 points", "23:59"),
    ("due 18:45; 10 points", "18:45"),
    ("due 9:05", "9:05"),
    ("due 23:59; 10 points\nhttps://yu.instructure.com/x", "23:59"),
    ("10 points", ""),
    ("", ""),
    (None, ""),
])
def test_the_due_hour_is_read_back_out_of_the_description(description, expected):
    """A Canvas deadline is an all-day event -- that is what lands it on the
    right day in every calendar app regardless of timezone -- so it carries no
    start time. The hour is written into the description and read back here."""
    bd = _bd()
    assert bd.due_time(description) == expected


def test_the_week_chip_shows_the_hour_it_is_due():
    bd = _bd()
    from studybuddy.calendar_sync import CalendarEvent
    bd.NAMES["ECO-1010"] = "Principles of Economics"
    due = CalendarEvent(uid="canvas-agent-due-1@x", summary="ECO-1010 — Homework 1",
                        start=datetime(2026, 9, 9), end=datetime(2026, 9, 10),
                        all_day=True, description="due 18:45; 10 points")
    chip = bd.due_chip(due)
    assert "due 18:45" in chip
    assert "Principles of Economics" in chip and "Homework 1" in chip


def test_a_deadline_with_no_stated_hour_still_renders():
    """Canvas can hold a dated assignment with no time. The chip must say it
    is due that day rather than printing a dangling "due"."""
    bd = _bd()
    from studybuddy.calendar_sync import CalendarEvent
    due = CalendarEvent(uid="canvas-agent-due-2@x", summary="ECO-1010 — Essay",
                        start=datetime(2026, 9, 9), end=datetime(2026, 9, 10),
                        all_day=True, description="10 points")
    chip = bd.due_chip(due)
    # The word alone, no hour: the time column of the week row (.t) is
    # "due" with nothing after it.
    assert "<b class=t>due</b>" in chip and "Essay" in chip
