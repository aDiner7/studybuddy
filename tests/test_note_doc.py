"""The Doc carries the same structure the board does, minus the drawing."""
from studybuddy.note_doc import note_html
from studybuddy.notes import parse_note

BODY = """---
course: COM-1320
week: 2026-02-09
title: Arrays
kind: notes
summary: One property explains the rest.
---

## NOTES

STRENGTHS

Prose here.

1. Constant-time access.

## QUIZ

QUESTIONS

1. Why constant time?

ANSWERS

1. Address arithmetic.

## DIAGRAM

graph TD
    A[x] --> B[y]
"""


def _html():
    return note_html(parse_note(BODY), board_url="https://example.test/board")


def test_headings_become_real_heading_elements():
    """Plain text converts to an undifferentiated wall; headings are the
    whole reason for uploading HTML."""
    assert ">Strengths</h2>" in _html()


def test_shouted_headings_are_title_cased():
    assert "STRENGTHS</h2>" not in _html()


def test_the_takeaway_is_a_labelled_bordered_panel():
    """A blockquote gave no border and no colour. A one-cell table is the
    only box Google's importer draws reliably."""
    html = _html()
    assert "TAKEAWAY</span>" in html
    assert "One property explains the rest." in html
    assert "border-left:4pt solid #9a6b2f" in html


def test_answers_are_a_separate_section_from_the_questions():
    """A question with its answer beside it is a reread, not a test."""
    html = _html()
    assert html.index("Why constant time?") < html.index("Address arithmetic")
    assert ">Answers</h2>" in html


def test_the_diagram_source_and_a_link_to_where_it_draws_are_both_present():
    html = _html()
    assert "graph TD" in html and "https://example.test/board" in html


def test_a_note_without_a_diagram_omits_the_concept_map_section():
    html = note_html(parse_note(BODY.split("## DIAGRAM")[0]))
    assert "Concept map" not in html


def test_content_is_escaped():
    body = BODY.replace("Prose here.", "a < b & c > d")
    assert "a &lt; b &amp; c &gt; d" in note_html(parse_note(body))


def test_formulae_are_boxed_in_a_table_because_pre_does_not_survive():
    """Verified against a real Drive upload: <pre> came back as an ordinary
    paragraph, so the formula lost every visual cue separating it from prose."""
    html = _html()
    assert "<pre>" not in html
    assert "<pre>" not in html
    assert "<table style=" in html and "graph TD" in html


def test_boxed_lines_are_separated_by_br_not_paragraphs():
    """Paragraphs collapse inside a table cell on conversion -- verified
    against a real upload, where two lines came back joined with no space."""
    html = _html()
    assert "graph TD<br>" in html


def test_every_panel_is_bordered_and_tinted():
    """Borders and colour were the request; a panel without both is a
    paragraph with extra markup."""
    html = _html()
    assert html.count("border:1pt solid") >= 3
    for accent in ("#9a6b2f", "#2f4b7c", "#3a6b52"):
        assert f"border-left:4pt solid {accent}" in html


def test_headings_carry_a_colour():
    assert 'style="color:#2f4b7c">Strengths</h2>' in _html()


def test_the_answers_start_on_a_new_page():
    """Distance is a document's only version of the board's disclosure: the
    answers must not be in view while the questions are attempted."""
    html = _html()
    # The break must be ON the heading: on a spacer paragraph it orphaned
    # "Answers" at the foot of the previous page, list overleaf.
    assert 'page-break-before:always">Answers</h2>' in html


def test_the_self_test_and_the_takeaway_do_not_share_an_accent():
    """Colour encodes what a panel IS; two panels sharing one teaches
    nothing."""
    html = _html()
    assert html.index("#9a6b2f") != html.index("#3a6b52")


def _note(week, title, summary="One idea."):
    from studybuddy.notes import parse_note
    return parse_note(
        f"---\ncourse: COM-1320\nweek: {week}\ntitle: {title}\nkind: notes\n"
        f"summary: {summary}\n---\n\n## NOTES\n\nHEADING\n\nProse for {title}.\n"
        "\n## QUIZ\n\nQUESTIONS\n\n1. Why?\n\nANSWERS\n\n1. Because.\n")


def test_the_course_doc_holds_every_lecture_in_the_order_given():
    """Order is the one thing a reader cannot repair on paper."""
    from studybuddy.note_doc import course_html
    weeks = [(_note("2026-02-02", "Git"), "", (0, 0)), (_note("2026-02-09", "Arrays"), "", (0, 0))]
    html = course_html("COM-1320", "Data Structures", weeks)
    assert html.index("Prose for Git.") < html.index("Prose for Arrays.")


def test_each_lecture_starts_a_new_page_except_the_first():
    """Printed, a lecture starting halfway down the previous one cannot be
    navigated or annotated."""
    from studybuddy.note_doc import course_html
    one = course_html("C", "One", [(_note("2026-02-02", "Git"), "", (0, 0))])
    two = course_html("C", "Two", [(_note("2026-02-02", "Git"), "", (0, 0)),
                                   (_note("2026-02-09", "Arrays"), "", (0, 0))])
    assert two.count('page-break-before:always">Arrays') == 1
    assert 'page-break-before:always">Git' not in one


