"""Render each note as HTML that Drive converts into a formatted Doc.

    PYTHONPATH=src python scripts/build_note_docs.py

Writes data/cache/note-docs/<COURSE>/<week>-<title>.html. Uploading is a
SEPARATE step on purpose: Drive's update_file changes only title and parent,
so a restyle creates a NEW document with a NEW url, and replacing a link Ari
already has is not a thing to do without asking.

Automating the upload needs a Drive scope on the Google token, which is one
browser consent Ari has not been asked for. Until then this produces the
files and the upload is done through the connector.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.dashboard import display_name       # noqa: E402
from studybuddy.mermaid import data_uri, png_of, png_size  # noqa: E402
from studybuddy.note_doc import (course_html, note_html,  # noqa: E402
                                   quiz_html, week_html)
from studybuddy.notes import group_by_course, parse_note  # noqa: E402
from studybuddy.extract.syllabus import load_extract  # noqa: E402
from studybuddy.review import week_groups, week_title  # noqa: E402

from datetime import date  # noqa: E402

# Overridable so a test can drive the whole generator over a scratch set of
# notes, rather than asserting on whatever happens to be in the repo.
def _shown(path: Path) -> str:
    """A path for the progress line, repo-relative when it can be.

    OUT_DIR is overridable, so it is not always under ROOT -- and a progress
    message is not worth an exception.
    """
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


NOTES_DIR = Path(os.environ.get("NOTE_DOCS_NOTES_DIR", ROOT / "data" / "notes"))
OUT_DIR = Path(os.environ.get("NOTE_DOCS_OUT_DIR",
                              ROOT / "data" / "cache" / "note-docs"))
BOARD = "https://claude.ai/code/artifact/5c11a1ce-8c8d-4935-8eb2-9d702e60dd9c"


def main() -> int:
    if not NOTES_DIR.exists():
        print("no notes yet")
        return 0
    written = 0
    loaded, uris = [], {}
    # One lookup per course, reused by every note: display_name strips the
    # code the extracts carry inside the name.
    named: dict[str, str] = {}

    def course_name(code: str) -> str:
        if code not in named:
            extract = load_extract(code)
            named[code] = display_name(extract.course_name if extract else "", code)
        return named[code]

    for path in sorted(NOTES_DIR.glob("**/*.md")):
        try:
            note = parse_note(path.read_text())
        except ValueError as exc:
            print(f"  skipped {path.name}: {exc}")
            continue
        out = OUT_DIR / note.course / f"{path.stem}.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        # Rendered ONCE per note and reused by the combined document: each
        # render launches a headless browser, and a term of lectures would
        # otherwise pay that twice.
        png = png_of(note.diagram) if note.diagram else None
        uri = data_uri(png) if png else ""
        size = png_size(png) if png else (0, 0)
        uris[(note.course, note.week, note.title)] = (uri, size)
        out.write_text(note_html(note, BOARD, diagram_uri=uri,
                                 diagram_size=size, name=course_name(note.course)))
        # The quiz ALSO on its own, to be answered with the notes shut.
        (out.parent / f"QUIZ-{path.stem}.html").write_text(
            quiz_html(note, name=course_name(note.course)))
        drawn = "diagram" if png else ("no diagram" if not note.diagram
                                       else "diagram NOT rendered")
        print(f"  {note.course:<10} {note.title:<24} {drawn:<20} "
              f"-> {_shown(out)}")
        loaded.append(note)
        written += 1

    # One accumulated document per course, to be printed before a final. Kept
    # SEPARATE from the weekly ones rather than replacing them: a 60-page
    # document is the wrong thing to open to check one week's takeaway.
    for course, notes in sorted(group_by_course(loaded).items()):
        weeks = sorted(notes, key=lambda n: n.week)
        extract = load_extract(course)
        # display_name: the extracts carry the code inside the name, so the
        # document heading read "Introduction to American Politics (POL 1101)"
        # while every other surface says just the name.
        name = course_name(course)
        out = OUT_DIR / course / f"ALL-{course}.html"
        out.write_text(course_html(
            course, name,
            [(n, *uris.get((n.course, n.week, n.title), ("", (0, 0))))
             for n in weeks],
            BOARD))
        print(f"  {course:<10} ALL ({len(weeks)} lecture(s)):{'':<14}"
              f" -> {_shown(out)}")

    # One document per course per WEEK: the week's chapters, in order, for
    # the Review tab. Between the chapter and the term document; neither
    # replaces it.
    groups = week_groups(loaded, date.today())
    for group in groups:
        out = OUT_DIR / group.course / f"WEEK-{group.course}-{group.week}.html"
        extract = load_extract(group.course)
        out.write_text(week_html(
            group.course, course_name(group.course), group.week,
            [(n, *uris.get((n.course, n.week, n.title), ("", (0, 0))))
             for n in group.notes],
            BOARD, title=week_title(group.week, getattr(extract, "term_start", None))))
        print(f"  {group.course:<10} WEEK {group.week} ({len(group.notes)} "
              f"lecture(s)):{'':<4} -> {_shown(out)}")

    print(f"{written} weekly document(s) + {len(groups)} week(s) + "
          f"{len(group_by_course(loaded))} combined, ready to upload")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
