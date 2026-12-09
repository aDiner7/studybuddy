"""Syllabus source location and text extraction -> structured course policy.

Returns validated pydantic models, never raw dicts. Cached on
(file_id, content_hash) -- see models.extraction.

Observed on the live account 2026-08-27, and why this module looks like it does:

  - `syllabus_body` is EMPTY on all 8 courses. Canvas's own syllabus field is
    unused at YU, so the source is always a course file.
  - Only 2 of 8 courses have a syllabus file at all. COM-1310/COM-1320 have
    49/34 lecture PDFs and no syllabus; their `00-course-intro` deck carries the
    grading breakdown instead, so intro decks are weak candidates.
  - The current-term syllabus is a **.docx**, not a PDF. A pypdf-only path
    would have missed the one course that matters.
  - That same file is `locked_for_user` with `url: ""` ("part of an unpublished
    module"). Canvas lists locked files rather than hiding them, and handing one
    to requests raises MissingSchema. Locked files are excluded at selection.
"""
from __future__ import annotations

import html
import io
import re
import threading
import zipfile
from html import unescape
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

# Ranked strongest first. A real syllabus beats an intro deck beats nothing.
STRONG_NAME_HINTS = ("syllab", "greensheet", "course outline", "course info")
# "Sylllabus" and "Sylabus" are syllabi too (student U's ENG-2841, 2026-09-16).
_SYLLABUS_SPELT = re.compile(r"sy+l+ab")
WEAK_NAME_HINTS = ("course-intro", "course intro", "overview", "policies", "grading")
MIN_TEXT_CHARS = 200      # below this a PDF is scanned images, not a text layer
WEEKDAY_ORDER = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


class SyllabusError(RuntimeError):
    """Base for syllabus sourcing failures."""


class LockedFileError(SyllabusError):
    """Canvas listed the file but will not serve it (unpublished module)."""


class UnsupportedFormatError(SyllabusError):
    """Not a format we can read. Legacy binary .DOC is the common case."""


class ScannedPdfError(SyllabusError):
    """PDF has no text layer. OCR would be required; we do not do OCR."""


class GradeComponent(BaseModel):
    name: str
    weight_pct: float = Field(ge=0, le=100)
    drop_lowest: int = 0
    count: int | None = None


class MeetingTime(BaseModel):
    """When a class actually meets.

    Absent from the Canvas API entirely (docs/api-findings.md §6) but present in
    1 of 6 readable syllabi, so it is extracted rather than always asked for.

    `start`/`end` are optional because MAT-1412 states meeting DAYS with no clock
    times. A partial record is kept -- it is still true, and it tells the calendar
    exactly which question to ask -- but it never becomes an event.
    """
    days: list[Literal["MO", "TU", "WE", "TH", "FR", "SA", "SU"]]
    start: str | None = None      # "15:00", 24h local
    end: str | None = None        # "16:15"
    room: str | None = None
    label: str | None = None      # "lecture", "recitation"
    # Explicit class dates when the syllabus lists them. These BEAT `days`:
    # PHY-1021 meets Mondays and Wednesdays, but a weekly rule over its span
    # invents 7 classes across the holiday break that do not exist.
    dates: list[str] = Field(default_factory=list)   # ISO dates
    # A block that meets for part of the term only (Banner gives each block
    # its own range; a mid-term room change is two blocks). Absent for a
    # block that runs the whole term. Clamped to the term by the calendar.
    first_day: str | None = None  # ISO
    last_day: str | None = None   # ISO

    @property
    def is_complete(self) -> bool:
        return bool(self.days and self.start and self.end)


class KeyDate(BaseModel):
    title: str
    kind: str          # midterm|final|exam|project|quiz
    date: str          # ISO 8601, or a raw string when ambiguous
    confidence: float = Field(ge=0, le=1)
    # What the exam covers, as STATED -- by the syllabus, the Canvas exam
    # page, or the professor in a transcript. All three stay None when nothing
    # says; exams.py then assumes "since the previous exam" and says so.
    cumulative: bool | None = None
    covers: str | None = None            # "Chapters 5-7", "lectures to 14 Oct"
    coverage_quote: str | None = None    # the sentence the two above came from