def test_the_course_doc_lists_its_contents():
    from studybuddy.note_doc import course_html
    html = course_html("C", "Data Structures",
                       [(_note("2026-02-02", "Git"), "", (0, 0))])
    assert "CONTENTS</span>" in html
    assert "2026-02-02 — Git" in html


def test_a_lecture_is_not_titled_twice():
    """The per-week document carries its own h1; reusing it whole would print
    every lecture title twice."""
    from studybuddy.note_doc import course_html
    html = course_html("C", "Course", [(_note("2026-02-02", "Git"), "", (0, 0))])
    assert html.count(">Git</h1>") == 1


def test_an_empty_course_still_produces_a_document():
    from studybuddy.note_doc import course_html
    html = course_html("COM-1320", "Data Structures", [])
    assert "0 week(s)" in html and "CONTENTS" not in html.upper()


def test_a_rendered_diagram_is_embedded_as_a_picture():
    """A data-URI <img> survives Drive's HTML import -- verified against a
    real upload. Source text is a diagram only to someone who reads graph
    syntax, so it is the fallback, not the plan."""
    from studybuddy.note_doc import note_html
    from studybuddy.notes import parse_note
    body = ("---\ncourse: C\nweek: 2026-02-09\ntitle: T\nkind: notes\n---\n\n"
            "## NOTES\n\nProse.\n\n## DIAGRAM\n\ngraph TD\n    A[x] --> B[y]\n")
    note = parse_note(body)
    html = note_html(note, diagram_uri="data:image/png;base64,AAAA")
    assert '<img src="data:image/png;base64,AAAA"' in html
    assert "graph TD" not in html


def test_without_a_renderer_the_diagram_source_is_still_carried():
    from studybuddy.note_doc import note_html
    from studybuddy.notes import parse_note
    body = ("---\ncourse: C\nweek: 2026-02-09\ntitle: T\nkind: notes\n---\n\n"
            "## NOTES\n\nProse.\n\n## DIAGRAM\n\ngraph TD\n    A[x] --> B[y]\n")
    html = note_html(parse_note(body), board_url="https://example.test")
    assert "graph TD" in html and "<img" not in html


def test_the_standalone_quiz_holds_the_questions_and_answers():
    from studybuddy.note_doc import quiz_html
    html = quiz_html(_note("2026-02-09", "Arrays"))
    assert "Why?" in html and "Because." in html
    assert "1 QUESTION</span>" in html


def test_the_standalone_quiz_answers_start_a_new_page():
    """A question with its answer in view is a reread, not a test."""
    from studybuddy.note_doc import quiz_html
    html = quiz_html(_note("2026-02-09", "Arrays"))
    assert 'page-break-before:always">Answers' in html
    assert html.index("Why?") < html.index("Because.")


def test_the_quiz_also_stays_inside_the_note():
    """Ari asked for both: the self-test at the end of a read, AND a paper to
    sit down with when the notes are shut."""
    from studybuddy.note_doc import note_html
    assert "Why?" in note_html(_note("2026-02-09", "Arrays"))


def test_a_lecture_with_no_questions_says_so_rather_than_printing_an_empty_page():
    from studybuddy.note_doc import quiz_html
    from studybuddy.notes import parse_note
    bare = parse_note("---\ncourse: C\nweek: 2026-02-09\ntitle: T\nkind: notes\n"
                      "---\n\n## NOTES\n\nProse only.\n")
    assert "No questions were written" in quiz_html(bare)


def test_the_question_count_is_not_written_as_one_questions():
    """A label reading "1 questions" makes generated work look generated."""
    from studybuddy.note_doc import quiz_html
    assert "1 QUESTIONS" not in quiz_html(_note("2026-02-09", "Arrays"))


def _drawn(week="2026-02-09", title="Arrays"):
    """A note that actually carries a diagram, so the image branch runs."""
    from studybuddy.notes import parse_note
    return parse_note(
        f"---\ncourse: COM-1320\nweek: {week}\ntitle: {title}\nkind: notes\n"
        "summary: s\n---\n\n## NOTES\n\nHEADING\n\nProse.\n"
        "\n## DIAGRAM\n\ngraph TD\n    A[x] --> B[y]\n")


def test_a_tall_diagram_is_sized_to_fit_a_page():
    """Width alone was capped, so a tall vertical map ran longer than a page:
    Docs bumped it to a fresh sheet and left the previous one mostly blank,
    which is what made the document look broken."""
    from studybuddy.note_doc import note_html
    html = note_html(_drawn(), diagram_uri="data:image/png;base64,AAAA",
                     diagram_size=(1000, 2400))
    # 1000x2400 scaled by 620/2400 -> 258x620: the HEIGHT is what binds.
    assert 'height="620"' in html
    assert 'width="258"' in html


def test_a_diagram_of_unknown_size_still_gets_a_width():
    from studybuddy.note_doc import note_html
    html = note_html(_drawn(), diagram_uri="data:image/png;base64,AAAA")
    assert 'width="620"' in html


