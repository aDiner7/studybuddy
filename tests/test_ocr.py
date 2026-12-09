"""OCR fallback for scanned PDFs.

Real tesseract is exercised on a PDF rendered here, rather than mocked: the
bug worth catching was tesseract returning nothing at all for a page, and a
mock cannot reproduce that.
"""
import subprocess

import pytest

from studybuddy.extract import ocr
from studybuddy.extract.syllabus import ScannedPdfError, extract_text

pytestmark = pytest.mark.skipif(not ocr.available(),
                                reason="tesseract or pymupdf not installed")


def _scanned_pdf(text: str, *, pages: int = 1) -> bytes:
    """A PDF whose pages are IMAGES of text -- no text layer at all."""
    pymupdf = pytest.importorskip("pymupdf")
    typed = pymupdf.open()
    for _ in range(pages):
        page = typed.new_page()
        # A textbox wraps; insert_text runs a single line off the page edge
        # and most of the words never get rendered to be recognised.
        page.insert_textbox(page.rect + (72, 72, -72, -72), text, fontsize=14)
    rendered = pymupdf.open()
    for page in typed:
        pix = page.get_pixmap(dpi=200)
        out = rendered.new_page(width=page.rect.width, height=page.rect.height)
        out.insert_image(out.rect, stream=pix.tobytes("png"))
    return rendered.tobytes()


BODY = ("The Senate was designed to check the democratic branch, and "
        "senators were elected not by the people but by the legislatures of "
        "their respective states, for terms of six years, so that a change "
        "of men would not force a change of measures. Frequent elections "
        "mean frequent changes in the membership of a body, and from a "
        "change of men must proceed a change of opinions, and from a change "
        "of opinions a change of measures. But a continual change even of "
        "good measures is inconsistent with every rule of prudence.")


def test_a_scanned_pdf_is_read_by_ocr_instead_of_refused():
    data = _scanned_pdf(BODY)
    assert len((__import__("pypdf").PdfReader(__import__("io").BytesIO(data))
                .pages[0].extract_text() or "").strip()) == 0, "fixture has a text layer"
    text = extract_text("reading.pdf", data)
    assert "Senate" in text
    assert "legislatures" in text


def test_every_page_is_labelled_so_a_quotation_can_be_cited():
    text = ocr.ocr_pdf(_scanned_pdf(BODY, pages=3))
    assert text.count("[page ") == 3
    assert "[page 3]" in text


def test_a_page_the_default_mode_cannot_read_is_retried_not_dropped(monkeypatch):
    """Automatic page segmentation returns NOTHING on a two-page book spread.
    That silently cost four thousand characters a page from the Corcyra
    reading, so a thin result must fall back, not be treated as a blank page.
    """
    real = subprocess.run
    calls: list[str] = []

    def fake(cmd, *args, **kwargs):
        mode = cmd[cmd.index("--psm") + 1]
        calls.append(mode)
        if mode == "3":                       # what tesseract really did
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        return real(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", fake)
    text = ocr.ocr_pdf(_scanned_pdf(BODY))
    assert calls == ["3", "6"], "the thin page was not retried"
    assert "Senate" in text


def test_missing_tesseract_reports_scanned_rather_than_pretending_to_read(monkeypatch):
    monkeypatch.setattr(ocr, "tool", lambda name: "")
    with pytest.raises(ScannedPdfError) as caught:
        extract_text("reading.pdf", _scanned_pdf(BODY))
    assert "tesseract is not installed" in str(caught.value)


def test_a_pdf_with_a_real_text_layer_never_reaches_ocr(monkeypatch):
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(page.rect + (72, 72, -72, -72), BODY * 3, fontsize=10)

    def explode(*args, **kwargs):             # pragma: no cover
        raise AssertionError("OCR ran on a PDF that already had text")

    monkeypatch.setattr(ocr, "ocr_pdf", explode)
    assert "Senate" in extract_text("digital.pdf", doc.tobytes())
