"""A Canvas course code is a path component in four writers, and an instructor
can type anything into it. `path_code` keeps a code that is a bare filename
segment and falls back to the course id for anything that could leave its
folder (security review 2026-09-11)."""
import pytest

from studybuddy.coursework import path_code


@pytest.mark.parametrize("code", ["ECO-1010-261", "JTH-1022-F10", "PHY 101", "cs.101_a"])
def test_ordinary_codes_pass_through(code):
    assert path_code({"course_code": code, "id": 42}) == code


@pytest.mark.parametrize("code", [
    "../../.claude/rules/studybuddy",
    "/Users/x/.claude/rules/studybuddy",
    "ECO/1010",
    "ECO\\1010",
    "..",
    ".",
    ".hidden",
    "x" * 65,
    "",
    None,
])
def test_unsafe_codes_fall_back_to_the_id(code):
    assert path_code({"course_code": code, "id": 42}) == "42"
