"""Grade weights from each course's Canvas syllabus, for the GPA card.

    PYTHONPATH=src python scripts/extract_weights.py --pending
    PYTHONPATH=src python scripts/extract_weights.py --points CODE
    PYTHONPATH=src python scripts/extract_weights.py --check
    PYTHONPATH=src python scripts/extract_weights.py [--dry-run]   # API route

Exit 0 = nothing to do, 10 = something is pending or was written, 1 = error.

THE SUBSCRIPTION ROUTE (default, decision 2026-09-03). No API key: the
scheduled 07:09 Claude session reads the syllabus, the same way it writes
notes. This script does the mechanical halves around that:

  --pending  lists every current course whose extract has no weights and
             where its syllabus text is (fetching it from Canvas if it is
             not cached yet). The sweep runs this; the session reads the
             list, writes `components` into data/extracts/<CODE>.json --
             or runs --points CODE when the syllabus adds points up -- and
             then runs --check.
  --points   records that a course's syllabus adds every point up and
             divides, so there are no weights to write.
  --check    validates every extract's weights sum to 100.

THE API ROUTE (optional, for a user with a key rather than a subscription):
with ANTHROPIC_API_KEY set, the plain run does the reading through
messages.parse, cached on the text's hash, and writes validated weights.
Without a key the plain run behaves as --pending.

Hand-written components are never overwritten by either route.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from studybuddy.extract.syllabus import EXTRACT_DIR, load_extract          # noqa: E402
from studybuddy.extract.weights import (MODEL, api_key_present, check,     # noqa: E402
                                   extract_weights, text_hash)
from roster_sync import SYLLABUS_TEXT, cache_syllabus, canvas_courses  # noqa: E402


MATERIAL = ROOT / "data" / "cache" / "material"


def syllabus_for(code: str, course_id: str) -> str:
    """The course's syllabus text, or the course material that reads like one.

    POL-1101's syllabus is a file called POLI1101.Reyes.Fall.2026, which no
    name hint catches; it reached the material cache through the notes
    pipeline instead. Any material file that talks about grading is offered
    -- the extractor says so if it holds no percentage breakdown.
    """
    where = syllabus_file(code, course_id)
    return where.read_text(errors="replace") if where else ""


def syllabus_file(code: str, course_id: str) -> Path | None:
    """Where the course's syllabus text is, fetching from Canvas if needed."""
    path = SYLLABUS_TEXT / f"{code}.txt"
    if path.exists() and path.stat().st_size > 200:
        return path
    where = cache_syllabus(code, course_id) if course_id else ""
    if where:
        return ROOT / where
    return material_syllabus(code)


def material_syllabus(code: str) -> Path | None:
    """The course-material file that reads most like a syllabus, or None.

    A reading that happens to mention grades must not win over the syllabus,
    so files are scored: the name or text saying "syllabus" counts most,
    then a grading section, then a percentage or points breakdown.
    """
    best, best_score = None, 0
    for folder in sorted(MATERIAL.glob(f"{code}-*")):
        for file in sorted(folder.glob("*.txt")):
            text = file.read_text(errors="replace").lower()
            score = (3 * ("syllab" in file.name.lower() or "syllabus" in text[:2000])
                     + 2 * ("grading" in text)
                     + ("%" in text or "points" in text))
            if score > best_score:
                best, best_score = file, score
    return best if best_score >= 2 else None


def needing_weights(rows) -> list[tuple[str, Path]]:
    """(code, extract path) for every current course with no weights yet."""
    ids = {code for code, _, _ in rows}
    out = []
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        extract = load_extract(path.stem)
        if extract is None or extract.components or extract.grading_scheme == "points":
            continue
        if rows and path.stem not in ids:
            continue                       # not a current course
        out.append((path.stem, path))
    return out


def mark_points(code: str) -> int:
    path = EXTRACT_DIR / f"{code}.json"
    if not path.exists():
        print(f"  no extract for {code}")
        return 1
    raw = json.loads(path.read_text())
    raw["grading_scheme"] = "points"
    note = (f"grading_scheme set to points on {date.today().isoformat()}: the "
            "syllabus adds every point up and the total decides the grade")
    raw["notes"] = (raw.get("notes") + "\n" + note) if raw.get("notes") else note
    path.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n")
    print(f"  {code}: points scheme recorded")
    return 10


def check_all() -> int:
    bad = 0
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        extract = load_extract(path.stem)
        if extract is None or not extract.components:
            continue
        total = extract.weights_sum()
        if abs(total - 100.0) > 1.0:
            print(f"  {path.stem}: weights sum to {total:g}, not 100")
            bad += 1
    print("  all weight tables sum to 100" if not bad else f"  {bad} table(s) wrong")
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    if "--check" in argv:
        return check_all()
    if "--points" in argv:
        return mark_points(argv[argv.index("--points") + 1])
    dry = "--dry-run" in argv
    rows = canvas_courses() or []
    ids = {code: cid for code, cid, _ in rows}
    pending_only = "--pending" in argv or not api_key_present()
    filled = pending = 0
    for code, path in needing_weights(rows):
        text = syllabus_for(code, ids.get(code, ""))
        if not text:
            print(f"  {code}: no syllabus on Canvas yet")
            continue
        if pending_only:
            where = syllabus_file(code, ids.get(code, ""))
            print(f"  PENDING {code}: read {where.relative_to(ROOT)} and write "
                  f"components into {path.relative_to(ROOT)}, or run "
                  f"--points {code} if it adds points up")
            pending += 1
            continue
        weights = extract_weights(text)
        why = check(weights)
        if why:
            print(f"  {code}: {why}")
            continue
        if weights.scheme == "points":
            print(f"  {code}: points are added up, no weights")
        else:
            print(f"  {code}: " + ", ".join(f"{c.name} {c.weight_pct:g}%"
                                            for c in weights.components))
        if dry:
            continue
        raw = json.loads(path.read_text())
        raw["components"] = [c.model_dump() for c in weights.components]
        raw["grading_scheme"] = "points" if weights.scheme == "points" else "weighted"
        note = (f"components extracted by {MODEL} on {date.today().isoformat()} "
                f"from syllabus text {text_hash(text)}; quote: {weights.source_quote!r}")
        raw["notes"] = (raw.get("notes") + "\n" + note) if raw.get("notes") else note
        path.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n")
        filled += 1
    if not filled and not pending:
        print("  no extract needed filling")
    return 10 if (filled or pending) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
