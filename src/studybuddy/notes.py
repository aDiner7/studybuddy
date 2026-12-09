"""Lecture notes and quizzes.

Written in a Claude Code session from staged slide text (generation is
in-session by decision -- see docs/DECISIONS.md), stored as markdown with a
small frontmatter block, and EMBEDDED in the dashboard rather than linked: a
`file://` link is useless on a phone, which is the whole point of the artifact.

The format is deliberately plain so a note stays readable and editable on its
own, without the tool.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

REQUIRED = ("course", "week", "title")
_Q = re.compile(r"^\s*Q:\s*(.+)$")
_A = re.compile(r"^\s*A:\s*(.*)$")
# The generated quizzes use numbered QUESTIONS / ANSWERS sections, because that
# is what reads well as a Google Doc -- which is where Ari actually sits the
# quiz. Q:/A: was the original hand-written shape and still parses.
_NUMBERED = re.compile(r"^\s*(\d+)[.)]\s*(.+)$")
_SECTION = re.compile(r"^\s*(QUESTIONS|ANSWERS)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Note:
    course: str
    week: str          # ISO date of that week's Monday
    title: str
    kind: str          # "notes" | "quiz"
    body: str
    # RETRACTED 2026-08-30: this used to say the dashboard shows only the
    # summary and links out. It now typesets the whole note inline, because
    # a diagram behind a separate control breaks the spatial-contiguity
    # principle -- text and the image explaining it must be read together.
    summary: str = ""
    notes_url: str = ""
    quiz_url: str = ""
    # The date Canvas says the source deck was posted. `week` is the Monday of
    # that week, which is what the material digest buckets by -- useful for
    # grouping and wrong to show a reader, who wants the day the slides
    # actually appeared. Empty when the date is not known.
    posted: str = ""

    @property
    def diagram(self) -> str:
        """Mermaid source for this week's concept diagram, or "".

        Read from the body rather than stored as frontmatter: a diagram is
        multi-line, and frontmatter here is one value per line.
        """
        found = section_of(self.body, "DIAGRAM")
        return found if valid_mermaid(found) else ""


@dataclass(frozen=True)
class QuizItem:
    question: str
    answer: str        # "" when a question has no answer written yet


def parse_note(text: str) -> Note:
    """Parse a note file. Raises rather than half-parsing.

    A malformed note silently rendering as an empty card is worse than a loud
    failure at build time, when it can still be fixed.
    """
    if not text.startswith("---"):
        raise ValueError("note is missing its frontmatter block")
    _, _, rest = text.partition("---")
    front, sep, body = rest.partition("---")
    if not sep:
        raise ValueError("note frontmatter is not closed")

    fields: dict[str, str] = {}
    for line in front.strip().splitlines():
        key, _, value = line.partition(":")
        if value:
            fields[key.strip().lower()] = value.strip()

    missing = [k for k in REQUIRED if k not in fields]
    if missing:
        raise ValueError(f"note is missing required field(s): {', '.join(missing)}")

    return Note(course=fields["course"], week=fields["week"], title=fields["title"],
                kind=fields.get("kind", "notes"), body=body.strip(),
                summary=fields.get("summary", ""),
                notes_url=fields.get("notes_url", ""),
                quiz_url=fields.get("quiz_url", ""),
                posted=fields.get("posted", ""))


# Mermaid diagram shapes worth accepting. Anything else is almost certainly the
# model free-writing prose into the block, which renders as a red error box in
# the artifact -- worse than no diagram at all.
_DIAGRAM_STARTS = ("graph ", "flowchart ", "mindmap", "sequenceDiagram",
                   "classDiagram", "stateDiagram", "erDiagram", "timeline",
                   "quadrantChart", "journey")


def section_of(body: str, name: str) -> str:
    """The text under a `## NAME` heading, up to the next `## `, or "".

    Notes store NOTES, QUIZ and DIAGRAM as sections of one file so a week is a
    single readable document rather than three files to keep in step.
    """
    marker = f"## {name.upper()}"
    _, sep, rest = body.partition(marker)
    if not sep:
        return ""
    return rest.split("\n## ", 1)[0].strip()


def valid_mermaid(text: str) -> bool:
    """Whether a diagram block is plausibly Mermaid rather than prose.

    Deliberately shallow -- a real parser is not worth carrying -- but it
    catches the failure that matters: prose in the block renders as a red error
    box on the dashboard, which is worse than showing no diagram.
    """
    stripped = (text or "").strip()
    if not stripped.startswith(_DIAGRAM_STARTS):
        return False
    return stripped.count("[") == stripped.count("]") and \
        stripped.count("(") == stripped.count(")")


def parse_quiz(body: str) -> list[QuizItem]:
    """Quiz items from either supported shape.

    `Q:`/`A:` first; numbered QUESTIONS/ANSWERS sections otherwise. Both exist
    for a reason -- the numbered form is what the daily task writes, because it
    is what reads well in the Google Doc.
    """
    # Scoped to the QUIZ section. _parse_numbered walks line by line and
    # stays in ANSWERS until another QUESTIONS/ANSWERS heading appears -- a
    # `## DIAGRAM` heading does not stop it, so the whole diagram was being
    # appended to the final answer. Verified in a real note.
    quiz = section_of(body, "QUIZ") or body
    items = _parse_qa_pairs(quiz)
    return items if items else _parse_numbered(quiz)


def _parse_numbered(body: str) -> list[QuizItem]:
    """A QUESTIONS section then an ANSWERS section, matched on their numbers.

    Matched by NUMBER, not by position: an answer list that skips or reorders
    must not silently attach answers to the wrong questions.
    """
    questions: dict[str, str] = {}
    answers: dict[str, list[str]] = {}
    section, current = None, None

    for line in body.splitlines():
        heading = _SECTION.match(line)
        if heading:
            section = heading.group(1).upper()
            current = None
            continue
        if section is None:
            continue
        numbered = _NUMBERED.match(line)
        if numbered:
            current = numbered.group(1)
            if section == "QUESTIONS":
                questions[current] = numbered.group(2).strip()
            else:
                answers[current] = [numbered.group(2).strip()]
        elif current is not None and section == "ANSWERS" and line.strip():
            answers.setdefault(current, []).append(line.strip())

    return [QuizItem(text, " ".join(answers.get(number, [])).strip())
            for number, text in sorted(questions.items(), key=lambda kv: int(kv[0]))]


def _parse_qa_pairs(body: str) -> list[QuizItem]:
    """`Q:` / `A:` pairs. A question with no answer is KEPT, with an empty
    answer, so an unfinished quiz is visible rather than silently shortened."""
    items: list[QuizItem] = []
    question, answer = None, []
    for line in body.splitlines():
        q = _Q.match(line)
        a = _A.match(line)
        if q:
            if question is not None:
                items.append(QuizItem(question, " ".join(answer).strip()))
            question, answer = q.group(1).strip(), []
        elif a and question is not None:
            answer.append(a.group(1).strip())
        elif question is not None and answer and line.strip():
            answer.append(line.strip())
    if question is not None:
        items.append(QuizItem(question, " ".join(answer).strip()))
    return items


def group_by_course(notes: list[Note]) -> dict[str, list[Note]]:
    """Course code -> its notes, newest week first."""
    grouped: dict[str, list[Note]] = {}
    for note in sorted(notes, key=lambda n: (n.course, n.week), reverse=False):
        grouped.setdefault(note.course, []).append(note)
    for course in grouped:
        grouped[course].sort(key=lambda n: n.week, reverse=True)
    return grouped


# The lecture-note body is written by the LLM in a house style: ALL-CAPS
# section headings, indented formulae, numbered or dashed lists, prose
# paragraphs. Parsing it into blocks lets the dashboard TYPESET the note
# instead of dumping it, which is the whole point of the reader.
_LIST_START = re.compile(r"^(?:[-*]\s+|\d+\.\s+)")


def is_heading(line: str) -> bool:
    """Whether a line is one of the body's ALL-CAPS section headings.

    Requires a letter and no lowercase: "STRENGTHS" is a heading, "O(n)" is
    not (no letters beyond the operator), and a sentence is not. A line that
    merely STARTS a list is never a heading, so "1. WHY" stays a list item.
    """
    text = line.strip()
    if len(text) < 3 or _LIST_START.match(text):
        return False
    return any(c.isalpha() for c in text) and text == text.upper()


_RESTATEMENT = re.compile(r"(?:[A-Z]{3,4}-\d{4} [-\u2013\u2014] )?(?:Week of\b|Source deck)")


def note_blocks(body: str) -> list[tuple[str, object]]:
    """The NOTES section as typed blocks: head, para, code and list.

    Returns (kind, payload) pairs -- payload is a string except for "list",
    which carries the items. The dashboard reader needs the STRUCTURE to give
    each kind its own typography; a single escaped blob cannot be styled.
    """
    text = section_of(body, "NOTES")
    if not text:
        return []
    # The note opens by restating the course, title and source deck -- all of
    # which the card header already shows. It is a RUN of lines, not one, so
    # the whole opening block is dropped when it carries the "Week of" line.
    lines = text.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    opening: list[str] = []
    for line in lines:
        if not line.strip():
            break
        opening.append(line)
    # The reading notes restate it in ONE line with the code up front,
    # "FYWR-1020 - Week of 21 September - ...", so "Week of" is matched
    # after an optional leading code rather than at the start.
    if any(_RESTATEMENT.match(l.strip()) for l in opening):
        lines = lines[len(opening):]

    blocks: list[tuple[str, object]] = []
    para: list[str] = []
    code: list[str] = []
    items: list[str] = []

    def flush() -> None:
        if para:
            blocks.append(("para", " ".join(para).strip()))
            para.clear()
        if code:
            blocks.append(("code", "\n".join(code).rstrip()))
            code.clear()
        if items:
            blocks.append(("list", list(items)))
            items.clear()

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        # Indentation marks a formula or code line, but only outside a list --
        # wrapped list continuations are indented too and must not become code.
        if line.startswith("    ") and not items:
            if para:
                flush()
            code.append(line[4:] if line.startswith("    ") else line)
            continue
        if is_heading(stripped):
            flush()
            blocks.append(("head", stripped))
            continue
        if _LIST_START.match(stripped):
            if para or code:
                flush()
            items.append(_LIST_START.sub("", stripped))
            continue
        if items:
            items[-1] = f"{items[-1]} {stripped}"
            continue
        para.append(stripped)
    flush()
    return blocks


# Which note describes "the last lecture" ------------------------------------
#
# Two things were wrong on the dashboard panel, and both are selection, not
# rendering:
#
#   1. it took the newest note for the course by week, with no upper bound, so
#      on 2 September POL-1101's panel showed the takeaway from the note filed
#      under 16 November. A lecture that has not happened is not what you left
#      off at.
#   2. a week holds more than one note -- POL-1101 has both a syllabus write-up
#      and the lecture Ari recorded himself, filed under the same Monday -- and
#      the winner was whichever sorted last, which is arbitrary.
#
# The recording is Ari's own live capture of the class. When one exists it IS
# the record of what was said, so it wins its week; slides are the fallback.
_SOURCE_LINE = "Source deck:"
_AUDIO = (".m4a", ".mp3", ".wav", ".aiff", ".aif", ".caf", ".mp4", ".mov")
# A transcript as transcribe.py files it: `<date>-<slug>.txt`. Staged slides
# and readings keep their own names, and none of those opens with a date.
_TRANSCRIPT = re.compile(r"^\d{4}-\d{2}-\d{2}-.+\.txt$", re.IGNORECASE)


def sources_of(body: str) -> list[str]:
    """The files a note says it was written from, as add_note.py records them.

    A body line, not frontmatter -- that is where add_note.py puts it, and
    pending_notes.py already reads it from the same place.
    """
    for line in body.splitlines():
        if line.startswith(_SOURCE_LINE):
            return [part.strip()
                    for part in line[len(_SOURCE_LINE):].split("+") if part.strip()]
    return []


def from_recording(note: Note) -> bool:
    """Whether this note was written from a lecture Ari recorded himself.

    Inferred from the source line naming an audio file ("New Recording
    47.m4a (lecture, 31 Aug 15:01)") or the transcript written from one
    ("2026-09-09-new-recording-56.txt" -- what the task names when it
    reads the transcript, as it is told to), because that is the only
    marker the format has. Deliberately not a frontmatter flag: every note
    already on disk would then be unmarked, and the one note this exists to
    surface is already written.
    """
    return any(any(suffix in source.lower() for suffix in _AUDIO)
               or _TRANSCRIPT.match(source.strip())
               for source in sources_of(note.body))


def last_covered(notes: list[Note], course: str, week: str,
                 *, inclusive: bool = True) -> Note | None:
    """The note that best describes this course's most recent lecture.

    `week` is the Monday the cutoff lecture falls in. `inclusive=False` asks
    for strictly earlier weeks, which is what a pre-class brief wants: the
    note for the class you are about to walk into has not happened yet.

    Ranked by lecture_rank(): the lecture's own date first, so the most
    recent class of a week wins rather than its first.
    """
    fits = (lambda w: w <= week) if inclusive else (lambda w: w < week)
    mine = [n for n in notes
            if n.course == course and n.kind != "quiz" and n.summary
            and fits(n.week)]
    if not mine:
        return None
    # The LAST of a stable sort, not max(): max() keeps the first of equal
    # keys and the browser's payload walk keeps the last, so on a tie the
    # two renderers parted. Sorted the same way from the same input order,
    # they now agree even if two files ever rank equal.
    return sorted(mine, key=lecture_rank)[-1]


def lecture_rank(note: Note) -> tuple:
    """Sort key placing the most recent lecture last.

    The lecture's own date leads: the day it was recorded, else the day its
    slides were posted, else the Monday it is filed under. Then a recording
    ahead of slides, then posted and title, which only break real ties so the
    choice is stable across builds. The 2026-09-09 bug: two recordings in one
    week were ranked on (week, recorded, posted, title), and with posted
    empty the title decided -- so the panel quoted 31 Aug over 2 Sep.

    Shared by last_covered() and the dashboard's live payload, which the
    browser walks in this order and takes the last entry that fits.
    """
    when = recorded_on(note) or note.posted or note.week
    # `week` stays in the key so a later week outranks an earlier one when
    # the dates tie (Codex, 2026-09-10).
    return (when, from_recording(note), note.posted, note.week, note.title)



# Saying so on the page ------------------------------------------------------
#
# A note written from Ari's own recording is a different KIND of record from
# one written off a slide deck: it is what was actually said in the room, and
# it exists only because he hit record. Ari asked for that stated in brackets
# wherever the note is read, with the date the lecture was recorded.
#
# The date is dug out of the source line rather than stored, because the note
# that needs it most is already written. add_note.py records the source as
# "New Recording 47.m4a (lecture, 31 Aug 15:01)", so the day is in there in
# prose; a filename carrying an ISO or compact stamp is read too.
_MONTHS = {m.lower(): i for i, m in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
     "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), start=1)}
_ISO_IN = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_COMPACT_IN = re.compile(r"(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)")
_DAY_MONTH = re.compile(r"(?<!\d)(\d{1,2})\s+([A-Za-z]{3,9})", re.IGNORECASE)


def recorded_on(note: Note) -> str:
    """ISO date the lecture was recorded, or "" when it cannot be established.

    "" rather than a guess. The note's own week is the Monday of a week that
    may hold two lectures, so falling back to it would confidently print the
    wrong day -- and a provenance line nobody can trust is worse than none.
    """
    if not from_recording(note):
        return ""
    for source in sources_of(note.body):
        found = _ISO_IN.search(source) or _COMPACT_IN.search(source)
        if found:
            year, month, day = (int(g) for g in found.groups())
        else:
            named = _DAY_MONTH.search(source)
            if not named:
                continue
            month = _MONTHS.get(named.group(2)[:3].lower(), 0)
            if not month:
                continue
            # The year is not in the source line. It comes from the note's own
            # week, which is right to within the few days that separate a
            # lecture from the Monday it is filed under.
            day, year = int(named.group(1)), int(note.week[:4])
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            continue
    return ""


def recording_tag(note: Note) -> str:
    """The bracketed provenance line, or "" for a note off a slide deck.

    Plain text, not markup: it is rendered on the board, in the last-class
    panel, in the live re-render and in the Google Doc, and each of those
    escapes for itself.
    """
    if not from_recording(note):
        return ""
    when = recorded_on(note)
    if not when:
        return "[from a recorded lecture \u2014 voice memo]"
    return (f"[from a recorded lecture \u2014 voice memo, "
            f"{date.fromisoformat(when):%-d %b}]")
