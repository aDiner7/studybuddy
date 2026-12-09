"""Lecture notes and quizzes: storage, parsing, and quiz structure.

Written in a Claude Code session from staged slide text, then EMBEDDED in the
dashboard rather than linked -- a file:// link is useless on a phone, which is
the whole point of the artifact.
"""
import pathlib

import pytest

from studybuddy.notes import Note, parse_note, parse_quiz, group_by_course

RAW = """---
course: COM-1320
week: 2026-02-03
title: Introduction to Git
kind: notes
---
Git stores snapshots, not diffs.

A commit is immutable.
"""


def test_frontmatter_fields_are_parsed():
    note = parse_note(RAW)
    assert note.course == "COM-1320"
    assert note.week == "2026-02-03"
    assert note.title == "Introduction to Git"
    assert note.kind == "notes"


def test_body_excludes_the_frontmatter():
    assert parse_note(RAW).body.startswith("Git stores snapshots")
    assert "---" not in parse_note(RAW).body


def test_a_file_without_frontmatter_is_rejected_rather_than_half_parsed():
    with pytest.raises(ValueError):
        parse_note("just some text\nwith no frontmatter")


def test_missing_required_field_is_rejected():
    with pytest.raises(ValueError):
        parse_note("---\ncourse: X\n---\nbody")


def test_kind_defaults_to_notes_when_absent():
    note = parse_note("---\ncourse: X\nweek: 2026-01-05\ntitle: T\n---\nbody")
    assert note.kind == "notes"


QUIZ = """---
course: COM-1320
week: 2026-02-03
title: Git quiz
kind: quiz
---
Q: What does a Git commit store?
A: A full snapshot of the tree, not a diff.

Q: Why is a commit hash stable?
A: It is a hash of content and history, so any change makes a new commit.
"""


def test_quiz_pairs_each_question_with_its_answer():
    items = parse_quiz(parse_note(QUIZ).body)
    assert len(items) == 2
    assert items[0].question.startswith("What does a Git commit store")
    assert items[0].answer.startswith("A full snapshot")


def test_a_question_with_no_answer_is_kept_and_marked():
    items = parse_quiz("Q: Dangling question?")
    assert len(items) == 1 and items[0].answer == ""


def test_an_answer_spanning_lines_is_joined():
    items = parse_quiz("Q: Why?\nA: First line.\nStill the answer.")
    assert "Still the answer" in items[0].answer


def test_text_that_is_not_a_quiz_yields_nothing_rather_than_garbage():
    assert parse_quiz("Just prose about git.") == []


def test_notes_group_by_course_newest_week_first():
    notes = [
        Note("COM-1320", "2026-02-03", "Old", "notes", "x"),
        Note("COM-1320", "2026-02-10", "New", "notes", "y"),
        Note("PHY-1021", "2026-02-10", "Phys", "notes", "z"),
    ]
    grouped = group_by_course(notes)
    assert list(grouped) == ["COM-1320", "PHY-1021"]
    assert [n.title for n in grouped["COM-1320"]] == ["New", "Old"]


def test_grouping_empty_input_is_empty():
    assert group_by_course([]) == {}


# ------------------------------------------------- summary and document links

WITH_LINKS = """---
course: COM-1320
week: 2026-02-02
title: Git and GitHub
kind: notes
summary: Version control as an undo button, and the three commands that do the work.
notes_url: https://docs.google.com/document/d/AAA/edit
quiz_url: https://docs.google.com/document/d/BBB/edit
---
body text
"""


def test_summary_and_both_links_are_parsed():
    note = parse_note(WITH_LINKS)
    assert note.summary.startswith("Version control as an undo button")
    assert note.notes_url.endswith("/AAA/edit")
    assert note.quiz_url.endswith("/BBB/edit")


def test_links_default_to_empty_so_a_note_without_docs_still_parses():
    note = parse_note(RAW)
    assert note.summary == "" and note.notes_url == "" and note.quiz_url == ""


def test_a_url_containing_a_colon_is_not_truncated():
    """`partition(':')` on 'notes_url: https://...' must keep the scheme."""
    assert parse_note(WITH_LINKS).notes_url.startswith("https://")


def test_full_text_in_the_body_is_kept_out_of_the_summary():
    """The repo carries the content; the dashboard shows only the summary. A
    note whose body holds the full text must still expose a short summary."""
    text = ("---\ncourse: X\nweek: 2026-02-09\ntitle: T\n"
            "summary: Short line for the dashboard.\n---\n"
            "## NOTES\n\nA very long body that should never reach the page.")
    note = parse_note(text)
    assert note.summary == "Short line for the dashboard."
    assert "## NOTES" in note.body


