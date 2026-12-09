"""Exam figures (Ari, 2026-11-12): a mock paper's graphs, drawn by StudyBuddy.

A mock exam read as notes: its supply-and-demand, cost and monopoly
questions were described in words, where the real paper hands the student a
graph. The agent now describes each graph as JSON in a ```figure fence
beside the question that uses it, and StudyBuddy draws it, the same way every
time: lines, shaded areas, points with guide lines, labels, on axes with
ticks or a grid. Nothing of the agent's runs; its numbers are placed and
its words escaped.

Drawn as SVG and rasterised by PyMuPDF, which the server already has. MuPDF
ignores stroke-dasharray, so a dashed line is drawn as its dashes.
"""
from __future__ import annotations

import json
import math
import re
from html.parser import HTMLParser
from xml.sax.saxutils import escape

import pymupdf
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

# LaTeX as the student would see it: any backslash command (a path or code is inline code, as the brief says),
# $$, a ^{ _{ group, or $…$ maths. Never a lone `$`: a paper is full of prices.
# A list of commands kept missing one (\sin, \cos: Codex, 2026-11-12), so any letters after a backslash count.
# $…$ read as Markdown maths tools read it (Pandoc's rule): a $ opens with no space after it and closes with no
# space before it and no digit after it, on one line, so $x$ and $2x$ are maths and $10 to $12 never pairs.
_DOLLAR_MATHS = r"\$(?=[^\s$])[^$\n]{1,80}?(?<=[^\s$])\$(?!\d)"
_LATEX = re.compile(r"\\[A-Za-z]+|\$\$|[\^_]\{|" + _DOLLAR_MATHS)
# A figure's labels are drawn as written, never through Markdown, so any backslash in one shows.
_DRAWN = re.compile(r"\\.|\$\$|[\^_]\{|" + _DOLLAR_MATHS)

Pair = tuple[float, float]
_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)


class Tick(BaseModel):
    model_config = _STRICT
    at: float
    label: str = Field(max_length=24)


class Axis(BaseModel):
    model_config = _STRICT
    label: str = Field(default="", max_length=30)
    min: float = 0
    max: float
    grid: float | None = Field(default=None, gt=0)
    ticks: list[Tick] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _span(self) -> Axis:
        # Bounds that keep every coordinate and grid step finite and exact enough to draw (Codex, 2026-11-12):
        # 1e16 lost a 0.1 step to rounding and 1e308 overflowed. Rescale the units for anything beyond.
        if max(abs(self.min), abs(self.max)) > 1e9:
            raise ValueError("min and max must lie within ±1e9: rescale the units")
        if self.max - self.min < 1e-9:
            raise ValueError(f"max ({self.max:g}) must be above min ({self.min:g}) by at least 1e-9")
        if self.grid and (self.max - self.min) / self.grid > 40:
            raise ValueError("grid is too fine: at most 40 steps across an axis")
        return self


class Line(BaseModel):
    model_config = _STRICT
    points: list[Pair] = Field(min_length=2, max_length=400)
    label: str = Field(default="", max_length=30)
    dashed: bool = False


class Area(BaseModel):
    model_config = _STRICT
    points: list[Pair] = Field(min_length=3, max_length=400)
    shade: str = Field(default="light", pattern="^(light|dark)$")


class Point(BaseModel):
    model_config = _STRICT
    at: Pair
    label: str = Field(default="", max_length=24)
    guides: bool = False


class Label(BaseModel):
    model_config = _STRICT
    at: Pair
    text: str = Field(max_length=40)
    bold: bool = False


class Figure(BaseModel):
    model_config = _STRICT
    caption: str = Field(default="", max_length=60)
    x: Axis
    y: Axis
    lines: list[Line] = Field(default_factory=list, max_length=12)
    areas: list[Area] = Field(default_factory=list, max_length=12)
    points: list[Point] = Field(default_factory=list, max_length=20)
    labels: list[Label] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def _inside(self) -> Figure:
        # A little slack for a label set just past a curve's end; nothing drawn far off the axes.
        sx, sy = (self.x.max - self.x.min) * 0.05, (self.y.max - self.y.min) * 0.05
        pairs = ([p for ln in self.lines for p in ln.points] + [p for a in self.areas for p in a.points]
                 + [p.at for p in self.points] + [lb.at for lb in self.labels])
        for px, py in pairs:
            if not (self.x.min - sx <= px <= self.x.max + sx and self.y.min - sy <= py <= self.y.max + sy):
                raise ValueError(f"point ({px:g}, {py:g}) is outside the axes "
                                 f"(x {self.x.min:g} to {self.x.max:g}, y {self.y.min:g} to {self.y.max:g})")
        return self


