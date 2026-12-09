"""Text from a scanned PDF, by rendering each page and running tesseract.

Kept out of syllabus.py because it is the only part of extraction that
shells out to a binary and depends on a rendering library. A scanned PDF has
no text layer at all -- the pages are photographs -- so there is nothing to
parse and the page has to be turned back into an image first.
"""
from __future__ import annotations

import io
import subprocess

from studybuddy.platform import find_tool, install_hint

# 300 dpi is the resolution tesseract is trained for. Below ~200 accuracy
# falls off sharply; above 400 costs time and buys nothing.
RENDER_DPI = 300

# Per page. A scan that takes longer than this is not going to be usable.
PAGE_TIMEOUT_SECONDS = 120

# Below this many characters a page is treated as a failed read, not a blank
# one, and retried with the fallback segmentation mode.
THIN_PAGE_CHARS = 100

# psm 3 is tesseract's automatic page segmentation, and is right for an
# ordinary page. psm 6 -- "one uniform block of text" -- is the fallback:
# automatic analysis returns NOTHING AT ALL on a scan of a two-page book
# spread, which is how four thousand characters a page silently went missing
# from the Corcyra reading. A blank page still yields nothing from both.
SEGMENTATION_MODES = ("3", "6")


class OcrUnavailable(RuntimeError):
    """No tesseract, or no renderer -- distinct from OCR running and failing."""


def tool(name: str) -> str:
    """Absolute path to a command line tool, or "" when there is none."""
    return find_tool(name)


def available() -> bool:
    if not tool("tesseract"):
        return False
    try:
        import pymupdf  # noqa: F401
    except ImportError:
        return False
    return True


def ocr_pdf(data: bytes, *, lang: str = "eng", max_pages: int | None = None) -> str:
    """Recognised text, one labelled block per page.

    Pages are labelled because a scanned reading is usually an excerpt from a
    book: page numbers are how a citation gets back to the source, and a
    quotation lifted from an unlabelled wall of OCR cannot be cited.
    """
    binary = tool("tesseract")
    if not binary:
        raise OcrUnavailable(
            f"tesseract is not installed -- `{install_hint('tesseract')}`.")
    try:
        import pymupdf
    except ImportError as exc:                        # pragma: no cover
        raise OcrUnavailable(
            "pymupdf is not installed -- `pip install pymupdf`.") from exc

    try:
        document = pymupdf.open(stream=io.BytesIO(data), filetype="pdf")
    except Exception as exc:
        raise OcrUnavailable(f"could not open the PDF to render it: {exc}") from exc

    parts: list[str] = []
    with document:
        pages = list(document)[:max_pages] if max_pages else list(document)
        for index, page in enumerate(pages, start=1):
            png = page.get_pixmap(dpi=RENDER_DPI).tobytes("png")
            text = ""
            for mode in SEGMENTATION_MODES:
                try:
                    done = subprocess.run(
                        # "-" for stdin, "-" for stdout: no temporary files.
                        [binary, "-", "-", "-l", lang, "--psm", mode],
                        input=png, capture_output=True,
                        timeout=PAGE_TIMEOUT_SECONDS, check=True)
                except subprocess.TimeoutExpired:
                    text = f"[OCR timed out on page {index}]"
                    break
                except subprocess.CalledProcessError as exc:
                    detail = exc.stderr.decode("utf-8", "replace").strip()
                    raise OcrUnavailable(f"tesseract failed: {detail}") from exc
                text = done.stdout.decode("utf-8", "replace").strip()
                if len(text) >= THIN_PAGE_CHARS:
                    break
            if text:
                parts.append(f"[page {index}]\n{text}")

    return "\n\n".join(parts)
