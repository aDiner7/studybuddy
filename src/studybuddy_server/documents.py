"""Downloads (hosted-behavior §9): a submission as Markdown, PDF or Word,
and a LaTeX draft compiled with Tectonic. Built on the first request,
kept in submission_files, served under the student's scope. PDF comes
from PyMuPDF's HTML layout, so the worker image needs no browser or
Cairo; Word from python-docx over the same block structure.

Mermaid fences become pictures through the library's renderer (mermaid-cli
in a headless browser), cached per student by the diagram's source. Where
no renderer is available the fence stays as code: a document without a
picture beats a sweep that dies.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import markdown as md
import nh3
import pymupdf
from sqlalchemy import Engine, text

from studybuddy import mermaid
from studybuddy.latex import LatexError, LatexUnavailable, compile_pdf
from studybuddy.latex import engine as latex_engine
from studybuddy_server import figures, resume_tex
from studybuddy_server.db import student_scope

Renderer = Callable[[str], bytes | None]
"""Mermaid source -> PNG bytes, or None when it cannot be drawn."""

_MERMAID_FENCE = re.compile(r"^```mermaid[ \t]*\n(.*?)^```[ \t]*$", re.M | re.S)
_CLOSER = re.compile(r"^```[ \t]*$", re.M)


def _closed(markdown: str) -> tuple[str, str]:
    """`markdown` cut after its last closing fence line. The fence regex scanned to the end from every opener with
    no closer after it, quadratic: 14 s on 200,000 characters of openers (2026-11-12). Before the cut every opener
    has a closer to stop at, and after it none matches, so the matches are the regex's own, found in one pass."""
    last = None
    for last in _CLOSER.finditer(markdown):
        pass
    return (markdown[:last.end()], markdown[last.end():]) if last else ("", markdown)


def mermaid_sources(markdown: str) -> list[str]:
    """`_MERMAID_FENCE.findall(markdown)` in one pass."""
    return _MERMAID_FENCE.findall(_closed(markdown)[0])


def mermaid_sub(repl, markdown: str) -> str:
    """`_MERMAID_FENCE.sub(repl, markdown)` in one pass."""
    head, tail = _closed(markdown)
    return _MERMAID_FENCE.sub(repl, head) + tail

CSS = """
body{font-family:Helvetica,Arial,sans-serif;font-size:11pt;line-height:1.4;color:#111}
h1{font-size:20pt;margin:0 0 8pt}h2{font-size:15pt;margin:16pt 0 6pt;color:#0040dd}
h3{font-size:12.5pt;margin:12pt 0 4pt}p{margin:0 0 7pt}li{margin:0 0 3pt}
pre,code{font-family:Courier,monospace;font-size:9.5pt}pre{background:#f2f2f7;padding:6pt}
blockquote{border-left:3pt solid #c6c6c8;margin:0;padding-left:8pt;color:#444}
table{border-collapse:collapse}td,th{border:.5pt solid #999;padding:3pt 6pt}
.meta{color:#6c6c70;font-size:9.5pt;margin-bottom:12pt}
.brand{margin:0 0 6pt}
"""
# Study material carries StudyBuddy's mark (Ari, 2026-11-14): notes, quizzes and mock papers stay with the student and
# get shared with classmates. Homework drafts, resumes and letters stay plain: they are handed in or sent, and a
# mark there would tell the reader a tool wrote them.
BRANDED = {"notes", "mock_exam"}


def branded(row: dict) -> bool:
    """Whether a submission's forms carry the mark: it and its item are both study material."""
    return row["kind"] in BRANDED and row.get("item_kind") in BRANDED


# The mark is one picture, the ring and the word drawn together (static/studybuddy-wordmark.png, from the
# apple-touch-icon): it carries no text, so a Doc's exported text holds nothing of it that could be taken for, or
# cut with, the student's words (Codex, train 75).
MARK = (Path(__file__).parent / "static" / "studybuddy-wordmark.png").read_bytes()
MARK_NAME = "studybuddy-mark.png"
MARK_SIZE = (126, 26)                 # points: 26 high as before, at the picture's 615 x 127 (StudyBuddy, 2026-12-09)
_MARKED = re.compile(r"\A[ \t\ufeff\ufffc\u200b]*\r?\n")       # the picture's own line, as a Doc exports it


def unmarked(exported: str) -> str:
    """A marked Doc's exported text without the mark's line at its top. That line holds no word, only the
    picture's placeholder if anything, so a line a student wrote is never taken: a read-back edit is stored without
    the mark, and a download draws one (Codex, 2026-11-14 and train 75)."""
    return _MARKED.sub("", exported, count=1)
MEDIA = {"pdf": "application/pdf",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "md": "text/markdown; charset=utf-8", "tex": "application/x-tex; charset=utf-8",
         "txt": "text/plain; charset=utf-8", "log": "text/plain; charset=utf-8", "zip": "application/zip"}


@dataclass(frozen=True)
class Doc:
    title: str
    body_markdown: str        # the whole document as Markdown, quiz and key appended


class DocumentError(ValueError):
    """Shown to the student: what could not be built and why."""


class Stale(DocumentError):
    """The item has a newer version than the one the edit was made from."""


class DiagramCache:
    """The student's rendered diagrams, by source hash."""

    def __init__(self, engine: Engine, sid: uuid.UUID, render: Renderer | None = None, careers: bool = False) -> None:
        # Resolved at call time, so a test (or a server without a browser)
        # swaps the library's renderer in one place. `careers`: a Careers draft's
        # diagrams, kept only while the account still has Careers access.
        self.engine, self.sid, self.careers = engine, sid, careers
        self.render = render or _drawn_or_held

    def png(self, source: str) -> bytes | None:
        """The picture, drawn once per style. One cached in an older style
        is redrawn under the same hash, and kept if the redraw fails."""
        h = source_hash(source)
        with student_scope(self.engine, self.sid) as c:
            hit = c.execute(text("SELECT png FROM diagram_cache WHERE source_hash = :h"), {"h": h}).scalar()
        if hit and mermaid.current(bytes(hit)):
            return bytes(hit)
        png = mermaid.stamped(self.render(source) or b"")
        if not mermaid.current(png):      # failed, or not a PNG: stored, it would be redrawn forever
            return bytes(hit) if hit else None
        with student_scope(self.engine, self.sid) as c:
            if self.careers:
                # Under the lock a revoke takes to purge these (decision 2026-10-24, Codex pass 4): a render that
                # finishes after access was taken away is drawn for this download and never kept.
                from studybuddy_server import careers as careers_      # careers reaches documents through its neighbours
                careers_.careers_lock(c, self.sid)
                if careers_.GATE and not careers_.granted(c, self.sid):
                    return png
            c.execute(text("INSERT INTO diagram_cache (student_id, source_hash, png) VALUES (:s, :h, :p) "
                           "ON CONFLICT (student_id, source_hash) DO UPDATE SET png = EXCLUDED.png, "
                           "rendered_at = now()"), {"s": self.sid, "h": h, "p": png})
        return png


# A source the renderer could not draw is held for a while (deepsec, 2026-11-21): it was drawn again on every
# download, seconds of headless browser each. A while and not for good, since png_of's None is a hung browser or a
# missing renderer as well as a broken source. Held in this process only, the most recent FAILED_MOST of them. A
# render under way is waited on, not started again (Codex gate pass 1: a burst drew one source once per request),
# and DRAWS_AT_ONCE browsers run at most; a render that finds none free in a render's time is not drawn, nor held.
FAILED_FOR, FAILED_MOST, DRAWS_AT_ONCE = 3600.0, 10_000, 4
_failed: dict[str, float] = {}
_drawing: dict[str, "_Drawing"] = {}
_failed_lock = threading.Lock()
_draws = threading.BoundedSemaphore(DRAWS_AT_ONCE)
_clock = time.monotonic


class _Drawing:
    def __init__(self) -> None:
        self.done, self.png = threading.Event(), None


def _drawn_or_held(source: str) -> bytes | None:
    """mermaid.png_of, or None at once for a source that failed within FAILED_FOR."""
    h = source_hash(source)
    with _failed_lock:
        if _failed.get(h, float("-inf")) > _clock():
            return None
        drawing = _drawing.get(h)
        mine = drawing is None
        if mine:
            drawing = _drawing[h] = _Drawing()
    if not mine:
        # As long as the render takes (Codex gate pass 2): a slot within TIMEOUT, then png_of's own TIMEOUT, and the
        # finally below sets done whatever happens. A shorter wait left a download's fence as code, kept.
        drawing.done.wait()
        return drawing.png
    try:
        if not _draws.acquire(timeout=mermaid.TIMEOUT):
            return None
        try:
            drawing.png = mermaid.png_of(source)
        finally:
            _draws.release()
        if not mermaid.current(mermaid.stamped(drawing.png or b"")):      # the cache's own rule for a failure
            with _failed_lock:
                _failed.pop(h, None)
                if len(_failed) >= FAILED_MOST:
                    _failed.pop(next(iter(_failed)))
                _failed[h] = _clock() + FAILED_FOR
        return drawing.png
    finally:
        with _failed_lock:
            _drawing.pop(h, None)
        drawing.done.set()


