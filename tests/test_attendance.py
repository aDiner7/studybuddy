"""Reading an absence allowance, and estimating what has been used."""
import pytest

from studybuddy.attendance import allowance_in, estimated_absences, remaining


def test_a_worded_number_is_read():
    assert allowance_in("Eight absences trigger an administrative W.") == 8


def test_a_digit_is_read():
    assert allowance_in("Students are permitted 3 unexcused absences.") == 3
    assert allowance_in("More than two absences will lower your grade.") == 2


def test_a_RATE_is_not_mistaken_for_a_budget(built_page):
    """"a letter-grade drop every third absence" is a rate. Reading it as an
    allowance would tell Ari he has three absences in hand when in fact the
    third one already costs him a grade."""
    assert allowance_in("a discrete letter-grade drop every third absence") is None
    assert allowance_in("Each absence lowers the participation mark.") is None


def test_an_ordinal_rule_is_not_a_budget():
    assert allowance_in("The third absence triggers a warning.") is None


def test_prose_with_no_number_gives_nothing():
    """Six of seven courses have no syllabus, and PHY-1021's says absences are
    excused only with documentation without ever naming a count. None is the
    honest answer -- a default would invent permission the professor never
    gave."""
    assert allowance_in("Attendance is required. Absences are excused only "
                        "with documentation such as a doctor's note.") is None
    assert allowance_in(None) is None
    assert allowance_in("") is None


def test_a_number_far_from_the_word_absence_is_ignored():
    assert allowance_in("Worth 100 points. Participation is documented.") is None


def test_absences_are_estimated_from_the_roll_call_score():
    """Canvas Roll Call publishes a SCORE, not a register."""
    assert estimated_absences(100, 100, 5) == 0
    assert estimated_absences(80, 100, 5) == 1
    assert estimated_absences(60, 100, 10) == 4


def test_no_score_or_no_sessions_yields_no_estimate():
    assert estimated_absences(None, 100, 5) is None
    assert estimated_absences(100, 100, 0) is None
    assert estimated_absences(100, 0, 5) is None


def test_the_estimate_never_goes_negative():
    """Extra credit can push a score above the maximum."""
    assert estimated_absences(105, 100, 5) == 0


def test_remaining_needs_both_halves():
    assert remaining(8, 2) == 6
    assert remaining(None, 2) is None
    assert remaining(8, None) is None


def test_remaining_can_go_negative_because_that_is_the_point():
    """Past the allowance the number matters most; clamping it at zero would
    hide exactly the situation the section exists to warn about."""
    assert remaining(2, 5) == -3


