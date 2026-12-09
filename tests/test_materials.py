"""Detecting newly posted course material.

Lecture slides arrive as course files or as File items inside modules. The job
needs to notice what is NEW since the last run so the weekly digest reports
material once, not every week forever.

Generation (notes, cliff notes, quizzes) is in-session by decision -- this
module only finds and fetches. See docs/DECISIONS.md.
"""
import pytest

from studybuddy.materials import (
    Material,
    is_lecture_material,
    new_materials,
    week_bucket,
)


def f(fid, name, ctype="application/pdf", url="https://x/f", locked=False, updated="2026-09-01T10:00:00Z"):
    return {"id": str(fid), "display_name": name, "content-type": ctype,
            "url": url, "locked_for_user": locked, "updated_at": updated}


# ----------------------------------------------------------- what counts

@pytest.mark.parametrize("name", [
    "26_01_20_03-Arrays.pdf", "Topic01B_PythonQuickstart.pdf",
    "Lecture 4 - Kinematics.pptx", "week3-slides.pdf",
])
def test_lecture_slides_are_material(name):
    assert is_lecture_material(f(1, name))


@pytest.mark.parametrize("name", [
    "Syllabus for MAT 1412.pdf", "download.jpg", "roster.xlsx", "logo.png",
])
def test_non_lecture_files_are_not_material(name):
    assert not is_lecture_material(f(1, name))


def test_a_locked_file_is_not_material_even_if_it_looks_like_slides():
    """Canvas lists locked files; fetching one raises MissingSchema."""
    assert not is_lecture_material(f(1, "Lecture 5.pdf", locked=True))


def test_a_file_with_no_url_is_not_material():
    assert not is_lecture_material(f(1, "Lecture 5.pdf", url=""))


# -------------------------------------------------------------- what is new

def test_everything_is_new_on_the_first_run():
    found = new_materials({"COM-1320": [f(1, "L1.pdf"), f(2, "L2.pdf")]}, seen=set())
    assert len(found) == 2


def test_previously_seen_material_is_not_reported_again():
    found = new_materials({"COM-1320": [f(1, "L1.pdf"), f(2, "L2.pdf")]}, seen={"1"})
    assert [m.file_id for m in found] == ["2"]


def test_material_carries_its_course_so_notes_can_be_filed_per_class():
    found = new_materials({"PHY-1021": [f(9, "L1.pdf")]}, seen=set())
    assert found[0].course_code == "PHY-1021"


def test_nothing_new_returns_empty():
    assert new_materials({"X": [f(1, "L1.pdf")]}, seen={"1"}) == []


def test_a_file_reposted_under_a_new_id_is_reported_again():
    """Canvas assigns a new id on re-upload. Reporting it is correct: the
    content may have changed, and a silent skip would hide a revised deck."""
    assert len(new_materials({"X": [f(2, "L1.pdf")]}, seen={"1"})) == 1


# ------------------------------------------------------------- week bucket

def test_material_is_bucketed_by_the_monday_of_its_week():
    m = Material("1", "X", "L1.pdf", "https://x/f", "2026-09-03T10:00:00Z")
    assert week_bucket(m) == "2026-08-31"


def test_material_with_no_timestamp_falls_back_to_unknown():
    m = Material("1", "X", "L1.pdf", "https://x/f", None)
    assert week_bucket(m) == "unknown"


def test_the_posted_date_is_the_day_not_the_monday():
    """week_bucket rounds to Monday for the digest; a reader wants the day the
    slides actually appeared."""
    from studybuddy.materials import Material, posted_date, week_bucket
    m = Material("1", "C", "deck.pdf", "u", "2026-02-11T14:05:00Z")
    assert posted_date(m) == "2026-02-11"
    assert week_bucket(m) == "2026-02-09"


def test_a_deck_name_supplies_the_date_when_canvas_cannot():
    """A concluded course disappears from the API with its timestamps. The
    instructor's own yy_mm_dd prefix is then the only date left."""
    from studybuddy.materials import Material, date_from_name, posted_date
    assert date_from_name("26_02_10_03-Arrays.pdf") == "2026-02-10"
    assert posted_date(Material("1", "C", "26_02_10_03-Arrays.pdf", "u", None)) \
        == "2026-02-10"


def test_a_nonsense_date_in_a_filename_is_rejected():
    from studybuddy.materials import date_from_name
    assert date_from_name("26_99_99_deck.pdf") == ""
    assert date_from_name("Arrays.pdf") == ""


def test_module_files_use_content_details_and_one_id_is_fetched_once():
    """A denied Files tab falls back to modules. content_details drops the
    GETs for a syllabus and a locked deck; the same lecture id in two items
    is one GET."""
    from studybuddy.canvas_client import CanvasPermissionError
    from studybuddy.materials import collect

    gets = []

    class Client:
        def files(self, course_id):
            raise CanvasPermissionError("401")

        def modules(self, course_id):
            return [{"items": [
                {"type": "File", "content_id": 8, "content_details": {
                    "display_name": "Lecture 4.pdf", "locked_for_user": False}},
                {"type": "File", "content_id": 8, "content_details": {
                    "display_name": "Lecture 4.pdf", "locked_for_user": False}},
                {"type": "File", "content_id": 9, "content_details": {
                    "display_name": "Syllabus.pdf", "locked_for_user": False}},
                {"type": "File", "content_id": 10, "content_details": {
                    "display_name": "Lecture 5.pdf", "locked_for_user": True}},
            ]}]

        def get(self, path):
            gets.append(path)
            return {"id": "8", "display_name": "Lecture 4.pdf", "url": "https://x/8",
                    "locked_for_user": False}

    found = collect(Client(), [{"id": 1, "course_code": "PHY-1021"}])
    assert [f["id"] for f in found["PHY-1021"]] == ["8"]
    assert gets == ["/api/v1/files/8"]
