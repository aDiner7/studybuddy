"""A course's percentage from the SYLLABUS's weights, not Canvas's."""
from studybuddy.extract.syllabus import GradeComponent
from studybuddy.syllabus_score import match_component, syllabus_score

COMPONENTS = [GradeComponent(name="Exam 1", weight_pct=30),
              GradeComponent(name="Exam 2", weight_pct=30),
              GradeComponent(name="Exam 3", weight_pct=30),
              GradeComponent(name="Homework", weight_pct=10, drop_lowest=1)]


def _a(name, group, score, possible, **kw):
    return {"name": name, "group": group, "score": score, "possible": possible, **kw}


def test_an_assignment_matches_a_component_by_its_own_name_first():
    assert match_component("Exam 1", "Exams", COMPONENTS).name == "Exam 1"
    assert match_component("exam 2 (in class)", "Exams", COMPONENTS).name == "Exam 2"


def test_then_by_its_canvas_group_name():
    assert match_component("HW 3", "Homework", COMPONENTS).name == "Homework"


def test_attendance_words_meet_each_other():
    comps = [GradeComponent(name="Class attendance and participation", weight_pct=15)]
    assert match_component("Roll Call Attendance", "Assignments", comps) is comps[0]


def test_nothing_alike_is_none_not_a_guess():
    assert match_component("Group project", "Projects", COMPONENTS) is None


def test_the_score_is_the_weighted_mean_over_components_with_graded_work():
    graded = [_a("Exam 1", "Exams", 80, 100),
              _a("HW 1", "Homework", 10, 10), _a("HW 2", "Homework", 5, 10)]
    percent, mapped, unmapped = syllabus_score(COMPONENTS, graded)
    # Homework drops its lowest: 10/10. Exam 1 80%. Active weight 40:
    # (30*0.8 + 10*1.0) / 40 = 85
    assert round(percent, 2) == 85.0
    assert set(mapped) == {"Exam 1", "Homework"}
    assert unmapped == []


def test_ungraded_work_does_not_count_and_no_grades_means_no_score():
    graded = [_a("Exam 1", "Exams", None, 100)]
    assert syllabus_score(COMPONENTS, graded)[0] is None


def test_graded_work_that_matches_no_component_is_named_not_dropped():
    graded = [_a("Exam 1", "Exams", 90, 100), _a("Group project", "Projects", 50, 50)]
    percent, _, unmapped = syllabus_score(COMPONENTS, graded)
    assert round(percent, 1) == 90.0
    assert unmapped == ["Group project"]


def test_no_components_gives_no_score_at_all():
    assert syllabus_score([], [_a("Exam 1", "Exams", 90, 100)])[0] is None


def test_a_points_syllabus_adds_every_graded_point_up():
    from studybuddy.syllabus_score import points_score
    graded = [_a("Quiz 1", "Quizzes", 4, 5), _a("Midterm", "Exams", 40, 50),
              _a("Final", "Exams", None, 60)]
    assert round(points_score(graded), 2) == 80.0         # 44 / 55
    assert points_score([_a("Final", "Exams", None, 60)]) is None
