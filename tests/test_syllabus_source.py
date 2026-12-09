"""Locating and reading syllabus source files.

Observed on the live account 2026-08-27:
  - syllabus_body is empty on all 8 courses; nobody uses Canvas's syllabus field
  - only 2 of 8 courses have a syllabus file at all
  - the current-term one is a .docx, not a PDF
  - and it is locked_for_user with url:"" (unpublished module)
Each of those is a test below.
"""
import io
import zipfile

import pytest

from studybuddy.extract.syllabus import (
    LockedFileError,
    UnsupportedFormatError,
    extract_text,
    rank_syllabus_candidates,
)


def _f(name, locked=False, url="https://x/f", ctype="application/pdf"):
    return {
        "id": "1", "display_name": name, "url": url,
        "locked_for_user": locked, "content-type": ctype,
        "lock_explanation": "unpublished module" if locked else None,
    }


# ------------------------------------------------------------------ ranking

def test_syllabus_named_file_outranks_lecture_notes():
    files = [_f("25_01_20_Topic01A_Intro.pdf"), _f("Syllabus for MAT 1412.pdf")]
    assert rank_syllabus_candidates(files)[0]["display_name"] == "Syllabus for MAT 1412.pdf"


def test_a_misspelt_syllabus_is_still_a_strong_candidate():
    """student U's ENG-2841 posted "Sylllabus, ENGL 2841, ... Fall, 2026.pdf",
    three l's, and the course went a week with no extract (2026-09-16)."""
    files = [_f("Mann, The Romance Hero.pdf"), _f("Sylllabus, ENGL 2841, Arthurian Legends, Fall, 2026.pdf"),
             _f("Course Sylabus.docx")]
    got = [f["display_name"] for f in rank_syllabus_candidates(files)]
    assert got == ["Sylllabus, ENGL 2841, Arthurian Legends, Fall, 2026.pdf", "Course Sylabus.docx"]


def test_docx_syllabus_is_found():
    """The Fall 2026 syllabus is a .docx -- a pdf-only filter would miss it."""
    files = [_f("Intro IR YC Fall 2026 syllabus.docx", ctype="application/vnd...")]
    assert len(rank_syllabus_candidates(files)) == 1


def test_course_intro_deck_is_a_weak_candidate():
    """The CS courses have no syllabus file, but their intro deck carries the
    grading breakdown. Include it, ranked below a real syllabus."""
    files = [_f("26_01_20_00-course-intro.pdf"), _f("03-Arrays.pdf")]
    ranked = rank_syllabus_candidates(files)
    assert [f["display_name"] for f in ranked] == ["26_01_20_00-course-intro.pdf"]


def test_locked_files_are_excluded_not_returned_broken():
    """Canvas lists locked files with url:"" -- returning one crashes the
    downloader with MissingSchema. Exclude at selection time."""
    assert rank_syllabus_candidates([_f("syllabus.pdf", locked=True)]) == []


def test_file_with_empty_url_is_excluded_even_if_not_flagged_locked():
    assert rank_syllabus_candidates([_f("syllabus.pdf", url="")]) == []


def test_no_candidates_returns_empty_not_an_error():
    assert rank_syllabus_candidates([_f("exodus.pdf"), _f("download.jpg")]) == []


# --------------------------------------------------------------- extraction

def _docx(paragraphs):
    buf = io.BytesIO()
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml",
                   f'<?xml version="1.0"?><w:document><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


def test_docx_text_is_extracted_in_paragraph_order():
    text = extract_text("s.docx", _docx(["Grading", "Midterm 35%", "Final 50%"]))
    assert text.splitlines() == ["Grading", "Midterm 35%", "Final 50%"]


def test_docx_xml_entities_are_unescaped():
    assert "Q&A" in extract_text("s.docx", _docx(["Q&amp;A session"]))


def test_unsupported_format_is_explicit():
    """JUD-1406 has a .DOC (not .docx) -- old binary Word, not a zip."""
    with pytest.raises(UnsupportedFormatError):
        extract_text("613 Mitzvos.DOC", b"\xd0\xcf\x11\xe0not-a-zip")


def test_locked_file_raises_a_named_error():
    with pytest.raises(LockedFileError):
        extract_text("s.docx", b"")