def parse(source: str) -> Figure:
    """The fence's JSON as a Figure. ValueError with a reason the agent can act on."""
    try:
        return Figure.model_validate(json.loads(source))
    except RecursionError as exc:
        raise ValueError("nested too deeply") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"not JSON ({exc.msg}, line {exc.lineno})") from exc
    except ValidationError as exc:
        err = exc.errors()[0]
        err["msg"] = err["msg"].removeprefix("Value error, ")
        where = ".".join(str(p) for p in err["loc"])
        raise ValueError(f"{where}: {err['msg']}" if where else err["msg"]) from exc


def _lines(markdown: str) -> list[str]:
    """The text's lines with their ends, split where Markdown splits them: at a newline, after CRLF and CR are
    made newlines. Python's splitlines also splits at U+2028 and a vertical tab (Codex, 2026-11-12)."""
    parts = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return [p + "\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def _fence(line: str) -> tuple[str, int, str] | None:
    """(character, run length, info string) when the line opens or closes a fenced block, as Markdown reads it:
    up to three spaces, three or more backticks or tildes, then the info string (no backtick after backticks).
    Read by hand: a regex for it backtracked cubically on a line of spaces (Codex, 2026-11-12)."""
    rest = line.lstrip(" ")
    if len(line) - len(rest) > 3 or rest[:1] not in ("`", "~"):
        return None
    run = len(rest) - len(rest.lstrip(rest[0]))
    info = rest[run:].strip(" \t")
    if run < 3 or (rest[0] == "`" and "`" in info):
        return None
    return rest[0], run, info


def _blocks(markdown: str) -> list[tuple[int, int | None, str]]:
    """(opening line, closing line or None, info string) of every fenced block, as Markdown pairs them, in one
    pass (Codex, 2026-11-12: a regex rescanned the paper from every unclosed opener, and a figure's closing
    fence was read as a code block's opener). A block closes on a line of its own character, at least as long
    as its opener, and nothing else; inside a block nothing opens, so a figure quoted in code stays code. A
    block never closed runs to the end, as in Markdown."""
    found, lines = [], [ln.rstrip("\n") for ln in _lines(markdown)]
    i = 0
    while i < len(lines):
        opened = _fence(lines[i])
        if opened:
            char, run, info = opened
            j = next((k for k in range(i + 1, len(lines))
                      if (c := _fence(lines[k])) and c[0] == char and c[1] >= run and not c[2]), None)
            found.append((i, j, info))
            if j is None:
                break
            i = j
        i += 1
    return found


def _fenced(markdown: str):
    """(first line, last line, body) of each closed ```figure block."""
    lines = _lines(markdown)
    for i, j, info in _blocks(markdown):
        if info == "figure" and j is not None:
            yield i, j, "".join(lines[i + 1:j])


def sub(markdown: str, swap) -> str:
    """The text with each figure fence replaced by `swap(its JSON)`; `swap` returning None keeps the fence."""
    lines = _lines(markdown)
    out, last = [], 0
    for i, j, body in _fenced(markdown):
        new = swap(body)
        if new is None:
            continue
        out += lines[last:i] + [new + ("\n" if lines[j].endswith("\n") else "")]
        last = j + 1
    return "".join(out + lines[last:])


MOST = 40
"""Figures drawn in one document. Each takes about 18 ms, and 2,400 in a draft held a request 43 s (Codex,
2026-11-12); a paper has a few."""


def problems(markdown: str) -> list[str]:
    """One line per figure fence that cannot be drawn, numbered as they appear."""
    found = []
    for n, (_, _, body) in enumerate(_fenced(markdown), 1):
        if n > MOST:
            return found + [f"figure {n}: a paper draws at most {MOST} figures"]
        try:
            parse(body)
        except ValueError as exc:
            found.append(f"figure {n}: {exc}")
    return found


def mention(source: str) -> str:
    """A figure fence as one line naming it, where the figure itself cannot be shown."""
    try:
        caption = parse(source).caption
    except ValueError:
        caption = ""
    return f"({caption or 'The figure'} is on the paper.)"


def latex(markdown: str) -> str | None:
    """The first piece of LaTeX the student would see in the Doc or the PDF, or None. Read from the paper as
    StudyBuddy renders it, its
    code left out, and from each figure's labels as drawn. Seven passes of Codex review (2026-11-12) found
    Markdown rules a hand-made reader got wrong and markup that split a command, so the rendered page is read
    the way a browser shows it: text joined as printed, comments and code skipped."""
    for _, _, body in _fenced(markdown):
        try:
            fig = parse(body)
        except ValueError:
            continue                          # problems() refuses it by name
        drawn = [fig.caption, fig.x.label, fig.y.label, *(t.label for t in fig.x.ticks + fig.y.ticks),
                 *(ln.label for ln in fig.lines), *(p.label for p in fig.points), *(lb.text for lb in fig.labels)]
        if m := _DRAWN.search("\n".join(drawn)):
            return m.group(0)
    # The page exactly as the Doc and the PDF get it, sanitised: Markdown's own HTML kept a <div> that nh3 strips,
    # so "$<div></div>$" printed $$ unseen (Codex, 2026-11-12).
    from studybuddy_server import documents
    shown = _Shown()
    shown.feed(documents.to_html(documents.Doc("", sub(markdown, lambda body: "")), heading=False))
    shown.close()
    m = _LATEX.search("".join(shown.text))
    return m.group(0) if m else None


class _Shown(HTMLParser):
    """The text a reader sees: outside <code> and <pre>, without comments, entities decoded, inline markup
    joined with nothing between (**\\al**pha prints \\alpha), a block ended by a line break. One pass."""

    _BLOCKS = {"p", "li", "td", "th", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "br", "hr", "blockquote", "div"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text: list[str] = []
        self.code = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in ("code", "pre"):
            self.code += 1
        elif tag in self._BLOCKS:
            self.text.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("code", "pre") and self.code:
            self.code -= 1
        elif tag in self._BLOCKS:
            self.text.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.code:
            self.text.append(data)


# The canvas, in SVG pixels; rasterised at twice this.
W, H = 480, 380
LEFT, RIGHT, TOP, BOTTOM = 70, 74, 24, 58
MARGIN = 4                                     # no text nearer the canvas edge than this
INK, GRID, LIGHT, DARK = "#111111", "#d0d0d0", "#d9d9d9", "#a6a6a6"
FONT = "font-family='Times New Roman,Times,serif'"


def _width(s: str, size: float, bold: bool = False) -> float:
    """How wide the text is drawn, in canvas pixels: MuPDF's own Times, the font the figure is drawn in."""
    return pymupdf.Font("tibo" if bold else "tiro").text_length(s, fontsize=size)


def _text(x: float, y: float, s: str, size: int = 13, anchor: str = "start", bold: bool = False) -> str:
    """Text, kept whole inside the canvas wherever it was asked for (Codex, 2026-11-12: tick, point, free and
    top-edge labels and wide captions ran off it). Too wide, it is set smaller, down to 7, then shortened with an
    ellipsis; then it is moved in from any edge it would cross."""
    room = W - 2 * MARGIN
    while size > 7 and _width(s, size, bold) > room:
        size -= 1
    while len(s) > 1 and _width(s, size, bold) > room:
        s = s[:-2] + "…"
    w = _width(s, size, bold)
    left = x - {"start": 0, "middle": w / 2, "end": w}[anchor]
    left = min(max(left, MARGIN), W - MARGIN - w)
    x = left + {"start": 0, "middle": w / 2, "end": w}[anchor]
    y = min(max(y, MARGIN + size * 0.8), H - MARGIN - size * 0.25)       # baseline: ascent above, descent below
    weight = " font-weight='bold'" if bold else ""
    return (f"<text x='{x:.1f}' y='{y:.1f}' font-size='{size}' text-anchor='{anchor}' {FONT}{weight} "
            f"fill='{INK}'>{escape(s)}</text>")


def _dashes(pts: list[tuple[float, float]], on: float = 6, off: float = 4, width: float = 1.0,
            colour: str = INK) -> str:
    """A dashed polyline as its dashes: MuPDF draws stroke-dasharray solid."""
    out = []
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        length = math.hypot(x2 - x1, y2 - y1)
        t = 0.0
        while t < length:
            a, b = t / length, min(t + on, length) / length
            out.append(f"<line x1='{x1 + (x2 - x1) * a:.1f}' y1='{y1 + (y2 - y1) * a:.1f}' "
                       f"x2='{x1 + (x2 - x1) * b:.1f}' y2='{y1 + (y2 - y1) * b:.1f}' "
                       f"stroke='{colour}' stroke-width='{width}'/>")
            t += on + off
    return "".join(out)


def svg(fig: Figure) -> str:
    x0, x1, y0, y1 = fig.x.min, fig.x.max, fig.y.min, fig.y.max
    pw, ph = W - LEFT - RIGHT, H - TOP - BOTTOM

    def at(px: float, py: float) -> tuple[float, float]:
        return LEFT + (px - x0) / (x1 - x0) * pw, TOP + ph - (py - y0) / (y1 - y0) * ph

    def poly(pts) -> str:
        return " ".join(f"{a:.1f},{b:.1f}" for a, b in (at(*p) for p in pts))

    out = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}'>",
           f"<rect width='{W}' height='{H}' fill='white'/>"]
    bx, by = at(x0, y0)
    # Grid and its numbers, under everything.
    for axis, horizontal in ((fig.x, True), (fig.y, False)):
        if not axis.grid:
            continue
        for step in range(int((axis.max - axis.min) / axis.grid + 1e-6) + 1):     # at most 41, by the model
            v = axis.min + step * axis.grid
            if horizontal:
                gx, _ = at(v, y0)
                out.append(f"<line x1='{gx:.1f}' y1='{TOP}' x2='{gx:.1f}' y2='{by:.1f}' stroke='{GRID}' stroke-width='0.7'/>")
                out.append(_text(gx, by + 16, f"{v:g}", 10, "middle"))
            else:
                _, gy = at(x0, v)
                out.append(f"<line x1='{bx:.1f}' y1='{gy:.1f}' x2='{LEFT + pw}' y2='{gy:.1f}' stroke='{GRID}' stroke-width='0.7'/>")
                out.append(_text(bx - 6, gy + 4, f"{v:g}", 10, "end"))
    for area in fig.areas:
        out.append(f"<polygon points='{poly(area.points)}' fill='{LIGHT if area.shade == 'light' else DARK}'/>")
    # Axes, with arrowheads.
    out.append(f"<line x1='{bx:.1f}' y1='{by:.1f}' x2='{LEFT + pw + 10}' y2='{by:.1f}' stroke='{INK}' stroke-width='1.4'/>")
    out.append(f"<line x1='{bx:.1f}' y1='{by:.1f}' x2='{bx:.1f}' y2='{TOP - 10}' stroke='{INK}' stroke-width='1.4'/>")
    out.append(f"<polygon points='{LEFT + pw + 16},{by:.1f} {LEFT + pw + 6},{by - 4:.1f} {LEFT + pw + 6},{by + 4:.1f}' fill='{INK}'/>")
    out.append(f"<polygon points='{bx:.1f},{TOP - 16} {bx - 4:.1f},{TOP - 6} {bx + 4:.1f},{TOP - 6}' fill='{INK}'/>")
    out.append(_text(LEFT + pw + 16, by + 34, fig.x.label, 13, "end"))
    out.append(_text(bx + 10, TOP - 8, fig.y.label, 13))     # right of the arrow: a long label has the width
    for t in fig.x.ticks:
        tx, _ = at(t.at, y0)
        out.append(f"<line x1='{tx:.1f}' y1='{by:.1f}' x2='{tx:.1f}' y2='{by + 5:.1f}' stroke='{INK}'/>")
        out.append(_text(tx, by + 19, t.label, 12, "middle"))
    for t in fig.y.ticks:
        _, ty = at(x0, t.at)
        out.append(f"<line x1='{bx - 5:.1f}' y1='{ty:.1f}' x2='{bx:.1f}' y2='{ty:.1f}' stroke='{INK}'/>")
        out.append(_text(bx - 8, ty + 4, t.label, 12, "end"))
    for p in fig.points:
        if p.guides:
            px, py = at(*p.at)
            out.append(_dashes([(bx, py), (px, py), (px, by)], 4, 3, 0.8))
    for line in fig.lines:
        pts = [at(*p) for p in line.points]
        if line.dashed:
            out.append(_dashes(pts, width=1.6))
        else:
            out.append(f"<polyline points='{poly(line.points)}' fill='none' stroke='{INK}' stroke-width='2'/>")
        if line.label:
            (ex, ey), (px, py) = pts[-1], pts[-2]
            dy = 14 if ey >= py else -6          # a line ending downward is labelled below its end
            bold = len(line.label) <= 3
            # Right of the end, unless it would run off the canvas: then left of it (Codex, 2026-11-12).
            if ex + 4 + _width(line.label, 13, bold) > W - 4:
                out.append(_text(ex - 6, ey + dy, line.label, 13, "end", bold))
            else:
                out.append(_text(ex + 4, ey + dy, line.label, 13, bold=bold))
    for p in fig.points:
        px, py = at(*p.at)
        out.append(f"<circle cx='{px:.1f}' cy='{py:.1f}' r='3.6' fill='{INK}'/>")
        if p.label:
            out.append(_text(px + 6, py - 6, p.label, 13, bold=True))
    for lb in fig.labels:
        lx, ly = at(*lb.at)
        out.append(_text(lx, ly + 4, lb.text, 13, "middle", lb.bold))
    if fig.caption:
        # Set smaller until it fits the canvas: a 60-character caption ran off both edges at 13 (Codex, 2026-11-12).
        size = 13
        while size > 8 and _width(fig.caption, size, True) > W - 12:
            size -= 1
        out.append(_text(W / 2, H - 6, fig.caption, size, "middle", bold=True))
    out.append("</svg>")
    return "".join(out)


def png_of(source: str) -> bytes | None:
    """The figure as a PNG at twice its size, or None when it cannot be drawn."""
    try:
        fig = parse(source)
    except ValueError:
        return None
    page = pymupdf.open(stream=svg(fig).encode(), filetype="svg")[0]
    return page.get_pixmap(dpi=144).tobytes("png")
