"""Banner's View Grades JSON becomes a grade history and Banner's raw prior GPA."""
import json
from datetime import date
from pathlib import Path

import pytest

from studybuddy.grades import GradesParseError, import_grades, parse_course_work, prior_gpa, seed_gpa_file

FIX = Path(__file__).parent / "fixtures"
PAYLOAD = (FIX / "banner-course-work.json").read_text()


def test_rows_parse_with_codes_and_numbers():
    rows = parse_course_work(PAYLOAD)
    assert [r.code for r in rows] == ["JTH-1023", "WDG-1010", "ART-2301", "PEX-1000", "POL-1101"]
    j = rows[0]
    assert j.term == "Zman Aviv (Spring) 2026" and j.term_code == "202603" and j.level == "UT"
    assert j.section == "F10" and j.crn == "30081" and j.final == "C+"
    assert j.gpa_hours == 5 and j.quality_points == 11.665 and j.is_graded


def test_in_progress_row_keeps_its_midterm_and_is_not_graded():
    pol = parse_course_work(PAYLOAD)[-1]
    assert pol.final is None and pol.midterm == "B+" and not pol.is_graded
    assert pol.gpa_hours is None and pol.quality_points is None


def test_prior_gpa_is_banners_raw_arithmetic_over_graded_rows_only():
    p = prior_gpa(parse_course_work(PAYLOAD))
    # 11.665 + 12 + 7.334 over 5 + 4 + 2; the P row has no GPA hours, POL has no final
    assert p.gpa_hours == 11 and p.quality_points == 30.999 and p.graded_rows == 3
    assert p.gpa == round(30.999 / 11, 3)


def test_torah_rows_count_at_banners_hours_not_as_one_unit():
    rows = parse_course_work(PAYLOAD)
    torah_only = prior_gpa([r for r in rows if r.level == "UT"])
    assert torah_only.gpa_hours == 5 and torah_only.gpa == round(11.665 / 5, 3)


@pytest.mark.parametrize("mutate, message", [
    (lambda p: "not json", "not JSON"),
    (lambda p: json.dumps({"rows": []}), "expected a JSON list"),
    (lambda p: json.dumps([]), "no rows"),
    (lambda p: json.dumps([{"SHRTCKN_TERM_CODE": "202601"}]), "lacks"),
    (lambda p: json.dumps(json.loads(p) + [json.loads(p)[1]]), "appears twice"),
    (lambda p: json.dumps([{**json.loads(p)[1], "SHRTCKG_QUAL_PTS": None}]), "disagree"),
    (lambda p: json.dumps([{**json.loads(p)[1], "SHRTCKG_GPA_HOURS": "four"}]), "not a number"),
])
def test_bad_payloads_are_refused(mutate, message):
    with pytest.raises(GradesParseError, match=message):
        parse_course_work(mutate(PAYLOAD))


def test_seed_gpa_file_replaces_prior_and_keeps_the_rest():
    existing = {"_comment": ["x"], "points": {"A": 4.0}, "scale": [["A", 93]],
                "prior_gpa": 3.6, "prior_credits": 15, "target_gpa": 3.7}
    p = prior_gpa(parse_course_work(PAYLOAD))
    out, changed = seed_gpa_file(existing, p, date(2026, 9, 5))
    assert changed
    assert out["prior_gpa"] == p.gpa and out["prior_credits"] == 11
    assert out["target_gpa"] == 3.7 and out["points"] == {"A": 4.0} and out["_comment"] == ["x"]
    assert "Banner View Grades read 2026-09-05" in out["prior_source"]
    again, changed_again = seed_gpa_file(out, p, date(2026, 9, 6))
    assert changed_again, "the read date is part of the provenance line"
    assert again["prior_gpa"] == out["prior_gpa"]


def test_import_dry_run_writes_nothing_and_apply_writes_both_files(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "gpa.json").write_text(json.dumps({"prior_gpa": 3.6, "prior_credits": 15, "target_gpa": 3.7}))
    rows, prior, changed = import_grades(PAYLOAD, tmp_path, date(2026, 9, 5), apply=False)
    assert changed and not (tmp_path / "data" / "grade-history.json").exists()
    assert json.loads((tmp_path / "data" / "gpa.json").read_text())["prior_gpa"] == 3.6

    import_grades(PAYLOAD, tmp_path, date(2026, 9, 5), apply=True)
    hist = json.loads((tmp_path / "data" / "grade-history.json").read_text())
    assert hist["prior"]["gpa"] == prior.gpa and len(hist["rows"]) == 5
    assert hist["rows"][-1]["midterm"] == "B+"
    gpa = json.loads((tmp_path / "data" / "gpa.json").read_text())
    assert gpa["prior_gpa"] == prior.gpa and gpa["prior_credits"] == 11 and gpa["target_gpa"] == 3.7


def test_the_prior_source_says_it_is_a_row_sum():
    from studybuddy.grades import parse_course_work, prior_gpa, seed_gpa_file
    from datetime import date
    out, _ = seed_gpa_file({}, prior_gpa(parse_course_work(PAYLOAD)), date(2026, 9, 5))
    assert "row sum" in out["prior_source"] and "repeated" in out["prior_source"]
