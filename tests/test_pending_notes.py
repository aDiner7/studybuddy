"""The signal that says a week needs notes written."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))

import pending_notes as pn
from datetime import date


def test_a_transcript_alone_marks_a_week_as_pending(tmp_path, monkeypatch):
    """The bug this exists for: the task keyed off NEW SLIDES only, so a
    lecture Ari recorded produced a transcript, no slides, and nothing ever
    triggered -- POL-1101 on 31 August was never written up."""
    monkeypatch.setattr(pn, "MATERIAL", tmp_path / "material")
    monkeypatch.setattr(pn, "TRANSCRIPTS", tmp_path / "transcripts")
    monkeypatch.setattr(pn, "NOTES", tmp_path / "notes")
    d = tmp_path / "transcripts" / "POL-1101"
    d.mkdir(parents=True)
    (d / "2026-08-31-lecture.txt").write_text("x")
    assert ("POL-1101", "2026-08-31") in pn.pending()


def test_a_note_for_the_week_does_NOT_cover_material_it_never_names(tmp_path, monkeypatch):
    """RETRACTED: this asserted that any note for a week silenced every file
    in it. That is what let one Economics note mark eighteen files done. What
    must hold is that each DECK is written up, so a note that does not name
    this material leaves it pending."""
    monkeypatch.setattr(pn, "MATERIAL", tmp_path / "material")
    monkeypatch.setattr(pn, "TRANSCRIPTS", tmp_path / "transcripts")
    monkeypatch.setattr(pn, "NOTES", tmp_path / "notes")
    t = tmp_path / "transcripts" / "POL-1101"
    t.mkdir(parents=True)
    (t / "2026-08-31-lecture.txt").write_text("x")
    n = tmp_path / "notes" / "POL-1101"
    n.mkdir(parents=True)
    (n / "2026-08-31-sovereignty.md").write_text(
        "---\ncourse: POL-1101\n---\n\nSource deck: something else.pptx\n")
    assert ("POL-1101", "2026-08-31") in pn.pending()


def test_a_midweek_recording_is_filed_under_that_week_monday():
    """Notes are keyed on the week's Monday, so a Wednesday lecture must not
    open a second week of its own."""
    assert pn.week_of(date(2026, 9, 2)) == "2026-08-31"
    assert pn.week_of(date(2026, 8, 31)) == "2026-08-31"


def test_both_filename_date_shapes_are_understood():
    """Transcripts are named 2026-08-31-...; slide decks 26_02_03_...."""
    assert pn.dated("2026-08-31-new-recording-47.txt") == date(2026, 8, 31)
    assert pn.dated("26_02_03_02.1-Intro-to-Git.txt") == date(2026, 2, 3)


def test_an_undated_file_is_skipped_rather_than_guessed():
    """A deck with no date cannot be placed in a week, and a guess files the
    lecture under the wrong one."""
    assert pn.dated("lecture-notes.txt") is None
    assert pn.dated("99_99_99-bad.txt") is None


def test_the_section_suffix_is_stripped_from_the_course_code():
    """Material is staged under ECO-1010-261 while notes live under
    ECO-1010, so an unnormalised folder looks like a course nobody has ever
    written notes for -- and reports pending forever."""
    assert pn.course_of("ECO-1010-261") == "ECO-1010"
    assert pn.course_of("POL-1101-231") == "POL-1101"
    assert pn.course_of("COM-1320") == "COM-1320"
    assert pn.course_of("JTH-1022-F10") == "JTH-1022"


def test_undated_material_is_reported_rather_than_silently_skipped(tmp_path, monkeypatch):
    """The bug behind Ari's question. Most professors do not date a filename,
    so every Economics deck was staged and then ignored, while the report
    cheerfully said nothing was waiting."""
    monkeypatch.setattr(pn, "MATERIAL", tmp_path / "material")
    monkeypatch.setattr(pn, "TRANSCRIPTS", tmp_path / "transcripts")
    monkeypatch.setattr(pn, "NOTES", tmp_path / "notes")
    d = tmp_path / "material" / "ECO-1010-261"
    d.mkdir(parents=True)
    (d / "E Ch 2 Thinking Like an Economist.txt").write_text("x")
    waiting = pn.pending()
    assert [c for c, _ in waiting] == ["ECO-1010"]
    assert any("week inferred" in s for s in next(iter(waiting.values())))


def _note(dirpath, name, source):
    dirpath.mkdir(parents=True, exist_ok=True)
    (dirpath / name).write_text(
        f"---\ncourse: X\n---\n\nSource deck: {source}\n\n## NOTES\n\nx\n")


def test_a_deck_already_written_up_is_not_reported_again(tmp_path, monkeypatch):
    monkeypatch.setattr(pn, "MATERIAL", tmp_path / "material")
    monkeypatch.setattr(pn, "TRANSCRIPTS", tmp_path / "transcripts")
    monkeypatch.setattr(pn, "NOTES", tmp_path / "notes")
    d = tmp_path / "material" / "ECO-1010-261"
    d.mkdir(parents=True)
    (d / "E Ch 2 Thinking Like an Economist.txt").write_text("x")
    _note(tmp_path / "notes" / "ECO-1010", "2026-08-31-a.md",
          "E Ch 2 Thinking Like an Economist.pptx + handouts")
    assert pn.pending() == {}


def test_an_unwritten_deck_is_still_reported_for_a_week_that_has_a_note(tmp_path, monkeypatch):
    """The bug: ECO-1010 posted eighteen files on day one, so they all
    collapsed into ONE inferred week. Writing a single note marked the whole
    term done and Chapters 3 and 14 were never written up."""
    monkeypatch.setattr(pn, "MATERIAL", tmp_path / "material")
    monkeypatch.setattr(pn, "TRANSCRIPTS", tmp_path / "transcripts")
    monkeypatch.setattr(pn, "NOTES", tmp_path / "notes")
    d = tmp_path / "material" / "ECO-1010-261"
    d.mkdir(parents=True)
    (d / "E Ch 2 Thinking Like an Economist.txt").write_text("x")
    (d / "E Ch 3 Interdependence.txt").write_text("x")
    _note(tmp_path / "notes" / "ECO-1010", "2026-08-31-a.md",
          "E Ch 2 Thinking Like an Economist.pptx")
    waiting = pn.pending()
    assert waiting, "the unwritten Chapter 3 deck was not reported"
    assert any("Ch 3" in s for v in waiting.values() for s in v)


def test_a_transcript_matches_the_recording_its_note_names(tmp_path, monkeypatch):
    """The note records the .m4a it was written from; the staged file is the
    extracted text with a date prefix. Exact matching misses it."""
    monkeypatch.setattr(pn, "MATERIAL", tmp_path / "material")
    monkeypatch.setattr(pn, "TRANSCRIPTS", tmp_path / "transcripts")
    monkeypatch.setattr(pn, "NOTES", tmp_path / "notes")
    t = tmp_path / "transcripts" / "POL-1101"
    t.mkdir(parents=True)
    (t / "2026-08-31-new-recording-47.txt").write_text("x")
    _note(tmp_path / "notes" / "POL-1101", "2026-08-31-s.md",
          "New Recording 47.m4a (lecture, 31 Aug 15:01)")
    assert pn.pending() == {}


SYLLABUS = """COURSE SCHEDULE ("not set in stone")
Tue Sep 8   Personal Narrative assignment overview; "Once More to the Lake" (White)
Thu Sep 10  Narrative form; "The Sanctuary of School" (Barry), "A Hanging" (Orwell);
            in-class writing
