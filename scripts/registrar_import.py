"""Import the registrar's schedule from saved Banner page text.

    PYTHONPATH=src .venv/bin/python scripts/registrar_import.py data/cache/registrar/*.txt
    PYTHONPATH=src .venv/bin/python scripts/registrar_import.py data/cache/registrar/*.txt --apply

One file per term: the full page text of Banner's View Registration
Information page with the Schedule Details tab open (the onboarding agent
saves it from the browser; a student can also select-all, copy, and paste
it into a file). Without --apply it only reports what would change. With
--apply it writes data/registrar-schedule.json and seeds
data/extracts/<CODE>.json, data/course-credits.json and
data/course-instructors.json. Exit 0 = nothing to change, 10 = changes
reported or applied, 1 = a page could not be parsed.

See src/studybuddy/registrar.py and
decisions/2026-09-05-the-agent-reads-the-registrar-page-nobody-retypes-it.md.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.registrar import RegistrarParseError, parse_schedule_page, seed_files  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pages", nargs="+", help="saved page text, one file per term")
    ap.add_argument("--apply", action="store_true", help="write the files; default is report only")
    ap.add_argument("--trust-extract", action="append", default=[], metavar="CODE",
                    help="keep this course's existing meeting times; the student has confirmed the registrar is stale")
    args = ap.parse_args()

    regs = []
    for p in args.pages:
        try:
            page = parse_schedule_page(Path(p).read_text())
        except RegistrarParseError as e:
            print(f"{p}: {e}", file=sys.stderr)
            return 1
        print(f"{p}: {page[0].term if page else '?'}: {len(page)} registration(s)")
        regs.extend(page)

    for r in regs:
        blocks = "; ".join(
            f"{''.join(b.days)} {b.start}-{b.end} {b.building or ''} {b.room or ''}".strip()
            for b in r.meetings) or "no meeting times"
        print(f"  {r.code:<10} {r.status:<10} {r.credit_hours:g} cr  {blocks}  [{r.primary_instructor or 'no instructor'}]")

    out = ROOT / "data" / "registrar-schedule.json"
    # A page for a term that is over is the wrong page: applying it would seed
    # last spring's courses and rewrite the morning group. Refuse before any
    # write, dry run included, so the report never shows it as sane.
    today = date.today()
    for term in sorted({r.term for r in regs}):
        ends = [r.class_end for r in regs if r.term == term and r.class_end]
        if ends and max(ends) < today.isoformat():
            print(f"{term}: every registration ended by {max(ends)} -- this is not a current term; "
                  "select the current term in Banner and save that page", file=sys.stderr)
            return 1

    # A drop is judged only when EVERY term of the previous snapshot was read
    # this run. With one page missing, a course that moved between terms
    # would look dropped from the one that was read.
    previous: set[str] = set()
    if out.exists():
        prior = json.loads(out.read_text()).get("registrations", [])
        terms_read = {r.term for r in regs}
        unread = sorted({r["term"] for r in prior if r.get("status") == "Registered"} - terms_read)
        if unread:
            print(f"drops not judged: {', '.join(unread)} not read this run")
        else:
            previous = {r["code"] for r in prior if r.get("status") == "Registered"}
    rep = seed_files(regs, ROOT, today, apply=args.apply, trust_extract=set(args.trust_extract),
                     previous_codes=previous)
    if args.apply:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"read_on": today.isoformat(),
                                   "registrations": [r.model_dump() for r in regs]}, indent=2) + "\n")
        print(f"wrote {out.relative_to(ROOT)}")
        # The sweep's "Canvas moved, re-read Banner" request is now answered.
        (ROOT / "data" / "cache" / "registrar" / "reread-requested").unlink(missing_ok=True)

    verb = "" if args.apply else " (would be)"
    for label, items in (("created", rep.created), ("updated", rep.updated), ("unchanged", rep.unchanged)):
        if items:
            print(f"extracts {label}{verb if label != 'unchanged' else ''}: {', '.join(items)}")
    for c in rep.changes:
        print(f"changed: {c}")
    for code in args.trust_extract:
        print(f"trusted the extract over the registrar: {code}")
    for s in rep.skipped:
        print(f"skipped: {s}")
    if rep.dropped:
        print(f"extracts archived{verb} (registered before, not now): {', '.join(rep.dropped)}")
    for n in rep.notes:
        print(f"note: {n}")
    changed = rep.created or rep.updated or rep.dropped or rep.notes
    if not args.apply and changed:
        print("re-run with --apply to write these, then scripts/regen_zman_dates.py for class dates")
    return 10 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
