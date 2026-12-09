"""A note as HTML that Google Drive converts into a styled Doc.

Drive's `update_file` changes only title and parent, so a Doc's body cannot be
rewritten in place -- a restyle means uploading a NEW document. Uploading
`text/html` is what buys headings, lists, colour and borders; plain text
converts to an undifferentiated wall.

Everything here is constrained by what survives Google's HTML importer, which
is narrower than a browser and was established by uploading probes and looking
at the result:

  - `<pre>` does NOT survive; it arrives as an ordinary paragraph, losing
    every cue that separates a formula from prose
  - a one-cell `<table>` DOES survive, and is the only reliable way to draw a
    box, so every panel here is one
  - inside a cell, `<p>` COLLAPSES -- two lines came back joined with no space
    -- so lines are separated with `<br>`
  - inline `style` on `td` (background, border) and on text survives

The colours match the dashboard deliberately: the board and the document are
one product, and a student reading both should not feel handed off between two
tools. Each panel's accent also encodes what it is -- brass for the takeaway,
blue for the map, green for the self-test -- so the document is skimmable by
colour before a word is read.
"""
from __future__ import annotations

from html import escape

from .notes import note_blocks, parse_quiz, recording_tag

# Shared with the dashboard stylesheet. Light values only: a Doc has no dark
# mode, and Google prints what it is given.
INK = "#191c23"
DIM = "#5f6470"
LINE = "#e0e1e4"
SUNK = "#f7f7f5"
ACCENT = "#2f4b7c"   # structure: headings, the concept map
BRASS = "#9a6b2f"    # the one thing to carry out of the week
CLEAR = "#3a6b52"    # retrieval: the self-test

# Mayer's spatial-contiguity principle wants the diagram beside the prose it
# explains, as a PICTURE. It is now rendered to a PNG and embedded -- verified
# against a real upload, where a data-URI <img> survives Drive's HTML import.
DIAGRAM_NOTE = "How this week's ideas hang together."
# Used only when mermaid-cli is absent. Source text is a diagram only to
# someone willing to read graph syntax, so it is the fallback, not the plan.
DIAGRAM_FALLBACK = ("The concept map for this week. It draws as a diagram on "
                    "the course board; the source is kept here so the "
                    "document is complete on its own.")


def _count(n: int, word: str) -> str:
    """`1 question`, `6 questions`. A label reading "1 questions" is the kind
    of detail that makes generated work look generated."""
    return f"{n} {word}" + ("" if n == 1 else "s")


def panel(body: str, accent: str, tint: str = SUNK, label: str = "",
          mono: bool = False) -> str:
    """One bordered, tinted box: a single-cell table with a thick left rule.

    A left rule rather than a full heavy border -- it marks the block without
    boxing the text in, and it is the one border style Docs renders
    consistently at any page width.
    """
    cell = (f'padding:10pt 12pt;background-color:{tint};'
            f'border:1pt solid {LINE};border-left:4pt solid {accent}')
    head = (f'<p><span style="color:{accent};font-size:9pt;'
            f'font-weight:bold">{escape(label).upper()}</span></p>'
            if label else "")
    inner = (f'<span style="font-family:\'Courier New\',monospace;'
             f'font-size:9pt;color:{INK}">{body}</span>' if mono else body)
    return (f'<table style="border-collapse:collapse;width:100%">'
            f'<tr><td style="{cell}">{head}{inner}</td></tr></table>')


def _boxed(text: str, label: str = "") -> str:
    """A formula or diagram source: monospaced, boxed, lines kept apart."""
    return panel(escape(text).replace("\n", "<br>"), ACCENT, "#f4f6fa",
                 label=label, mono=True)


def _box(size: tuple[int, int]) -> str:
    """width/height attributes that keep the map on one page.

    Width alone was not enough: a tall vertical graph then ran longer than a
    page, so Docs moved it to a fresh sheet and left the previous one mostly
    empty -- which is what made the document look broken.
    """
    from .mermaid import MAX_W, fit

    width, height = fit(size)
    return f'width="{width}" height="{height}"' if height else f'width="{MAX_W}"'


