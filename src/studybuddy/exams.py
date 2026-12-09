"""Mock exams: which notes and transcripts an exam draws on, and the brief
that a session writes the three papers from.

Coverage is a FACT, never a guess. A syllabus extract's key date may say what
an exam covers and whether it is cumulative; when it does not, the window is
the conservative one -- everything since the previous exam -- and the brief
says in its first lines that this is an assumption. A final assumed cumulative
doubles the study hours; a final assumed not cumulative drops half the paper.
Neither is the tool's call to make silently.

The three papers themselves are written in-session (see docs/DECISIONS.md,
"Lecture material: detection automated, generation in-session"). This module
decides the inputs and records them, so a lecture recorded after the papers
were written is noticed: the source set is fingerprinted, and a changed
fingerprint re-stages the exam.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .notes import Note, from_recording

# Days before the exam to stage it. One week, by Ari's call (decision
# 2026-09-04): the papers are for the final run-up, and a week out the
# lectures the exam draws on have mostly been given. Previously fourteen,
# to match the study planner's furthest session.
LEAD_DAYS = 7

# The hosted product's papers in two rounds (decision 2026-09-29): each
# level and how many days before the exam it is staged. Round one, two weeks
# out, is easy, moderate and hard; round two is staggered so the last papers
# are written from the last lectures. LEAD_DAYS and LEVELS stay the local
# build's single round.
PAPERS = (("easy", 14), ("moderate", 14), ("hard", 14),
          ("advanced-moderate", 7), ("advanced-hard", 5), ("advanced-hard-2", 2))
MOCK_LEAD_DAYS = max(days for _, days in PAPERS)

# Which key-date kinds are exams at all. A project deadline has no paper.
EXAM_KINDS = ("exam", "midterm", "final", "quiz")

# Three papers, starting at moderate. Recall-only questions are what the
# weekly quizzes already ask; the third paper goes past the real exam.
LEVELS = ("moderate", "hard", "extra-hard")

# Singular "Ch 2" / "Chapter 14" / "Ch. 3" in a note title names its chapter.
# Plural "Chapters 1-2" is a practice set spanning several and names none --
# the same rule add_note.py applies to source filenames.
_CHAPTER = re.compile(r"\bCh(?:apter)?(?!s)\.?\s*(\d+)\b", re.IGNORECASE)
# `2026-11-09-...` at the front of a transcript filename.
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_RANGE = re.compile(r"(\d+)\s*(?:-|–|—|to|through)\s*(\d+)")
_THROUGH = re.compile(
    r"\b(?:through|up to(?: and including)?|until)\s+ch(?:apter)?\.?\s*(\d+)",
    re.IGNORECASE)
_NUMBER = re.compile(r"\d+")


@dataclass(frozen=True)
class Exam:
    course: str
    title: str
    on: date
    kind: str
    cumulative: bool | None = None      # None: the syllabus did not say
    covers: str | None = None           # "Chapters 5-7", as stated
    coverage_quote: str | None = None   # the sentence it was read from


@dataclass(frozen=True)
class Sources:
    notes: list[Note]
    transcripts: list[Path]


def slug(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")


def exam_key(exam: Exam) -> str:
    """`ECO-1010-exam-2`: the brief's filename stem and the registry key."""
    return f"{exam.course}-{slug(exam.title)}"


def exams_from_extracts(extract_dir: Path, load) -> list[Exam]:
    """Every DATED exam in every syllabus extract.

    A date that is not a date ("TBD") is skipped, not guessed: the same rule
    the study planner applies. Nothing is staged for an exam nobody has
    scheduled yet.
    """
    found: list[Exam] = []
    for path in sorted(extract_dir.glob("*.json")):
        extract = load(path.stem)
        if extract is None:
            continue
        for entry in extract.key_dates or []:
            if entry.kind not in EXAM_KINDS:
                continue
            try:
                when = date.fromisoformat(entry.date)
            except (ValueError, TypeError):
                continue
            found.append(Exam(course=path.stem, title=entry.title, on=when,
                              kind=entry.kind,
                              cumulative=getattr(entry, "cumulative", None),
                              covers=getattr(entry, "covers", None),
                              coverage_quote=getattr(entry, "coverage_quote", None)))
    return found