class SyllabusExtract(BaseModel):
    course_name: str
    components: list[GradeComponent]
    # "weighted": components carry percentages. "points": the syllabus adds
    # every point up and divides -- POL-1101's "all your points will be added
    # up" -- so components stay empty and the score is earned over possible.
    grading_scheme: Literal["weighted", "points"] = "weighted"
    key_dates: list[KeyDate]
    meeting_times: list[MeetingTime] = Field(default_factory=list)
    term_start: str | None = None      # ISO date
    term_end: str | None = None
    attendance_policy: str | None = None
    max_absences: int | None = None
    late_policy: str | None = None
    final_exempt_rule: str | None = None
    # Provenance. Extraction is a judgement call, so record who made it.
    source_file: str | None = None
    extracted_by: str | None = None
    notes: str | None = None

    def weights_sum(self) -> float:
        return sum(c.weight_pct for c in self.components)


EXTRACT_DIR = Path(__file__).resolve().parents[3] / "data" / "extracts"


def review_flags(extract: SyllabusExtract) -> list[str]:
    """Problems a human must look at. Empty means the extract is trustworthy.

    Deliberately does NOT repair anything. Silently normalizing weights to 100
    is how a study planner ends up confidently sizing the wrong assignment.
    """
    flags: list[str] = []

    total = extract.weights_sum()
    if abs(total - 100.0) > 1.0:
        flags.append(
            f"component weights sum to {total:g}, not 100 -- a missing or "
            "misread component. Do not rank against this until resolved."
        )
    if not extract.components:
        flags.append("no grade components extracted.")
    for meeting in extract.meeting_times:
        if not meeting.is_complete:
            flags.append(
                f"meeting time {'/'.join(meeting.days)} has no clock times -- "
                "ask rather than guess; a wrong block is worse than no block."
            )
        # A listed date that falls on a day the class does not meet is either a
        # syllabus typo or a genuine one-off. Never silently correct it: report
        # it and keep the date as written.
        from datetime import date as _date

        wanted = {WEEKDAY_ORDER.index(d) for d in meeting.days if d in WEEKDAY_ORDER}
        for iso in meeting.dates:
            try:
                parsed = _date.fromisoformat(iso)
            except ValueError:
                flags.append(f"class date {iso!r} is not a valid ISO date.")
                continue
            if wanted and parsed.weekday() not in wanted:
                flags.append(
                    f"class date {iso} is a {parsed.strftime('%A')}, but this block "
                    f"meets {'/'.join(meeting.days)}. Kept as written -- confirm it."
                )
    return flags


def load_extract(course_code: str) -> SyllabusExtract | None:
    """Validated policy for a course, or None when none has been extracted.

    None is the normal case: 6 of 8 courses have no readable syllabus at all.
    """
    path = EXTRACT_DIR / f"{course_code}.json"
    if not path.exists():
        return None
    return SyllabusExtract.model_validate(json.loads(path.read_text()))


# Extraction of meeting times, dates and policies runs IN-SESSION (Claude Code
# on the Max plan), not through the Anthropic API -- decision 2026-08-27.
# review_flags() is the safety net, and every extract carries source_file +
# extracted_by. To add a course: read its syllabus, write
# data/extracts/<COURSE_CODE>.json, and confirm review_flags() comes back empty.
#
# ONE field is automated since 2026-09-03: the components table, which the
# GPA card needs and which must not wait for a person. See extract/weights.py
# and scripts/extract_weights.py -- messages.parse cached on the text's hash,
# written only into an extract whose components are empty.