def note_html(note, board_url: str = "", diagram_uri: str = "",
              diagram_size: tuple[int, int] = (0, 0), name: str = "") -> str:
    """One week's note as an HTML document for Drive to convert.

    `diagram_uri` is a rendered data: URI for the concept map. Passed in
    rather than rendered here so this module stays pure and testable, and so
    one browser launch can serve a whole batch.
    """
    out = [
        "<!doctype html><html><head><meta charset=utf-8>",
        f"<title>{escape(name or note.course)} — {escape(note.title)}</title>",
        "</head><body>",
        f'<h1 style="color:{ACCENT}">{escape(note.title)}</h1>',
        # The NAME, not the code. Ari asked three times for real class names
        # rather than codes; the dashboard was fixed and the documents were
        # not, so every Doc still opened with "POL-1101 · week of ...".
        f'<p><span style="color:{DIM}"><i>{escape(name or note.course)} · week of '
        f'{escape(note.week)}</i></span></p>',
    ]
    if note.summary:
        # Where a note came from belongs WITH its takeaway, not in a footer.
        # A note written off Ari's own recording is what was said in the room;
        # one written off a deck is what the professor uploaded. Reading the
        # summary without knowing which is reading it without its warranty.
        tag = recording_tag(note)
        provenance = (f'<br><span style="color:{DIM};font-size:9pt">'
                      f'{escape(tag)}</span>' if tag else "")
        out.append(panel(f'<p>{escape(note.summary)}{provenance}</p>',
                         BRASS, "#faf6f0", label="Takeaway"))
        out.append("<p></p>")
    if note.diagram:
        out.append(f'<h2 style="color:{ACCENT}">Concept map</h2>')
        if diagram_uri:
            # The picture itself, boxed like every other panel so the document
            # reads as one thing. No source text beside it: the whole point is
            # that the reader should not have to parse graph syntax.
            out.append(panel(
                f'<p><img src="{diagram_uri}" alt="Concept map for '
                f'{escape(note.title)}" {_box(diagram_size)}></p>'
                f'<p><span style="color:{DIM}"><i>{escape(DIAGRAM_NOTE)}'
                "</i></span></p>", ACCENT, "#f4f6fa"))
        else:
            out.append(f'<p><span style="color:{DIM}"><i>'
                       f'{escape(DIAGRAM_FALLBACK)}</i></span></p>')
            out.append(_boxed(note.diagram))
            if board_url:
                out.append(f'<p><a href="{escape(board_url)}">'
                           "See it drawn on the course board</a></p>")

    for kind, payload in note_blocks(note.body):
        if kind == "head":
            # Title case: the body SHOUTS its headings, which is a plain-text
            # convention and reads as anger once real heading styles exist.
            out.append(f'<h2 style="color:{ACCENT}">'
                       f"{escape(str(payload).title())}</h2>")
        elif kind == "para":
            out.append(f"<p>{escape(str(payload))}</p>")
        elif kind == "code":
            out.append(_boxed(str(payload)))
        elif kind == "list":
            cells = "".join(f"<li>{escape(i)}</li>" for i in payload)
            out.append(f"<ul>{cells}</ul>")

    quiz = parse_quiz(note.body)
    if quiz:
        out.append(f'<h2 style="color:{CLEAR}">Self-test</h2>')
        questions = "".join(f"<li>{escape(q.question)}</li>" for q in quiz)
        out.append(panel(
            "<p><i>Answer these before scrolling on. Retrieval is the point; "
            f"rereading is not.</i></p><ol>{questions}</ol>",
            CLEAR, "#f2f7f4", label=_count(len(quiz), "question")))
        out.append("<p></p>")
        # The break goes ON THE HEADING, not on a spacer paragraph before it.
        # On a spacer it left "Answers" orphaned at the foot of the previous
        # page with its list overleaf -- verified by looking at the document.
        # The point stands either way: the answers must not be in view while
        # the questions are attempted. A disclosure does this on the board; in
        # a document the only equivalent is distance.
        out.append(f'<h2 style="color:{CLEAR};page-break-before:always">'
                   "Answers</h2>")
        out.append("<ol>" + "".join(
            f"<li>{escape(q.answer) or 'Not written yet.'}</li>"
            for q in quiz) + "</ol>")
    out.append("</body></html>")
    return "".join(out)


def course_html(course: str, name: str, weeks: list, board_url: str = "") -> str:
    """Every lecture of one course in a single printable document.

    Exists to be PRINTED before a final. The per-week documents are the ones
    used during term; this is the accumulation, kept separate rather than
    replacing them -- a 60-page document is the wrong thing to open to check
    one week's takeaway.

    `weeks` is a list of (note, diagram_uri) in lecture order. Order is the
    caller's job: it is the one thing a reader cannot repair.
    """
    heading = escape(name or course)
    return _stitched(f"{heading} — all lectures", heading,
                     f"Every lecture, in order. {len(weeks)} week(s).",
                     weeks, board_url, name)


