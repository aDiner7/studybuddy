"""The note body is typeset, not dumped -- so its structure must survive parsing."""
from studybuddy.notes import is_heading, note_blocks, parse_note

BODY = """---
course: COM-1320
week: 2026-02-09
title: Arrays
kind: notes
---

Source deck: 03-Arrays.pdf

## NOTES

COM-1320 — Arrays
Week of 9 February 2026 · from 03-Arrays

THE ONE PROPERTY

An array is a fixed number of elements.
Every other strength follows from it.

    address of index i = start + (size x i)

No searching, no pointers.

STRENGTHS

1. Constant-time access to any index,
   by the address arithmetic above.
2. No wasted space on bookkeeping.

## QUIZ

QUESTIONS

1. Why is access constant time?

ANSWERS

1. Address arithmetic.
"""


def _blocks():
    return note_blocks(parse_note(BODY).body)


def test_all_caps_lines_become_headings():
    assert ("head", "THE ONE PROPERTY") in _blocks()
    assert ("head", "STRENGTHS") in _blocks()


def test_a_sentence_is_not_a_heading():
    assert not is_heading("An array is a fixed number of elements.")
    assert not is_heading("O(n)")          # no letters to capitalise
    assert not is_heading("1. STRENGTHS")  # a list item that shouts


def test_wrapped_prose_lines_join_into_one_paragraph():
    """Rendering each source line as its own paragraph would double-space the
    whole note; the line breaks are wrapping, not structure."""
    paras = [b for k, b in _blocks() if k == "para"]
    assert "An array is a fixed number of elements. Every other strength "\
           "follows from it." in paras


def test_indented_lines_are_kept_as_code_not_reflowed():
    codes = [b for k, b in _blocks() if k == "code"]
    assert codes == ["address of index i = start + (size x i)"]


def test_numbered_items_become_one_list_with_markers_stripped():
    lists = [b for k, b in _blocks() if k == "list"]
    assert len(lists) == 1
    assert lists[0][0] == "Constant-time access to any index, by the address "\
                          "arithmetic above."
    assert lists[0][1] == "No wasted space on bookkeeping."


def test_the_quiz_section_is_not_part_of_the_notes_blocks():
    """QUIZ is rendered separately as a self-test; leaking it into the prose
    would show every answer while reading."""
    text = " ".join(str(b) for _, b in _blocks())
    assert "Address arithmetic" not in text


def test_the_repeated_course_line_is_dropped():
    """The card header already says the course, title and week."""
    assert not any(str(b).startswith("Week of") for _, b in _blocks())


def test_a_body_with_no_notes_section_yields_nothing():
    assert note_blocks("## QUIZ\n\nnothing here") == []


def test_the_whole_restatement_run_is_dropped_not_just_its_second_line():
    """The note opens with "COURSE -- Title" then "Week of ...". Dropping only
    the "Week of" line leaves the title glued to the first real paragraph."""
    body = ("## NOTES\n\nCOM-1320 — Arrays\nWeek of 9 February 2026\n\n"
            "HEADING\n\nReal prose here.\n")
    blocks = note_blocks(body)
    assert blocks[0] == ("head", "HEADING")
    assert not any("Week of" in str(b) or "COM-1320" in str(b)
                   for _, b in blocks)


def test_a_one_line_restatement_with_the_code_up_front_is_dropped():
    """The reading notes open with one line, "FYWR-1020 - Week of 21 September
    - "Title" (Author) - Notes": the code leads and "Week of" sits mid-line,
    so a startswith() test kept it and put a course code on the page."""
    body = ('## NOTES\n\nFYWR-1020 - Week of 21 September - "Eat, Memory: '
            'Orange Crush" (Yiyun Li) - Notes\n\n'
            "THE JAR\n\nOne jar of Tang carries the whole childhood.\n")
    blocks = note_blocks(body)
    assert not any("FYWR-1020" in str(b) for _, b in blocks), blocks
    assert blocks[0] == ("head", "THE JAR")


def test_the_diagram_does_not_leak_into_the_last_answer():
    """_parse_numbered stays in ANSWERS until another QUESTIONS/ANSWERS
    heading; `## DIAGRAM` does not stop it, so the whole diagram was being
    appended to the final answer. Found in a real note, not a fixture."""
    from studybuddy.notes import parse_quiz
    body = ("## QUIZ\n\nQUESTIONS\n\n1. Why?\n\nANSWERS\n\n1. Because.\n\n"
            "## DIAGRAM\n\ngraph TD\n    A[x] --> B[y]\n")
    items = parse_quiz(body)
    assert len(items) == 1
    assert items[0].answer == "Because."
    assert "graph TD" not in items[0].answer


def test_a_note_carries_the_date_its_deck_was_posted():
    from studybuddy.notes import parse_note
    note = parse_note("---\ncourse: C\nweek: 2026-02-09\ntitle: T\nkind: notes\n"
                      "posted: 2026-02-10\n---\n\n## NOTES\n\nProse.\n")
    assert note.posted == "2026-02-10"
    assert note.week == "2026-02-09"      # the bucket is still the Monday


def test_a_note_without_a_posted_date_is_still_valid():
    from studybuddy.notes import parse_note
    note = parse_note("---\ncourse: C\nweek: 2026-02-09\ntitle: T\nkind: notes\n"
                      "---\n\n## NOTES\n\nProse.\n")
    assert note.posted == ""
