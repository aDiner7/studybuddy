"""Which course-weeks have lecture material but no notes yet.

    PYTHONPATH=src python scripts/pending_notes.py

Exit 0 = nothing waiting, 10 = at least one week needs notes written, 1 = error.

The scheduled Claude task used to key off NEW SLIDES alone: weekly_prep --fetch
returning 10. A lecture Ari recorded himself produced a transcript and no
slides, so nothing ever triggered and the notes were never written -- which is
exactly what happened to POL-1101 on 31 August.

Material is EITHER staged slide text or a lecture transcript. One is enough.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATERIAL = ROOT / "data" / "cache" / "material"
TRANSCRIPTS = ROOT / "data" / "cache" / "transcripts"
NOTES = ROOT / "data" / "notes"
SYLLABI = ROOT / "data" / "cache" / "syllabi"
EXTRACTS = ROOT / "data" / "extracts"

# `2026-08-31-...` from a transcript, `26_02_03_...` from a slide deck.
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_COMPACT = re.compile(r"^(\d{2})_(\d{2})_(\d{2})")


def dated(name: str) -> date | None:
    """The date a file's name carries, or None.

    None is not a failure to report loudly: a deck with no date in its name
    cannot be placed in a week, and guessing one would file a lecture under
    the wrong week -- worse than leaving it for a human.
    """
    iso = _ISO.match(name)
    if iso:
        try:
            return date(*(int(p) for p in iso.groups()))
        except ValueError:
            return None
    compact = _COMPACT.match(name)
    if compact:
        year, month, day = (int(p) for p in compact.groups())
        try:
            return date(2000 + year, month, day)
        except ValueError:
            return None
    return None


# A class-day line in a syllabus schedule: `Tue Sep 8   ...`. Indented lines
# that follow belong to the same day.
_SCHEDULE_DAY = re.compile(
    r"^(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\.?\s+"
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})\b(.*)$")
_MONTHS = {m: i for i, m in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)}
_QUOTED = re.compile(r"[\"\u201c]([^\"\u201d]+)[\"\u201d]")
_STOPWORDS = {"a", "an", "the", "of", "in", "on", "to", "and", "or", "from", "for", "at", "by"}


def _tokens(text: str) -> frozenset[str]:
    """The words that identify a title -- lowercased, no stopwords, no
    bracketed `(1) (1)` copy counters, no author surname in `Name_Title`."""
    text = re.sub(r"\(\d+\)", " ", text)
    return frozenset(w for w in re.findall(r"[a-z0-9]+", text.lower())
                     if w not in _STOPWORDS)


def syllabus_dates(course: str) -> tuple[tuple[date, str], ...]:
    """Every dated class-day line in the course's cached syllabus, with its
    text (continuation lines folded in). Empty when there is no syllabus, no
    schedule, or no term dates to hang the year on.

    The year is the term's: the schedule says `Tue Sep 8` and nothing more,
    and a spring course's January readings belong to the term's END year.
    """
    text_path = SYLLABI / f"{course}.txt"
    extract_path = EXTRACTS / f"{course}.json"
    if not text_path.exists() or not extract_path.exists():
        return ()
    try:
        extract = json.loads(extract_path.read_text())
        start = date.fromisoformat(extract["term_start"])
        end = date.fromisoformat(extract["term_end"])
    except (ValueError, KeyError, TypeError):
        return ()
    days: list[tuple[date, str]] = []
    for line in text_path.read_text().splitlines():
        found = _SCHEDULE_DAY.match(line)
        if found:
            month = _MONTHS[found.group(1)[:3]]
            year = start.year if month >= start.month else end.year
            try:
                days.append((date(year, month, int(found.group(2))), found.group(3)))
            except ValueError:
                continue
        elif days and line[:1].isspace() and line.strip():
            when, so_far = days[-1]
            days[-1] = (when, so_far + " " + line.strip())
    return tuple(days)


def dated_by_syllabus(course: str, filename: str) -> date | None:
    """The class day the syllabus schedule assigns this reading to, or None.

    A reading matches a day when a title quoted on that day is contained in
    the file name ("The Courage of Turtles" in `Courage of Turtles
    Hoagland.txt`), or the whole file name is contained in the day's text
    (`Hummus.txt` in `"In Search of Perfect Hummus"`). Two matching days is
    an ambiguity, not a match: picking one would be the guess this exists to
    avoid.
    """
    stem = _tokens(filename.rsplit(".", 1)[0])
    if not stem:
        return None
    matched: set[date] = set()
    for when, text in syllabus_dates(course):
        day_words = _tokens(text)
        titles = [_tokens(t) for t in _QUOTED.findall(text)]
        if stem <= day_words or any(t and t <= stem for t in titles):
            matched.add(when)
    return matched.pop() if len(matched) == 1 else None


def course_of(folder: str) -> str:
    """`ECO-1010-261` -> `ECO-1010`. Material is staged under the SECTION code.

    Extracts, notes and the dashboard all key on the course code without the
    section, so an unnormalised folder name looks like a course nobody has
    ever written notes for -- and would keep reporting pending forever while
    the notes sat under the real code.
    """
    parts = folder.split("-")
    if len(parts) >= 3 and len(parts[-1]) <= 4:
        return "-".join(parts[:-1])
    return folder


def week_of(day: date) -> str:
    """The ISO date of that week's Monday -- the key notes are filed under."""
    return (day - timedelta(days=day.weekday())).isoformat()