def test_a_reworded_title_does_not_create_a_second_entry_for_the_week(tmp_path):
    """The slug comes from the title, so re-running a week with different
    wording used to write a SECOND file and render the week twice."""
    import os, subprocess, sys
    root = pathlib.Path(__file__).resolve().parent.parent
    folder = tmp_path / "COM-1320"
    folder.mkdir()
    (folder / "2026-02-02-git.md").write_text("existing")
    env = {**os.environ, "PYTHONPATH": str(root / "src"),
           "CANVAS_NOTES_DIR": str(tmp_path)}
    done = subprocess.run(
        [sys.executable, str(root / "scripts" / "add_note.py"),
         "--course", "COM-1320", "--week", "2026-02-02",
         "--title", "Git and GitHub", "--summary", "s"],
        capture_output=True, text=True, env=env, cwd=root)
    assert done.returncode == 1, done.stdout
    assert "already has an entry" in done.stderr
    assert len(list(folder.glob("*.md"))) == 1


def test_the_numbered_quiz_format_the_daily_task_writes_actually_parses():
    """Retraction, 2026-08-29: parse_quiz only understood Q:/A:, so every quiz
    the daily task had generated parsed to ZERO items. The Doc format is
    numbered sections because that is what reads well as a Google Doc."""
    body = ("QUESTIONS\n\n1. What is git?\n2. What is GitHub?\n\n"
            "ANSWERS\n\n1. A version control system.\n2. A host for git repos.\n")
    items = parse_quiz(body)
    assert [i.question for i in items] == ["What is git?", "What is GitHub?"]
    assert items[0].answer == "A version control system."


def test_answers_are_matched_by_number_not_by_position():
    """An answer list that skips a number must not shift every answer onto the
    wrong question."""
    body = ("QUESTIONS\n\n1. First?\n2. Second?\n\n"
            "ANSWERS\n\n2. Answer to the second.\n")
    items = parse_quiz(body)
    assert items[0].question == "First?" and items[0].answer == ""
    assert items[1].answer == "Answer to the second."


def test_a_multi_line_numbered_answer_is_kept_whole():
    body = ("QUESTIONS\n\n1. Why?\n\nANSWERS\n\n1. First line.\nStill the answer.\n")
    assert parse_quiz(body)[0].answer == "First line. Still the answer."


def test_the_original_qa_shape_still_parses():
    assert parse_quiz("Q: Why?\nA: Because.")[0].answer == "Because."


# ------------------------------------------------------------------ diagrams

def test_the_diagram_section_is_read_from_the_body():
    text = ("---\ncourse: X\nweek: 2026-09-07\ntitle: T\nsummary: s\n---\n"
            "## NOTES\n\nprose\n\n## DIAGRAM\n\ngraph TD\n  A[x] --> B[y]\n")
    assert parse_note(text).diagram == "graph TD\n  A[x] --> B[y]"


def test_a_note_without_a_diagram_has_an_empty_one():
    text = ("---\ncourse: X\nweek: 2026-09-07\ntitle: T\nsummary: s\n---\n"
            "## NOTES\n\nprose\n")
    assert parse_note(text).diagram == ""


def test_prose_in_the_diagram_block_is_rejected_rather_than_rendered():
    """Prose renders as a red error box on the dashboard -- worse than showing
    no diagram at all."""
    text = ("---\ncourse: X\nweek: 2026-09-07\ntitle: T\nsummary: s\n---\n"
            "## DIAGRAM\n\nThe array is stored contiguously.\n")
    assert parse_note(text).diagram == ""


def test_unbalanced_brackets_are_rejected():
    from studybuddy.notes import valid_mermaid
    assert not valid_mermaid("graph TD\n  A[x --> B[y]")
    assert not valid_mermaid("graph TD\n  A(x --> B(y)")


def test_the_supported_diagram_shapes_are_accepted():
    from studybuddy.notes import valid_mermaid
    for start in ("graph TD", "flowchart LR", "mindmap", "sequenceDiagram",
                  "timeline"):
        assert valid_mermaid(f"{start}\n  A[x] --> B[y]"), start


def test_a_section_stops_at_the_next_heading():
    """A trailing paragraph was once swallowed into the DIAGRAM block and
    would have rendered as a diagram error."""
    from studybuddy.notes import section_of
    body = "## DIAGRAM\n\ngraph TD\n  A[x]\n\n## QUIZ\n\nQ: why?"
    assert section_of(body, "DIAGRAM") == "graph TD\n  A[x]"
    assert section_of(body, "QUIZ") == "Q: why?"