def window(exam: Exam, exams: list[Exam]) -> tuple[date | None, date]:
    """(start, end): material dated after `start` and up to `end` is on the paper.

    `start` is None for "from the beginning of term". A cumulative exam goes
    back that far. Anything else starts at the previous exam in the same
    course -- including a final whose cumulativeness is unknown, because the
    conservative reading is the one that does not invent material.
    """
    if exam.cumulative:
        return None, exam.on
    earlier = [e.on for e in exams if e.course == exam.course and e.on < exam.on]
    return (max(earlier) if earlier else None), exam.on


def chapters_named(covers: str | None) -> set[str]:
    """The chapter numbers a coverage statement names, expanded.

    "Chapters 1-7" is seven chapters; "through Chapter 3" is three. An empty
    set means the statement names no chapters and the date window decides.
    """
    if not covers:
        return set()
    through = _THROUGH.search(covers)
    if through:
        return {str(n) for n in range(1, int(through.group(1)) + 1)}
    if not re.search(r"\bch(?:apter)?s?\b", covers, re.IGNORECASE):
        return set()
    found: set[str] = set()
    rest = covers
    for lo, hi in _RANGE.findall(covers):
        found.update(str(n) for n in range(int(lo), int(hi) + 1))
        rest = _RANGE.sub(" ", rest)
    found.update(_NUMBER.findall(rest))
    return found


def chapter_of(title: str) -> str | None:
    match = _CHAPTER.search(title)
    return match.group(1) if match else None


def _dated(path: Path) -> date | None:
    match = _ISO.match(path.name)
    if not match:
        return None
    try:
        return date(*(int(p) for p in match.groups()))
    except ValueError:
        return None


def _inside(when: date, start: date | None, end: date) -> bool:
    return (start is None or when > start) and when <= end


def sources_for(exam: Exam, notes: list[Note], transcripts: list[Path],
                start: date | None, end: date) -> Sources:
    """The notes and transcripts on this paper.

    Chapters stated in the coverage beat the date window for notes: ECO-1010
    posted the whole term's decks on day one, so by date every chapter sits in
    week one and the window would see all or nothing. A note that names no
    chapter (a course map, a recorded lecture) still goes by date, because a
    chapter list says nothing about it either way.

    Transcripts always go by the date in their filename. A transcript with no
    date cannot be placed and is left out rather than guessed in.
    """
    chapters = chapters_named(exam.covers)
    picked_notes = []
    for note in sorted(notes, key=lambda n: (n.week, n.title)):
        if note.course != exam.course:
            continue
        chapter = chapter_of(note.title)
        if chapters and chapter is not None:
            if chapter in chapters:
                picked_notes.append(note)
            continue
        try:
            when = date.fromisoformat(note.week)
        except ValueError:
            continue
        if _inside(when, start, end):
            picked_notes.append(note)

    picked_transcripts = []
    for path in sorted(transcripts):
        when = _dated(path)
        if when is not None and _inside(when, start, end):
            picked_transcripts.append(path)
    return Sources(notes=picked_notes, transcripts=picked_transcripts)


def note_path(note: Note) -> str:
    """Repo-relative path of a note, the way add_note.py names them."""
    return f"data/notes/{note.course}/{note.week}-{slug(note.title)}.md"


def fingerprint(sources: Sources) -> str:
    """Changes exactly when the source set changes -- the re-stage signal.

    A note's provenance is part of the set: the same file rewritten from a
    recording instead of the deck changes what the papers should lean on.
    """
    names = sorted([note_path(n) + (" (lecture)" if from_recording(n) else "")
                    for n in sources.notes]
                   + [p.name for p in sources.transcripts])
    return hashlib.sha256("\n".join(names).encode()).hexdigest()[:16]


def has_lecture_material(sources: Sources) -> bool:
    """Whether anything on the paper records what was said in the room."""
    return bool(sources.transcripts) or any(from_recording(n) for n in sources.notes)