def covered(course: str) -> set[str]:
    """Source files a note for this course already says it was written from.

    Weeks were the wrong key. A professor who posts the whole term at once --
    ECO-1010 posted eighteen files on day one -- collapses into ONE inferred
    week, so writing a single note marked the entire term done and Chapters 3
    and 14 were never written up. What must be true is that every DECK gets
    written up once, whatever week it belongs to.
    """
    seen: set[str] = set()
    for path in (NOTES / course).glob("*.md") if (NOTES / course).exists() else []:
        for line in path.read_text().splitlines():
            # add_note.py writes it into the BODY as "Source deck: ...", not
            # as a frontmatter field.
            if line.startswith("Source deck:"):
                seen.update(part.strip() for part in
                            line.split(":", 1)[1].split("+") if part.strip())
                break
    return seen


def _key(text: str) -> str:
    """Letters and digits only, lowercased -- for comparing names that
    describe the same material in different words."""
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _covers(sources: set[str], filename: str) -> bool:
    """Whether a note's recorded sources include this file.

    Compared loosely on purpose. A note records what it was WRITTEN FROM --
    "E Ch 2 ....pptx", or "New Recording 47.m4a (lecture, 31 Aug 15:01)" --
    while the staged file is the extracted text, and a transcript also gains
    a date prefix. Exact matching misses every one of those.
    """
    stem = filename.rsplit(".", 1)[0]
    stem = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", stem)     # transcript date prefix
    wanted = _key(stem)
    if not wanted:
        return False
    return any(wanted in _key(recorded) for recorded in sources)


def _scan() -> tuple[dict[tuple[str, str], list[str]], dict[str, list[str]]]:
    """Unwritten material, split into weeks and the library.

    Returns ({(course, week): [source lines]}, {course: [file names]}).
    """
    weeks: dict[tuple[str, str], list[str]] = {}
    library: dict[str, list[str]] = {}
    for root, label in ((MATERIAL, "slides"), (TRANSCRIPTS, "transcript")):
        if not root.exists():
            continue
        for path in sorted(root.glob("*/*.txt")):
            course = course_of(path.parent.name)
            if _covers(covered(course), path.name):
                continue
            when = dated(path.name)
            mark = ""
            if when is None:
                # No date in the name -- most professors do not put one there.
                # The syllabus schedule usually says which class a reading is
                # for, and that is a fact, not a guess: FYWR-1020 posted
                # seventeen undated readings in one afternoon and every one
                # landed in the week it was fetched.
                when = dated_by_syllabus(course, path.name)
                mark = " (dated by the syllabus schedule)"
            if when is None and syllabus_dates(course):
                # The syllabus HAS a schedule and does not place this file,
                # so the syllabus is saying it is not any week's material
                # yet: FYWR-1020's 54-file reading library for the whole
                # term, posted in one afternoon. Listed, so nothing is
                # hidden; not a week, so it does not wake the notes task.
                library.setdefault(course, []).append(path.name)
                continue
            if when is None:
                # No schedule to consult. Falling back to the file's own
                # timestamp IS a guess, so it is LABELLED as one. Skipping
                # instead is what hid every Economics deck: the material was
                # staged and then silently ignored, and the report cheerfully
                # said nothing was waiting.
                when = date.fromtimestamp(path.stat().st_mtime)
                mark = " (week inferred from when it was fetched)"
            weeks.setdefault((course, week_of(when)), []).append(
                f"{label}: {path.name}{mark}")
    return weeks, library


def pending() -> dict[tuple[str, str], list[str]]:
    """{(course, week): [source file names]} for weeks with no note yet."""
    return _scan()[0]


def unplaced() -> dict[str, list[str]]:
    """{course: [file names]} the syllabus schedule does not place anywhere.

    Written up in the week a class day finally names them, or when the
    filename is corrected to match the schedule ("Baptism" for "Baptist"
    is enough to miss)."""
    return _scan()[1]


def main() -> int:
    waiting, library = _scan()
    for course, names in sorted(library.items()):
        print(f"  {course}  {len(names)} file(s) not placed by the syllabus "
              "schedule -- a reading library, not a week")
        for name in names:
            print(f"      {name}")
    if not waiting:
        print("every week with material already has notes")
        return 0
    for (course, week), sources in sorted(waiting.items()):
        print(f"  {course}  week of {week}")
        for source in sources:
            print(f"      {source}")
    print(f"{len(waiting)} week(s) need notes written")
    return 10


if __name__ == "__main__":
    raise SystemExit(main())