def week_html(course: str, name: str, week: str, lectures: list,
              board_url: str = "", title: str = "") -> str:
    """One course's lectures of ONE week in a single document.

    Between the chapter Doc and the term Doc: the chapters stay their own
    documents (decision 2026-09-02), and this gathers the week's, in the
    order taught, into the one place the Review tab points at. Rebuilt at
    every sweep, so mid-week it holds the week so far.
    """
    heading = escape(name or course)
    label = escape(title or f"Lectures of the week of {week}")
    return _stitched(f"{heading} — {label[0].lower()}{label[1:]}", label,
                     f"{heading} · week of {escape(week)}. "
                     f"{_count(len(lectures), 'lecture')}, in order.",
                     lectures, board_url, name)


def _stitched(title: str, heading: str, intro: str, lectures: list,
              board_url: str, name: str) -> str:
    """Several lectures as one document: a contents list, then each lecture
    from a new page. Shared by the term and the week documents."""
    out = [
        "<!doctype html><html><head><meta charset=utf-8>",
        f"<title>{title}</title></head><body>",
        f'<h1 style="color:{ACCENT}">{heading}</h1>',
        f'<p><span style="color:{DIM}"><i>{intro}</i></span></p>',
    ]
    if lectures:
        # A contents list, because this document exists to be navigated on
        # paper where there is no search.
        items = "".join(
            f"<li>{escape(note.week)} — {escape(note.title)}</li>"
            for note, *_ in lectures)
        out.append(panel(f"<ol>{items}</ol>", BRASS, "#faf6f0",
                         label="Contents"))

    for index, (note, diagram_uri, diagram_size) in enumerate(lectures):
        # Each lecture starts a page: printed, a lecture that begins halfway
        # down the previous one is hard to navigate and impossible to
        # annotate.
        brk = ";page-break-before:always" if index else ""
        out.append(f'<h1 style="color:{ACCENT}{brk}">{escape(note.title)}</h1>')
        out.append(f'<p><span style="color:{DIM}"><i>week of '
                   f'{escape(note.week)}</i></span></p>')
        # The per-week document minus its own <html> wrapper and title block:
        # one heading per lecture, not two.
        inner = note_html(note, board_url, diagram_uri, diagram_size, name)
        body = inner[inner.index("<body>") + 6:inner.index("</body>")]
        body = body[body.index("</p>") + 4:]      # drop its h1 and subtitle
        out.append(body)
    out.append("</body></html>")
    return "".join(out)


def quiz_html(note, name: str = "") -> str:
    """One week's quiz as its own document, to be answered away from the notes.

    The quiz also stays inside the note -- Ari asked for both -- and they serve
    different moments. Inside the note it is the self-test at the end of a
    read. On its own it is a paper you can sit down with when the notes are
    shut, which is the harder and more useful test.

    Answers are on their own page for the same reason they are in the note:
    a question with its answer in view is a reread, not a test.
    """
    quiz = parse_quiz(note.body)
    out = [
        "<!doctype html><html><head><meta charset=utf-8>",
        f"<title>{escape(name or note.course)} — {escape(note.title)} quiz</title>",
        "</head><body>",
        f'<h1 style="color:{CLEAR}">{escape(note.title)} — quiz</h1>',
        f'<p><span style="color:{DIM}"><i>{escape(name or note.course)} · week of '
        f'{escape(note.week)}</i></span></p>',
    ]
    if not quiz:
        out.append('<p><i>No questions were written for this lecture.</i></p>'
                   "</body></html>")
        return "".join(out)

    questions = "".join(f"<li>{escape(q.question)}</li>" for q in quiz)
    out.append(panel(
        "<p><i>Close the notes before starting. Retrieval is the point; "
        f"rereading is not.</i></p><ol>{questions}</ol>",
        CLEAR, "#f2f7f4", label=_count(len(quiz), "question")))
    out.append(f'<h2 style="color:{CLEAR};page-break-before:always">Answers'
               "</h2>")
    out.append("<ol>" + "".join(
        f"<li>{escape(q.answer) or 'Not written yet.'}</li>" for q in quiz)
        + "</ol>")
    out.append("</body></html>")
    return "".join(out)
