"""Term selection. The `concluded` filter is a no-op at YU -- see docs/api-findings.md.

Every YU term has start_at/end_at null, so Canvas can never compute `concluded`
and the original filter returned 16 courses across 5 terms. These tests pin the
replacement, including the case it must refuse rather than guess.
"""
import pytest

from studybuddy.canvas_client import (
    AmbiguousTermError,
    current_term_id,
    select_current_courses,
    without_dropped,
)


def _c(cid, term_id, name="Term", code="X"):
    return {
        "id": cid,
        "course_code": code,
        "term": None if term_id is None else {"id": term_id, "name": name},
    }


# ------------------------------------------------------------ current_term_id

def test_picks_highest_term_id():
    courses = [_c(1, 402), _c(2, 506), _c(3, 511)]
    assert current_term_id(courses) == 511


def test_term_ids_compare_numerically_not_as_strings():
    """Canvas string-ids means "99" > "511" under a naive string sort."""
    courses = [_c(1, "99"), _c(2, "511")]
    assert current_term_id(courses) == "511"


def test_default_term_is_never_selected_alone():
    """Term id 1 is the "Default Term" bucket for non-course sites."""
    assert current_term_id([_c(1, 1, "Default Term")]) is None


def test_courses_without_a_term_are_ignored():
    assert current_term_id([_c(1, None), _c(2, 506)]) == 506


def test_empty_input_returns_none():
    assert current_term_id([]) is None


# ------------------------------------------------- select_current_courses

def test_filters_to_the_current_term_only():
    courses = [_c(1, 402), _c(2, 506), _c(3, 511), _c(4, 511)]
    assert [c["id"] for c in select_current_courses(courses)] == [3, 4]


def test_default_term_courses_are_excluded():
    """The SGC Career Hub is term 1 and is not a course."""
    courses = [_c(1, 511), _c(23144, 1, "Default Term")]
    assert [c["id"] for c in select_current_courses(courses)] == [1]


def test_explicit_term_id_overrides_detection():
    courses = [_c(1, 402), _c(2, 511)]
    assert [c["id"] for c in select_current_courses(courses, term_id=402)] == [1]


def test_explicit_term_id_that_matches_nothing_raises():
    """A pinned term that returns no courses is a config error, not an empty
    semester. Refuse rather than silently operate on zero courses."""
    with pytest.raises(AmbiguousTermError):
        select_current_courses([_c(1, 511)], term_id=999)


def test_no_courses_at_all_raises():
    with pytest.raises(AmbiguousTermError):
        select_current_courses([])


# ------------------------------------------------------------ without_dropped

def test_a_dropped_course_canvas_still_serves_is_left_out():
    """Canvas lagged Banner by a day on 2026-09-05: JUD-2640 was archived at
    14:22 and still served at 15:00. The section suffix on course_code must
    not hide the match."""
    courses = [_c(1, 512, code="JUD-2640-F42"), _c(2, 512, code="TAN-1051-F22")]
    got = without_dropped(courses, {"JUD-2640"})
    assert [c["course_code"] for c in got] == ["TAN-1051-F22"]


def test_nothing_dropped_changes_nothing():
    courses = [_c(1, 511, code="ECO-1010-261")]
    assert without_dropped(courses, set()) == courses
    assert without_dropped(courses, {"PHY-1021"}) == courses


def test_active_courses_applies_the_archive(tmp_path, monkeypatch):
    """The wiring, not the pure function: a fake page through the real
    method, with the archive pointed at tmp_path."""
    import studybuddy.extract.syllabus as syllabus
    from types import SimpleNamespace
    from studybuddy.canvas_client import CanvasClient
    (tmp_path / "TAN-1051.json").write_text("{}")
    (tmp_path / "archived").mkdir()
    (tmp_path / "archived" / "JUD-2640.json").write_text("{}")
    monkeypatch.setattr(syllabus, "EXTRACT_DIR", tmp_path)
    page = [_c(1, 512, "Zman Stav (Fall) 2026", "JUD-2640-F42"),
            _c(2, 512, "Zman Stav (Fall) 2026", "TAN-1051-F22")]
    client = CanvasClient.__new__(CanvasClient)
    client.settings = SimpleNamespace(canvas_term_id=None)
    monkeypatch.setattr(client, "paginate", lambda path, **params: iter(page))
    assert [c["course_code"] for c in client.active_courses()] == ["TAN-1051-F22"]
    assert [c["course_code"] for c in client.active_courses(include_dropped=True)] \
        == ["JUD-2640-F42", "TAN-1051-F22"]
