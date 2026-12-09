"""Find new lecture material and stage it for an in-session working pass.

    PYTHONPATH=src python scripts/weekly_prep.py            # report only
    PYTHONPATH=src python scripts/weekly_prep.py --fetch    # also download + extract text

Generation is deliberately NOT here. This script finds what is new, downloads
it, and extracts the text into data/cache/material/<COURSE>/<file>.txt so a
Claude Code session can read it and write the notes, cliff notes and quiz.
That keeps the recurring cost at zero for a tool whose purpose is to cost less
than it saves. See docs/DECISIONS.md.

New ASSIGNMENTS are reported too, and they are the reason this runs at all on
a week with no slides: a project proposal was posted to PHY-1021 on 2 Sep due
the next night, and this script said "no new lecture material" -- true of
files, and silent about the only thing that mattered. canvas_watch.py saw it
and wrote the line into a launchd log nobody reads, so the seen-set here is
deliberately its OWN. Sharing watch-state.json would mean whichever job ran
first consumed the news.

Exit 0 = nothing new, 10 = new material or a new assignment (worth a session),
1 = error.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from studybuddy.canvas_client import CanvasClient
from studybuddy.extract.syllabus import extract_text, SyllabusError
from studybuddy.coursework import page_documents, path_code, quiz_documents
from studybuddy.assignments import collect_assignments, due_label, new_assignments
from studybuddy.materials import collect, new_materials, week_bucket

ROOT = Path(__file__).resolve().parents[1]
SEEN_FILE = ROOT / "data" / "cache" / "seen-material.json"
SEEN_ASSIGNMENTS_FILE = ROOT / "data" / "cache" / "seen-assignments.json"
TEXT_DIR = ROOT / "data" / "cache" / "material"


def load_seen() -> set[str]:
    if not SEEN_FILE.exists():
        return set()
    return set(json.loads(SEEN_FILE.read_text()))


def save_seen(seen: set[str]) -> None:
    SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEEN_FILE.write_text(json.dumps(sorted(seen), indent=2))


def load_seen_assignments() -> set[str]:
    if not SEEN_ASSIGNMENTS_FILE.exists():
        return set()
    return set(json.loads(SEEN_ASSIGNMENTS_FILE.read_text()))


def save_seen_assignments(seen: set[str]) -> None:
    SEEN_ASSIGNMENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEEN_ASSIGNMENTS_FILE.write_text(json.dumps(sorted(seen), indent=2))


def report_assignments(client, courses) -> list:
    """New assignments, printed soonest first. Returns what was found.

    Marked seen only on --fetch, matching the material path: a report-only run
    is a look, and a look must not silently spend the one notification this
    assignment will ever get. That is precisely how canvas_watch lost it.
    """
    from datetime import datetime

    seen = load_seen_assignments()
    found = new_assignments(collect_assignments(client, courses), seen)
    if not found:
        return []
    now = datetime.now().astimezone()
    print(f"\n{len(found)} new assignment(s):\n")
    for assignment in found:
        points = ("" if assignment.points is None
                  else f"  {assignment.points:g} pts")
        print(f"    {assignment.course_code:<14} {assignment.name}")
        print(f"    {'':<14} {due_label(assignment, now)}{points}")
        # The submission route decides whether the draft pipeline can even
        # hand this in: an external_tool assignment is an LTI form, not a
        # file upload, so a Google Doc draft has nowhere to go.
        print(f"    {'':<14} via {', '.join(assignment.submission_types) or 'unspecified'}")
        print(f"    {'':<14} {assignment.url}\n")
    return found


def fetch_coursework(client, courses) -> None:
    """Canvas Pages and quiz metadata, refreshed for every course.

    Deliberately NOT tracked in seen-material.json. That file exists so a
    slide deck is not re-reported every run, but a page has no download and
    costs one request to re-read; rewriting it each time means an edited page
    is picked up instead of being frozen at whatever it said the first time.
    """
    print("\ncourse pages and quizzes:")
    for course in courses:
        code = path_code(course)
        target = TEXT_DIR / code
        documents = (page_documents(client, course["id"])
                     + quiz_documents(client, course["id"]))
        if not documents:
            continue
        target.mkdir(parents=True, exist_ok=True)
        for name, text in documents:
            (target / name).write_text(text)
            print(f"    {code:<14} {name}  ({len(text)} chars)")


def main() -> int:
    client = CanvasClient()
    courses = client.active_courses()
    seen = load_seen()
    found = new_materials(collect(client, courses), seen)
    assignments = report_assignments(client, courses)

    if "--fetch" in sys.argv and assignments:
        save_seen_assignments(load_seen_assignments()
                              | {a.id for a in assignments})

    if not found:
        print("no new lecture material")
        # Pages and quizzes are NOT tracked in seen-material.json, so this
        # early return used to skip them entirely: once a course stopped
        # posting files, an edited Canvas page could never be picked up.
        if "--fetch" in sys.argv:
            fetch_coursework(client, courses)
        # An assignment with no slides beside it is still a reason to have
        # run. Returning 0 here told launchd nothing happened on the exact
        # day something did.
        return 10 if assignments else 0

    print(f"{len(found)} new item(s):\n")
    by_week: dict[str, list] = {}
    for material in found:
        by_week.setdefault(week_bucket(material), []).append(material)
    for week in sorted(by_week):
        print(f"  week of {week}")
        for material in by_week[week]:
            print(f"    {material.course_code:<14} {material.name}")

    if "--fetch" in sys.argv:
        print("\nfetching text:")
        for material in found:
            target = TEXT_DIR / material.course_code
            target.mkdir(parents=True, exist_ok=True)
            try:
                data = client.session.get(material.url, timeout=60).content
                text = extract_text(material.name, data)
            except SyllabusError as exc:
                print(f"    {material.name}: unreadable -- {exc}")
                continue
            except Exception as exc:                      # noqa: BLE001
                print(f"    {material.name}: fetch failed -- {type(exc).__name__}")
                continue
            out = target / (Path(material.name).stem + ".txt")
            out.write_text(text)
            print(f"    {material.course_code:<14} {out.name}  ({len(text)} chars)")
            seen.add(material.file_id)
        save_seen(seen)
        fetch_coursework(client, courses)
        print(f"\nStaged in {TEXT_DIR}. Open Claude Code and ask for this week's "
              "notes, cliff notes and quiz.")
    else:
        print("\nRun again with --fetch to download and extract the text.")
    return 10


if __name__ == "__main__":
    raise SystemExit(main())
