"""The weekend review.

Stateless by design: what is due is a pure function of the week date and today,
so these tests are the whole contract -- there is no hidden store to diverge.
The week of 2026-09-07 is a Monday; its review weekend is 12-13 September.
"""
from datetime import date

from studybuddy.notes import Note
from studybuddy.review import due_reviews, upcoming_review

QUIZ_BODY = """## QUIZ

QUESTIONS

1. What is a pointer?
2. What is an array?

ANSWERS

1. A variable holding an address.
2. Contiguous fixed-size elements.
"""


def _note(week="2026-09-07", body=QUIZ_BODY, course="COM-1320"):
    return Note(course=course, week=week, title="T", kind="notes", body=body)


def test_the_weeks_lectures_come_up_on_saturday():
    due = due_reviews([_note()], date(2026, 9, 12))
    assert len(due) == 1
    assert due[0].label == "Weekend review"


def test_the_review_is_still_up_on_sunday():
    assert len(due_reviews([_note()], date(2026, 9, 13))) == 1


def test_nothing_is_due_during_the_week_it_is_taught():
    for offset in range(5):                       # Monday to Friday
        assert due_reviews([_note()], date(2026, 9, 7) + _days(offset)) == []


def test_last_weeks_material_is_gone_once_the_new_week_starts():
    assert due_reviews([_note()], date(2026, 9, 14)) == []
    assert due_reviews([_note()], date(2026, 9, 19)) == []


def test_only_the_week_just_finished_is_reviewed():
    """Two weeks of notes, one weekend: only the week that just ended shows."""
    due = due_reviews([_note(week="2026-08-31"), _note(week="2026-09-07")],
                      date(2026, 9, 12))
    assert [d.note.week for d in due] == ["2026-09-07"]


def test_every_lecture_from_the_week_is_reviewed_together():
    due = due_reviews([_note(course="COM-1320"), _note(course="PHY-1021")],
                      date(2026, 9, 12))
    assert sorted(d.note.course for d in due) == ["COM-1320", "PHY-1021"]


def test_a_note_with_no_questions_is_never_a_review():
    assert due_reviews([_note(body="Just prose, no quiz.")], date(2026, 9, 12)) == []


def test_the_questions_come_with_the_review():
    due = due_reviews([_note()], date(2026, 9, 12))
    assert [q.question for q in due[0].questions] == [
        "What is a pointer?", "What is an array?"]
    assert due[0].questions[0].answer == "A variable holding an address."


def test_a_week_written_as_a_tuesday_still_reviews_that_weekend():
    """POL-1301's first note carries 2026-09-01, a Tuesday. It belongs to the
    week of 31 August and must not fall through the schedule."""
    assert len(due_reviews([_note(week="2026-09-01")], date(2026, 9, 5))) == 1
    assert upcoming_review(_note(week="2026-09-01"), date(2026, 9, 2)) == 3


def test_a_malformed_week_is_skipped_not_crashed():
    assert due_reviews([_note(week="sometime")], date(2026, 9, 12)) == []


def test_upcoming_counts_the_days_to_saturday():
    assert upcoming_review(_note(), date(2026, 9, 7)) == 5
    assert upcoming_review(_note(), date(2026, 9, 11)) == 1


def test_upcoming_is_zero_over_the_review_weekend():
    assert upcoming_review(_note(), date(2026, 9, 12)) == 0
    assert upcoming_review(_note(), date(2026, 9, 13)) == 0


def test_upcoming_is_none_once_the_weekend_has_passed():
    assert upcoming_review(_note(), date(2026, 9, 14)) is None
    assert upcoming_review(_note(week="sometime"), date(2026, 9, 7)) is None


def _days(n):
    from datetime import timedelta
    return timedelta(days=n)


def _render(notes, today, courses=("CS-1010",), exams=()):
    import sys, pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root / "scripts"))
    from build_dashboard import review_section
    return review_section(notes, today, list(courses), exams=list(exams))


def test_the_exams_and_the_quiz_share_one_card_with_the_exam_first():
    """One class list for both: two cards each carrying a 13-class sidebar
    put the quiz a screen below one exam row. The exam is dated and sooner,
    so it leads; the tab count is exams plus quizzes."""
    html = _render([_note(course="CS-1010")], date(2026, 9, 12), exams=[{
        "course": "CS-1010", "title": "Exam 1", "date": "2026-10-21",
        "covers": "Chapters 1-5", "moderate": "https://m"}])
    assert html.count("<div class=card id=rv>") == 1
    assert html.index("Chapters 1-5") < html.index("What is a pointer?")
    # Exam, quiz, and the "Lectures of the week" row the class keeps.
    assert "for=rv-0>All<span class=tabn>3<" in html


def test_the_review_section_hides_answers_behind_a_disclosure():
    """Seeing the answer next to the question is not a test, and this section
    exists to be a test."""
    html = _render([_note()], date(2026, 9, 12))
    assert "<details class=q><summary>What is a pointer?</summary>" in html
    assert html.index("What is a pointer?") < html.index("A variable holding")