PLACEHOLDER = "_Written in-session by Claude Code. Everything above is context._"


def coverage_line(exam: Exam, start: date | None) -> str:
    """One line a reader can act on: what is on the paper, and how sure."""
    if exam.covers or exam.cumulative is not None:
        parts = []
        if exam.covers:
            parts.append(exam.covers)
        if exam.cumulative is True:
            parts.append("cumulative")
        elif exam.cumulative is False:
            parts.append("not cumulative")
        return "Coverage: " + "; ".join(parts)
    since = f"since {start.isoformat()}" if start else "from the start of term"
    return (f"Coverage: NOT STATED -- assumed to be everything {since}, up to "
            "the exam date. Check the syllabus, the Canvas exam page and the "
            "transcripts before writing; if any of them says what the exam "
            "covers, record it in the extract and re-run exam_prep.py.")


def brief(exam: Exam, sources: Sources, start: date | None) -> str:
    """The staged file the session writes the three papers from."""
    lines = [
        "---",
        f"course: {exam.course}",
        f"title: {exam.title}",
        f"date: {exam.on.isoformat()}",
        f"kind: {exam.kind}",
        "cumulative: " + {True: "true", False: "false"}.get(exam.cumulative, "unknown"),
        f"covers: {exam.covers or ''}",
        # In the frontmatter so a brief staged under older tiers compares
        # unequal, is rewritten, and its papers are marked stale.
        f"levels: {', '.join(LEVELS)}",
        f"sources_hash: {fingerprint(sources)}",
        "---",
        "",
        f"# {exam.course} — {exam.title} — {exam.on:%A %d %B %Y}",
        "",
        coverage_line(exam, start),
    ]
    if exam.coverage_quote:
        lines += ["", f"> {exam.coverage_quote}"]
    lines += ["", "## Material on this paper", ""]
    if not sources.notes and not sources.transcripts:
        lines.append("_No notes or transcripts fall inside the window yet._")
    for note in sources.notes:
        tag = " — from a recorded lecture" if from_recording(note) else ""
        lines.append(f"- note: {note_path(note)} — {note.title}{tag}")
    for path in sources.transcripts:
        lines.append(f"- transcript: {path.name}")
    if has_lecture_material(sources):
        # Lecturers set questions on what they said in class more than on
        # the slides; a paper built from the deck alone misses the emphasis
        # the room heard. Said only when there IS such material: for a
        # slides-only course the instruction would be noise.
        lines += [
            "",
            "## Weighting",
            "",
            "Lean on the recorded lecture material above -- the transcripts "
            "and the notes marked as written from a recorded lecture. What "
            "the lecturer chose to say, repeat, or work through in class is "
            "what gets examined; the slides fill in what the lectures did "
            "not reach. Most questions on every paper should come from the "
            "lectures, phrased the way the lecturer framed them.",
        ]
    lines += [
        "",
        "## Papers",
        "",
        "Three papers, each in the QUESTIONS / ANSWERS shape the quizzes use, "
        "with every answer worked. Register them with scripts/add_exam.py.",
        "",
        "- moderate: apply and compare ideas across lectures, at the length "
        "of the real paper",
        "- hard: multi-step synthesis; every question needs two or more ideas "
        "combined",
        "- extra-hard: past the real paper -- edge cases, unstated "
        "assumptions, the questions that separate the top of the class",
        "",
        PLACEHOLDER,
        "",
    ]
    return "\n".join(lines)


def parse_brief(text: str) -> dict[str, str]:
    """The frontmatter of a brief as a dict. Raises on a malformed file."""
    if not text.startswith("---"):
        raise ValueError("brief is missing its frontmatter block")
    _, _, rest = text.partition("---")
    front, sep, _ = rest.partition("---")
    if not sep:
        raise ValueError("brief frontmatter is not closed")
    fields: dict[str, str] = {}
    for line in front.strip().splitlines():
        key, _, value = line.partition(":")
        fields[key.strip().lower()] = value.strip()
    return fields
