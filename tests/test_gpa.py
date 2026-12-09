"""GPA arithmetic: letters from scores, points from letters, and what each
class needs. Arithmetic on scores that exist -- never a prediction."""
import pytest

from studybuddy.gpa import (
    cumulative, letter_for, needed_term_gpa, next_letter, points_for,
    smallest_step, term_gpa,
)

SCALE = [("A", 93), ("A-", 90), ("B+", 87), ("B", 83), ("B-", 80),
         ("C+", 77), ("C", 73), ("C-", 70), ("D", 60), ("F", 0)]
POINTS = {"A": 4.0, "A-": 3.67, "B+": 3.33, "B": 3.0, "B-": 2.67,
          "C+": 2.33, "C": 2.0, "C-": 1.67, "D": 1.0, "F": 0.0}


def test_a_score_maps_to_the_highest_band_it_clears():
    assert letter_for(93.0, SCALE) == "A"
    assert letter_for(92.9, SCALE) == "A-"
    assert letter_for(59.0, SCALE) == "F"


def test_no_scale_or_no_score_gives_no_letter():
    assert letter_for(None, SCALE) is None
    assert letter_for(88.0, []) is None


def test_points_follow_the_letter_and_are_absent_for_unknown_letters():
    assert points_for("B+", POINTS) == 3.33
    assert points_for("P", POINTS) is None
    assert points_for(None, POINTS) is None


def test_term_gpa_is_credit_weighted():
    # 3 credits of A (4.0) and 3 of B (3.0) -> 3.5
    assert term_gpa([(3, 4.0), (3, 3.0)]) == pytest.approx(3.5)
    # 4 credits of A and 2 of C -> (16 + 4) / 6
    assert term_gpa([(4, 4.0), (2, 2.0)]) == pytest.approx(20 / 6)


def test_term_gpa_is_none_with_nothing_to_weigh():
    assert term_gpa([]) is None
    assert term_gpa([(0, 4.0)]) is None


def test_cumulative_folds_the_term_into_the_prior_record():
    # 30 credits at 3.2, plus 15 at 3.8 -> (96 + 57) / 45
    assert cumulative(3.2, 30, 3.8, 15) == pytest.approx(153 / 45)


def test_cumulative_with_no_prior_record_is_the_term_itself():
    assert cumulative(None, 0, 3.8, 15) == pytest.approx(3.8)


def test_the_term_gpa_needed_to_reach_a_target_is_solved_not_guessed():
    # Prior 3.2 over 30 credits; 15 this term; want 3.4 overall.
    # (96 + 15x) / 45 = 3.4 -> x = (153 - 96) / 15 = 3.8
    assert needed_term_gpa(3.4, 3.2, 30, 15) == pytest.approx(3.8)
    # No prior record: the term must simply hit the target.
    assert needed_term_gpa(3.4, None, 0, 15) == pytest.approx(3.4)


def test_the_needed_gpa_is_none_when_the_term_has_no_credits():
    assert needed_term_gpa(3.4, 3.2, 30, 0) is None


def test_next_letter_names_the_band_above_and_its_threshold():
    assert next_letter(88.0, SCALE) == ("A-", 90)
    assert next_letter(93.0, SCALE) is None          # already at the top
    assert next_letter(None, SCALE) is None


def test_the_smallest_step_is_the_course_that_needs_the_fewest_points():
    """Which single class, moved up one letter, reaches the target term GPA
    with the least movement. Reports the threshold; recommends nothing."""
    courses = [
        # code, credits, percent
        ("ECO", 3, 88.0),   # B+ -> A- needs +2.0
        ("PHY", 3, 82.0),   # B- -> B  needs +1.0
    ]
    # Current: (3.33*3 + 2.67*3)/6 = 3.0. Target 3.15.
    # PHY to B: (3.33*3 + 3.0*3)/6 = 3.165 >= 3.15 -- and it is the cheaper.
    step = smallest_step(courses, 3.15, SCALE, POINTS)
    assert step == ("PHY", "B", 83, 1.0)


