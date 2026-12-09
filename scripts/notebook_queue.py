"""Work out what each course's NotebookLM notebook is still missing.

    PYTHONPATH=src python scripts/notebook_queue.py

Exit codes: 0 = nothing to upload, 10 = queue written, 1 = error.

This script does NOT upload. NotebookLM is reached over MCP, which a launchd
Python process has no access to -- so this computes the queue and the scheduled
Claude task drains it. Keeping the diff here means the decision of what to
ingest is deterministic and testable, and the session only does the I/O.
"""
from __future__ import annotations

import sys
from pathlib import Path

from studybuddy.notebooks import (
    QUEUE, collect_sources, load_manifest, load_registry, pending, write_queue,
)

ROOT = Path(__file__).resolve().parents[1]
SYLLABUS_DIR = ROOT / "data" / "cache" / "syllabus_text"
MATERIAL_DIR = ROOT / "data" / "cache" / "material"
NOTES_DIR = ROOT / "data" / "notes"


def paths_for(course: str) -> tuple[list[Path], list[Path], list[Path]]:
    """Files belonging to one course.

    Syllabus extracts are named <COURSE>-<section>.txt or <COURSE>.txt, so the
    match is on the code prefix rather than an exact filename.
    """
    syllabi = ([p for p in SYLLABUS_DIR.glob(f"{course}*.txt")]
               if SYLLABUS_DIR.exists() else [])
    material = (sorted((MATERIAL_DIR / course).glob("*.txt"))
                if (MATERIAL_DIR / course).exists() else [])
    notes = (sorted((NOTES_DIR / course).glob("*.md"))
             if (NOTES_DIR / course).exists() else [])
    return syllabi, material, notes


def main() -> int:
    registry = load_registry()
    if not registry:
        print("no notebooks registered yet -- see data/notebooks.json")
        return 0

    manifest = load_manifest()
    queue, refused, unconfigured = [], [], []

    for course, url in sorted(registry.items()):
        if not url:
            unconfigured.append(course)
            continue
        sources = collect_sources(course, *paths_for(course))
        fresh, overflow = pending(sources, manifest.get(course, []))
        queue.extend(fresh)
        refused.extend(overflow)
        if fresh:
            print(f"{course}: {len(fresh)} source(s) to add "
                  f"({len(sources)} known, {len(manifest.get(course, []))} already in)")

    if unconfigured:
        print(f"not wired up yet: {', '.join(unconfigured)} "
              "-- paste each notebook's share link into data/notebooks.json")
    for source in refused:
        print(f"REFUSED {source.title}: notebook is at the 50-source cap")

    if not queue:
        print("nothing to upload")
        return 0

    write_queue(queue)
    print(f"queued {len(queue)} source(s) -> {QUEUE.relative_to(ROOT)}")
    return 10


if __name__ == "__main__":
    raise SystemExit(main())