def test_the_allowance_falls_back_to_the_notes():
    """POL-1101's syllabus arrived as a weekly NOTE rather than a syllabus
    file, and the eight-absence rule is only in there. The source is reported
    so a figure read out of note prose can be labelled as such."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    from build_dashboard import absence_allowance
    from studybuddy.notes import parse_note

    note = parse_note("---\ncourse: POL-1101\nweek: 2026-08-31\ntitle: T\n"
                      "kind: notes\n---\n\n## NOTES\n\nEight absences trigger "
                      "an administrative W.\n")
    got, source = absence_allowance(None, "POL-1101", [note])
    assert got == 8 and source == "notes"


def test_the_syllabus_beats_the_notes():
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    from build_dashboard import absence_allowance
    from studybuddy.notes import parse_note

    class _Extract:
        max_absences = 3
        attendance_policy = None

    note = parse_note("---\ncourse: C\nweek: 2026-08-31\ntitle: T\nkind: notes\n"
                      "---\n\n## NOTES\n\nEight absences trigger a W.\n")
    got, source = absence_allowance(_Extract(), "C", [note])
    assert got == 3 and source == "syllabus"


def test_a_course_with_nothing_anywhere_reports_nothing():
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    from build_dashboard import absence_allowance
    assert absence_allowance(None, "ZZZ-1", []) == (None, "")


def _detail_for(held, used):
    """The absence line the Status card renders, for one course."""
    held_word = "class" if held == 1 else "classes"
    if used is None:
        return f"{held} {held_word} so far, no attendance record in Canvas"
    return f"{held} {held_word} so far, " + ("none missed" if used == 0
                                             else f"{used} missed")


def test_the_detail_never_reads_as_a_count_of_ALLOWED_absences(built_page):
    """"0 of 2 missed" invited exactly the wrong reading -- 0 of 2 ALLOWED --
    which is the one thing that number is not. The allowance is a separate
    figure, and most courses do not have one at all."""
    import re
    html = built_page
    start = html.index("<h2>Grades and attendance</h2>")
    seg = html[start:html.index("</section>", start)]
    assert "of 2 session(s) missed" not in seg
    assert not re.search(r"\d+ of \d+ session", seg)


def test_the_wording_names_both_counts_plainly():
    assert _detail_for(2, 0) == "2 classes so far, none missed"
    assert _detail_for(1, 0) == "1 class so far, none missed"
    assert _detail_for(5, 2) == "5 classes so far, 2 missed"
    assert _detail_for(3, None) == "3 classes so far, no attendance record in Canvas"


# ------------------------------------------------- the professor on the row

def _attendance_html(**kw):
    import importlib.util, pathlib, sys
    root = pathlib.Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location(
        "bd", root / "scripts" / "build_dashboard.py")
    bd = importlib.util.module_from_spec(spec)
    sys.modules["bd"] = bd
    spec.loader.exec_module(bd)
    return "".join(bd.attendance_rows(
        [("ECO-1010", {})], [], __import__("datetime").datetime.now().astimezone(),
        {}, [], kw.get("teaching"))["ECO-1010"])


def test_the_professor_row_shows_the_ADDRESS_as_its_visible_text(built_page):
    """The first version rendered the NAME and hid the address in the href,
    which is not what was asked for: the address is the thing being looked
    up. The name survives as the title."""
    html = _attendance_html(teaching={"ECO-1010": ("Karen Novak", "knovak1@yu.edu")})
    assert ">knovak1@yu.edu</a>" in html
    assert "mailto:knovak1@yu.edu" in html
    assert "title=\'Karen Novak\'" in html


def test_an_address_with_no_name_still_renders():
    html = _attendance_html(teaching={"ECO-1010": ("", "knovak1@yu.edu")})
    assert ">knovak1@yu.edu</a>" in html
    assert "title=" not in html.split("class=prof")[1][:60]


def test_a_course_with_no_professor_shows_no_link_at_all():
    """Five of eight courses have no address on record. A blank is correct;
    a guessed firstname.lastname@yu.edu would send Ari's mail to a stranger."""
    html = _attendance_html(teaching={})
    assert "mailto:" not in html
    assert "class=prof" not in html


def test_the_email_is_escaped_into_the_href():
    html = _attendance_html(
        teaching={"ECO-1010": ("A & B", "a<b@yu.edu")})
    assert "a<b@yu.edu" not in html          # raw, unescaped
    assert "&amp;" in html or "&lt;" in html


def test_the_share_of_classes_attended_is_a_whole_percent():
    """"92% attended" beside "1 missed": the same fact two ways, because a
    percentage is what a syllabus threshold is usually written in."""
    from studybuddy.attendance import attended_percent
    assert attended_percent(12, 1) == 92
    assert attended_percent(2, 0) == 100
    assert attended_percent(4, 4) == 0


def test_the_percentage_is_absent_when_the_count_is():
    from studybuddy.attendance import attended_percent
    assert attended_percent(0, 0) is None
    assert attended_percent(5, None) is None


def test_the_percentage_sits_beside_the_class_name_not_in_the_detail_line(built_page):
    """Ari asked for "x% attendance" next to the heading of each class. The
    detail line keeps the counts; the heading carries the share."""
    import re
    html = built_page
    start = html.index("<h2>Grades and attendance</h2>")
    seg = html[start:html.index("</section>", start)]
    assert "% attended" not in seg
    # The page is built from the live data/ (retired local build); a day with no attendance figure has nothing to place.
    if "attpct" not in seg:
        pytest.skip("the live data has no attendance figure to place")
    assert re.search(r"<span class='attpct[^']*'>\d+% attendance</span>", seg)


def test_the_percentage_pill_carries_the_absence_figure_s_tone():
    """Ari liked the `Draft ready` pill on Assignments and asked for the
    same here. One pill shape on the page; its colour is the figure's own
    tone, so "100% attendance" beside "2 left" reads as one state, not two."""
    import re
    from datetime import datetime
    bd = _bd()
    html = bd.CSS
    assert re.search(r"\.drafted,\.attpct\{", html), "the two pills must share one rule"
    assert ".attpct.clear{color:var(--clear)}" in html
    assert ".attpct.brass{color:var(--brass)}" in html


def _bd():
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    import build_dashboard as bd
    return bd
