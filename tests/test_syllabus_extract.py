"""Validation of hand-extracted syllabus policy.

Extraction runs in-session (Claude Code on the Max plan) rather than through the
Anthropic API -- 8 documents a semester does not justify a metered integration.
See docs/DECISIONS.md. That makes VALIDATION the load-bearing part: nothing
checks the extractor, so the checks live here.
"""
import pytest

from studybuddy.extract.syllabus import (
    SyllabusExtract,
    load_extract,
    review_flags,
)


def _extract(**kw):
    base = dict(
        course_name="T", components=[{"name": "Final", "weight_pct": 100.0}],
        key_dates=[], source_file="s.pdf", extracted_by="claude-code",
    )
    base.update(kw)
    return SyllabusExtract(**base)


def test_weights_must_sum_to_100_or_flag():
    """Do NOT silently normalize -- a wrong weight is what makes the study
    planner lie about which assignment matters."""
    bad = _extract(components=[
        {"name": "Midterm", "weight_pct": 35.0},
        {"name": "Final", "weight_pct": 50.0},
    ])
    assert any("85" in f for f in review_flags(bad))


def test_weights_summing_to_100_are_clean():
    good = _extract(components=[
        {"name": "Midterm", "weight_pct": 35.0},
        {"name": "Final", "weight_pct": 50.0},
        {"name": "Attendance", "weight_pct": 15.0},
    ])
    assert review_flags(good) == []


def test_missing_extract_returns_none_not_an_error():
    assert load_extract("NOPE-0000") is None


ALL_EXTRACTS = ["MAT-1412", "POL-2290", "MAT-1160", "COM-1300"]


@pytest.mark.parametrize("code", ALL_EXTRACTS)
def test_real_extracts_weights_sum_to_100(code):
    e = load_extract(code)
    if e is None:
        pytest.skip(f"{code} extract not present")
    assert e.weights_sum() == pytest.approx(100.0)


@pytest.mark.parametrize("code", ["MAT-1160", "COM-1300"])
def test_extracts_with_full_grading_are_clean(code):
    e = load_extract(code)
    if e is None:
        pytest.skip(f"{code} extract not present")
    assert review_flags(e) == []


def test_mat_1412_flags_only_its_missing_clock_times():
    """Its syllabus states lecture DAYS ("Mondays and Wednesdays", "Fridays
    recitations") but no clock times anywhere. The extract keeps those partial
    records -- they are true, and they tell the calendar which question to ask --
    so it is legitimately flagged, and every flag must be about that and nothing
    else."""
    e = load_extract("MAT-1412")
    if e is None:
        pytest.skip("MAT-1412 extract not present")
    flags = review_flags(e)
    assert flags and all("meeting time" in f for f in flags)


def test_pol_2290_weights_match_canvas_group_weights():
    """The one course with apply_assignment_group_weights=True. Its syllabus
    weights matched Canvas's live group weights exactly -- the only cross-check
    of the extractor against ground truth that exists. Pin it."""
    e = load_extract("POL-2290")
    if e is None:
        pytest.skip("POL-2290 extract not present")
    by_name = {c.name.lower(): c.weight_pct for c in e.components}
    assert by_name["participation"] == 25.0
    assert by_name["midterm exam"] == 15.0
    assert by_name["final exam"] == 60.0
