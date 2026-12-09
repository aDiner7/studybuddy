"""Grade history from Banner's View Grades page.

InsideTrack -> Students -> View My Grades opens a Banner Page Builder page
(`BannerExtensibility/customPage/page/yu_ViewGrade`) whose grid is fed by a
JSON endpoint on the same host:

    /BannerExtensibility/internalPb/virtualDomains.yu_ViewGrade_CourseWork
        ?offset=0&max=100&keylevel=-All-&keyterm=[All]

One row per course taken: term, level, subject, number, section, CRN,
title, midterm grade, final grade, credit hours, earned hours, GPA hours,
quality points. The onboarding agent fetches that JSON from the page in the
student's signed-in browser session and saves it; this module turns it into
`data/grade-history.json` and seeds the GPA card's prior figures.

The prior GPA is Banner's own arithmetic, nothing else: the sum of quality
points over the sum of GPA hours across every row with a final grade,
Torah-studies rows included at the hours Banner gives them. Ari chose the
raw figure on 2026-09-05 over the one-unit morning-session reading in
data/course-credits.json; see the decision.

Rows with no final grade are the term in progress. They are kept in the
history (with any midterm grade) and excluded from the prior GPA.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pydantic import BaseModel

REQUIRED = (
    "SHRTCKN_TERM_CODE", "STVTERM_DESC", "SHRTCKL_LEVL_CODE", "SHRTCKN_SUBJ_CODE",
    "SHRTCKN_CRSE_NUMB", "SHRTCKN_CRN", "SHRTCKN_CRSE_TITLE",
)


class GradeRow(BaseModel):
    term_code: str
    term: str
    level: str                       # UG | UT
    code: str                        # "JTH-1023"
    section: str | None = None
    crn: str
    title: str
    midterm: str | None = None
    final: str | None = None
    credit_hours: float | None = None
    earned_hours: float | None = None
    gpa_hours: float | None = None
    quality_points: float | None = None

    @property
    def is_graded(self) -> bool:
        return self.final is not None


class GradesParseError(ValueError):
    pass


def _num(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        raise GradesParseError(f"not a number: {v!r}")


def parse_course_work(payload) -> list[GradeRow]:
    """Banner's course-work JSON (a list of row objects) into GradeRows.

    Refuses anything that is not a list of objects carrying the Banner
    column names, and a row whose final grade has GPA hours but no quality
    points (or the reverse), because a half row silently skews the average.
    """
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as e:
            raise GradesParseError(f"not JSON: {e}")
    if not isinstance(payload, list):
        raise GradesParseError("expected a JSON list of course-work rows")
    rows: list[GradeRow] = []
    seen: set[tuple[str, str]] = set()
    for i, raw in enumerate(payload, 1):
        if not isinstance(raw, dict):
            raise GradesParseError(f"row {i} is not an object")
        missing = [k for k in REQUIRED if not raw.get(k)]
        if missing:
            raise GradesParseError(f"row {i} lacks {', '.join(missing)}; is this the yu_ViewGrade_CourseWork payload?")
        row = GradeRow(
            term_code=str(raw["SHRTCKN_TERM_CODE"]),
            term=str(raw["STVTERM_DESC"]).strip(),
            level=str(raw["SHRTCKL_LEVL_CODE"]).strip(),
            code=f"{raw['SHRTCKN_SUBJ_CODE'].strip()}-{str(raw['SHRTCKN_CRSE_NUMB']).strip()}",
            section=(str(raw["SHRTCKN_SEQ_NUMB"]).strip() or None) if raw.get("SHRTCKN_SEQ_NUMB") else None,
            crn=str(raw["SHRTCKN_CRN"]).strip(),
            title=str(raw["SHRTCKN_CRSE_TITLE"]).strip(),
            midterm=(str(raw["SFRSTCR_GRDE_CODE_MID"]).strip() or None) if raw.get("SFRSTCR_GRDE_CODE_MID") else None,
            final=(str(raw["SHRTCKG_GRDE_CODE_FINAL"]).strip() or None) if raw.get("SHRTCKG_GRDE_CODE_FINAL") else None,
            credit_hours=_num(raw.get("SHRTCKG_CREDIT_HOURS")),
            earned_hours=_num(raw.get("SHRTCKG_EARN_HOURS")),
            gpa_hours=_num(raw.get("SHRTCKG_GPA_HOURS")),
            quality_points=_num(raw.get("SHRTCKG_QUAL_PTS")),
        )
        key = (row.term_code, row.crn)
        if key in seen:
            raise GradesParseError(f"CRN {row.crn} appears twice in term {row.term}")
        seen.add(key)
        if row.is_graded and ((row.gpa_hours or 0) > 0) != (row.quality_points is not None):
            raise GradesParseError(f"{row.code} {row.term}: GPA hours and quality points disagree")
        rows.append(row)
    if not rows:
        raise GradesParseError("no rows; select '-- All Terms --' and '-- All Levels --' before fetching")
    return rows


@dataclass(frozen=True)
class PriorGpa:
    gpa: float | None
    gpa_hours: float
    quality_points: float
    graded_rows: int


def prior_gpa(rows: list[GradeRow]) -> PriorGpa:
    """Banner's raw cumulative over every row with a final grade."""
    graded = [r for r in rows if r.is_graded and (r.gpa_hours or 0) > 0]
    hours = sum(r.gpa_hours or 0 for r in graded)
    points = sum(r.quality_points or 0 for r in graded)
    return PriorGpa(gpa=round(points / hours, 3) if hours else None,
                    gpa_hours=hours, quality_points=round(points, 3), graded_rows=len(graded))


def seed_gpa_file(gpa_json: dict, prior: PriorGpa, today: date) -> tuple[dict, bool]:
    """Set prior_gpa / prior_credits from Banner; keep everything else."""
    out = json.loads(json.dumps(gpa_json))
    new = {
        "prior_gpa": prior.gpa,
        "prior_credits": prior.gpa_hours,
        "prior_source": (f"Banner View Grades read {today.isoformat()}: {prior.quality_points:g} quality points "
                         f"over {prior.gpa_hours:g} GPA hours across {prior.graded_rows} graded rows. "
                         "A row sum, not the transcript's cumulative: Torah-studies rows count at "
                         "Banner's hours, and a repeated course counts every attempt"),
    }
    changed = any(out.get(k) != v for k, v in new.items())
    out.update(new)
    return out, changed


def history_document(rows: list[GradeRow], prior: PriorGpa, today: date) -> dict:
    return {
        "read_on": today.isoformat(),
        "source": "Banner View Grades (yu_ViewGrade_CourseWork)",
        "prior": {"gpa": prior.gpa, "gpa_hours": prior.gpa_hours,
                  "quality_points": prior.quality_points, "graded_rows": prior.graded_rows},
        "rows": [r.model_dump() for r in rows],
    }


def import_grades(payload, root: Path, today: date, apply: bool) -> tuple[list[GradeRow], PriorGpa, bool]:
    """Parse, compute, and (with apply) write data/grade-history.json and seed data/gpa.json."""
    rows = parse_course_work(payload)
    prior = prior_gpa(rows)
    gpa_path = root / "data" / "gpa.json"
    gpa_json = json.loads(gpa_path.read_text()) if gpa_path.exists() else {}
    seeded, changed = seed_gpa_file(gpa_json, prior, today)
    if apply:
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "data" / "grade-history.json").write_text(json.dumps(history_document(rows, prior, today), indent=2) + "\n")
        if changed or not gpa_path.exists():
            gpa_path.write_text(json.dumps(seeded, indent=2) + "\n")
    return rows, prior, changed
