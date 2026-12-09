"""A resume in the layout a US software employer expects (decision
2026-11-23, which supersedes StudyBuddy's own layout of 2026-10-01): one page,
the name in small capitals, ruled sections, each role as two rows (what and
when, then where), tight bullets. It follows Jake Gutierrez's resume
template (MIT, after sb2nov/resume), the one most CS students use, rebuilt
on the packages the image already warms.

The student's agent writes the resume in a small Markdown and never in
LaTeX: `latex()` sets those words in the one template below, every
character LaTeX would act on escaped, so a line of a resume is words and
never a command. The template uses Latin Modern from Tectonic's bundle with
ligatures and kerning off: the PDF then carries each letter as itself and
each word unbroken, which is what an employer's system reads (a resume set
with pdfTeX's bitmap fonts read as "Educa tion" and "Certi cate" here on
2026-10-01). Every package and font file named in PREAMBLE must be warmed in
the image, because a confined compile has no network: docker/warm-resume.tex
is a resume set by this module, and a test holds the two together.
"""
from __future__ import annotations

import re
import unicodedata

PREAMBLE = r"""\documentclass[11pt,letterpaper]{article}
\usepackage[margin=0.5in]{geometry}
\usepackage{fontspec}
\usepackage{enumitem}
\setmainfont{lmroman10-regular.otf}[BoldFont=lmroman10-bold.otf,ItalicFont=lmroman10-italic.otf,SmallCapsFont=lmromancaps10-regular.otf,Ligatures={NoCommon},Kerning=Off]
\pagestyle{empty}
\setlength{\parindent}{0pt}
\raggedbottom
\setlist[itemize]{leftmargin=0.4in,itemsep=-1pt,topsep=2pt,parsep=0pt}
\newcommand{\rsection}[1]{\par\vspace{7pt}{\large\scshape #1}\par\vspace{1pt}\hrule\vspace{4pt}}
\newcommand{\rentry}[2]{\par\vspace{3pt}\hspace*{0.15in}#1\hfill\mbox{#2}\par}
\newcommand{\rsub}[2]{\hspace*{0.15in}{\small\itshape #1\hfill\mbox{#2}}\par}
\newcommand{\rline}[1]{\hspace*{0.15in}{\small #1}\par}
\begin{document}
"""
END = "\\end{document}\n"

_SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
            "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_BULLET = re.compile(r"^\s*[-*•]\s+(.*)$")
_BAR = " $|$ "

NAME = "latex"          # what a brief's `layout` says when its resume is written for this template

# What an agent is told of the Markdown `latex()` sets, and of the resume a US software employer expects.
LAYOUT = (
    "Write it in Markdown, never LaTeX: StudyBuddy sets your Markdown as a LaTeX resume in the layout US software "
    "employers expect and makes the PDF. Use only this: `# Name` first; under it one line of contact details "
    "separated by ` | `; `## Section`; a role as `### Title | dates` with `Employer | City, ST` on the next line; a "
    "school as `### School | City, ST` with `Degree | dates` on the next line; a project as `### Name | what it is "
    "built with | dates`; `- ` for a bullet; skills as lines of `**Label:**` and a list (Languages, Frameworks, "
    "Developer Tools, Libraries, or the resume's own labels). No links, tables or "
    "other Markdown. Sections in this order, leaving out any the student has nothing for: Education, Experience, "
    "Projects, Technical Skills. Leave out a place or a date the resume does not give: never guess one.")
STYLE = (
    " No summary, objective, photo or references. A bullet is one line, two at most, and opens with a past-tense "
    "verb for what the student built or did, then its result; never \"Responsible for\", never \"I\". Two to four "
    "bullets a role, the strongest first.")


# What the page can show (Codex, 2026-11-23): one policy, applied before the template sets a word and before the
# fact check reads it, so neither sees a character the other does not. Beyond Latin up to U+017F, these marks; a
# test compiles every kept character in each of the template's fonts and reads it back.
MARKS = frozenset("\u2013\u2014\u2018\u2019\u201c\u201d\u2022\u2026\u20ac")
_NOTHING = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Mn", "Me", "Zl", "Zp"))     # prints as nothing, or ends a line
_FILLERS = "\u115f\u1160\u3164\uffa0"                                          # letters by category, blank on the page
_ABSENT = "\u0138\u0149\u0166\u0167\u017f"                                     # Latin the fonts have no letter for
STAND_IN = "?"


def _kept(words: str, raw: bool = False) -> str:
    """`words` as the page can show them. What prints as nothing (a control, a line break, a zero-width or
    combining mark left after composing, a filler) is dropped, so it joins its neighbours for the eye and for
    the fact check alike; a space of any width is a space; a character the fonts have no letter for is a
    visible STAND_IN, never a silent gap. `raw` keeps such a character as itself, for naming what the page
    does not show."""
    out = []
    for ch in unicodedata.normalize("NFC", words):
        if ch == "\t" or " " <= ch <= "~":
            out.append(ch)
        elif ch in _FILLERS or unicodedata.category(ch) in _NOTHING:
            continue
        elif unicodedata.category(ch) == "Zs":
            out.append(" ")
        else:
            out.append(ch if raw or ("\xa1" <= ch <= "\u017f" and ch not in _ABSENT) or ch in MARKS else STAND_IN)
    return "".join(out)


