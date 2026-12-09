"""regen_zman_dates works from whatever extracts exist, not the author's list.

The first version named six of Ari's course codes. A second student's courses
would have received no dates at all, though every block was meant to be
filled. The rules now: every extract is a candidate; a block whose dates came
from a syllabus (dates present, no `dates_generated` marker) is left alone;
the UTS track is whatever the credits file lists under `groups.morning`.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from regen_zman_dates import run  # noqa: E402

CAL = {
    "term_start": "2026-08-31",
    "last_regular_class_day": {"uts": "2026-12-10", "general": "2026-12-23"},
    "all_schools": {"2026-09-07": "Labor Day"},
    "uts_only": {"2026-09-14": "UTS day off"},
    "schedule_swaps": {},
}


def _extract(days, dates=None, generated=False):
    block = {"days": days, "start": "10:00", "end": "11:00", "room": None,
             "label": None, "dates": dates or []}
    if generated:
        block["dates_generated"] = True
    return {"course_name": "x", "components": [], "key_dates": [],
            "meeting_times": [block], "term_start": "2026-08-31",
            "term_end": "2026-12-23"}


@pytest.fixture
def site(tmp_path):
    extracts = tmp_path / "extracts"
    extracts.mkdir()
    cal = tmp_path / "cal.json"
    cal.write_text(json.dumps(CAL))
    credits = tmp_path / "credits.json"
    credits.write_text(json.dumps(
        {"credits": {}, "groups": {"morning": {"courses": ["JTH-9999"]}}}))

    def write(code, extract):
        (extracts / f"{code}.json").write_text(json.dumps(extract))

    def read(code):
        return json.loads((extracts / f"{code}.json").read_text())["meeting_times"][0]

    return extracts, cal, credits, write, read


def test_a_course_the_author_never_had_gets_dates(site):
    extracts, cal, credits, write, read = site
    write("XYZ-1234", _extract(["MO"]))
    run(extracts, cal, credits)
    block = read("XYZ-1234")
    assert block["dates"], "an unknown course code must still be dated"
    assert "2026-09-07" not in block["dates"]          # Labor Day, all schools
    assert "2026-09-14" in block["dates"]              # UTS-only day: general meets
    assert block["dates"][-1] <= "2026-12-23"
    assert block["dates_generated"] is True


def test_the_uts_track_comes_from_the_credits_file(site):
    extracts, cal, credits, write, read = site
    write("JTH-9999", _extract(["MO"]))
    run(extracts, cal, credits)
    block = read("JTH-9999")
    assert "2026-09-14" not in block["dates"]          # uts_only day skipped
    assert block["dates"][-1] <= "2026-12-10"          # UTS ends earlier


def test_syllabus_dates_are_left_alone(site):
    extracts, cal, credits, write, read = site
    own = ["2026-09-01", "2026-09-08"]
    write("PHY-1021", _extract(["MO", "WE"], dates=own))
    lines = run(extracts, cal, credits)
    assert read("PHY-1021")["dates"] == own
    assert "dates_generated" not in read("PHY-1021")
    assert any("keep their own dates" in line for line in lines)


def test_generated_dates_are_regenerated_and_removals_reported(site):
    extracts, cal, credits, write, read = site
    stale = ["2026-09-07", "2026-09-14"]               # a Labor Day class, pre-fix
    write("XYZ-1234", _extract(["MO"], dates=stale, generated=True))
    lines = run(extracts, cal, credits)
    assert "2026-09-07" not in read("XYZ-1234")["dates"]
    assert any("REMOVED 2026-09-07" in line for line in lines)


def test_no_credits_file_means_everything_is_general(site):
    extracts, cal, credits, write, read = site
    credits.unlink()
    write("JTH-9999", _extract(["MO"]))
    run(extracts, cal, credits)
    assert "2026-09-14" in read("JTH-9999")["dates"]


def test_empty_extract_dir_says_so(site):
    extracts, cal, credits, _, _ = site
    assert run(extracts, cal, credits) == ["no extracts under data/extracts/ -- nothing to date"]


def test_a_finished_course_is_not_given_this_terms_dates(site):
    extracts, cal, credits, write, read = site
    old = _extract(["MO"])
    old["term_start"], old["term_end"] = "2026-01-20", "2026-05-20"
    write("MAT-1412", old)
    lines = run(extracts, cal, credits)
    assert read("MAT-1412")["dates"] == []
    assert any("finished" in line for line in lines)


def test_an_extract_without_meeting_times_is_skipped_not_crashed(site):
    extracts, cal, credits, write, _ = site
    e = _extract(["MO"]); del e["meeting_times"]
    write("COM-1300", e)
    assert any("no meeting times" in line for line in run(extracts, cal, credits))


def test_an_extract_without_term_dates_is_skipped(site):
    """MAT-1412 has days, no times, and no term: the old script never touched
    it. Generating a semester of dates for it would be inventing a course."""
    extracts, cal, credits, write, read = site
    e = _extract(["MO"]); e["term_start"] = e["term_end"] = None
    write("MAT-1412", e)
    lines = run(extracts, cal, credits)
    assert read("MAT-1412")["dates"] == []
    assert any("no term dates" in line for line in lines)