def test_no_single_step_reaching_the_target_says_so():
    courses = [("ECO", 3, 88.0), ("PHY", 3, 82.0)]
    assert smallest_step(courses, 3.9, SCALE, POINTS) is None


def _section(**kw):
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    from build_dashboard import gpa_section
    courses = [("ECO-1010", None), ("PHY-1021", None), ("POL-1101", None)]
    base = dict(courses=courses,
                scores={"ECO-1010": 88.0, "PHY-1021": 82.0, "POL-1101": None},
                scales={}, credits={"ECO-1010": 3, "PHY-1021": 3, "POL-1101": None},
                inputs={"scale": SCALE, "points": POINTS, "course_scales": {},
                        "prior_gpa": 3.2, "prior_credits": 30, "target_gpa": 3.25})
    base.update(kw)
    return gpa_section(**base)


def test_the_card_names_the_threshold_for_each_classs_next_letter():
    html = _section()
    assert "90% for A-" in html          # ECO at 88 (B+)
    assert "83% for B" in html           # PHY at 82 (B-)
    assert "no score yet" in html        # POL


def test_the_card_counts_only_classes_with_a_score_a_letter_and_credits():
    html = _section()
    assert "2 of 3 classes counted" in html
    assert "3.00" in html                # (3.33*3 + 2.67*3) / 6


def test_an_unconfirmed_scale_gives_no_letters_and_says_why():
    html = _section(inputs={"scale": [], "points": {}, "course_scales": {},
                            "prior_gpa": None, "prior_credits": 0, "target_gpa": None})
    assert "scale not confirmed" in html
    assert "0 of 3 classes counted" in html
    assert "% for " not in html


def test_the_card_never_uses_the_forbidden_words():
    """The 2026-09-02 decision: nothing predicts, nothing says skip."""
    html = _section().lower()
    for word in ("skip", "satisfice", "predict"):
        assert word not in html.replace("does not predict", "")


def test_a_syllabus_scale_beats_the_default_and_says_so():
    """POL-1101's syllabus puts B+ at 87.5, not 87: a score of 87.2 is a B
    there and a B+ on the default bands."""
    half = [(l, 87.5 if l == "B+" else f) for l, f in SCALE]
    html = _section(scores={"ECO-1010": 87.2, "PHY-1021": 87.2, "POL-1101": None},
                    inputs={"scale": SCALE, "points": POINTS,
                            "course_scales": {"PHY-1021": half},
                            "prior_gpa": None, "prior_credits": 0, "target_gpa": None})
    assert "87.2% B+" in html and "87.2% B" in html
    assert "syllabus scale" in html and "default scale" in html


def test_yus_catalog_points_are_the_ones_in_the_inputs_file():
    """Catalog 2020-2022, 'Academic Average': A 4.000 ... D- 0.667, F 0, no A+.

    data/gpa.json is one student's record and is gitignored, so the catalog
    cannot live only there. The inputs reader uses this table whenever the
    file names none of its own.
    """
    from studybuddy.gpa import GradePoints
    catalog = {"A": 4.0, "A-": 3.667, "B+": 3.333, "B": 3.0,
               "B-": 2.667, "C+": 2.333, "C": 2.0, "C-": 1.667,
               "D+": 1.333, "D": 1.0, "D-": 0.667, "F": 0.0}
    assert GradePoints.yeshiva() == catalog
    assert "A+" not in GradePoints.yeshiva()
    assert _bd_inputs()["points"] == catalog


def _bd_inputs() -> dict:
    import pathlib
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    from build_dashboard import gpa_inputs
    return gpa_inputs()


def test_the_max_gpa_is_an_a_in_every_credit_of_the_term_folded_into_the_record():
    """Ari, 2026-09-06: the third figure is the ceiling, not a typed target.
    Prior 3.2 over 30; 9 term credits: (96 + 4*9) / 39 = 3.385, over all 9
    credits, scored or not. Today neither scored class is at A."""
    html = _section(credits={"ECO-1010": 3, "PHY-1021": 3, "POL-1101": 3})
    assert "3.38" in html
    assert "max GPA this term can reach" in html
    assert "an A in every class over 9 credits; today 0 of 2 scored classes are there" in html
    assert "target" not in html.lower()