def draw_notes(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID,
               render: Renderer | None = None) -> int:
    """Every diagram of one notes submission into the cache, so the reader
    shows it. Only the Docs copy and a download drew them before, and a
    student without Google Docs saw "not drawn yet" for good (alight,
    2026-09-29). The diagrams drawn or already there; 0 for anything else."""
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT kind, content, meta FROM submissions WHERE id = :i"),
                        {"i": submission_id}).first()
    if row is None or row.kind != "notes":
        return 0
    cache = DiagramCache(engine, sid, render)
    # The diagrams a download draws, in its order and no more (deepsec, 2026-11-21; Codex gate pass 1): each is
    # seconds of headless browser, and the drawer and the download draw the same ones.
    doc = compose({**row._mapping, "title": "", "content": row.content or ""})
    return sum(cache.png(src) is not None for src in mermaid_sources(doc.body_markdown)[:figures.MOST])


def draw_later(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> None:
    """draw_notes off the request: a diagram takes seconds in a headless
    browser, and the agent's submit should not wait on it."""
    import logging
    import threading

    def run() -> None:
        try:
            draw_notes(engine, sid, submission_id)
        except Exception:                               # noqa: BLE001 - the reader says "not drawn yet"
            logging.getLogger(__name__).warning("drawing %s failed", submission_id, exc_info=True)
    threading.Thread(target=run, daemon=True).start()


@dataclass
class Pictures:
    """Diagrams found in a document: name -> PNG, and the markdown with each
    fence replaced by an image tag naming it (or left as code)."""
    markdown: str
    images: dict[str, bytes]


def pictures(body_markdown: str, render: Renderer | None) -> Pictures:
    images: dict[str, bytes] = {}
    fences = 0

    def swap(m: re.Match) -> str:
        # At most as many diagrams as a paper's figures (deepsec, 2026-11-21): the rest stay as written.
        nonlocal fences
        fences += 1
        png = render(m.group(1)) if render and fences <= figures.MOST else None
        if not png:
            return m.group(0)
        name = f"diagram{len(images) + 1}.png"
        images[name] = png
        w, h = mermaid.fit(mermaid.png_size(png))
        return f'\n<img src="{name}" alt="diagram" width="{w}" height="{h}">\n'

    drawn = 0

    def figure(source: str) -> str | None:
        # A mock paper's graph (figures.py): drawn here, in milliseconds, so it needs no cache or browser.
        nonlocal drawn
        drawn += 1
        if drawn > figures.MOST:
            return None                       # left as written; submit_mock_exam refuses a paper with more
        png = figures.png_of(source)
        if not png:
            return None
        name = f"diagram{len(images) + 1}.png"
        images[name] = png
        pw, ph = mermaid.png_size(png)
        w, h = mermaid.fit((pw // 2, ph // 2))
        return f'\n<img src="{name}" alt="figure" width="{w}" height="{h}">\n'
    return Pictures(figures.sub(mermaid_sub(swap, body_markdown), figure), images)


def source_hash(source: str) -> str:
    """The key a diagram is cached under: its source, trimmed."""
    return hashlib.sha256(source.strip().encode()).hexdigest()


def quiz_markdown(quiz: list[dict]) -> str:
    """The questions, then the answers, as the Docs and the quiz Doc carry them."""
    if not quiz:
        return ""
    return ("## Quiz\n\n" + "".join(
        f"{i}. {q['question']}\n" + ("".join(f"   - {c}\n" for c in (q.get('choices') or [])))
        for i, q in enumerate(quiz, 1))
        + "\n## Answers\n\n" + "".join(f"{i}. {q['answer']}\n" for i, q in enumerate(quiz, 1)))


def compose(row: dict) -> Doc:
    """The submission as one Markdown document."""
    meta = row.get("meta") or {}
    title = row["title"]
    body = row["content"]
    if row["kind"] == "notes":
        if meta.get("chapter") and not body.lstrip().startswith("#"):
            body = f"# {meta['chapter']}\n\n{body}"
        quiz = meta.get("quiz") or []
        if quiz:
            body += "\n\n" + quiz_markdown(quiz)
    if row["kind"] == "mock_exam" and meta.get("answer_key"):
        body += "\n\n## Answer key\n\n" + meta["answer_key"]
    extra = [m for m in (meta.get("mermaid") or []) if isinstance(m, str) and m.strip()]
    if extra:
        body += "\n\n## Diagrams\n\n" + "\n\n".join(f"```mermaid\n{m.strip()}\n```" for m in extra)
    return Doc(title=title, body_markdown=body)


_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr", "ul", "ol", "li",
         "pre", "code", "blockquote", "strong", "em", "del", "sup", "sub",
         "table", "thead", "tbody", "tr", "th", "td", "a", "img"}
_ATTRS = {"a": {"href", "title"}, "img": {"src", "alt", "title", "width", "height"},
          "code": {"class"}, "ol": {"start"}, "th": {"align"}, "td": {"align"}}


_EXTENSIONS = ["fenced_code", "tables", "sane_lists"]
RENDER_SECONDS = 5.0
_CHILD = ("import sys, markdown; sys.stdout.buffer.write(markdown.markdown(sys.stdin.buffer.read().decode("
          f"'utf-8', 'surrogatepass'), extensions={_EXTENSIONS!r}).encode('utf-8', 'surrogatepass'))")


def _markdown(markdown: str) -> str:
    """Markdown as HTML, in bounded time. Python-Markdown is quadratic in the matches in a block: 200,000 characters
    of "` a " took 207 s and unclosed fences 40 s (2026-11-12), and a 200,000-character note takes 0.1 s. Short
    drafts are no safer: 2,000 backticks took 14 s and 10,000 "[" 8 s (Codex), so every draft is rendered in a child
    process stopped at RENDER_SECONDS, about 50 ms to start. A thread cannot be stopped, signal.alarm works only on
    the main thread, and a fork of a threaded server can deadlock, hence a fresh interpreter. Stopped, the draft is
    shown as written."""
    try:
        done = subprocess.run([sys.executable, "-I", "-c", _CHILD], input=markdown.encode("utf-8", "surrogatepass"),
                              capture_output=True, timeout=RENDER_SECONDS, check=True)
    except subprocess.TimeoutExpired:
        note = "<p><em>This draft is too complex to lay out, so it is shown as written.</em></p>"
        return note + "".join(f"<p>{escape(block).replace(chr(10), '<br>')}</p>"
                              for block in markdown.split("\n\n") if block.strip())
    return done.stdout.decode("utf-8", "surrogatepass")


def to_html(doc: Doc, subtitle: str = "", render: Renderer | None = None,
            inline_images: bool = True, heading: bool = True, brand: bool = False) -> str:
    """The document as HTML. Diagrams are data URIs (Docs, Word) unless
    `inline_images` is off, in which case they are named files for the PDF
    layout's archive. `brand` puts StudyBuddy's mark above the title."""
    pics = pictures(doc.body_markdown, render)
    inner = _markdown(pics.markdown)
    # Markdown passes raw HTML through, and a draft is not only the
    # student's: the mirrored Doc's collaborators and a copied-in assignment
    # description reach it. CSP stops scripts on the edit page, but a <base>
    # or a meta refresh does not need one (security review 2026-09-11).
    # The allow-list is what Markdown itself emits. The diagram data URIs
    # go in below, after the clean, so `data:` need not be a link scheme.
    inner = nh3.clean(inner, tags=_TAGS, attributes=_ATTRS,
                      url_schemes={"http", "https", "mailto"})
    # A mock paper's key starts a page of its own in its Doc, so the questions can be worked without it
    # (Ari, 2026-11-12). Set after the clean, which keeps no style.
    inner = inner.replace("<h2>Answer key</h2>", '<h2 style="page-break-before:always">Answer key</h2>')
    inner = _choices(inner)
    if inline_images:
        # One pass: a replace per picture rescanned the growing page, 15 s for 3,000 diagrams (Codex, 2026-11-12).
        inner = re.sub(r'src="(diagram\d+\.png)"', lambda m: f'src="{mermaid.data_uri(pics.images[m.group(1)])}"'
                       if m.group(1) in pics.images else m.group(0), inner)
    head = f"<h1>{escape(doc.title)}</h1>" if heading and not doc.body_markdown.lstrip().startswith("# ") else ""
    sub = f"<p class=meta>{escape(subtitle)}</p>" if subtitle else ""
    src = mermaid.data_uri(MARK) if inline_images else MARK_NAME
    mark = (f'<p class=brand><img src="{src}" alt="StudyBuddy" width="{MARK_SIZE[0]}" height="{MARK_SIZE[1]}"></p>'
            if brand else "")
    return f"{mark}{head}{sub}{inner}"


_UL = re.compile(r"<ul>(.*?)</ul>", re.S)
_LI = re.compile(r"<li>(.*?)</li>", re.S)
# A choice's letter as agents write it: (a) a) a. (A) A). Not "A." alone: that is how initials are written
# ("A. Smith"), so a list of names never prints as answers (train 78 review). Bold or italic letters count.
_CHOICE = re.compile(r"(?:\*\*|__|\*|_)?(\(([a-hA-H])\)|([a-h])[.)]|([A-H])\))(?:\*\*|__|\*|_)?\s")


def _lettering(text: str) -> tuple[str, str] | None:
    """(letter, style) of a choice's text, plain or as cleaned HTML; None when it opens with no choice letter."""
    m = _CHOICE.match(re.sub(r"\A(?:<(?:strong|em|b|i)>)+", "", text.strip()).replace("</strong>", "", 1)
                      .replace("</em>", "", 1).lstrip())
    if not m:
        return None
    letter = m.group(2) or m.group(3) or m.group(4)
    return letter, ("(x)" if m.group(2) else m.group(1)[-1]) + ("A" if letter.isupper() else "a")


def is_choice_list(items: list[str]) -> bool:
    """The one test both renderers use (train 78 review): two or more items lettered a, b, c… in order, all in the
    same style. Anything else is an ordinary list and keeps its bullets."""
    marks = [_lettering(i) for i in items]
    if len(items) < 2 or None in marks or len({style for _, style in marks}) != 1:
        return False
    return "".join(letter.lower() for letter, _ in marks) == "abcdefgh"[:len(items)]
CHOICE_STYLE = "margin:0 0 3pt 18pt"
CHOICE_LAST_STYLE = "margin:0 0 12pt 18pt"


def _choices(html: str) -> str:
    """A list whose every item is a lettered choice, as an exam prints it: each choice its own indented line, no
    bullet (Ari, 2026-11-16, "the multiple choice format isnt nice"). Inline style, as the Answer key's page break
    is, so the PDF's layout and a Google Doc keep it alike. Any other list stays a list."""
    def swap(m: re.Match) -> str:
        body = m.group(1)
        # A list with blank lines between its items wraps each one in a paragraph of its own.
        items = [re.sub(r"\A<p>(.*)</p>\Z", r"\1", i.strip(), flags=re.S) for i in _LI.findall(body)]
        if "<ul" in body or "<ol" in body or not is_choice_list(items):
            return m.group(0)
        last = len(items) - 1                         # the last choice keeps the next question its own space
        # The class is for StudyBuddy's own pages, whose CSP drops inline style (studybuddy.css); the style for a PDF and a Doc.
        return "".join(f'<p class="choice{" last" if n == last else ""}" '
                       f'style="{CHOICE_LAST_STYLE if n == last else CHOICE_STYLE}">{i.strip()}</p>'
                       for n, i in enumerate(items))
    return _UL.sub(swap, html)


_PIECE = re.compile(r"(<[^>]*>|&#?\w+;)")         # a tag or an entity, never split
_JOINED = re.compile(r"(?<=f)([fijlt])")


def _unjoined(html: str) -> str:
    """`html` with each letter that follows an "f" in a span of its own (2026-10-19). PyMuPDF shapes a run of
    text with the font's ligatures and no CSS turns them off, so "office" was set as "o" + one "ffi" glyph and
    an employer's system read "oﬃce". A span ends the run: each letter is set as itself, and nothing is added
    to the text, as a zero-width character would be."""
    return "".join(piece if i % 2 else _JOINED.sub(r"<span>\1</span>", piece)
                   for i, piece in enumerate(_PIECE.split(html)))


_TAG = re.compile(r"(<[^>]*>)")
_RUN = re.compile(r"(?:[^\s&<]|&#?\w+;){80}")


def _unrun(html: str) -> str:
    """`html` with each long run of text without a space cut into spans of 80 characters. PyMuPDF measures an
    unbroken run again for each place it tries to break it: 200,000 "<" never finished drawing, 20,000 letters
    took 0.4 s and 40,000 1.6 s (Codex, 2026-11-12). A span adds no character, as in `_unjoined`."""
    return "".join(piece if i % 2 else _RUN.sub(r"<span>\g<0></span>", piece)
                   for i, piece in enumerate(_TAG.split(html)))


PAGES = 300
"""Pages laid out in one PDF. A 200,000-character note is about 70; 66,666 one-letter paragraphs made 2,223,
and laying out pages past a thousand slows down page by page (Codex, 2026-11-12)."""


def pdf_bytes(doc: Doc, subtitle: str = "", render: Renderer | None = None, brand: bool = False) -> bytes:
    pics = pictures(doc.body_markdown, render)
    archive = pymupdf.Archive()
    for name, png in pics.images.items():
        archive.add(png, name)
    archive.add(MARK, MARK_NAME)
    html = _unjoined(_unrun(to_html(Doc(doc.title, pics.markdown), subtitle, render=None, inline_images=False,
                                    brand=brand)))
    story = pymupdf.Story(html=html, user_css=CSS, archive=archive)
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    page = pymupdf.paper_rect("letter")
    where = page + (54, 54, -54, -54)
    more, pages = True, 0
    while more and pages < PAGES:
        dev = writer.begin_page(page)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
        pages += 1
    if more:
        dev = writer.begin_page(page)
        end = pymupdf.Story(html=f"<p>The draft runs past {PAGES} pages; the rest is in its Doc.</p>", user_css=CSS)
        end.place(where)
        end.draw(dev)
        writer.end_page()
    writer.close()
    # The layout writes each picture uncompressed: one 37 KB figure made a 2.2 MB PDF (2026-11-12).
    return pymupdf.open(stream=buf.getvalue(), filetype="pdf").tobytes(deflate=True, garbage=3)


def subtitle_for(when) -> str:
    """The line under a draft's title in its PDF and Word forms. It names the
    watermark: since August 2026 Claude and Gemini mark their text invisibly
    (EU AI Act Article 50), so an unrewritten draft can be traced to a model."""
    # One line on a letter page even on 30 September: a wrapped line pushes a
    # one-page tailored resume onto two (tools.py checks the page count).
    return f"StudyBuddy draft, {when:%d %B %Y}. May carry an AI watermark: rewrite it in your own words."


def pages(doc: Doc, subtitle: str = "") -> int:
    """How many pages the PDF form of `doc` is (decision 2026-10-15: a tailored resume is one page, as set)."""
    with pymupdf.open(stream=pdf_bytes(doc, subtitle), filetype="pdf") as pdf:
        return pdf.page_count


_FENCE = re.compile(r"^```(\w*)\s*$")


def docx_bytes(doc: Doc, subtitle: str = "", render: Renderer | None = None, brand: bool = False) -> bytes:
    """Word from the Markdown blocks: headings, paragraphs, lists, code,
    quotes, diagrams as pictures. Inline emphasis is kept as text; a Word
    draft is for editing."""
    from docx import Document
    from docx.shared import Inches, Pt

    pics = pictures(doc.body_markdown, render)
    d = Document()
    d.styles["Normal"].font.size = Pt(11)
    lines = pics.markdown.splitlines()
    if brand:
        top = d.sections[0].header.paragraphs[0]
        top.add_run().add_picture(io.BytesIO(MARK), width=Inches(MARK_SIZE[0] / 72))
    if not doc.body_markdown.lstrip().startswith("# "):
        d.add_heading(doc.title, level=0)
    if subtitle:
        d.add_paragraph(subtitle).runs[0].italic = True
    choice_lines = _choice_lines(lines)
    i, para = 0, []

    def flush():
        if para:
            d.add_paragraph(_inline(" ".join(para)))
            para.clear()
    while i < len(lines):
        ln = lines[i]
        fence = _FENCE.match(ln)
        if fence:
            flush()
            code = []
            i += 1
            while i < len(lines) and not _FENCE.match(lines[i]):
                code.append(lines[i])
                i += 1
            p = d.add_paragraph("\n".join(code))
            p.style = d.styles["Normal"]
            for r in p.runs:
                r.font.name = "Courier New"
                r.font.size = Pt(9.5)
            i += 1
            continue
        if not ln.strip():
            flush()
        elif ln.startswith('<img src="diagram'):
            flush()
            name = ln.split('"')[1]
            w, _ = mermaid.fit(mermaid.png_size(pics.images[name]))
            d.add_picture(io.BytesIO(pics.images[name]), width=Inches(min(6.5, w / 96)))
        elif "|" in ln and i + 1 < len(lines) and _rule(lines[i + 1]):
            # A table as Markdown reads one: a header with a pipe and a |---| rule under it, outer pipes or not. Any
            # other pipe is text, |x| = 5 (Codex, 2026-11-12). Read cell by cell: a regex for the rule backtracked.
            flush()
            rows, block = [_cells(ln)], [ln.strip(), lines[i + 1].strip()]
            i += 2
            while i < len(lines) and lines[i].strip():          # every line to a blank one is a row, pipe or not
                block.append(lines[i].strip())
                rows.append(_cells(lines[i]))
                i += 1
            # A table too big to build (a 10,000-column row over 10,000 rows asked for 100 million cells, Codex
            # 2026-11-12): kept as written.
            if len(rows) * max(len(r) for r in rows) > 5000:
                para.extend(block)
                continue
            t = d.add_table(rows=len(rows), cols=max(len(r) for r in rows))
            t.style = "Table Grid"
            # Row by row: t.cell() rebuilds the table's cell list each call, 13 s for 400 rows (Codex, 2026-11-12).
            for row, cells in zip(t.rows, rows):
                for cell, value in zip(row.cells, cells):
                    cell.text = _inline(value)
            continue
        elif ln.startswith("#"):
            flush()
            level = min(len(ln) - len(ln.lstrip("#")), 4)
            d.add_heading(_inline(ln.lstrip("#").strip()), level=level)
        elif re.match(r"^\s*[-*+]\s+", ln):
            flush()
            item = _inline(re.sub(r"^\s*[-*+]\s+", "", ln))
            if i in choice_lines:                     # a lettered choice: its own indented line, no bullet
                p = d.add_paragraph(item)
                p.paragraph_format.left_indent, p.paragraph_format.space_after = Inches(0.25), Pt(3)
                if choice_lines[i]:
                    p.paragraph_format.space_after = Pt(12)      # the last choice: space before the next question
            else:
                d.add_paragraph(item, style="List Bullet")
        elif re.match(r"^\s*\d+[.)]\s+", ln):
            flush()
            d.add_paragraph(_inline(re.sub(r"^\s*\d+[.)]\s+", "", ln)), style="List Number")
        elif ln.startswith(">"):
            flush()
            d.add_paragraph(_inline(ln.lstrip("> ")), style="Intense Quote")
        else:
            para.append(ln.strip())
        i += 1
    flush()
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


_ITEM = re.compile(r"^\s*[-*+]\s+(.*)$")


def _choice_lines(lines: list[str]) -> dict[int, bool]:
    """The Markdown lines that are choices, each mapped to whether it is its list's last: a run of list items,
    blank lines allowed between them, that is_choice_list accepts, as the HTML side reads the same list."""
    out: dict[int, bool] = {}
    run: list[int] = []

    def close() -> None:
        if is_choice_list([_ITEM.match(lines[k]).group(1) for k in run]):
            out.update({k: k == run[-1] for k in run})
        run.clear()
    for k, ln in enumerate(lines):
        if _ITEM.match(ln):
            run.append(k)
        elif ln.strip():
            close()
    close()
    return out


def _cells(line: str) -> list[str]:
    """A table row's cells, as Markdown reads them, outer pipes optional: \\| is a pipe in its cell, P(A \\| B),
    and \\\\ a backslash, so \\\\| is a backslash and then a column (Codex, 2026-11-12). One pass."""
    cells, cell, k, row = [], [], 0, line.strip()
    # A pipe inside inline code is the code's, `a|b` (Codex, 2026-11-12): each backtick run closes at the next run
    # of its length, found for every run at once from the end, so the row is still read in one pass.
    runs = [(m.start(), m.end()) for m in re.finditer(r"(?<!\\)`+", row)]      # \` is a backtick, not code
    partner, seen = [None] * len(runs), {}
    for r in range(len(runs) - 1, -1, -1):
        n = runs[r][1] - runs[r][0]
        partner[r], seen[n] = seen.get(n), r
    code_end, r = {}, 0
    while r < len(runs):
        if partner[r] is None:
            r += 1
            continue
        code_end[runs[r][0]] = runs[partner[r]][1]
        r = partner[r] + 1
    while k < len(row):
        if k in code_end:
            cell.append(row[k:code_end[k]])
            k = code_end[k]
            continue
        if row[k] == "\\" and row[k + 1:k + 2] in ("\\", "|", "`"):
            cell.append(row[k + 1])
            k += 2
            continue
        if row[k] == "|":
            cells.append("".join(cell))
            cell = []
        else:
            cell.append(row[k])
        k += 1
    cells.append("".join(cell))
    if row.startswith("|"):
        cells = cells[1:]
    if len(cells) > 1 and not cells[-1].strip() and row.endswith("|") and len(row) > 1:
        cells = cells[:-1]                    # the closing pipe ends the row, it opens no cell
    return [c.strip() for c in cells]


def _rule(line: str) -> bool:
    """The |---| line under a table's header: a pipe, and every cell dashes with optional alignment colons."""
    return "|" in line and all(re.fullmatch(r":?-+:?", c) for c in _cells(line))


def _inline(s: str) -> str:
    return re.sub(r"[*_`]{1,2}(.+?)[*_`]{1,2}", r"\1", s)


NO_ENGINE = "no LaTeX engine on this server"


def compile_tex(source: str, timeout: int = 300, files: dict[str, bytes] | None = None) -> tuple[bytes | None, str]:
    """(pdf bytes or None, log). Tectonic in a temp dir with nothing else in
    it but `files`, StudyBuddy's own, in untrusted mode, with a scrubbed environment (Codex pass B)."""
    with tempfile.TemporaryDirectory(prefix="studybuddy-tex-") as tmp:
        for name, data in (files or {}).items():
            (Path(tmp) / name).write_bytes(data)
        tex = Path(tmp) / "draft.tex"
        tex.write_text(source)
        try:
            pdf = compile_pdf(tex, timeout=timeout, confined=True)
        except LatexUnavailable as exc:
            return None, f"{NO_ENGINE}: {exc}"
        except LatexError as exc:
            return None, str(exc)
        return pdf.read_bytes(), "compiled"


# A mock paper in LaTeX (Ari, 2026-11-17: the student sees a typeset paper): the agent hands in the paper and its
# answer key as two whole documents, which StudyBuddy compiles in the sandbox and keeps as one PDF, the key starting on
# the page its bookmark names. A paper from before is Markdown, and reads and downloads as it always did. Every way
# a LaTeX paper is kept (the agent's submit, revise and chat paper, the site's editor) goes through paper_pdf's
# checks and compile, so no version is kept without its PDF and no download compiles anything.
_TEX_START = re.compile(r"\A(?:[ \t]*(?:%[^\n]*)?\r?\n)*[ \t]*\\documentclass")


def is_tex(row: dict) -> bool:
    return row.get("kind") == "mock_exam" and bool(_TEX_START.match(row.get("content") or ""))


# What a paper may load. The sandbox (no network, its job and the warmed cache only) is the boundary: a paper that
# names anything else in a way this reading misses (TeX can spell a load many ways) compiles with what the cache
# holds or fails to compile, and either way reaches nothing outside. This check is there to name the problem to the
# agent before a compile would. Options only for geometry (none of its own files) and the xcolor ones warmed.
MOCK_PACKAGES = ("amsmath", "amssymb", "geometry", "booktabs", "array", "multicol", "siunitx", "xcolor", "tikz",
                 "pgfplots")
MOCK_TIKZ = ("arrows.meta", "calc", "patterns", "positioning", "decorations.pathreplacing", "fillbetween")
MOCK_OPTIONS = {"xcolor": ("table", "dvipsnames", "svgnames", "x11names")}
MOCK_CLASS_OPTIONS = ("10pt", "11pt", "12pt", "addpoints", "answers", "letterpaper", "a4paper")
# A % starts a comment unless a backslash escapes it, and \\% is an escaped backslash then a comment (Codex pass 2).
_TEX_COMMENT = re.compile(r"(?<!\\)((?:\\\\)*)%[^\n]*")
_COMMENT_START = re.compile(r"(?<!\\)(?:\\\\)*%")
_TEX_CLASS = re.compile(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}")
_TEX_LOADS = re.compile(r"\\(usepackage|RequirePackage|usetikzlibrary|usepgfplotslibrary)\s*(?:\[([^\]]*)\])?\s*\{([^}]*)\}")
BEGIN_DOCUMENT = "\\begin{document}"


def check_paper_tex(part: str, tex: str) -> None:
    """Raises DocumentError naming what is wrong with one of a paper's two documents."""
    body = _TEX_COMMENT.sub(r"\1", tex)
    if not _TEX_START.match(tex):
        raise DocumentError(f"The {part} is not a LaTeX document. A mock paper and its answer key are each a whole "
                            "document opening \\documentclass[11pt]{exam}, as the brief's layout says: write them so")
    cls = _TEX_CLASS.search(body)
    if not cls or cls.group(1).strip() != "exam":
        raise DocumentError(f"The {part} is set in the {cls.group(1).strip() if cls else 'unnamed'} class; a mock "
                            "paper is set in exam: \\documentclass[11pt]{exam}")
    options = re.match(r"\\documentclass\s*\[([^\]]*)\]", body[cls.start():])
    odd = [o.strip() for o in (options.group(1).split(",") if options else []) if o.strip() not in MOCK_CLASS_OPTIONS]
    if odd:       # a class option is passed on to the packages too (Codex pass 2)
        raise DocumentError(f"The {part}'s class takes {', '.join(odd)}; it takes only " + ", ".join(MOCK_CLASS_OPTIONS))
    # Only a question is numbered (Codex pass 2): a list inside one is the exam class's parts or an itemize, so a
    # numbered line in the PDF is a question wherever it sits, in one column or two.
    if re.search(r"\\begin\s*\{enumerate\}", body):
        raise DocumentError(f"The {part} numbers a list inside a question. Number nothing but the questions: write a "
                            "question's steps or items as \\begin{parts} (or subparts), or as an itemize")
    if body.count(BEGIN_DOCUMENT) != 1:
        raise DocumentError(f"The {part} must have {BEGIN_DOCUMENT} once, written just so: StudyBuddy sets its mark there")
    bad = []
    for m in _TEX_LOADS.finditer(body):
        kind = "package" if m.group(1) in ("usepackage", "RequirePackage") else "library"
        for name in (n.strip() for n in m.group(3).split(",") if n.strip()):
            if name not in (MOCK_PACKAGES if kind == "package" else MOCK_TIKZ):
                bad.append(name)
            elif kind == "package" and m.group(2) and name != "geometry":
                bad += [f"{name}[{o.strip()}]" for o in m.group(2).split(",")
                        if o.strip() and o.strip() not in MOCK_OPTIONS.get(name, ())]
    if bad:
        raise DocumentError(f"The {part} loads {', '.join(sorted(set(bad)))}, which StudyBuddy's compiler does not carry "
                            "(it works offline). Use only these packages: " + ", ".join(MOCK_PACKAGES) + " (options "
                            "only for geometry, and xcolor's " + ", ".join(MOCK_OPTIONS["xcolor"]) + "); and these "
                            "libraries: " + ", ".join(MOCK_TIKZ))


def merge_paper(paper_pdf: bytes, key_pdf: bytes) -> bytes:
    doc = pymupdf.open(stream=paper_pdf)
    first = doc.page_count + 1
    doc.insert_pdf(pymupdf.open(stream=key_pdf))
    doc.set_toc([[1, "Paper", 1], [1, "Answer key", first]])
    return doc.tobytes(garbage=3, deflate=True)


# StudyBuddy's mark above the title, as on every study PDF it makes (Ari, 2026-11-17: a paper Muse made itself carried
# none). StudyBuddy sets it into each document as it compiles, beside the picture; what is kept is the agent's own LaTeX.
# Whether it landed is read from the PDF, not trusted to the source (Codex pass 1).
# And the question label is StudyBuddy's (Codex passes 2 and 3): whatever label a paper sets in its preamble, each question
# prints as "N.", the line the marking page and the missed-question cards read.
MARKED_HEAD = ("\\usepackage{graphicx}\n\\renewcommand{\\thequestion}{\\arabic{question}}\n"
               "\\renewcommand{\\questionlabel}{\\thequestion.}\n")
MARKED_TOP = f"\n\\noindent\\includegraphics[width={MARK_SIZE[0]}bp]{{{MARK_NAME}}}\\par\\vspace{{6pt}}\n"


def _marked(tex: str, answers: bool = False) -> str:
    """The document with the mark set at its \\begin{document}: the one outside a comment (Codex pass 2). The exam
    class's solutions print in the key and never in the paper, whatever the document asks (train 87 review: a key
    whose answers sat in solution boxes compiled with them hidden)."""
    shown = "\\printanswers\n" if answers else "\\noprintanswers\n"
    for m in re.finditer(re.escape(BEGIN_DOCUMENT), tex):
        if not _COMMENT_START.search(tex[tex.rfind("\n", 0, m.start()) + 1:m.start()]):
            return tex[:m.start()] + MARKED_HEAD + shown + BEGIN_DOCUMENT + MARKED_TOP + tex[m.end():]
    return tex


# Two compiles at a time, whoever asks (Codex pass 2): each is a Tectonic process, and every hand-in, revise and
# site save now runs two.
_COMPILES = threading.BoundedSemaphore(2)
# One request per draft source at a time, its cache read included (whole-train review of train 117, passes 1-2):
# requests for the same broken draft that arrive together wait for the first and read the PDF or failure it kept,
# instead of compiling it again. Each entry is [lock, holders and waiters]; it goes when the count is zero.
_SAME_SOURCE: dict[str, list] = {}
_SAME_SOURCE_GUARD = threading.Lock()


@contextlib.contextmanager
def _one_at_a_time(key: str):
    with _SAME_SOURCE_GUARD:
        entry = _SAME_SOURCE.setdefault(key, [threading.Lock(), 0])
        entry[1] += 1
    try:
        if not entry[0].acquire(timeout=COMPILE_WAIT):
            raise DocumentError("busy: StudyBuddy is compiling other documents right now; try again in a minute")
        try:
            yield
        finally:
            entry[0].release()
    finally:
        with _SAME_SOURCE_GUARD:
            entry[1] -= 1
            if entry[1] == 0:
                del _SAME_SOURCE[key]
COMPILE_WAIT = 90


def resume_pdf(markdown: str, wait: float = COMPILE_WAIT) -> tuple[bytes | None, str]:
    """A resume's Markdown as the one-page LaTeX resume an employer is sent (decision 2026-11-23), and the log:
    None with why when no slot came free in `wait` seconds ("busy"), the compile failed, or there is no engine
    or no sandbox to run one in."""
    if not _COMPILES.acquire(timeout=wait):
        return None, "busy: StudyBuddy is compiling other documents right now"
    try:
        return compile_tex(resume_tex.latex(markdown), timeout=60)
    finally:
        _COMPILES.release()


def compile_paper(paper: str, key: str, timeout: int = 120) -> tuple[bytes | None, str]:
    """(the paper then its key as one PDF, or None, and the log), each compiled as compile_tex does."""
    mark = {MARK_NAME: MARK}
    # A wait with an end (security review, 2026-11-17): a request queued behind full slots is refused, not held.
    if not _COMPILES.acquire(timeout=COMPILE_WAIT):
        return None, "busy: StudyBuddy is compiling other papers right now; send it again in a minute"
    try:
        return _compile_paper(paper, key, timeout, mark)
    finally:
        _COMPILES.release()


def _compile_paper(paper: str, key: str, timeout: int, mark: dict[str, bytes]) -> tuple[bytes | None, str]:
    paper_pdf, log = compile_tex(_marked(paper), timeout=timeout, files=mark)
    if paper_pdf is None:
        return None, f"paper: {log}"
    key_pdf, log = compile_tex(_marked(key, answers=True), timeout=timeout, files=mark)
    if key_pdf is None:
        return None, f"answer key: {log}"
    return merge_paper(paper_pdf, key_pdf), "compiled"


def compile_error(log: str) -> str:
    """The lines of a compile log that say what went wrong, short enough to hand back to the agent."""
    lines = log.splitlines()
    said = [ln for ln in lines[1:] if "error" in ln.lower() or ln.lstrip().startswith("!") or re.match(r"l\.\d+", ln)]
    return "\n".join([lines[0] if lines else "", *said[:8]])[:1500]


def paper_pdf(paper: str, key: str) -> bytes:
    """The paper then its key as one PDF, checked, compiled and marked, or DocumentError with the reason."""
    check_paper_tex("paper", paper)
    check_paper_tex("answer key", key)
    pdf, log = compile_paper(paper, key, timeout=60)
    if pdf is None and log.startswith("busy:"):
        raise DocumentError(log.removeprefix("busy: "))
    if pdf is None:
        raise DocumentError("It did not compile, so nothing was kept:\n" + compile_error(log))
    doc = pymupdf.open(stream=pdf)
    firsts = {t[1]: t[2] - 1 for t in doc.get_toc()}
    for part, page in (("paper", firsts.get("Paper", 0)), ("answer key", firsts.get("Answer key", 0))):
        if not doc[page].get_images():
            raise DocumentError(f"StudyBuddy's mark did not land on the {part}'s first page: keep {BEGIN_DOCUMENT} "
                                "as written and put nothing before the first page's text that moves it")
    # The mark shares its page with the paper's own words (train 87 review: \\maketitle starts a page, leaving the
    # mark alone on one before the title).
    for part, page in (("paper", firsts.get("Paper", 0)), ("answer key", firsts.get("Answer key", 0))):
        if not _words_below_mark(doc[page]):
            raise DocumentError(f"StudyBuddy's mark landed on a page of its own before the {part}: head the first page with "
                                "a centred block, not \\maketitle, so the mark sits above it")
    # The questions as the marking page and the missed-question cards will read them, checked on the PDF itself
    # rather than trusted to the source (Codex passes 2 to 4): every \question numbered 1 to N on the paper, and the
    # key answering each number.
    from studybuddy_server import srs
    asked = len(_QUESTION.findall(_TEX_COMMENT.sub(r"\1", paper)))
    key_page = firsts.get("Answer key", doc.page_count)
    want = set(range(1, asked + 1))
    for part, pages in (("paper", doc[:key_page]), ("answer key", doc[key_page:])):
        got = set(srs.numbered(pages_text(pages)))
        if not asked or not want <= got:
            missing = ", ".join(str(n) for n in sorted(want - got)) or "any"
            raise DocumentError(f"StudyBuddy could not read question {missing} on the {part}'s pages. Write every question "
                                "as \\question in \\begin{questions}, numbered as the exam class numbers them, and "
                                "number the key's answers the same way")
    return pdf


_QUESTION = re.compile(r"\\question(?![A-Za-z])")


def _words_below_mark(page) -> bool:
    """Whether the page has words of its own under StudyBuddy's mark, above its footer: a header line alone is not a
    paper (train 87 review)."""
    bottom = max((i["bbox"][3] for i in page.get_image_info()), default=0.0)
    return any(b[1] >= bottom and b[3] <= page.rect.height * 0.9 and b[4].strip() and not _PAGE_LINE.match(b[4].strip())
               for b in page.get_text("blocks"))


def keep_paper_pdf(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID, pdf: bytes) -> None:
    """A version's paper PDF, kept once: a retry fills one that is missing, never replaces one a student may already
    hold (train 87 review: a paper with \\today compiles to new bytes)."""
    with student_scope(engine, sid) as c:
        _keep_in(c, sid, submission_id, "pdf", pdf, replace=False)


def _tex_paper_pdf(engine: Engine, sid: uuid.UUID, row: dict) -> bytes:
    """The PDF kept with the version. A download never compiles (a paper's compile is seconds of the server's)."""
    cached = _cached(engine, sid, row["id"], "pdf")
    if cached is None:
        raise DocumentError("StudyBuddy has no PDF for this version: hand the paper in again, or save it again here")
    return cached


_PAGE_LINE = re.compile(r"^\s*Page \d+( of \d+)?\s*$")


def pages_text(pages) -> str:
    """Compiled pages as the numbered-question reader reads a paper, a line a time, column by column as PyMuPDF
    reads blocks. Only questions are numbered (check_paper_tex refuses a numbered list), so a numbered line is a
    question wherever it sits. A number alone on its line is joined to the words after it, and the page's own
    footer is dropped."""
    lines = []
    for page in pages:
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                words = "".join(span["text"] for span in line["spans"]).strip()
                if words and not _PAGE_LINE.match(words):
                    lines.append(words)
    out, i = [], 0
    while i < len(lines):
        if re.fullmatch(r"\d+\.", lines[i]) and i + 1 < len(lines):
            out.append(f"{lines[i]} {lines[i + 1]}")
            i += 1
        else:
            out.append(lines[i])
        i += 1
    return "\n".join(out)


def paper_texts(engine: Engine, sid: uuid.UUID, row: dict) -> tuple[str, str]:
    """(paper, answer key) as the student reads them: a Markdown paper's own words, a LaTeX paper's from its PDF."""
    if not is_tex(row):
        return row["content"], (row.get("meta") or {}).get("answer_key") or ""
    doc = pymupdf.open(stream=_tex_paper_pdf(engine, sid, row))
    first = next((t[2] for t in doc.get_toc() if t[1] == "Answer key"), doc.page_count + 1)
    return pages_text(doc[:first - 1]), pages_text(doc[first - 1:])


def _load(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> dict | None:
    with student_scope(engine, sid) as c:
        row = c.execute(text(
            "SELECT s.id, s.kind, s.content, s.meta, s.created_at, w.title, w.kind AS item_kind, "
            "w.brief->>'layout' AS layout FROM submissions s JOIN work_items w ON w.id = s.item_id WHERE s.id = :i"),
            {"i": submission_id}).mappings().first()
    return dict(row) if row else None


def _cached(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID, fmt: str) -> bytes | None:
    with student_scope(engine, sid) as c:
        return c.execute(text(
            "SELECT bytes FROM submission_files WHERE submission_id = :i AND format = :f"),
            {"i": submission_id, "f": fmt}).scalar()


def _keep(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID, fmt: str, data: bytes) -> None:
    with student_scope(engine, sid) as c:
        _keep_in(c, sid, submission_id, fmt, data)


def _keep_in(c, sid: uuid.UUID, submission_id: uuid.UUID, fmt: str, data: bytes, replace: bool = True) -> None:
    """_keep on a transaction already open, so a file is kept with the version it belongs to."""
    c.execute(text(
        "INSERT INTO submission_files (student_id, submission_id, format, bytes) VALUES (:s, :i, :f, :b) "
        + ("ON CONFLICT (submission_id, format) DO UPDATE SET bytes = EXCLUDED.bytes, built_at = now()" if replace
           else "ON CONFLICT (submission_id, format) DO NOTHING")), {"s": sid, "i": submission_id, "f": fmt, "b": data})


def _stem(row: dict) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", row["title"]).strip("-")[:80] or "studybuddy"


def formats_for(kind: str, tex: bool = False) -> list[str]:
    if tex:                       # a LaTeX mock paper: its PDF, and its two .tex files in a zip
        return ["pdf", "tex"]
    return {"tex": ["pdf", "tex"], "source": ["txt"], "project": ["zip"]}.get(kind, ["pdf", "docx", "md"])


# A project (00-inbox/2026-11-03-code-project-homework-spec.md, slice 2): the agent's files, written and tested in
# its own sandbox. StudyBuddy stores them as text and never runs them.
PROJECT_FILES, PROJECT_FILE_CAP, PROJECT_PATH_CAP = 60, 200_000, 200
# ASCII only (Codex, 2026-11-03): a Unicode name has spellings a Mac folds together, Windows device aliases
# (COM¹) and more bytes than characters, and code homework names its files in ASCII.
_PATH_PART = re.compile(r"^[A-Za-z0-9_\-. ]+$")
# Names Windows keeps for devices, whatever follows the first dot: CON.py cannot be unzipped there (Codex, 2026-11-03).
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)", re.I)


def project_path(path: str) -> str:
    """A project file's path as handed in: relative, `/` between its parts, each part a plain name. ValueError says
    why not, since the path becomes a name inside the student's zip."""
    if not isinstance(path, str) or not path or len(path) > PROJECT_PATH_CAP:
        raise ValueError(f"a file's path is 1 to {PROJECT_PATH_CAP} characters")
    if path.startswith("/") or "\\" in path:
        raise ValueError(f"path {path!r}: relative to the project's root, with / between folders")
    parts = path.split("/")
    if any(p in ("", ".", "..") or not _PATH_PART.fullmatch(p) for p in parts):
        raise ValueError(f"path {path!r}: each part a plain ASCII name (letters, digits, - _ . and spaces), no . or ..")
    # What a Mac or Linux keeps and Windows changes as it unzips (Codex, 2026-11-03): main.py. is main.py there.
    if any(p != p.rstrip(". ") or p != p.lstrip(" ") for p in parts):      # .gitignore is fine
        raise ValueError(f"path {path!r}: no part may begin or end with a space or end with a dot")
    if any(_RESERVED.match(p) for p in parts):
        raise ValueError(f"path {path!r}: {parts[-1]} is a name Windows keeps for a device")
    return path


def check_project(files: list[dict]) -> list[dict]:
    """The files, each path checked, no path twice (ignoring case, as a Mac or Windows unzips), text only, within
    the caps. ValueError with the reason."""
    if not files:
        raise ValueError("a project needs at least one file in `files`")
    if len(files) > PROJECT_FILES:
        raise ValueError(f"a project is at most {PROJECT_FILES} files")
    seen: set[str] = set()
    folders: set[str] = set()                        # every folder a path needs, so none is also a file
    for f in files:
        path, body = project_path(f.get("path")), f.get("content")
        if not isinstance(body, str) or len(body) > PROJECT_FILE_CAP:
            raise ValueError(f"{path}: a file's content is text of at most {PROJECT_FILE_CAP} characters")
        if "\x00" in body:
            raise ValueError(f"{path}: text files only; a binary file cannot be handed in")
        key = path.lower()                       # as a Mac or Windows compares names
        if key in seen:
            raise ValueError(f"{path}: the same path twice")
        seen.add(key)
        parts = key.split("/")
        folders.update("/".join(parts[:i]) for i in range(1, len(parts)))
    if clash := seen & folders:
        raise ValueError(f"{sorted(clash)[0]}: a file and a folder of the same name; unzipped, one of them is lost")
    return files


def project_files(content: str) -> list[dict]:
    """A stored project's files, checked again before they are zipped: a row is only as safe as its last check."""
    try:
        files = json.loads(content)["files"]
        if not isinstance(files, list) or not all(isinstance(f, dict) for f in files):
            raise ValueError("not a file list")
        return check_project(files)
    except (ValueError, KeyError, TypeError) as exc:
        raise DocumentError(f"this project's files could not be read: {exc}") from exc


def build(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID, fmt: str
          ) -> tuple[str, bytes, str]:
    """(filename, bytes, media type). Raises DocumentError with the reason,
    or KeyError when the scope has no such submission."""
    row = _load(engine, sid, submission_id)
    if row is None:
        raise KeyError(submission_id)
    tex = is_tex(row)
    if fmt not in formats_for(row["kind"], tex):
        raise DocumentError(f"a {row['kind']} submission has no {fmt} form")
    stem = _stem(row)
    if tex:
        if fmt == "pdf":
            return f"{stem}.pdf", _tex_paper_pdf(engine, sid, row), MEDIA["pdf"]
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(f"{stem}.tex", row["content"])
            z.writestr(f"{stem}-answer-key.tex", (row.get("meta") or {}).get("answer_key") or "")
        return f"{stem}-latex.zip", buf.getvalue(), MEDIA["zip"]
    if row["kind"] == "project":
        # The top folder comes from the title, which can be ".." (an imported draft): checked as any path is.
        try:
            root = project_path(stem)
        except ValueError:
            root = "project"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in project_files(row["content"]):
                z.writestr(f"{root}/{f['path']}", f["content"])
        return f"{root}.zip", buf.getvalue(), MEDIA["zip"]
    if row["kind"] == "source":
        name = (row.get("meta") or {}).get("filename") or f"{stem}.txt"
        return name, row["content"].encode(), MEDIA["txt"]
    if row["kind"] == "tex":
        if fmt == "tex":
            return f"{stem}.tex", row["content"].encode(), MEDIA["tex"]
        source = hashlib.sha256(row["content"].encode()).hexdigest()
        with _one_at_a_time(f"{submission_id}:{source}"):
            with student_scope(engine, sid) as c:        # the PDF and the log in one read (Codex gate pass 1)
                kept = {f: bytes(b) for f, b in c.execute(text(
                    "SELECT format, bytes FROM submission_files WHERE submission_id = :i AND format IN ('pdf', 'log')"),
                    {"i": submission_id})}
            cached = kept.get("pdf")
            if cached is None:
                if _held_tex(kept.get("log") or b"", source):
                    raise DocumentError("the LaTeX draft did not compile; open the log")
                # A slot shared with the papers, refused when full (deepsec, 2026-11-21): a download held none.
                if not _COMPILES.acquire(timeout=COMPILE_WAIT):
                    raise DocumentError("busy: StudyBuddy is compiling other documents right now; try again in a minute")
                try:
                    pdf, log = compile_tex(row["content"], timeout=120)
                finally:
                    _COMPILES.release()
                # A failure is kept against the source's hash (deepsec, 2026-11-21: a failed draft was compiled
                # again on every download), a timeout too, for FAILED_FOR: a compile can fail for the server's sake
                # (Tectonic killed, a package missing), so not for good (Codex gate pass 1). No engine is never the
                # draft's failure.
                held = f"{_FAILED_TEX}{source} until {int(_wall() + FAILED_FOR)}\n"
                _keep(engine, sid, submission_id, "log",
                      (("" if pdf is not None or log.startswith(NO_ENGINE) else held) + log).encode())
                if pdf is None:
                    raise DocumentError("the LaTeX draft did not compile; open the log")
                _keep(engine, sid, submission_id, "pdf", pdf)
                cached = pdf
        return f"{stem}.pdf", cached, MEDIA["pdf"]
    doc = compose(row)
    # A resume written for the LaTeX template (decision 2026-11-23) goes to an employer as it is: no line of
    # StudyBuddy's over it, and its PDF is the LaTeX one. One written to an older brief is set as it always was.
    resume = row.get("item_kind") == "tailored_resume" and row.get("layout") == resume_tex.NAME
    subtitle = "" if resume else subtitle_for(row["created_at"])
    if fmt == "md":
        return f"{stem}.md", doc.body_markdown.encode(), MEDIA["md"]
    cached = _cached(engine, sid, submission_id, fmt)
    # A machine with no engine, which the server is not, has only the older layout to give: a submit there
    # counted its pages in that layout too (train 108, shards 6, 10, 12, 13, 14: the pack's hand-out builds this
    # file). It is kept, so the file a pack names by its hash is the file the student downloads.
    older = resume and fmt == "pdf" and latex_engine() is None
    if cached is None and resume and fmt == "pdf" and not older:
        cached, _ = resume_pdf(row["content"])
        if cached is None:
            # Never the other layout in its place, and nothing kept: the next download compiles it.
            raise DocumentError("StudyBuddy could not set this resume as a PDF just now; try again in a minute, or take "
                                "the Word file")
        _keep(engine, sid, submission_id, fmt, cached)
    if cached is None:
        from studybuddy_server import careers
        render = DiagramCache(engine, sid, careers=row.get("item_kind") in careers.KINDS).png
        # By the item too: a homework item handed in through submit_notes stays plain (Codex, 2026-11-14).
        brand = branded(row)
        cached = (pdf_bytes(doc, subtitle, render, brand) if fmt == "pdf"
                  else docx_bytes(doc, subtitle, render, brand))
        _keep(engine, sid, submission_id, fmt, cached)
    return f"{stem}.{fmt}", cached, MEDIA[fmt]


_LETTER = re.compile(r"^## Cover letter[ \t]*\r?\n(.*?)(?=^#{1,2} |\Z)", re.M | re.S | re.I)


def letter_text(markdown: str) -> str:
    """The `## Cover letter` section of a job's drafted answers, without its heading; empty when there is none."""
    found = _LETTER.search(markdown)
    return found.group(1).strip() if found else ""


def cover_letter(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> tuple[str, bytes, str]:
    """The cover letter in a job's drafted answers, as a PDF of its own for the
    form's upload (plan 2026-10-11, F2): the `## Cover letter` section alone,
    with no line saying StudyBuddy drafted it, since an employer reads this file.
    KeyError when the scope has no such submission or it holds no letter."""
    row = _load(engine, sid, submission_id)
    letter = letter_text(row["content"]) if row and row["item_kind"] == "application_answers" else ""
    if not letter:
        raise KeyError(submission_id)
    return f"{_stem(row)}-cover-letter.pdf", pdf_bytes(Doc("Cover letter", letter)), MEDIA["pdf"]


def latest_for_edit(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> dict | None:
    """The newest version of the item this submission belongs to: an edit
    always starts from the latest, whichever version's link was followed."""
    with student_scope(engine, sid) as c:
        row = c.execute(text(
            "SELECT s2.id, s2.kind, s2.content, s2.meta, s2.version, s2.created_at, w.title, w.kind AS item_kind, "
            "w.brief->>'layout' AS layout, co.code AS course_code, co.name AS course_name "
            "FROM submissions s JOIN work_items w ON w.id = s.item_id LEFT JOIN courses co ON co.id = w.course_id "
            "JOIN submissions s2 ON s2.item_id = s.item_id WHERE s.id = :i "
            "ORDER BY s2.version DESC LIMIT 1"), {"i": submission_id}).mappings().first()
    return dict(row) if row else None


# What the mirror writes onto a version to keep its Doc: carried to the next version so the same Doc is updated,
# but never part of what a version says (Codex, 2026-11-16).
# `doc_text` is the Doc's text as last read: kept, so the read-back still sees a student's edits there before
# the mirror writes a new version over the Doc (Codex pass 2).
_MIRROR_META = {"doc_id", "doc_url", "legacy_doc_url", "quiz_doc_id", "quiz_doc_url", "quiz_mirrored_hash",
                "doc_text", "doc_marked"}
_CARRIED = ("chapter", "quiz", "mermaid", "filename", "answer_key", "from_lecture", "notes_to_student") + \
    tuple(sorted(_MIRROR_META))


# Written by the mirror or the restore mark, never by the version's author; `mirrored_hash` is not carried (a new
# version is mirrored afresh) and is not what a version says either (Codex pass 3).
_NOT_AUTHORED = _MIRROR_META | {"mirrored_hash", "restored_at_version", "pdf_file_id", "pdf_mirrored_hash"}


def _authored(meta: dict) -> dict:
    return {k: v for k, v in meta.items() if k not in _NOT_AUTHORED}


def save_edit(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID, content: str,
              by: str = "edited_on_site", answer_key: str | None = None,
              expect_version: int | None = None) -> uuid.UUID:
    """A new version from the editor, or the newest one's id when it already says this.
    `by` names who made it: the site's editor, or the student's agent revising
    it in the chat; `answer_key` replaces a mock paper's key when given; with
    `expect_version`, the edit was made from that version, and a newer one
    raises Stale rather than being written over (Codex, 2026-11-16).
    Raises KeyError outside the scope, DocumentError on an empty or
    oversized body."""
    row = latest_for_edit(engine, sid, submission_id)
    if row is None:
        raise KeyError(submission_id)
    if row["kind"] == "project":
        raise DocumentError("a project is not edited here: download the zip and edit its files")
    body = content.replace("\r\n", "\n")
    cap = {"notes": 200_000, "mock_exam": 200_000, "source": 200_000}.get(row["kind"], 1_000_000)
    if not body.strip():
        raise DocumentError("nothing to save: the text is empty")
    if len(body) > cap:
        raise DocumentError(f"too long: a {row['kind']} is capped at {cap} characters")
    # A LaTeX paper stays LaTeX, and every version of one is checked and compiled before it is kept, whoever saves
    # it, its PDF kept in the same transaction (Codex pass 1: the site's editor skipped what the agent's tools
    # checked). The key compiled is the one the version will carry; one changed meanwhile is caught under the lock.
    pdf, compiled_key = None, None
    if row["kind"] == "mock_exam" and (is_tex(row) or is_tex({"kind": "mock_exam", "content": body})):
        if not is_tex({"kind": "mock_exam", "content": body}):
            raise DocumentError("this paper is LaTeX, so an edit to it is LaTeX too: a whole document opening "
                                "\\documentclass[11pt]{exam}")
        compiled_key = answer_key if answer_key is not None else (row.get("meta") or {}).get("answer_key") or ""
        pdf = paper_pdf(body, compiled_key)
    # A resume the LaTeX template sets stays one page, whoever saves it (decision 2026-11-23; Codex pass 2: the
    # editor and the agent's revise skipped what the agent's submit checked). Compiled with no connection held.
    # A machine with no engine, which the server is not, counts the pages of the older layout, as a submit does.
    if row.get("item_kind") == "tailored_resume" and row.get("layout") == resume_tex.NAME:
        if latex_engine() is None:
            count = pages(Doc(row["title"], body), subtitle_for(row["created_at"]))
        else:
            set_, _ = resume_pdf(body, wait=5)
            if set_ is None:
                raise DocumentError("StudyBuddy could not set this resume as a PDF just now, so it is not saved: save "
                                    "it again in a minute")
            with pymupdf.open(stream=set_, filetype="pdf") as doc:
                count = doc.page_count
        if count > 1:
            raise DocumentError(f"StudyBuddy sets this resume at {count} pages and a tailored resume is one page: cut "
                                "it and save again")
    with student_scope(engine, sid) as c:
        item = c.execute(text("SELECT item_id FROM submissions WHERE id = :i"), {"i": row["id"]}).scalar_one()
        # One writer at a time per item: the newest version is read, compared and followed under the lock.
        c.execute(text("SELECT 1 FROM work_items WHERE id = :i FOR UPDATE"), {"i": item})
        head = c.execute(text("SELECT id, version, content, meta FROM submissions WHERE item_id = :i "
                              "ORDER BY version DESC LIMIT 1"), {"i": item}).one()
        if expect_version is not None and head.version != expect_version:
            raise Stale(f"it has changed since version {expect_version}: it is at version {head.version} now")
        # What is carried comes from the newest version, read under the lock, never from the read before it: an
        # edit made from an older read would otherwise put back a key a later version changed (Codex pass 2).
        meta = {k: v for k, v in (head.meta or {}).items() if k in _CARRIED}
        meta[by] = True
        if answer_key is not None:
            meta["answer_key"] = answer_key
        if pdf is not None and (meta.get("answer_key") or "") != compiled_key:
            raise Stale("its answer key changed while this was being compiled")
        # Whether it must be LaTeX is decided again from the newest version, under the lock (Codex pass 3): a paper
        # made LaTeX by another save meanwhile is never followed by an uncompiled version.
        if pdf is None and row["kind"] == "mock_exam" and is_tex({"kind": "mock_exam", "content": head.content}):
            raise Stale("it became a LaTeX paper while this was being saved")
        # Only the newest counts as already saying this: earlier words saved again become the newest.
        if head.content == body and _authored(head.meta or {}) == _authored(meta):
            kept = head.id
        else:
            version = head.version + 1
            # The hash is the connector's rule, content plus authored meta. Words an earlier version said share its
            # hash, which the table holds once per item, so going back to them is marked with the version it makes.
            h = _edit_hash(body, _authored(meta))
            if c.execute(text("SELECT 1 FROM submissions WHERE item_id = :i AND content_hash = :h"),
                         {"i": item, "h": h}).first():
                meta["restored_at_version"] = version
                h = _edit_hash(body, {**_authored(meta), "restored_at_version": version})
            kept = c.execute(text(
                "INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                "VALUES (:s, :i, :k, :v, :h, :c, :m) RETURNING id"
            ), {"s": sid, "i": item, "k": row["kind"], "v": version, "h": h, "c": body,
                "m": json.dumps(meta)}).scalar_one()
        if pdf is not None:
            _keep_in(c, sid, kept, "pdf", pdf, replace=False)
    return kept


def _edit_hash(body: str, meta: dict) -> str:
    return hashlib.sha256((body + "\x00" + json.dumps(meta, sort_keys=True, default=str)).encode()).hexdigest()


# The first line of a failed draft's log: the hash of the source that failed and when the hold ends, so a download
# gives the failure back without compiling until the source changes or the hold ends. log_for leaves it out.
_FAILED_TEX = "% StudyBuddy: did not compile, source sha256 "
_wall = time.time


def _held_tex(log: bytes, source: str) -> bool:
    m = re.match(re.escape(_FAILED_TEX) + r"([0-9a-f]{64}) until (\d+)\n", log[:200].decode(errors="replace"))
    return bool(m) and m.group(1) == source and int(m.group(2)) > _wall()


def log_for(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> str | None:
    data = _cached(engine, sid, submission_id, "log")
    if not data:
        return None
    log = data.decode(errors="replace")
    return log.split("\n", 1)[1] if log.startswith(_FAILED_TEX) else log


def attachment(name: str) -> dict[str, str]:
    """The Content-Disposition naming a download (deepsec, 2026-11-21): a name outside Latin-1 made the response
    raise, and a quote broke the header. An ASCII filename= for old browsers, and the exact name as RFC 5987's
    filename*, which every current browser prefers."""
    plain = re.sub(r'[^\x20-\x7e]|["\\]', "_", name) or "download"
    return {"Content-Disposition": f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"}
