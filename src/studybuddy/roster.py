"""Keeping the repo's course list in step with Canvas enrolment.

Two jobs: notice a class Ari added, and drop one he left.

The second is destructive, and the naive rule -- "delete anything not in
Canvas" -- would have deleted his CURRENT writing class the first time it ran.
FYWR-1020 has never been in Canvas; its schedule came from the registrar. So
had four finished courses. Absence from Canvas does not mean dropped; it
usually means the course was never there.

The rule is therefore about CHANGE, not state: a course is only ever removed
if Canvas showed it before and has now stopped. That needs provenance, which
is what the roster file is -- a record of what Canvas has actually served.

Three further guards, because this deletes a student's coursework:

  - a failed or EMPTY Canvas response is never evidence. An expired token and
    "dropped every class" look identical from here, and one of them is far
    more likely.
  - a course must be missing from CONSECUTIVE runs before it counts. A single
    partial page from the API should not delete a term's work.
  - removal ARCHIVES the extract rather than deleting it, so a wrong call
    costs a move rather than the material.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

# Two runs, not one. The sweep runs three times a day, so a course really
# dropped is archived within hours; a blip is forgotten at the next run.
ABSENT_RUNS_BEFORE_REMOVAL = 2


@dataclass
class Reconciliation:
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    pending: dict[str, int] = field(default_factory=dict)   # code -> misses so far
    roster: dict = field(default_factory=dict)
    refused: str = ""          # non-empty when nothing was decided, and why


def load_roster(path: Path) -> dict:
    """What Canvas has served before. An unreadable file is an empty roster.

    Empty means "nothing has been seen from Canvas yet", which makes the
    first run add everything and remove nothing -- the safe direction.
    """
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    seen = raw.get("seen")
    return seen if isinstance(seen, dict) else {}


def save_roster(roster: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "_comment": [
            "Courses Canvas has actually served, and how many consecutive runs",
            "each has been missing. This is PROVENANCE, not a course list:",
            "removal only ever applies to a course Canvas showed before and",
            "has now stopped showing. A course that was never here -- FYWR-1020",
            "and the finished courses came from the registrar -- is never",
            "touched by roster sync.",
        ],
        "seen": roster,
    }, indent=2) + "\n")


def reconcile(canvas_codes: list[str] | None, roster: dict,
              known: set[str],
              threshold: int = ABSENT_RUNS_BEFORE_REMOVAL) -> Reconciliation:
    """Decide what to add and what to remove.

    `canvas_codes` is None when the fetch FAILED and [] when Canvas genuinely
    returned nothing. Both refuse: an expired token and a cleared enrolment
    are indistinguishable here, and only one of them is plausible.

    `known` is what the repo already holds, so a course Canvas serves that is
    already extracted is not reported as new every run.
    """
    if canvas_codes is None:
        return Reconciliation(roster=roster,
                              refused="Canvas could not be reached")
    if not canvas_codes:
        return Reconciliation(
            roster=roster,
            refused="Canvas returned no courses at all -- refusing to treat "
                    "that as every class being dropped")

    current = set(canvas_codes)
    updated = dict(roster)
    result = Reconciliation(roster=updated)

    for code in sorted(current):
        entry = updated.setdefault(code, {"missing": 0})
        entry["missing"] = 0
        if code not in known:
            result.added.append(code)

    for code in sorted(set(roster) - current):
        entry = updated.setdefault(code, {"missing": 0})
        entry["missing"] = int(entry.get("missing", 0)) + 1
        if entry["missing"] >= threshold:
            result.removed.append(code)
            updated.pop(code, None)
        else:
            result.pending[code] = entry["missing"]

    return result


def dropped_codes(extract_dir: Path) -> set[str]:
    """Courses whose extract is archived and not live: the dropped set.

    Both archivers -- roster_sync when Canvas stops serving a course, the
    registrar import when Banner stops listing it -- move the extract into
    `archived/`. A second drop is filed as `<code>.<date>.json`, so the code
    is the stem up to the first dot. A code that is live again is not
    dropped: a stale archived copy must not hide a re-enrolled course.
    """
    extract_dir = Path(extract_dir)
    live = {p.stem for p in extract_dir.glob("*.json")}
    archived = {p.stem.split(".", 1)[0]
                for p in (extract_dir / "archived").glob("*.json")}
    return archived - live
