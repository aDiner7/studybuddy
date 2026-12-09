"""The loop must CHANGE the next draft, not merely log a diff.

A store of corrections nothing reads is a log file with ambitions.
"""
from pathlib import Path

from studybuddy.feedback import (add_lesson, apply_analysis,
                                   edit_since_snapshot, lessons_for,
                                   lessons_section, record_snapshot)
from studybuddy.homework import assignment_brief

ASSIGNMENT = {"id": 991, "name": "Essay 1", "due_at": "2026-09-20T03:59:00Z",
              "points_possible": 100, "description": "<p>Write an essay.</p>"}


def _brief(lessons: str = "") -> str:
    return assignment_brief(ASSIGNMENT, "POL-1301", materials=[], lessons=lessons)


def test_an_edit_travels_all_the_way_into_the_next_brief(tmp_path):
    store = tmp_path / "lessons.json"
    draft = tmp_path / "drafts" / "POL-1301-991.md"
    draft.parent.mkdir(parents=True)

    # 1. the tool writes the DRAFT, and banks what it wrote. A brief whose
    #    draft section is still the placeholder is not something Ari edits:
    #    the first text to land there is the tool's, and is not an edit.
    draft.write_text(_brief().replace(
        "_Written in-session by Claude Code. Everything above is context._",
        "Opening with a throat-clearing sentence, then the argument."))
    record_snapshot(draft)

    # 2. Ari edits it
    draft.write_text(draft.read_text().replace(
        "Opening with a throat-clearing sentence, then the argument.",
        "I always cut the throat-clearing opener."))

    # 3. the sweep detects it -- but a bare detection is NOT usable yet
    lesson = edit_since_snapshot(draft)
    assert lesson is not None and not lesson.analysed
    assert lessons_section([lesson]) == ""

    # 4. a session with a model explains it
    lesson = apply_analysis(lesson, {
        "why": "The closing line was boilerplate that said nothing.",
        "instead": "End on the argument's last point, not a sign-off.",
        "scope": "structure", "confidence": "high"})
    add_lesson(lesson, store)

    # 5. the NEXT brief carries the REASON, not the diff
    later = _brief(lessons_section(lessons_for("POL-1301", store)))
    assert "The closing line was boilerplate" in later
    assert "End on the argument's last point" in later
    assert "What Ari changed in earlier drafts" in later


def test_the_corrections_sit_above_the_drafting_space(tmp_path):
    """Below the draft heading they would be read after the writing, which is
    too late to change it."""
    store = tmp_path / "lessons.json"
    draft = tmp_path / "d" / "POL-1301-991.md"
    draft.parent.mkdir(parents=True)
    drafted = _brief().replace(
        "_Written in-session by Claude Code. Everything above is context._",
        "The draft.")
    draft.write_text(drafted)
    record_snapshot(draft)
    draft.write_text(drafted.replace("Write an essay.", "Cut this line."))
    add_lesson(apply_analysis(edit_since_snapshot(draft),
                              {"why": "w", "instead": "i", "scope": "tone",
                               "confidence": "low"}), store)

    later = _brief(lessons_section(lessons_for("POL-1301", store)))
    assert later.index("What Ari changed") < later.index("## Draft")


def test_a_course_with_no_history_gets_an_unchanged_brief():
    """The section must be absent, not an empty heading."""
    assert "What Ari changed" not in _brief("")


def test_another_courses_corrections_do_not_leak_in(tmp_path):
    store = tmp_path / "lessons.json"
    draft = tmp_path / "d" / "PHY-1021-5.md"
    draft.parent.mkdir(parents=True)
    draft.write_text("a\nb\n")
    record_snapshot(draft)
    draft.write_text("a\n")
    add_lesson(apply_analysis(edit_since_snapshot(draft),
                              {"why": "w", "instead": "i"}), store)
    assert lessons_for("POL-1301", store) == []
