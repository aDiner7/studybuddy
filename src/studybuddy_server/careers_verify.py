"""The resume file itself, checked (decision 2026-11-08, careers verifies the artefact and the fill).

A pack hands the student's agent a link to the resume StudyBuddy made for the job
(`resume.pdf`), and the agent downloads it and attaches it in the student's
browser. StudyBuddy cannot see the browser's file input, and it cannot see the file
on the agent's disk. What it can see, exactly, is the file it serves: the bytes
at that link, made from the pack's own words. So the pack names that file by
its hash, size and page count, worked out from the bytes themselves after
checking the bytes are what they claim to be — a real PDF, a resume's number
of pages, and a text layer that is the pack's resume and not something else.
A file whose words are a page of the site's HTML, or another job's resume,
fails here before any form is filled, and a `report_fill` naming any other
file than this one is refused in `tools.report_fill`, which compares the
hash the agent sends with the one computed here.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from collections import Counter
from typing import Any

import pymupdf
from sqlalchemy import Engine

MAX_PAGES = 10          # a resume is a page or two; a sane bound, not a target
COVERAGE = 0.85         # of the pack resume's words, by count, that the file's text layer must hold
MIN_WORDS = 20          # a pack resume shorter than this has too little to check a file against


def _words(words: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", words.casefold())


def check_pdf(data: bytes, pack_text: str) -> tuple[bool, str, int]:
    """(is the artefact, why not, pages): a real PDF, a resume's shape, and the pack's own words in its text
    layer. The words are counted as a bag, so the PDF's own line breaks and the Markdown's marks do not
    matter; a file made from another job's resume, or from no resume at all, comes up short."""
    if not data.startswith(b"%PDF-"):
        return False, "it is not a PDF (no %PDF- header)", 0
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            pages = doc.page_count
            shown = "".join(page.get_text() for page in doc)
    except Exception:                                     # noqa: BLE001 - a file that will not parse is not one
        return False, "it does not parse as a PDF", 0
    if not 1 <= pages <= MAX_PAGES:
        return False, f"it has {pages} pages, which is not a resume's shape", pages
    want, have = Counter(_words(pack_text)), Counter(_words(shown))
    if sum(want.values()) < MIN_WORDS:
        # Too little text to compare: the file is a PDF of the right shape, and its identity is the
        # hash, which binds whatever words there are. Agreement is checked whenever there is enough
        # text to check (artefact says whether it was).
        return True, "", pages
    covered = sum(min(n, have[w]) for w, n in want.items())
    if covered / sum(want.values()) < COVERAGE:
        return False, "its text is not the pack's resume", pages
    return True, "", pages


def artefact(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> dict[str, Any] | None:
    """The resume file StudyBuddy serves for one submission, as an identity: its hash, size and page count, and
    whether the file itself checks out against the words it was made from, all computed from the served
    bytes (`documents.build`, the download route's own path). None when the scope holds no such submission."""
    from studybuddy_server import documents
    row = documents._load(engine, sid, submission_id)
    if row is None:
        return None
    try:
        _, data, media = documents.build(engine, sid, submission_id, "pdf")
    except (KeyError, documents.DocumentError):
        return {"ok": False, "why": "StudyBuddy could not build the resume file", "sha256": None, "bytes": 0, "pages": 0}
    ok, why, pages = check_pdf(data, row["content"])
    if media != documents.MEDIA["pdf"]:
        ok, why = False, "what StudyBuddy serves for it is not a PDF"
    return {"ok": ok, "why": why, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "pages": pages,
            "text_checked": len(_words(row["content"])) >= MIN_WORDS}