class SyllabusNames:
    """Which file names can be a syllabus. Shared by the ranker and by the
    module-item fetch, so a content_details preview is judged by the same rule
    as the file object it would have become."""

    @staticmethod
    def rank(file_object: dict) -> int | None:
        """0 for a strong name, 1 for a weak one, None when it is not a
        syllabus name or it is locked. The download URL is the caller's
        concern: a content_details preview has none yet."""
        if file_object.get("locked_for_user"):
            return None
        name = (file_object.get("display_name") or "").lower()
        if any(h in name for h in STRONG_NAME_HINTS) or _SYLLABUS_SPELT.search(name):
            return 0
        if any(h in name for h in WEAK_NAME_HINTS):
            return 1
        return None

    @staticmethod
    def might_be(file_object: dict) -> bool:
        return SyllabusNames.rank(file_object) is not None


def rank_syllabus_candidates(files: list[dict]) -> list[dict]:
    """Syllabus-like files, best first, with unreadable ones removed.

    Excludes locked files and files with an empty `url` BEFORE returning, so a
    caller can never hand requests a URL that raises MissingSchema. Returns []
    when nothing looks like a syllabus -- that is a normal outcome for 6 of 8
    courses here, not an error.
    """
    scored: list[tuple[int, dict]] = []
    for f in files:
        if not (f.get("url") or "").strip():
            continue
        rank = SyllabusNames.rank(f)
        if rank is None:
            continue
        scored.append((rank, f))
    scored.sort(key=lambda pair: pair[0])
    return [f for _, f in scored]


DOCX_XML_MAX = 5 * 1024 * 1024
# One slide or sheet of a .pptx or .xlsx, inflated, and every one of a file
# together. Generous here, where the worker reads Canvas's own files (a data
# sheet of tens of thousands of rows is real); the child that reads a
# student's upload lowers both (UNTRUSTED_MEMBER, UNTRUSTED_TOTAL).
ZIP_MEMBER_MAX = 50 * 1024 * 1024
ZIP_TOTAL_MAX = 200 * 1024 * 1024


def _member(archive: zipfile.ZipFile, name: str) -> bytes:
    """One member of a .pptx or .xlsx, refused when it inflates past the
    limit: the same zip trick the Word reader guards against."""
    if archive.getinfo(name).file_size > ZIP_MEMBER_MAX:
        raise UnsupportedFormatError(f"{name} inflates past the limit")
    return archive.read(name)


def _within_total(archive: zipfile.ZipFile, names: list[str]) -> None:
    """Sixty slides each under the cap still added up to two gigabytes
    (review, 2026-09-30): the members a reader is about to read, together."""
    if sum(archive.getinfo(n).file_size for n in names) > ZIP_TOTAL_MAX:
        raise UnsupportedFormatError("the file's text inflates past the limit")


