"""Bank what Ari changed in the staged drafts, so the next one starts closer.

    PYTHONPATH=src python scripts/learn_from_edits.py [--dry-run]

Polled from the sweep rather than run as a live filesystem watcher, on
purpose. A watcher fires on the tool's OWN writes and on every keystroke of a
half-finished sentence; a sweep sees the file after Ari has put it down, which
is the only state worth learning from.

Exit 0 = nothing new, 10 = banked at least one lesson, 1 = error.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.feedback import (add_lesson, edit_since_snapshot,  # noqa: E402
                                   first_draft_written, record_snapshot)

DRAFT_DIR = ROOT / "data" / "drafts"
LESSONS_FILE = ROOT / "data" / "lessons.json"


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    if not DRAFT_DIR.exists():
        print("no drafts staged yet")
        return 0
    banked = 0
    for draft in sorted(DRAFT_DIR.glob("*.md")):
        # The tool's first draft is not an edit. Bank the snapshot and move
        # on, so the NEXT change is measured against the draft, not the
        # empty brief it replaced.
        if not dry and first_draft_written(draft):
            print(f"  {draft.name}: first draft written -- snapshot moved on")
            continue
        lesson = edit_since_snapshot(draft)
        if lesson is None:
            continue
        print(f"  {draft.name}: {', '.join(lesson.tags)} "
              f"(-{len(lesson.removed)} +{len(lesson.added)})")
        for line in lesson.removed[:3]:
            print(f"      removed: {line[:88]}")
        for line in lesson.added[:3]:
            print(f"      added:   {line[:88]}")
        if not dry:
            # Banked WITHOUT a reason. Nothing renders it into a brief until a
            # session with a model explains it -- a raw diff in the brief is
            # the thing this was asked to stop doing.
            add_lesson(lesson, LESSONS_FILE)
            # Re-snapshot so this edit is banked once and the NEXT change is
            # measured against what Ari left, not against the tool's original.
            record_snapshot(draft)
        banked += 1
    if not banked:
        print("no edits since the last sweep")
        return 0
    print(f"{banked} edit(s) {'seen (dry run)' if dry else 'banked'} "
          f"-> {LESSONS_FILE.relative_to(ROOT)}")
    if not dry:
        print("  awaiting a reason: scripts/analyse_edits.py --list")
    return 10


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
