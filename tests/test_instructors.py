"""Attach the teaching professor's email to a course.

Canvas names the teachers but publishes no address; the syllabus carries the
address but no structure. Neither alone is enough, and the syllabus is full of
addresses that belong to nobody teaching the class -- the Office of Disability
Services and the Learning Success Center appear in a boilerplate paragraph in
every syllabus YU issues.

So the address is only accepted when it MATCHES A CANVAS TEACHER OF THAT
COURSE. That is what separates the professor from the accommodations office,
and it is why nothing here guesses an address from a name.
"""
from studybuddy.instructors import (
    instructor_in, matches_name, emails_in,
)


def teacher(name):
    return {"display_name": name}


# ----------------------------------------------------------- name matching

def test_firstname_dot_lastname_matches():
    assert matches_name("august.kessler@yu.edu", "August Kessler")


def test_initial_plus_surname_matches():
    """`knovak1@yu.edu` is Karen Novak -- first initial, surname, a
    disambiguating digit. The digit is not part of the name."""
    assert matches_name("knovak1@yu.edu", "Karen Novak")


def test_a_middle_initial_in_the_canvas_name_does_not_break_it():
    assert matches_name("aaron.reyes@yu.edu", "Aaron M. Reyes")


def test_the_disability_office_does_not_match_any_teacher():
    """The one that matters. `ahartmann@yu.edu` sits in the accommodations
    paragraph of THREE different syllabi; no course is taught by a Hartmann."""
    for name in ("August Kessler", "Aaron Reyes", "Karen Novak"):
        assert not matches_name("ahartmann@yu.edu", name), name


def test_a_shared_surname_alone_is_not_enough():
    """`rmoss1` is the Office of Disability Services, not a teacher, and no
    initial matches either."""
    assert not matches_name("rmoss1@yu.edu", "Karen Novak")


def test_a_bare_surname_matches_when_it_is_the_whole_local_part():
    assert matches_name("okafor@yu.edu", "Paolo Okafor")


# ------------------------------------------------------------- extraction

SYLLABUS = """
Prof. Karen Novak
Contact:
knovak1@yu.edu

Students with disabilities should make an appointment with the Office of
Disability Services, rmoss1@yu.edu, during the first week of class.
For the Learning Success Center, email learningsuccesscenter@yu.edu.
"""


def test_emails_in_finds_every_address():
    assert set(emails_in(SYLLABUS)) == {
        "knovak1@yu.edu", "rmoss1@yu.edu", "learningsuccesscenter@yu.edu"}


def test_the_instructor_is_the_one_matching_a_teacher():
    got = instructor_in(SYLLABUS, [teacher("Karen Novak"), teacher("James Brandt")])
    assert got == ("Karen Novak", "knovak1@yu.edu")


def test_no_match_returns_None_rather_than_the_first_address():
    """A syllabus with only boilerplate addresses must yield nothing. Falling
    back to "the first email we saw" would put the disability office on the
    board as Ari's professor."""
    text = "Office of Disability Services, ahartmann@yu.edu, first week of class."
    assert instructor_in(text, [teacher("August Kessler")]) is None


def test_no_teachers_means_no_instructor():
    assert instructor_in(SYLLABUS, []) is None


def test_empty_text_is_safe():
    assert instructor_in("", [teacher("Karen Novak")]) is None
    assert instructor_in(None, [teacher("Karen Novak")]) is None