Thu Sep 24  REMOTE. "Eat, Memory: Orange Crush" (Li), "The Courage of Turtles" (Hoagland),
            "Indian Camp" (Hemingway); sample student narratives
Tue Nov 17  They Say/I Say: a Rogerian argument; "Letter from a Birmingham Jail" (King);
            small group peer review
"""


def _course(tmp_path, monkeypatch, syllabus=SYLLABUS):
    monkeypatch.setattr(pn, "MATERIAL", tmp_path / "material")
    monkeypatch.setattr(pn, "TRANSCRIPTS", tmp_path / "transcripts")
    monkeypatch.setattr(pn, "NOTES", tmp_path / "notes")
    monkeypatch.setattr(pn, "SYLLABI", tmp_path / "syllabi")
    monkeypatch.setattr(pn, "EXTRACTS", tmp_path / "extracts")
    (tmp_path / "syllabi").mkdir()
    (tmp_path / "syllabi" / "FYWR-1020.txt").write_text(syllabus)
    (tmp_path / "extracts").mkdir()
    (tmp_path / "extracts" / "FYWR-1020.json").write_text(
        '{"term_start": "2026-08-31", "term_end": "2026-12-22"}')
    d = tmp_path / "material" / "FYWR-1020-361"
    d.mkdir(parents=True)
    return d


def test_a_reading_is_dated_by_the_syllabus_schedule_not_by_when_it_was_fetched(tmp_path, monkeypatch):
    """The bug: FYWR-1020 posted seventeen readings on one day, none with a
    date in the name, so every one was filed under the week it was fetched.
    The syllabus says exactly which class each reading is for."""
    d = _course(tmp_path, monkeypatch)
    (d / "Once More to the Lake.txt").write_text("x")
    (d / "A Hanging.txt").write_text("x")
    (d / "Courage of Turtles Hoagland.txt").write_text("x")
    (d / "Eat Memory Orange Crush.txt").write_text("x")
    (d / "Letter_from_Birmingham_Jail.txt").write_text("x")
    waiting = pn.pending()
    assert set(waiting) == {("FYWR-1020", "2026-09-07"), ("FYWR-1020", "2026-09-21"),
                            ("FYWR-1020", "2026-11-16")}
    assert sorted(waiting[("FYWR-1020", "2026-09-07")]) == [
        "slides: A Hanging.txt (dated by the syllabus schedule)",
        "slides: Once More to the Lake.txt (dated by the syllabus schedule)"]
    assert not any("inferred" in s for v in waiting.values() for s in v)


def test_a_reading_the_schedule_does_not_place_is_a_library_item_not_a_week(tmp_path, monkeypatch):
    """This used to fall back to the fetch date. FYWR-1020 posted the whole
    term's reading library in one afternoon, 54 undated files the schedule
    names nowhere, and every one landed in the week of 31 August as a week
    needing notes. When the syllabus HAS a schedule and does not place a
    file, the syllabus is saying it is not this week's material."""
    d = _course(tmp_path, monkeypatch)
    (d / "Didion_On Keeping a Notebook (Exploratory).txt").write_text("x")
    assert pn.pending() == {}
    assert pn.unplaced() == {
        "FYWR-1020": ["Didion_On Keeping a Notebook (Exploratory).txt"]}


