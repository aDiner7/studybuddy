"""YU runs two parallel term tracks that are current at the same time.

  402 Fall 2025   || 403 Zman Stav (Fall) 2025
  506 Spring 2026 || 507 Zman Aviv (Spring) 2026
  511 Fall 2026   || 512 Zman Stav (Fall) 2026

Selecting the highest term id picks ONE track and silently hides the other --
which is exactly what happened on 2026-08-28 when term 512 appeared and the
filter dropped both Fall 2026 courses.
"""
import pytest

from studybuddy.canvas_client import AmbiguousTermError, season_year, select_current_courses


def _c(cid, term_id, term_name):
    return {"id": cid, "course_code": f"C{cid}", "term": {"id": term_id, "name": term_name}}


# ------------------------------------------------------------- name parsing

@pytest.mark.parametrize("name,expected", [
    ("Fall 2026", ("FALL", 2026)),
    ("Zman Stav (Fall) 2026", ("FALL", 2026)),
    ("Spring 2026", ("SPRING", 2026)),
    ("Zman Aviv (Spring) 2026", ("SPRING", 2026)),
    ("Summer 2025", ("SUMMER", 2025)),
])
def test_season_and_year_are_read_from_the_term_name(name, expected):
    assert season_year(name) == expected


def test_unparseable_term_name_returns_none():
    assert season_year("Default Term") is None
    assert season_year(None) is None


# ---------------------------------------------------------------- selection

def test_both_parallel_fall_tracks_are_selected():
    """The actual 2026-08-28 bug: 512 outranked 511 and hid two courses."""
    courses = [
        _c(80177, 511, "Fall 2026"),
        _c(80290, 511, "Fall 2026"),
        _c(79851, 512, "Zman Stav (Fall) 2026"),
        _c(76319, 507, "Zman Aviv (Spring) 2026"),
    ]
    assert sorted(c["id"] for c in select_current_courses(courses)) == [79851, 80177, 80290]


def test_a_later_season_still_wins_over_an_earlier_one():
    courses = [_c(1, 506, "Spring 2026"), _c(2, 511, "Fall 2026")]
    assert [c["id"] for c in select_current_courses(courses)] == [2]


def test_a_later_year_wins():
    courses = [_c(1, 511, "Fall 2026"), _c(2, 600, "Spring 2027")]
    assert [c["id"] for c in select_current_courses(courses)] == [2]


def test_terms_with_unparseable_names_fall_back_to_the_highest_id():
    """Never crash on an unexpected term name -- degrade to the old behaviour."""
    courses = [_c(1, 300, "Weird Term"), _c(2, 400, "Another Weird")]
    assert [c["id"] for c in select_current_courses(courses)] == [2]


def test_default_term_is_still_excluded():
    courses = [_c(1, 511, "Fall 2026"), _c(23144, 1, "Default Term")]
    assert [c["id"] for c in select_current_courses(courses)] == [1]


def test_explicit_term_id_still_overrides_and_selects_only_that_term():
    courses = [_c(1, 511, "Fall 2026"), _c(2, 512, "Zman Stav (Fall) 2026")]
    assert [c["id"] for c in select_current_courses(courses, term_id=511)] == [1]


def test_no_courses_still_raises():
    with pytest.raises(AmbiguousTermError):
        select_current_courses([])
