"""Keep the repo's courses in step with Canvas enrolment.

    PYTHONPATH=src python scripts/roster_sync.py [--dry-run]

Exit 0 = nothing changed, 10 = a course was added or archived, 1 = error.

ADDING a course is half mechanical and half not. The syllabus text can be
fetched here -- Canvas serves it either as syllabus_body or as a file in the
modules -- but turning prose into meeting times, grade weights and exam dates
is a reading job. So this caches the text and says the course needs an
extract; the scheduled Claude session writes it, the same split the notebook
queue and the note writer already use.

REMOVING is destructive and deliberately cautious. See studybuddy/roster.py:
only a course Canvas served before and has now stopped serving is touched, it
must be missing from two consecutive runs, and its extract is ARCHIVED rather
than deleted.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.extract.syllabus import (EXTRACT_DIR,          # noqa: E402
                                           fetch_syllabus_text)
from studybuddy.coursework import path_code                     # noqa: E402
from studybuddy.roster import (dropped_codes, load_roster,      # noqa: E402
                                 reconcile, save_roster)

ROSTER = ROOT / "data" / "roster.json"
ARCHIVE = EXTRACT_DIR / "archived"
SYLLABUS_TEXT = ROOT / "data" / "cache" / "syllabus_text"


def canvas_courses():
    """[(code, id, name)] from Canvas, or None when it cannot be reached.

    None and [] mean different things downstream, so the failure is NOT
    flattened into an empty list here.
    """
    try:
        from studybuddy.canvas_client import CanvasClient
        # Dropped courses included: this is the one stage that reports them.
        rows = CanvasClient().active_courses(include_dropped=True)
    except Exception as exc:                       # noqa: BLE001
        print(f"  Canvas unreachable: {type(exc).__name__}: {exc}")
        return None
    return [(path_code(c).rsplit("-", 1)[0],
             str(c.get("id")), c.get("name") or "") for c in rows]


def cache_syllabus(code: str, course_id: str) -> str:
    """Save whatever syllabus text Canvas has, so the extractor has a source.

    Tries the modules/files route first because that is what most YU courses
    use, then syllabus_body -- which api-findings.md recorded as always empty
    and which ECO-1010 proved is not.
    """
    from studybuddy.canvas_client import CanvasClient
    client = CanvasClient()
    text = ""
    try:
        got = fetch_syllabus_text(client, course_id)
        if got:
            text = got[0]
    except Exception:                              # noqa: BLE001
        pass
    if not text:
        import html as htmllib
        for course in client.active_courses():
            if str(course.get("id")) != course_id:
                continue
            body = course.get("syllabus_body") or ""
            stripped = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body,
                              flags=re.S)
            stripped = htmllib.unescape(re.sub(r"<[^>]+>", "\n", stripped))
            text = "\n".join(l.strip() for l in stripped.splitlines() if l.strip())
    if not text:
        return ""
    SYLLABUS_TEXT.mkdir(parents=True, exist_ok=True)
    out = SYLLABUS_TEXT / f"{code}.txt"
    out.write_text(text + "\n")
    return str(out.relative_to(ROOT))


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    rows = canvas_courses()
    # A course the archive says is dropped and Canvas still serves. For the
    # day Canvas lags Banner that is expected and the course is simply held
    # out of every stage; if the archive was a mistake (two partial pages
    # once looked like a drop), this line is the only place that says so,
    # and the remedy is the file move back.
    held = sorted({c for c, _, _ in rows or []} & dropped_codes(EXTRACT_DIR))
    for code in held:
        print(f"  HELD {code} -- archived, Canvas still serves it; if that is "
              f"wrong, move data/extracts/archived/{code}.json back")
    codes = None if rows is None else [code for code, _, _ in rows if code not in held]
    known = {p.stem for p in EXTRACT_DIR.glob("*.json")}

    result = reconcile(codes, load_roster(ROSTER), known)
    if result.refused:
        print(f"  no changes: {result.refused}")
        return 0

    changed = 0
    for code in result.added:
        course_id = next((i for c, i, _ in rows if c == code), "")
        where = cache_syllabus(code, course_id) if not dry else "(dry run)"
        print(f"  NEW  {code}  syllabus -> {where or 'NONE FOUND on Canvas'}")
        print(f"       needs data/extracts/{code}.json -- the scheduled "
              "Claude session writes it")
        changed += 1

    for code, misses in sorted(result.pending.items()):
        print(f"  ...  {code} missing from Canvas ({misses} run(s)) -- "
              "not removed yet")

    for code in result.removed:
        source = EXTRACT_DIR / f"{code}.json"
        print(f"  GONE {code} -- archived, no longer in Canvas")
        if not dry and source.exists():
            ARCHIVE.mkdir(parents=True, exist_ok=True)
            source.rename(ARCHIVE / source.name)
        changed += 1

    if not dry:
        save_roster(result.roster, ROSTER)
    if not changed:
        print("  roster matches Canvas")
    return 10 if changed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
