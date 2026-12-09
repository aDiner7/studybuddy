"""The Coast -> StudyBuddy rename (decision 2026-12-09) must not touch real schools' names."""
from pathlib import Path

CSV = Path(__file__).resolve().parent.parent / "src" / "studybuddy_server" / "migrations" / "data" / "canvas_schools.csv"


def test_no_school_is_named_for_the_product():
    text = CSV.read_text(encoding="utf-8")
    assert "StudyBuddy" not in text
    for name in ("Coast Community College District Office", "Orange Coast College",
                 "Oregon Coast Community College", "United States Coast Guard Academy"):
        assert name in text
