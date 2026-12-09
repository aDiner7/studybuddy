"""Canvas content that is not a file: Pages, quiz metadata, and .xlsx.

The collector only ever read FILES, so four ECO-1010 worked examples written
straight into Canvas Pages, and a spreadsheet exercise, were never fetched --
while the tool reported the course fully covered because every FILE was.
"""
import pytest

from studybuddy.coursework import html_to_text, page_documents, quiz_documents
from studybuddy.extract.syllabus import UnsupportedFormatError, extract_text
from studybuddy.materials import MATERIAL_SUFFIXES, is_lecture_material


class FakeClient:
    def __init__(self, pages=(), bodies=None, quizzes=(), deny=()):
        self._pages, self._bodies = list(pages), dict(bodies or {})
        self._quizzes, self._deny = list(quizzes), set(deny)

    def paginate(self, path):
        from studybuddy.canvas_client import CanvasError
        if "pages" in path:
            if "pages" in self._deny:
                raise CanvasError("Pages tab disabled")
            return iter(self._pages)
        if "quizzes" in path:
            if "quizzes" in self._deny:
                raise CanvasError("Quizzes tab disabled")
            return iter(self._quizzes)
        return iter(())

    def get(self, path):
        return self._bodies[path.rsplit("/", 1)[1]]


def test_a_page_with_real_content_becomes_material():
    body = "<p>" + ("Atlantis grows potatoes and catches fish. " * 6) + "</p>"
    client = FakeClient(
        pages=[{"url": "ppf-atlantis"}],
        bodies={"ppf-atlantis": {"title": "PPF- Atlantis example",
                                 "body": body, "updated_at": "2026-08-10T14:17:20Z"}})
    (name, text), = page_documents(client, "1")
    assert name == "PPF- Atlantis example (page).txt"
    assert "Atlantis grows potatoes" in text
    assert "only as a Canvas page" in text


def test_a_page_that_is_only_a_link_is_kept_as_a_pointer():
    """"How To: Linear Curves" holds nothing but a Mathplanet link, and the
    syllabus assumes that skill rather than teaching it. Dropping it for being
    short would silently lose an assigned resource."""
    client = FakeClient(
        pages=[{"url": "how-to"}],
        bodies={"how-to": {"title": "How To: Linear Curves",
                           "body": '<ul><li><a href="https://mathplanet.com/slope">x</a>'
                                   '</li></ul>'}})
    (name, text), = page_documents(client, "1")
    assert "POINTER" in text
    assert "mathplanet.com/slope" in text


def test_a_genuinely_empty_page_is_skipped():
    client = FakeClient(pages=[{"url": "stub"}],
                        bodies={"stub": {"title": "Stub", "body": "<p>&nbsp;</p>"}})
    assert page_documents(client, "1") == []


def test_a_disabled_pages_tab_yields_nothing_rather_than_raising():
    """Every course except ECO-1010 has Pages switched off; the fetch must not
    die on the first one."""
    assert page_documents(FakeClient(deny=["pages"]), "1") == []
    assert quiz_documents(FakeClient(deny=["quizzes"]), "1") == []


def test_quiz_metadata_records_that_questions_are_unavailable():
    """Canvas serves quiz questions only during an attempt. Saying so beats an
    empty file that looks like coverage."""
    client = FakeClient(quizzes=[{"title": "Practice Quiz Exam 2",
                                  "quiz_type": "practice_quiz", "question_count": 32,
                                  "points_possible": 32.0, "due_at": None,
                                  "description": "<p>Same questions as exam 2</p>"}])
    (name, text), = quiz_documents(client, "1")
    assert name == "Canvas quizzes (metadata).txt"
    assert "questions: 32" in text
    assert "Same questions as exam 2" in text
    assert "403" in text and "NOT recorded" in text


def test_html_to_text_keeps_row_and_list_breaks():
    text = html_to_text("<ul><li>one</li><li>two</li></ul><p>after</p>")
    assert "one" in text and "two" in text and "after" in text
    assert text.count("\n") >= 2


# --- .xlsx -------------------------------------------------------------

def _workbook(rows):
    """A minimal .xlsx: labels in the shared-string table, as Excel writes them."""
    import io, zipfile
    labels, body = [], []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if isinstance(value, str):
                if value not in labels:
                    labels.append(value)
                cells.append(f'<c r="{ref}" t="s"><v>{labels.index(value)}</v></c>')
            elif value is None:
                cells.append(f'<c r="{ref}"/>')
            else:
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
        body.append(f'<row r="{r}">{"".join(cells)}</row>')
    shared = "".join(f"<si><t>{l}</t></si>" for l in labels)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<sst>{shared}</sst>")
        z.writestr("xl/worksheets/sheet1.xml",
                   f"<worksheet><sheetData>{''.join(body)}</sheetData></worksheet>")
    return buffer.getvalue()


def test_xlsx_resolves_the_shared_string_table():
    """Cell VALUES live in a shared table and the sheet holds only an index.
    Reading the sheet alone gives bare numbers with every label missing."""
    text = extract_text("Monopoly Example.xlsx",
                        _workbook([["Q", "P", "TR"], [0, 11, None], [1, 10, None]]))
    assert "Q\tP\tTR" in text
    assert "0\t11" in text


def test_xlsx_is_an_accepted_material_type():
    """ECO-1010 posted its monopoly worked example as a spreadsheet, and it was
    skipped in silence for not being a deck."""
    assert ".xlsx" in MATERIAL_SUFFIXES
    assert is_lecture_material(
        {"display_name": "Monopoly Example.xlsx", "url": "https://x/f"})


def test_a_corrupt_workbook_raises_rather_than_returning_junk():
    with pytest.raises(UnsupportedFormatError):
        extract_text("broken.xlsx", b"not a zip at all")