def escape(words: str) -> str:
    """`words` as LaTeX sets them: themselves, whatever they are."""
    return "".join(_SPECIAL.get(ch, ch) for ch in _kept(words))


def _inline(words: str) -> str:
    """Escaped words, with `**bold**` as bold and nothing else as anything."""
    out, at = [], 0
    for m in _BOLD.finditer(words):
        out.append(escape(words[at:m.start()]) + r"\textbf{" + escape(m.group(1)) + "}")
        at = m.end()
    return "".join(out) + escape(words[at:])


def printed(words: str, raw: bool = False) -> str:
    """A row's words as the PDF prints them: `_inline`'s reading, without the LaTeX. Bold is its words, joined
    to what stands beside them; everything else is itself, a link's brackets and address included. The fact
    check reads this and nothing else (Codex, 2026-11-23), so it cannot be shown one thing and the page another."""
    return _BOLD.sub(lambda m: m.group(1), _kept(words, raw))


def _sides(words: str) -> tuple[str, str]:
    """A row's left and right: what follows its last ` | ` is set against the right margin."""
    left, bar, right = words.rpartition("|")
    return (left.strip(), right.strip()) if bar else (words.strip(), "")


def rows(markdown: str, raw: bool = False) -> list[tuple]:
    """The resume as the template sets it, a row a time, for a resume written as:

        # Name
        contact | contact (one or more lines, under the name)
        ## Section
        ### Title | when                  (a project: ### Name | what it is built with | when)
        Employer | where                  (the line under a ###: the role's second row)
        - a bullet
        any other line, as a line of text

    ("name" | "contact" | "section" | "bullet" | "line", words) and ("entry" | "sub", left, right). The one
    reading of the Markdown: `latex()` sets these rows and the fact check reads them, so what stands on a role's
    row in the PDF is what was checked as that row (Codex, 2026-11-23). A line is what "\n" ends, less what
    the template drops."""
    out: list[tuple] = []
    heading, entry = False, False                    # under the name; right under a ### row
    for line_ in markdown.replace("\r", "").split("\n"):
        kept = _kept(line_, raw)
        line = kept.strip()
        bullet = _BULLET.match(kept)
        if not line:
            continue
        under, entry = entry, False
        if line.startswith("### "):
            out.append(("entry", *_sides(line[4:])))
            heading, entry = False, True
        elif line.startswith("## "):
            out.append(("section", line[3:].strip()))
            heading = False
        elif line.startswith("# ") and not out:
            out.append(("name", line[2:].strip()))
            heading = True
        elif heading:
            out.append(("contact", line))
        elif bullet:
            out.append(("bullet", bullet.group(1).strip()))
        elif under:
            out.append(("sub", *_sides(line)))
        else:
            out.append(("line", line))
    return out


def latex(markdown: str) -> str:
    """The whole document for a resume written as `rows` reads it."""
    out: list[str] = []
    listing, heading = False, False                  # in an itemize; under the name

    def close() -> None:
        nonlocal listing, heading
        if listing:
            out.append(r"\end{itemize}")
            listing = False
        if heading:
            out.append(r"\end{center}")
            heading = False

    for kind, *said in rows(markdown):
        if kind == "entry":
            close()
            name, bar, built = said[0].partition("|")
            # A project names what it is built with beside its name: the name bold, the rest as it is.
            left = r"\textbf{" + _inline(name.strip()) + "}" + (_BAR + r"\textit{" + _inline(built.strip()) + "}" if bar else "")
            out.append(rf"\rentry{{{left}}}{{{_inline(said[1])}}}")
        elif kind == "section":
            close()
            out.append(rf"\rsection{{{_inline(said[0])}}}")
        elif kind == "name":
            out.append(r"\begin{center}{\Huge\scshape " + _inline(said[0]) + "}")
            heading = True
        elif kind == "contact":
            out.append(r"\\[2pt]" + "\n" + r"{\small " + _BAR.join(_inline(part.strip()) for part in said[0].split("|")) + "}")
        elif kind == "bullet":
            if not listing:
                out.append(r"\begin{itemize}\small")
                listing = True
            # "\item [x]" would make x the bullet's own mark: the braces keep a bracket a bracket.
            out.append((r"\item{} " if said[0].startswith("[") else r"\item ") + _inline(said[0]))
        elif kind == "sub":
            out.append(rf"\rsub{{{_inline(said[0])}}}{{{_inline(said[1])}}}")
        else:
            close()
            out.append(rf"\rline{{{_inline(said[0])}}}")
    close()
    return PREAMBLE + "\n".join(out) + "\n" + END