def test_max_cumulative_is_arithmetic_on_the_credits():
    from studybuddy.gpa import max_cumulative
    assert max_cumulative(3.2, 30, 9) == pytest.approx((96 + 36) / 39)
    assert max_cumulative(None, 0, 15) == pytest.approx(4.0)
    assert max_cumulative(3.2, 30, 0) is None


def test_a_morning_session_counts_once_at_its_own_credit_weight():
    """YU's dual curriculum: three morning classes are ONE unit on the GPA,
    2.5 credits this term, graded as the mean of their scores. The members
    are listed but not counted on their own."""
    courses = [("ECO-1010", None), ("JTH-1022", None), ("JTH-1101", None), ("JUD-2640", None)]
    html = _section(
        courses=courses,
        scores={"ECO-1010": 95.0, "JTH-1022": 100.0, "JTH-1101": 100.0, "JUD-2640": 50.0},
        credits={"ECO-1010": 3, "JTH-1022": None, "JTH-1101": None, "JUD-2640": None},
        inputs={"scale": SCALE, "points": POINTS, "course_scales": {},
                "prior_gpa": None, "prior_credits": 0, "target_gpa": None},
        groups={"morning": {"name": "Morning session",
                            "courses": ["JTH-1022", "JTH-1101", "JUD-2640"],
                            "credits": 2.5, "grade": "mean"}})
    assert "Morning session" in html
    assert "2 of 2 classes counted" in html
    # mean 83.3 -> B (3.0) at 2.5 cr; ECO A (4.0) at 3 cr -> (12 + 7.5) / 5.5
    assert f"{(12 + 7.5) / 5.5:.2f}" in html
    assert "part of Morning session, counted there" in html
    assert "83.3% B" in html


def test_the_row_says_where_its_score_came_from_and_what_was_left_out():
    html = _section(score_source={"ECO-1010": "syllabus weights",
                                  "PHY-1021": "Canvas score, no syllabus weights"},
                    unmapped={"ECO-1010": ["Group project"]})
    assert "syllabus weights" in html
    assert "Canvas score, no syllabus weights" in html
    assert "graded but not in the syllabus" in html and "Group project" in html


def test_the_status_card_is_one_list_with_the_absence_line_under_the_grade_line():
    """One card, one row per class: the grade figure and its threshold, then
    the absences on a line of their own. Two cards each listed every class."""
    html = _section(attendance={
        "ECO-1010": (" <span class=attpct>92% attendance</span>",
                     "<div class=who><span class='att clear'>2 left</span> "
                     "· 12 classes so far, 1 missed</div>")})
    assert "<h2>Grades and attendance</h2>" in html
    assert "<h2>GPA</h2>" not in html and "<h2>Attendance</h2>" not in html
    row = html[html.index("<div class=row>"):html.index("<div class=row>", html.index("<div class=row>") + 1)]
    assert row.index("92% attendance") < row.index("90% for A-") < row.index("2 left")
    assert "Roll Call" in html


def test_a_group_with_no_grade_rule_is_a_track_and_folds_nothing():
    """Banner grades each morning class on its own, at its own hours. The
    morning group stays in the credits file as the calendar track, so it
    must not become a GPA unit just by existing."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    import build_dashboard as bd
    courses = [("JTH-1022", None), ("JTH-1101", None), ("ECO-1010", None)]
    scores = {"JTH-1022": 95.0, "JTH-1101": 80.0, "ECO-1010": 90.0}
    credits = {"JTH-1022": 5.0, "JTH-1101": 7.5, "ECO-1010": 3}
    out_courses, out_scores, out_credits, part_of = bd.fold_groups(
        courses, scores, credits, {"morning": {"name": "Morning session",
                                               "courses": ["JTH-1022", "JTH-1101"]}})
    assert part_of == {}
    assert out_courses == courses
    assert out_credits == credits, "each morning class keeps its own hours"
    assert "group:morning" not in out_scores