def test_a_library_item_is_listed_but_does_not_make_the_run_say_notes_are_needed(tmp_path, monkeypatch, capsys):
    """Not silently dropped -- that is what hid the Economics decks. Listed,
    labelled, and outside the count that wakes the scheduled task."""
    d = _course(tmp_path, monkeypatch)
    (d / "Didion_On Keeping a Notebook (Exploratory).txt").write_text("x")
    assert pn.main() == 0
    out = capsys.readouterr().out
    assert "Didion_On Keeping a Notebook" in out
    assert "not placed by the syllabus schedule" in out
    assert "need notes written" not in out


def test_a_name_that_matches_two_schedule_dates_is_not_guessed(tmp_path, monkeypatch):
    """`Narrative` appears on two class days; picking either would be a guess."""
    d = _course(tmp_path, monkeypatch)
    (d / "Narrative.txt").write_text("x")
    assert pn.syllabus_dates("FYWR-1020")  # the schedule was parsed
    assert pn.dated_by_syllabus("FYWR-1020", "Narrative.txt") is None


def test_the_schedule_year_comes_from_the_term_not_from_today(tmp_path, monkeypatch):
    """`Tue Sep 8` carries no year. A spring reading in January belongs to
    the term's END year, not its start."""
    _course(tmp_path, monkeypatch, syllabus="Tue Sep 8  \"Alpha\"\nThu Jan 14  \"Omega\"\n")
    (tmp_path / "extracts" / "FYWR-1020.json").write_text(
        '{"term_start": "2026-08-31", "term_end": "2027-01-20"}')
    assert pn.dated_by_syllabus("FYWR-1020", "Alpha.txt") == date(2026, 9, 8)
    assert pn.dated_by_syllabus("FYWR-1020", "Omega.txt") == date(2027, 1, 14)


def test_a_course_with_no_cached_syllabus_is_simply_undated(tmp_path, monkeypatch):
    _course(tmp_path, monkeypatch)
    assert pn.dated_by_syllabus("ECO-1010", "E Ch 2.txt") is None