def _docx_text(data: bytes) -> str:
    """Paragraph text from a .docx.

    A .docx is a zip; word/document.xml holds the text. Reading the XML
    directly rather than adding python-docx also keeps TABLE cells, which is
    where grading breakdowns usually live.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            # A zip says how large each member inflates to: a few hundred kilobytes can
            # claim gigabytes, and a real document's text is nowhere near this.
            if archive.getinfo("word/document.xml").file_size > DOCX_XML_MAX:
                raise UnsupportedFormatError("not a readable .docx: its text inflates past the limit")
            xml = archive.read("word/document.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise UnsupportedFormatError(f"not a readable .docx: {exc}") from exc

    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    text = unescape(re.sub(r"<[^>]+>", "", xml))
    lines = [ln.strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


# A PDF a student hands the web server (review, 2026-09-30). A 51 KB file
# whose one content stream inflates to 20 MB cost a gigabyte and fifteen
# seconds to parse, on a 512 MB machine with a 5 s health check; capping
# pypdf's streams in place was got around twice (a /Contents array, a form
# drawn a thousand times). So the read happens in a child process that is
# killed when its time is up and cannot grow past its memory limit, and the
# parent takes back text and nothing else. Word, PowerPoint and Excel files
# are zips that inflate the same way, so they are read there too (2026-09-30).
UNTRUSTED_SECONDS = 3.0
UNTRUSTED_PAGES = 300
UNTRUSTED_MEMORY = 256 * 1024 * 1024
UNTRUSTED_TURN = 2.0          # how long a read waits for another upload's child before it is told to try again
UNTRUSTED_MEMBER = 5 * 1024 * 1024
UNTRUSTED_TOTAL = 20 * 1024 * 1024
UNTRUSTED_STREAM_MAX = 2 * 1024 * 1024
UNTRUSTED_CHARS = 2_000_000
# pypdf's own default: in a font with no space glyph, a gap in a line of at least about a tenth of an em is
# read as a space. A caller may ask for more (a resume does: LaTeX kerns inside words by that much).
PDF_SPACE = 200.0

_UNTRUSTED_CHILD = """
import io, os, resource, sys
kind, src = sys.argv[1], sys.argv[2]
memory, cpu, pages, stream, chars, member, total = (int(a) for a in sys.argv[3:10])
space = float(sys.argv[10])
for limit, value in ((resource.RLIMIT_AS, memory), (resource.RLIMIT_CPU, cpu)):
    try:
        resource.setrlimit(limit, (value, value))
    except (ValueError, OSError):
        pass                      # macOS refuses RLIMIT_AS; the parent's timeout still holds
try:
    os.nice(10)                   # the web app's own work comes first
    with open("/proc/self/oom_score_adj", "w") as f:
        f.write("1000")           # out of memory, the kernel takes this child, never the web app
except OSError:
    pass
data = sys.stdin.buffer.read()
if kind == "pdf":
    import pypdf.filters as filters
    from pypdf import PdfReader
    for name in ("ZLIB_MAX_OUTPUT_LENGTH", "LZW_MAX_OUTPUT_LENGTH", "RUN_LENGTH_MAX_OUTPUT_LENGTH",
                 "MAX_ARRAY_BASED_STREAM_OUTPUT_LENGTH"):
        if not hasattr(filters, name):
            sys.exit(4)               # pypdf renamed a limit: fail loudly, not uncapped
        setattr(filters, name, stream)
    reader = PdfReader(io.BytesIO(data))
    if len(reader.pages) > pages:
        sys.exit(3)
    out, size = [], 0
    for page in reader.pages:
        part = page.extract_text(space_width=space) or ""
        out.append(part)
        size += len(part)
        if size > chars:
            break
    text = "\\n".join(out)
else:
    sys.path.insert(0, src)
    from studybuddy.extract import syllabus
    syllabus.ZIP_MEMBER_MAX, syllabus.ZIP_TOTAL_MAX = member, total
    text = {"docx": syllabus._docx_text, "pptx": syllabus._pptx_text, "xlsx": syllabus._xlsx_text}[kind](data)
