"""Interviews per hour across every student, for Ari (plan 2026-10-12, M1): counts only, no name, no company, no
email. Run on Fly by the owner role, which reads every student's rows:

    python -m studybuddy_server.careers_results
    python -m studybuddy_server.careers_results --funnel      # where students drop off on the way to an offer
"""
from __future__ import annotations

import sys

from sqlalchemy import Engine, text

from studybuddy_server import careers_mcp


def show(engine: Engine, only: list | None = None) -> None:
    """`only`: these students alone (a test's own), else every student with an application."""
    total = {"students": 0, "applications": 0, "minutes": 0.0, "interviews": 0}
    split: dict[str, dict[str, dict[str, int]]] = {}
    with engine.connect() as c:
        sids = only if only is not None else c.execute(text(
            "SELECT DISTINCT student_id FROM job_leads WHERE sent_at IS NOT NULL")).scalars().all()
        for sid in sids:
            got = careers_mcp.results(c, sid)
            total["students"] += 1
            total["applications"] += got["applications"]
            total["minutes"] += got["minutes"]
            total["interviews"] += got["interviews"]
            for name in ("by_source", "cover_letter", "warm"):
                for bucket, row in got[name].items():
                    into = split.setdefault(name, {}).setdefault(bucket, {"applications": 0, "interviews": 0})
                    into["applications"] += row["applications"]
                    into["interviews"] += row["interviews"]
    hours = total["minutes"] / 60
    per = f"{total['interviews'] / hours:.2f}" if hours else "-"
    print(f"{total['students']} students, {total['applications']} applications, {hours:.1f} hours, "
          f"{total['interviews']} interviews, {per} interviews per hour")
    for name, buckets in sorted(split.items()):
        for bucket, row in sorted(buckets.items()):
            print(f"  {name}={bucket}: {row['applications']} applications, {row['interviews']} interviews")


# Where students drop off on the way to an offer (plan 2026-10-12, step 8): each step counts the students who reached
# it, owner-side, counts only.
_FUNNEL = (
    ("careers on", "SELECT student_id FROM preferences WHERE careers_on"),
    # Set up as careers_mcp._missing says it: a search, and a resume with its lines confirmed (Codex, PR 217).
    ("set up (resume, search, lines confirmed)",
     "SELECT p.student_id FROM preferences p JOIN resumes r ON r.student_id = p.student_id "
     "WHERE p.careers_on AND p.careers_profile IS NOT NULL "
     "AND jsonb_array_length(r.confirmed) + jsonb_array_length(coalesce(r.extras, '[]'::jsonb)) > 0"),
    ("first application written", "SELECT w.student_id FROM work_items w JOIN submissions s ON s.item_id = w.id "
                                  "WHERE w.kind = 'tailored_resume'"),
    ("first application sent", "SELECT student_id FROM job_leads WHERE sent_at IS NOT NULL"),
    ("first interview", "SELECT student_id FROM job_outcomes WHERE outcome IN ('interview', 'offer')"),
    ("first offer", "SELECT student_id FROM job_outcomes WHERE outcome = 'offer'"),
)


def funnel(engine: Engine, only: list | None = None) -> list[tuple[str, int]]:
    """(step, students who reached it), in order. `only`: these students alone (a test's own)."""
    out = []
    with engine.connect() as c:
        for name, sql in _FUNNEL:
            ids = set(c.execute(text(sql)).scalars())
            out.append((name, len(ids if only is None else ids & set(only))))
    return out


def set_up_minutes(engine: Engine, only: list | None = None) -> tuple[float | None, float | None]:
    """Median minutes from Careers on to set up, and from set up to the first application written (step 9)."""
    from statistics import median
    with engine.connect() as c:
        rows = c.execute(text(
            "SELECT p.student_id, (p.careers_plan->>'started_at')::timestamptz AS started, "
            "(p.careers_plan->>'set_up_at')::timestamptz AS set_up, (SELECT min(s.created_at) FROM work_items w "
            "JOIN submissions s ON s.item_id = w.id WHERE w.student_id = p.student_id AND w.kind = 'tailored_resume') "
            "AS first FROM preferences p WHERE p.careers_plan ? 'set_up_at'")).all()
    rows = [r for r in rows if only is None or r.student_id in set(only)]
    on = [(r.set_up - r.started).total_seconds() / 60 for r in rows if r.started and r.set_up]
    first = [(r.first - r.set_up).total_seconds() / 60 for r in rows if r.first and r.set_up and r.first >= r.set_up]
    return (round(median(on)) if on else None), (round(median(first)) if first else None)


def fields_left(engine: Engine, only: list | None = None) -> float | None:
    """Median fields the agent left for the student per form it reported filling (step 12): the count that should fall
    as the standard answers cover more of what forms ask."""
    from statistics import median
    with engine.connect() as c:
        # Only a form the agent filled something in: an attempt stopped at a sign-in, with nothing filled and nothing
        # named as left, is not a form with no fields left (Codex, PR 225).
        rows = c.execute(text("SELECT student_id, jsonb_array_length(coalesce(fill->'left', '[]'::jsonb)) AS n "
                              "FROM job_leads WHERE jsonb_array_length(coalesce(fill->'filled', '[]'::jsonb)) > 0")).all()
    n = [r.n for r in rows if only is None or r.student_id in set(only)]
    return median(n) if n else None


def show_funnel(engine: Engine, only: list | None = None) -> None:
    before = None
    for name, n in funnel(engine, only):
        drop = "" if before in (None, 0) else f"  ({round(100 * (before - n) / before)}% fewer than the step before)"
        print(f"{name}: {n}{drop}")
        before = n
    on, first = set_up_minutes(engine, only)
    print(f"median minutes, Careers on to set up: {'-' if on is None else on}")
    print(f"median minutes, set up to first application written: {'-' if first is None else first}")
    left = fields_left(engine, only)
    print(f"median fields left for the student per filled form: {'-' if left is None else left}")


def main() -> int:
    from studybuddy_server.db import migrate_engine
    if "--funnel" in sys.argv[1:]:
        show_funnel(migrate_engine())
    else:
        show(migrate_engine())
    return 0


if __name__ == "__main__":
    sys.exit(main())
