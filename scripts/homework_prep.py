"""Stage a working file for every new assignment, ready to be drafted.

    PYTHONPATH=src python scripts/homework_prep.py

For each assignment not staged before, writes data/drafts/<COURSE>-<id>.md
containing the prompt, the deadline, what it is worth,
and the lecture material from the weeks before it is due.

The draft itself is written by Claude Code in-session -- open the repo and say
"draft the staged homework". Fully unattended drafting would need an Anthropic
API key, which this project deliberately does not have.

Exit 0 = nothing new, 10 = something staged, 1 = error.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from studybuddy.canvas_client import CanvasClient, CanvasError, CanvasPermissionError
from studybuddy.coursework import path_code
from studybuddy.feedback import (lessons_for, lessons_section, patch_snapshot,
                            record_snapshot)
from studybuddy.homework import (assignment_brief, attachment_file_ids, draftable,
                            is_test_file,
                           is_spreadsheet, relevant_material)

ROOT = Path(__file__).resolve().parents[1]
LESSONS_FILE = ROOT / "data" / "lessons.json"
DRAFT_DIR = ROOT / "data" / "drafts"
MATERIAL_DIR = ROOT / "data" / "cache" / "material"
STAGED_FILE = ROOT / "data" / "cache" / "staged-homework.json"


def staged_material(course_code: str) -> dict[str, list[str]]:
    """Extracted lecture text on disk, bucketed by the week it was posted."""
    folder = MATERIAL_DIR / course_code
    if not folder.exists():
        return {}
    from datetime import date, datetime, timedelta

    buckets: dict[str, list[str]] = {}
    for path in sorted(folder.glob("*.txt")):
        when = date.fromtimestamp(path.stat().st_mtime)
        monday = (when - timedelta(days=when.weekday())).isoformat()
        buckets.setdefault(monday, []).append(path.name)
    return buckets


def main() -> int:
    client = CanvasClient()
    staged = set(json.loads(STAGED_FILE.read_text())) if STAGED_FILE.exists() else set()
    written = []
    repaired: list[str] = []
    skipped: list[str] = []
    templates: list[str] = []

    for course in client.active_courses():
        code = path_code(course)
        try:
            assignments = client.assignments(course["id"])
        except (CanvasError, CanvasPermissionError) as exc:
            print(f"{code}: assignments unavailable -- {str(exc)[:50]}")
            continue

        for assignment in assignments:
            key = str(assignment["id"])
            if not draftable(assignment):
                # Skipped BEFORE the staged check, so an attendance widget
                # staged by an earlier run is not repaired and kept alive.
                skipped.append(f"{code}: {assignment.get('name')}")
                continue
            if key in staged:
                # Already staged, but the brief may predate a field. The Canvas
                # link was added 2026-09-02 and the drafts written before it
                # have none, so the uploaded Doc would lead with a dead space
                # where the link to the source belongs. Repaired in place --
                # header only, never below the Draft heading, because that half
                # is Ari's work and this script does not own it.
                url = assignment.get("html_url")
                path = DRAFT_DIR / f"{code}-{key}.md"
                if url and path.exists():
                    text = path.read_text()
                    if "- **Canvas:**" not in text:
                        marker = f"- **Canvas id:** {assignment.get('id')}"
                        if marker in text:
                            path.write_text(text.replace(
                                marker, f"{marker}\n- **Canvas:** {url}", 1))
                            # The snapshot moves with it, or the sweep banks
                            # this line as an edit Ari made.
                            patch_snapshot(path, marker,
                                           f"{marker}\n- **Canvas:** {url}")
                            repaired.append(path.name)
                continue
            materials = relevant_material(staged_material(code), assignment.get("due_at"))
            brief = assignment_brief(
                assignment, code,
                materials=materials,
                lessons=lessons_section(lessons_for(code, LESSONS_FILE)),
            )
            DRAFT_DIR.mkdir(parents=True, exist_ok=True)
            path = DRAFT_DIR / f"{code}-{key}.md"
            path.write_text(brief)
            # A spreadsheet assignment nearly always ships a TEMPLATE to fill:
            # the instructor's layout, headers and rubric, with blanks for the
            # answers. Downloaded beside the brief so the drafting step fills
            # THAT rather than inventing a workbook whose shape the grader's
            # key does not match.
            for file_id in attachment_file_ids(assignment):
                try:
                    meta = client.get(f"/api/v1/files/{file_id}")
                except (CanvasError, CanvasPermissionError):
                    continue
                name = meta.get("display_name") or meta.get("filename") or ""
                if not meta.get("url"):
                    continue
                suffix = Path(name).suffix.lower()
                # The instructor's tests go beside the brief the same way,
                # for scripts/check_source.py to run (decision 2026-09-07).
                if is_spreadsheet(name):
                    dest = DRAFT_DIR / f"{code}-{key}.template{suffix}"
                elif is_test_file(name):
                    dest = DRAFT_DIR / f"{code}-{key}.tests{suffix}"
                else:
                    continue
                try:
                    blob = client.session.get(meta["url"], timeout=60).content
                except Exception:                       # noqa: BLE001
                    continue
                dest.write_bytes(blob)
                templates.append(f"{dest.name} ({name})")
            # Bank exactly what was written. Everything that differs from this
            # later is Ari's, by construction -- nothing else writes the file.
            record_snapshot(path, brief)
            written.append(path)
            staged.add(key)

    STAGED_FILE.parent.mkdir(parents=True, exist_ok=True)
    STAGED_FILE.write_text(json.dumps(sorted(staged), indent=2))

    if skipped:
        print(f"{len(skipped)} item(s) skipped as not draftable "
              f"(external tool only, or ungraded):")
        for name in skipped:
            print(f"    {name}")

    if templates:
        print(f"{len(templates)} template workbook(s) downloaded to fill:")
        for name in templates:
            print(f"    {name}")

    if repaired:
        print(f"{len(repaired)} existing brief(s) given their Canvas link:")
        for name in repaired:
            print(f"    {name}")

    if not written:
        print("no new assignments to stage")
        # Exit 0 still: a repair is not a new assignment, and the sweep keys
        # its "anything to draft?" branch on 10.
        return 0
    print(f"{len(written)} assignment(s) staged in {DRAFT_DIR}:")
    for path in written:
        print(f"    {path.name}")
    print("\nOpen Claude Code and say: draft the staged homework.")
    return 10


if __name__ == "__main__":
    raise SystemExit(main())