sys.stdout.buffer.write(text[:chars].encode("utf-8", "replace"))
"""


class BusyError(UnsupportedFormatError):
    """This read never started: `turn` says another upload's file was still
    being read, otherwise its own time had already run out."""

    def __init__(self, message: str, turn: bool = False) -> None:
        super().__init__(message)
        self.turn = turn


# One child at a time in this process. The uploads run on threadpool threads,
# and six children reading at once used 743 MB on a 512 MB machine (review,
# 2026-09-30); one at a time also makes the child's memory limit the ceiling.
_ONE_PDF_CHILD = threading.BoundedSemaphore(1)


def _bounded_text(kind: str, data: bytes, seconds: float, space_width: float = PDF_SPACE) -> str:
    """The text of an untrusted pdf, docx, pptx or xlsx, read in the child."""
    import subprocess
    import sys
    import time

    started = time.monotonic()
    # A short wait for a turn, apart from the read's own budget: a queue of uploads each
    # waiting its whole budget would hold the threads the dashboard shares (review, 2026-09-30).
    if seconds <= 0:
        raise BusyError("unreadable: no time left to read it")
    if not _ONE_PDF_CHILD.acquire(timeout=min(seconds, UNTRUSTED_TURN)):
        raise BusyError("unreadable: another upload is being read", turn=True)
    try:
        left = seconds - (time.monotonic() - started)     # the wait for a turn counts against the budget
        if left <= 0:
            raise BusyError("unreadable: no time left to read it")
        done = subprocess.run(
            # -I: no environment, no user site. The child sees the bytes on stdin and nothing of the server's.
            [sys.executable, "-I", "-c", _UNTRUSTED_CHILD, kind, str(Path(__file__).resolve().parents[2]),
             str(UNTRUSTED_MEMORY), str(int(left) + 2),
             str(UNTRUSTED_PAGES), str(UNTRUSTED_STREAM_MAX), str(UNTRUSTED_CHARS),
             str(UNTRUSTED_MEMBER), str(UNTRUSTED_TOTAL), str(space_width)],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=left, env={})
    except subprocess.TimeoutExpired as exc:           # run() has killed the child
        raise UnsupportedFormatError("unreadable: it takes too long to read") from exc
    finally:
        _ONE_PDF_CHILD.release()
    if done.returncode != 0:
        raise UnsupportedFormatError("unreadable: it could not be read within the limits")
    return done.stdout.decode("utf-8", "replace")


def _pdf_text(data: bytes, untrusted: bool = False, seconds: float = UNTRUSTED_SECONDS,
              space_width: float = PDF_SPACE) -> str:
    from pypdf import PdfReader

    try:
        if untrusted:
            text = _bounded_text("pdf", data, seconds, space_width)
        else:
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join(page.extract_text(space_width=space_width) or "" for page in reader.pages)
    except BusyError:
        raise
    except Exception as exc:                      # pypdf raises a wide variety
        raise UnsupportedFormatError(f"unreadable PDF: {exc}") from exc
    if len(text.strip()) >= MIN_TEXT_CHARS:
        return text
    if untrusted:
        # No OCR in a web request: it is minutes of work on a file nobody vouched for.
        raise ScannedPdfError(f"PDF has {len(text.strip())} chars of text layer; it is scanned.")

    # No usable text layer: the pages are photographs. Fall back to OCR
    # rather than refusing, which is what left two POL-1101 readings
    # permanently unreadable.
    from .ocr import OcrUnavailable, ocr_pdf

    layer = len(text.strip())
    try:
        recognised = ocr_pdf(data)
    except OcrUnavailable as exc:
        raise ScannedPdfError(
            f"PDF has {layer} chars of text layer; it is scanned, and OCR is "
            f"unavailable: {exc}"
        ) from exc
    if len(recognised.strip()) < MIN_TEXT_CHARS:
        raise ScannedPdfError(
            f"PDF has {layer} chars of text layer and OCR recovered only "
            f"{len(recognised.strip())} -- the scan is too poor to read."
        )
    return recognised


def _pptx_text(data: bytes) -> str:
    """Slide text from a .pptx, slide by slide, in order.

    A .pptx is a zip like a .docx -- ppt/slides/slideN.xml each hold one
    slide -- so this needs no new dependency. It was NOT handled at all, and
    since MATERIAL_SUFFIXES downloads .pptx, every lecture deck was fetched
    and then thrown away with a message blaming legacy .doc. ECO-1010 posted
    its chapters as .pptx, so the practice questions were staged and the
    actual lectures were not.

    Slides are numbered slide1, slide2 ... slide10, so they must be sorted
    NUMERICALLY: sorted() puts slide10 before slide2 and quietly scrambles
    the deck.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = [n for n in archive.namelist()
                     if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
            if not names:
                raise UnsupportedFormatError("no slides in the archive")
            names.sort(key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
            _within_total(archive, names)
            parts = []
            for index, name in enumerate(names, start=1):
                xml = _member(archive, name).decode("utf-8", "replace")
                # <a:p> is a paragraph, <a:t> the text inside a run.
                xml = re.sub(r"</a:p>", "\n", xml)
                text = "\n".join(
                    m.group(1) for m in re.finditer(r"<a:t[^>]*>(.*?)</a:t>", xml, re.S))
                text = html.unescape(re.sub(r"<[^>]+>", "", text)).strip()
                if text:
                    parts.append(f"[slide {index}]\n{text}")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise UnsupportedFormatError(f"not a readable .pptx: {exc}") from exc
    if not parts:
        raise UnsupportedFormatError("no text on any slide -- images only")
    return "\n\n".join(parts)


def _xlsx_text(data: bytes) -> str:
    """Cell text from a .xlsx, sheet by sheet, as tab-separated rows.

    A .xlsx is a zip like a .docx. Most cell VALUES live in a shared string
    table and the sheet holds only an index into it, so a sheet read on its
    own comes back as a wall of bare numbers with every label missing.

    Numbers are kept as stored, not as displayed: a worked example whose cell
    reads 0.3 but shows 30% is recorded as 0.3, which is the figure the
    formula uses.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            shared: list[str] = []
            if "xl/sharedStrings.xml" in archive.namelist():
                xml = _member(archive, "xl/sharedStrings.xml").decode("utf-8", "replace")
                # Split, not a lazy regex: four million unclosed <si> made that one quadratic.
                for item in (part.split("</si>", 1)[0] for part in xml.split("<si>")[1:] if "</si>" in part):
                    text = "".join(re.findall(r"<t[^>]*>(.*?)</t>", item, re.S))
                    shared.append(html.unescape(text))
            sheets = sorted(
                (n for n in archive.namelist()
                 if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
            if not sheets:
                raise UnsupportedFormatError("no worksheets in the archive")
            _within_total(archive, sheets)
            parts = []
            for index, name in enumerate(sheets, start=1):
                xml = _member(archive, name).decode("utf-8", "replace")
                rows = []
                for row in re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S):
                    cells = []
                    for cell in re.findall(r"<c\b([^>]*)>(.*?)</c>", row, re.S):
                        attrs, inner = cell
                        value = re.search(r"<v>(.*?)</v>", inner, re.S)
                        if value is None:
                            inline = "".join(re.findall(r"<t[^>]*>(.*?)</t>", inner, re.S))
                            cells.append(html.unescape(inline))
                            continue
                        raw = html.unescape(value.group(1))
                        if 't="s"' in attrs:          # an index into the shared table
                            try:
                                raw = shared[int(raw)]
                            except (ValueError, IndexError):
                                pass
                        cells.append(raw)
                    while cells and not cells[-1].strip():
                        cells.pop()
                    if cells:
                        rows.append("\t".join(cells))
                if rows:
                    parts.append(f"[sheet {index}]\n" + "\n".join(rows))
    except (zipfile.BadZipFile, KeyError) as exc:
        raise UnsupportedFormatError(f"not a readable .xlsx: {exc}") from exc
    if not parts:
        raise UnsupportedFormatError("no cells with content on any sheet")
    return "\n\n".join(parts)


def extract_text(filename: str, data: bytes, untrusted: bool = False, seconds: float = UNTRUSTED_SECONDS,
                 space_width: float = PDF_SPACE) -> str:
    """Plain text from a syllabus or lecture file. Raises rather than junk.
    `untrusted` is a file a student uploaded: a PDF is read in a child
    process that has `seconds` and a memory limit, and is killed past either.
    `space_width` is how wide a gap in a PDF's line must be to read as a space
    (see PDF_SPACE); only a PDF is read with it."""
    if not data:
        raise LockedFileError(f"{filename}: no bytes -- locked or empty.")
    name = filename.lower()
    if untrusted and name.endswith((".docx", ".pptx", ".xlsx")):
        return _bounded_text(name.rsplit(".", 1)[1], data, seconds)
    if name.endswith(".docx"):
        return _docx_text(data)
    if name.endswith(".pptx"):
        return _pptx_text(data)
    if name.endswith(".xlsx"):
        return _xlsx_text(data)
    if name.endswith(".pdf"):
        return _pdf_text(data, untrusted, seconds, space_width)
    raise UnsupportedFormatError(
        f"{filename}: unsupported. .ppt and .doc are the LEGACY binary "
        "formats, not zips -- convert them to .pptx or .docx."
    )


def syllabus_candidates_from_modules(client: Any, course_id: str,
                                     modules: list[dict] | None = None) -> list[dict]:
    """Syllabus-like files reachable through modules when /files is denied.

    PHY-1021 denies `/courses/:id/files` with 403 but publishes the same
    syllabus PDF as a File item in a module. Pass `modules` when the caller
    already fetched them: the night reads each course's modules once. A file
    content_details already describes is fetched only when its name can be a
    syllabus, and a repeated content id is fetched once.
    """
    from ..canvas_client import CanvasError, CanvasPermissionError, ModuleFiles

    if modules is None:
        try:
            modules = client.modules(course_id)
        except (CanvasError, CanvasPermissionError):
            return []

    return rank_syllabus_candidates(ModuleFiles.files(client, modules, SyllabusNames.might_be))


# What a syllabus says about itself. A file whose text carries at least
# SYLLABUS_MARKS of these is a syllabus whatever its name (student U's FIN-2505,
# "FIN 2505_INVESTMENTS_Marsh_Fall 26.docx", 2026-09-16). Slides say
# "exam" and "grading" too, so one or two marks prove nothing.
SYLLABUS_MARKERS = ("syllabus", "office hours", "grading", "course description", "learning outcomes",
                    "learning objectives", "academic integrity", "plagiarism", "attendance",
                    "textbook", "instructor", "exam", "prerequisite", "late work", "late policy")
SYLLABUS_MARKS = 5
SYLLABUS_TEXT_RANGE = (1_500, 60_000)   # shorter is a handout, longer is a reader

# The course's syllabus page (2026-10-04): ECO-1010 links its syllabus from there and nowhere else.
PAGE_SOURCE = "Canvas syllabus page"
PAGE_FILES = 5                          # linked files read at most, named ones first
PAGE_FILE_BYTES = 10 * 1024 * 1024      # one linked file, downloaded at most
_READABLE = (".pdf", ".docx", ".pptx", ".xlsx")


def syllabus_marks(text: str) -> int:
    low = text.lower()
    return sum(1 for m in SYLLABUS_MARKERS if m in low)


def _bounded(client: Any, url: str) -> bytes:
    """A linked file's bytes, refused past PAGE_FILE_BYTES or on any status but 200 (Codex, 2026-10-04)."""
    import requests

    try:
        resp = client.session.get(url, timeout=60, stream=True)
    except requests.RequestException as exc:
        raise LockedFileError(f"not fetched: {type(exc).__name__}") from exc
    try:
        if getattr(resp, "status_code", 200) != 200:
            raise LockedFileError(f"not fetched: HTTP {resp.status_code}")
        data = bytearray()
        try:
            for chunk in resp.iter_content(65536):
                data += chunk
                if len(data) > PAGE_FILE_BYTES:
                    raise UnsupportedFormatError("larger than a syllabus")
        except requests.RequestException as exc:
            raise LockedFileError(f"not fetched: {type(exc).__name__}") from exc
        return bytes(data)
    finally:
        close = getattr(resp, "close", None)
        if close:
            close()


def syllabus_from_page(client: Any, course_id: str) -> tuple[str, dict] | None:
    """The syllabus the course's Canvas syllabus page gives: of the readable files it
    links (named like a syllabus first, at most PAGE_FILES), the one that reads most
    like a syllabus, else the page's own text when it does. A file named like a
    syllabus counts as one; any other file or the page needs SYLLABUS_MARKS marks and
    a syllabus's length, so exam instructions or slides linked there are not taken
    for the course's policy (Codex, 2026-10-04). A download that fails is passed over."""
    from ..canvas_client import CanvasError, CanvasPermissionError

    try:
        body = (client.get(f"/api/v1/courses/{course_id}", **{"include[]": "syllabus_body"}) or {}).get("syllabus_body") or ""
    except (CanvasError, CanvasPermissionError):
        return None
    linked: list[dict] = []
    for fid in dict.fromkeys(re.findall(r"/files/(\d+)", body)):
        try:
            f = client.get(f"/api/v1/files/{fid}")
        except (CanvasError, CanvasPermissionError):
            continue
        name = (f.get("display_name") or "").lower()
        if (f.get("locked_for_user") or not (f.get("url") or "").strip() or not name.endswith(_READABLE)
                or (f.get("size") or 0) > PAGE_FILE_BYTES):
            continue
        linked.append(f)
    # Only a name that says syllabus vouches for a file: a weak hint ("overview", "policies", "grading")
    # names exam sheets too, so those files pass the same test as any other (Codex, 2026-10-04).
    named = [f for f in linked if any(h in (f.get("display_name") or "").lower() for h in STRONG_NAME_HINTS)
             or _SYLLABUS_SPELT.search((f.get("display_name") or "").lower())]
    weak = rank_syllabus_candidates([f for f in linked if f not in named])
    ordered = (named + weak + [f for f in linked if f not in named and f not in weak])[:PAGE_FILES]
    lo, hi = SYLLABUS_TEXT_RANGE
    best = None
    for f in ordered:
        try:
            text = extract_text(f["display_name"], _bounded(client, f["url"]), **_untrusted(client))
        except SyllabusError:
            continue
        marks = syllabus_marks(text)
        if f in named and text.strip():
            key = (2, marks)
        elif marks >= SYLLABUS_MARKS and lo <= len(text) <= hi:
            key = (1, marks)
        else:
            continue
        if best is None or key > best[0]:
            best = (key, text, f)
    if best is not None:
        return best[1], best[2]
    page = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", body)))
    page = "\n".join(ln for ln in (" ".join(l.split()) for l in page.splitlines()) if ln)
    if syllabus_marks(page) >= SYLLABUS_MARKS and lo <= len(page) <= hi:
        return page, {"id": None, "display_name": PAGE_SOURCE, "updated_at": None}
    return None


def _untrusted(client: Any) -> dict:
    """A client whose files came from a student's own browser (the Canvas
    extension, `private`) is read as an upload is: bounded."""
    return {"untrusted": True} if getattr(client, "private", False) else {}


def fetch_syllabus_text(client: Any, course_id: str) -> tuple[str, dict] | None:
    """Best syllabus text for a course, with the file it came from.

    Returns None when the course has no readable candidate -- the common case.
    Tries candidates in rank order so a locked or scanned best-guess falls
    through to the next rather than failing the course outright.

    Sources, in order: the Files tab, then modules, then the course's syllabus
    page. Files is denied outright on some courses (403 on PHY-1021), and on
    others simply has no syllabus while a module does, so the fallback runs
    whenever Files yields no usable candidate -- not only when it errors. The
    page is last: ECO-1010 links its syllabus from there and nowhere else.
    """
    from ..canvas_client import CanvasError, CanvasPermissionError

    try:
        candidates = rank_syllabus_candidates(client.files(course_id))
    except (CanvasError, CanvasPermissionError):
        candidates = []

    if not candidates:
        candidates = syllabus_candidates_from_modules(client, course_id)

    for candidate in candidates:
        try:
            data = client.session.get(candidate["url"], timeout=60).content
            return extract_text(candidate["display_name"], data, **_untrusted(client)), candidate
        except SyllabusError:
            continue
    return syllabus_from_page(client, course_id)