def test_every_course_with_notes_gets_a_combined_document(tmp_path):
    """The gap Ari found: Data Structures had an all-lectures doc and Intro to
    American Politics did not, though both had notes. Nothing special about
    either -- one combined document per course that has any note, always."""
    import subprocess, sys, pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    notes = tmp_path / "notes"
    for course, week in (("AAA-1000", "2026-01-05"), ("BBB-2000", "2026-01-12")):
        d = notes / course
        d.mkdir(parents=True)
        (d / f"{week}-x.md").write_text(
            f"---\ncourse: {course}\nweek: {week}\ntitle: T\nkind: notes\n"
            "summary: s\n---\n\n## NOTES\n\nHEADING\n\nProse.\n")
    out = tmp_path / "docs"
    env = {"PYTHONPATH": "src", "PATH": "/usr/bin:/bin",
           "NOTE_DOCS_NOTES_DIR": str(notes), "NOTE_DOCS_OUT_DIR": str(out)}
    result = subprocess.run([sys.executable, "scripts/build_note_docs.py"],
                            cwd=root, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    for course in ("AAA-1000", "BBB-2000"):
        assert (out / course / f"ALL-{course}.html").exists(), \
            f"{course} has notes but no combined document"


def test_the_document_header_shows_the_class_name_not_the_code():
    from studybuddy.note_doc import note_html
    """Ari asked three times for real class names rather than codes. The
    dashboard was fixed and the DOCUMENTS were not, so every Doc still opened
    with "POL-1101 · week of ..." above the title."""
    import re
    note = _note("2026-11-16", "Caro: The Desks of the Senate")
    html = note_html(note, name="Introduction to American Politics")
    assert "Introduction to American Politics · week of" in html
    assert not re.search(r"\b[A-Z]{3,4}-\d{4}\b", html)


def test_the_quiz_header_shows_the_class_name_too():
    import re
    from studybuddy.note_doc import quiz_html
    html = quiz_html(_note("2026-11-16", "Monopoly"),
                     name="Principles of Economics")
    assert "Principles of Economics · week of" in html
    assert not re.search(r"\b[A-Z]{3,4}-\d{4}\b", html)


def test_without_a_name_it_still_falls_back_to_the_code():
    from studybuddy.note_doc import note_html
    """A course with no extract must not render a blank subtitle."""
    html = note_html(_note("2026-11-16", "Monopoly"))
    assert "· week of" in html


# --- lectures of the week -------------------------------------------------

def test_the_week_doc_holds_the_weeks_chapters_in_order():
    from studybuddy.note_doc import week_html
    html = week_html("COM-1320", "Data Structures", "2026-02-02",
                     [(_note("2026-02-02", "Git"), "", (0, 0)),
                      (_note("2026-02-02", "Arrays"), "", (0, 0))])
    assert html.index("Prose for Git.") < html.index("Prose for Arrays.")
    assert html.count(">Git</h1>") == 1
    assert "CONTENTS</span>" in html


def test_the_week_doc_is_titled_lectures_of_week_n():
    """Ari: the title should read "Lectures of week 1", the way a syllabus
    and a professor say it; the date rides in the subtitle."""
    from studybuddy.note_doc import week_html
    html = week_html("COM-1320", "Data Structures", "2026-02-02",
                     [(_note("2026-02-02", "Git"), "", (0, 0))],
                     title="Lectures of week 3")
    assert "<title>Data Structures — lectures of week 3</title>" in html
    assert ">Lectures of week 3</h1>" in html and "week of 2026-02-02" in html
    assert "1 lecture" in html and "1 lectures" not in html
    # Without a term start the date stands in.
    plain = week_html("COM-1320", "Data Structures", "2026-02-02",
                      [(_note("2026-02-02", "Git"), "", (0, 0))])
    assert ">Lectures of the week of 2026-02-02</h1>" in plain


def test_every_course_week_gets_a_week_document(tmp_path):
    """Two chapters in one week make ONE week document; a chapter in another
    week makes a second."""
    import subprocess, sys, pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    notes = tmp_path / "notes" / "AAA-1000"
    notes.mkdir(parents=True)
    for week, title in (("2026-01-05", "a"), ("2026-01-05", "b"), ("2026-01-12", "c")):
        (notes / f"{week}-{title}.md").write_text(
            f"---\ncourse: AAA-1000\nweek: {week}\ntitle: {title}\nkind: notes\n"
            "summary: s\n---\n\n## NOTES\n\nHEADING\n\nProse.\n")
    out = tmp_path / "docs"
    env = {"PYTHONPATH": "src", "PATH": "/usr/bin:/bin",
           "NOTE_DOCS_NOTES_DIR": str(notes.parent), "NOTE_DOCS_OUT_DIR": str(out)}
    result = subprocess.run([sys.executable, "scripts/build_note_docs.py"],
                            cwd=root, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    first = (out / "AAA-1000" / "WEEK-AAA-1000-2026-01-05.html").read_text()
    assert (out / "AAA-1000" / "WEEK-AAA-1000-2026-01-12.html").exists()
    assert ">a</h1>" in first and ">b</h1>" in first and ">c</h1>" not in first