def test_every_question_in_a_due_quiz_is_rendered():
    """Count question disclosures, not every <details>: since 1040b52 the quiz
    itself sits behind a "Show quiz" disclosure, which is not a question."""
    html = _render([_note()], date(2026, 9, 12))
    assert html.count("<details class=q>") == 2


def test_the_empty_state_explains_the_schedule_rather_than_going_blank():
    html = _render([], date(2026, 9, 12))
    assert "Nothing to review" in html and "Saturday" in html


def test_every_class_gets_a_tab_even_with_nothing_to_review():
    """An empty tab is the answer to "does this class want anything from me".
    Deriving tabs from the items present would silently drop the quiet ones."""
    html = _render([], date(2026, 9, 12), courses=["CS-1010", "PHY-1021"])
    assert "for=rv-0>All" in html
    assert "CS-1010" in html and "PHY-1021" in html


def test_a_class_with_nothing_due_still_shows_its_own_empty_state():
    html = _render([_note()], date(2026, 9, 12), courses=["CS-1010", "PHY-1021"])
    assert "c-PHY-1021" in html and "Nothing to review" in html


def test_a_question_with_no_answer_says_so_instead_of_rendering_empty():
    body = "QUESTIONS\n\n1. Unanswered?\n\nANSWERS\n"
    html = _render([_note(body=body)], date(2026, 9, 12))
    assert "No answer written for this one." in html


def test_the_course_tag_on_a_review_card_wears_the_class_colour():
    """Ari: the class line under each Review item should match the class's
    colour, the one its tab and its Assignments rows already use."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    import build_dashboard as bd
    bd.assign_tints(["ECO-1010"])
    head = bd.card_head("ECO-1010", "Week 2", "Sat 06 Sep")
    assert f"<span class=ncourse style='color:{bd.tint_of('ECO-1010')}'>" in head
    assert bd.tint_of("ECO-1010") != "var(--accent)", "the class has no tint assigned"


# --- lectures of the week -------------------------------------------------
# One group per course per week: every chapter taught that week, in one
# place, kept after the weekend. What the group holds is a pure function of
# the notes on disk and today, like the review itself.

def _titled(course, week, title, posted=""):
    return Note(course=course, week=week, title=title, kind="notes",
                body="## NOTES\n\nProse.\n", posted=posted)


def test_a_weeks_chapters_of_one_course_form_one_group():
    from studybuddy.review import week_groups
    groups = week_groups([_titled("ECO-1010", "2026-08-31", "Basics"),
                          _titled("ECO-1010", "2026-08-31", "Thinking")],
                         date(2026, 9, 2))
    assert len(groups) == 1
    assert groups[0].course == "ECO-1010" and groups[0].week == "2026-08-31"
    assert [n.title for n in groups[0].notes] == ["Basics", "Thinking"]


def test_chapters_are_ordered_by_the_day_they_were_posted():
    from studybuddy.review import week_groups
    groups = week_groups([_titled("ECO-1010", "2026-08-31", "Later", posted="2026-09-03"),
                          _titled("ECO-1010", "2026-08-31", "First", posted="2026-09-01")],
                         date(2026, 9, 4))
    assert [n.title for n in groups[0].notes] == ["First", "Later"]


def test_groups_are_newest_week_first_within_a_course():
    from studybuddy.review import week_groups
    groups = week_groups([_titled("ECO-1010", "2026-08-31", "A"),
                          _titled("ECO-1010", "2026-09-07", "B")], date(2026, 9, 9))
    assert [g.week for g in groups] == ["2026-09-07", "2026-08-31"]


def test_a_week_not_yet_taught_is_not_a_group():
    """Readings dated months ahead are staged, not taught; the Review page
    lists what has happened."""
    from studybuddy.review import week_groups
    groups = week_groups([_titled("FYWR-1020", "2026-12-21", "Far"),
                          _titled("FYWR-1020", "2026-09-07", "Now")], date(2026, 9, 9))
    assert [g.week for g in groups] == ["2026-09-07"]


def test_a_midweek_date_is_bucketed_to_its_monday():
    from studybuddy.review import week_groups
    groups = week_groups([_titled("POL-1301", "2026-09-01", "Tue"),
                          _titled("POL-1301", "2026-08-31", "Mon")], date(2026, 9, 5))
    assert len(groups) == 1 and groups[0].week == "2026-08-31"


def test_the_current_group_is_marked_and_the_rest_are_past():
    from studybuddy.review import week_groups
    groups = week_groups([_titled("ECO-1010", "2026-08-31", "A"),
                          _titled("ECO-1010", "2026-09-07", "B")], date(2026, 9, 13))
    assert [g.current for g in groups] == [True, False]


def test_week_numbers_count_from_the_terms_first_week():
    from studybuddy.review import week_number, week_title
    assert week_number("2026-08-31", "2026-08-31") == 1
    assert week_number("2026-09-07", "2026-08-31") == 2
    # A term opening on a Wednesday: that week is still week 1.
    assert week_number("2026-08-24", "2026-08-26") == 1
    assert week_number("2026-08-17", "2026-08-31") is None
    assert week_number("2026-09-07", None) is None
    assert week_title("2026-09-07", "2026-08-31") == "Lectures of week 2"
    assert week_title("2026-09-07", None) == "Lectures of the week of 7 Sep"
