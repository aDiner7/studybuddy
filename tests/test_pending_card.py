"""A transcript that is waiting for notes is visible on the dashboard.

Both 2 September recordings were transcribed within minutes and then sat
invisible until the next scheduled run: the Classes tab only knew about
finished notes. The gap between "transcribed" and "written up" now shows as
a card, so a missing note reads as "pending" rather than "lost".
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import build_dashboard as bd  # noqa: E402


def test_a_pending_transcript_renders_as_a_waiting_card():
    bd.NAMES["PHY-1021"] = "Physics of Everyday Life (PHY 1021)"
    html = bd.pending_card(
        "PHY-1021", "2026-08-31",
        ["transcript: 2026-09-02-new-recording-51.txt"])
    assert "Notes pending" in html
    assert "transcript ready" in html
    assert "New Recording 51" in html          # the recording, named
    assert "2026-08-31" not in html            # ISO week is not for reading
    assert "PHY-1021" not in html              # no codes on the page


def test_staged_slides_are_labelled_as_slides_not_transcripts():
    html = bd.pending_card("ECO-1010", "2026-09-07",
                           ["slides: E Ch 3.txt (week inferred from when it was fetched)"])
    assert "slides staged" in html
    assert "transcript ready" not in html
    assert "week inferred" in html


def test_pending_rows_sit_under_their_own_course_only():
    waiting = {("PHY-1021", "2026-08-31"): ["transcript: 2026-09-02-new-recording-51.txt"],
               ("POL-1101", "2026-08-31"): ["transcript: 2026-09-02-new-recording-50.txt"]}
    rows = bd.pending_rows("PHY-1021", waiting)
    assert len(rows) == 1
    assert "c-PHY-1021" in rows[0]
    assert "New Recording 50" not in rows[0]
    assert bd.pending_rows("ECO-1010", waiting) == []


def test_a_discarded_recording_renders_as_a_notice_for_its_course():
    bd.NAMES["ECO-1010"] = "Principles of Economics (ECO 1010)"
    html = bd.discard_card({
        "name": "New Recording 52.m4a", "course": "ECO-1010",
        "started": "2026-09-02T18:50:00", "minutes": 71.1,
        "words": 0, "words_per_minute": 0.0, "floor": 20,
        "discarded_at": "2026-09-02T21:40:00"})
    assert "too faint" in html.lower()
    assert "New Recording 52" in html
    assert "ECO-1010" not in html
    assert "Wed 2 Sep" in html or "2 Sep" in html


def test_discard_rows_are_per_course_and_recent_only():
    from datetime import date
    entries = [
        {"name": "a.m4a", "course": "ECO-1010", "started": "2026-09-02T18:50:00",
         "minutes": 71, "words": 0, "words_per_minute": 0, "floor": 20,
         "discarded_at": "2026-09-02T21:40:00"},
        {"name": "old.m4a", "course": "ECO-1010", "started": "2026-08-01T18:50:00",
         "minutes": 71, "words": 0, "words_per_minute": 0, "floor": 20,
         "discarded_at": "2026-08-01T21:40:00"},
    ]
    rows = bd.discard_rows("ECO-1010", entries, date(2026, 9, 3))
    assert len(rows) == 1 and "c-ECO-1010" in rows[0]
    assert bd.discard_rows("POL-1101", entries, date(2026, 9, 3)) == []
