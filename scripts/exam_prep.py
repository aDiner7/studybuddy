"""Stage a mock-exam brief for every exam inside the next seven days.

    PYTHONPATH=src python scripts/exam_prep.py
    PYTHONPATH=src python scripts/exam_prep.py --lead 60     # look further out
    PYTHONPATH=src python scripts/exam_prep.py --today 2026-11-06

For each dated exam in the syllabus extracts that falls within `--lead` days,
writes data/exams/<COURSE>-<exam>.md: what the exam covers (or that nothing
says), the exact notes and transcripts on the paper, and -- when any of it
came from a recorded lecture -- the instruction to weight the papers toward
what was said in class. The three papers -- moderate, hard, extra-hard, each
with solutions -- are written in-session by Claude Code and registered with
scripts/add_exam.py. Unattended generation would need an API key this
project deliberately does not have.

A brief is rewritten when its source set changes, and the registered papers
are marked stale, so a lecture recorded after the papers were written is not
silently missing from them.

Exit 0 = nothing to do, 10 = a brief was written or rewritten, 1 = error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

from studybuddy.exams import (LEAD_DAYS, brief, exam_key, exams_from_extracts,
                         fingerprint, parse_brief, sources_for, window)
from studybuddy.extract.syllabus import SyllabusExtract
from studybuddy.notes import parse_note

ROOT = Path(__file__).resolve().parents[1]
# Every path overridable so a test can drive the script over scratch data.
EXTRACT_DIR = Path(os.environ.get("STUDYBUDDY_EXTRACT_DIR", ROOT / "data" / "extracts"))
NOTES_DIR = Path(os.environ.get("STUDYBUDDY_NOTES_DIR", ROOT / "data" / "notes"))
TRANSCRIPT_DIR = Path(os.environ.get("STUDYBUDDY_TRANSCRIPT_DIR",
                                     ROOT / "data" / "cache" / "transcripts"))
EXAM_DIR = Path(os.environ.get("STUDYBUDDY_EXAM_DIR", ROOT / "data" / "exams"))
REGISTRY = Path(os.environ.get("STUDYBUDDY_EXAM_REGISTRY",
                               ROOT / "data" / "exam-docs.json"))


def load_extract(code: str) -> SyllabusExtract | None:
    path = EXTRACT_DIR / f"{code}.json"
    if not path.exists():
        return None
    return SyllabusExtract.model_validate(json.loads(path.read_text()))


def load_notes(course: str) -> list:
    folder = NOTES_DIR / course
    if not folder.exists():
        return []
    notes = []
    for path in sorted(folder.glob("*.md")):
        try:
            notes.append(parse_note(path.read_text()))
        except ValueError as exc:
            print(f"{path.name}: unreadable note skipped -- {exc}", file=sys.stderr)
    return notes


def load_transcripts(course: str) -> list[Path]:
    folder = TRANSCRIPT_DIR / course
    return sorted(folder.glob("*.txt")) if folder.exists() else []


def read_registry() -> dict:
    if not REGISTRY.exists():
        return {"exams": {}}
    return json.loads(REGISTRY.read_text())


def write_registry(registry: dict) -> None:
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY.write_text(json.dumps(registry, indent=2) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lead", type=int, default=LEAD_DAYS,
                        help="days ahead to stage (default %(default)s)")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    args = parser.parse_args(argv)

    exams = exams_from_extracts(EXTRACT_DIR, load_extract)
    registry = read_registry()
    staged = 0
    for exam in exams:
        if not (args.today <= exam.on <= args.today + timedelta(days=args.lead)):
            continue
        start, end = window(exam, exams)
        picked = sources_for(exam, load_notes(exam.course),
                             load_transcripts(exam.course), start, end)
        key = exam_key(exam)
        path = EXAM_DIR / f"{key}.md"
        text = brief(exam, picked, start)
        fresh = parse_brief(text)
        # The whole frontmatter, not just the source hash: coverage recorded
        # in the extract after the first staging must reach the brief, or
        # the papers are written against "NOT STATED" for an exam whose
        # syllabus names its chapters.
        if path.exists() and parse_brief(path.read_text()) == fresh:
            continue
        EXAM_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        entry = registry["exams"].get(key)
        if entry:
            # Papers exist but were written from an older source set or an
            # older reading of the coverage.
            entry["stale"] = True
            write_registry(registry)
            print(f"{key}: sources or coverage changed since the papers were "
                  f"written -- brief rewritten, papers marked stale")
        else:
            print(f"{key}: staged {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}"
                  f" ({len(picked.notes)} notes, {len(picked.transcripts)} transcripts)")
        staged += 1
    return 10 if staged else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 -- a sweep stage reports, never tracebacks
        print(f"exam_prep: {exc}", file=sys.stderr)
        sys.exit(1)
