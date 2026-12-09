"""Import the grade history from Banner's View Grades JSON.

    PYTHONPATH=src .venv/bin/python scripts/grades_import.py data/cache/registrar/grades.json
    PYTHONPATH=src .venv/bin/python scripts/grades_import.py data/cache/registrar/grades.json --apply

The input is the JSON list the View Grades page loads its grid from. The
onboarding agent fetches it in the student's signed-in browser session:
open InsideTrack -> Students -> View My Grades, choose "-- All Terms --" and
"-- All Levels --", then fetch, from that page,

    /BannerExtensibility/internalPb/virtualDomains.yu_ViewGrade_CourseWork
        ?offset=0&max=100&keylevel=-All-&keyterm=[All]

and save the response. Without --apply it reports. With --apply it writes
data/grade-history.json and sets prior_gpa / prior_credits in data/gpa.json
to Banner's raw cumulative. Exit 0 = nothing to change, 10 = changes
reported or applied, 1 = the payload could not be parsed.

See src/studybuddy/grades.py and
decisions/2026-09-05-the-gpa-card-starts-from-banners-own-figure.md.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.grades import GradesParseError, import_grades  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("payload", help="saved JSON from the View Grades page")
    ap.add_argument("--apply", action="store_true", help="write the files; default is report only")
    args = ap.parse_args()

    try:
        rows, prior, changed = import_grades(Path(args.payload).read_text(), ROOT, date.today(), apply=args.apply)
    except GradesParseError as e:
        print(f"{args.payload}: {e}", file=sys.stderr)
        return 1

    by_term: dict[str, list] = {}
    for r in rows:
        by_term.setdefault(r.term, []).append(r)
    for term, trs in by_term.items():
        print(term)
        for r in trs:
            grade = r.final or (f"midterm {r.midterm}" if r.midterm else "in progress")
            print(f"  {r.code:<10} {r.title[:34]:<34} {grade:<12} {r.gpa_hours if r.gpa_hours is not None else '-':>4} h  {r.quality_points if r.quality_points is not None else '-':>7} pts")
    print(f"prior GPA (row sum over Banner's graded rows): {prior.gpa} over {prior.gpa_hours:g} GPA hours, {prior.graded_rows} graded rows")

    gpa_path = ROOT / "data" / "gpa.json"
    if gpa_path.exists():
        cur = json.loads(gpa_path.read_text())
        print(f"gpa.json now: prior_gpa={cur.get('prior_gpa')} prior_credits={cur.get('prior_credits')}"
              + ("" if changed else "  (already matches)"))
    if args.apply:
        print("wrote data/grade-history.json" + (" and updated data/gpa.json" if changed else ""))
    elif changed:
        print("re-run with --apply to write data/grade-history.json and update data/gpa.json")
    return 10 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
