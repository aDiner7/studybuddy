"""How often a deadline beats the night (decision 2026-10-17, the relay decision, item 2).

    python -m studybuddy_server.late_deadlines                 # the last 60 days
    python -m studybuddy_server.late_deadlines --since 2026-09-01

StudyBuddy reads Canvas in the nightly refresh and the agent writes at its next run, so an
assignment posted in the morning and due that night is never drafted. This counts those,
over every student's draftable Canvas assignments due in the window, before anything is
built for the day (a daytime Canvas poll, the tool-call line, an afternoon check).

An assignment is visible from the latest of its Canvas `created_at`, its `unlock_at` and
the student's sign-up. It is reached when, after the first nightly refresh following
that, the agent took any item (`get_item`) before the deadline. Each one falls in exactly
one bucket:

- drafted:        a StudyBuddy draft existed by the deadline
- not_reached:    no agent run reached it before the deadline (what the day would fix);
                  split by whether the student handed it in themselves
- reached:        an agent run came in time but no draft was written by the deadline

Counts and hour buckets only: no titles, no names, no emails. Runs as the owner, read
only, like the other maintenance commands.
"""
from __future__ import annotations

import argparse
import bisect
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from sqlalchemy import Engine, text

from studybuddy.homework import undraftable_reason

WINDOWS = ((12, "under 12h"), (24, "12-24h"), (48, "24-48h"))   # visible-to-due, for not_reached


def _ts(v: Any) -> datetime | None:
    if not v:
        return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def _after(times: list[datetime], t: datetime) -> datetime | None:
    """The first of sorted `times` strictly after t."""
    i = bisect.bisect_right(times, t)
    return times[i] if i < len(times) else None


def window(hours: float) -> str:
    for edge, name in WINDOWS:
        if hours < edge:
            return name
    return "48h or more"


def classify(a: dict, joined: datetime, nights: list[datetime], agent: list[datetime],
             drafted_at: datetime | None) -> tuple[str, float] | None:
    """One assignment's bucket and its visible-to-due hours, or None when it is not counted.

    `nights` are the student's nightly refresh starts and `agent` their get_item calls,
    both sorted ascending."""
    due = _ts(a.get("due_at"))
    if due is None or undraftable_reason(a):
        return None
    visible = max(t for t in (_ts(a.get("created_at")), _ts(a.get("unlock_at")), joined) if t)
    if visible >= due:
        return None
    hours = (due - visible).total_seconds() / 3600
    if drafted_at is not None and drafted_at <= due:
        return "drafted", hours
    night = _after(nights, visible)
    run = _after(agent, night) if night else None
    if run is None or run >= due:
        sub = a.get("submission") or {}
        mine = sub.get("submitted_at") and sub.get("workflow_state") in ("submitted", "graded")
        return ("not_reached_handed_in" if mine else "not_reached_not_handed_in"), hours
    return "reached", hours


@dataclass
class Report:
    students: int = 0
    counted: int = 0
    buckets: Counter = field(default_factory=Counter)
    windows: Counter = field(default_factory=Counter)      # not_reached only

    def add(self, got: tuple[str, float] | None) -> None:
        if got is None:
            return
        bucket, hours = got
        self.counted += 1
        self.buckets[bucket] += 1
        if bucket.startswith("not_reached"):
            self.windows[window(hours)] += 1

    def lines(self, since: datetime, until: datetime) -> list[str]:
        missed = self.buckets["not_reached_handed_in"] + self.buckets["not_reached_not_handed_in"]
        out = [f"Draftable assignments due {since.date()} to {until.date()}: {self.counted} "
               f"across {self.students} student(s)",
               f"  drafted by StudyBuddy in time:            {self.buckets['drafted']}",
               f"  an agent run came, no draft in time: {self.buckets['reached']}",
               f"  no agent run before the deadline:    {missed}",
               f"    handed in by the student:          {self.buckets['not_reached_handed_in']}",
               f"    not handed in:                     {self.buckets['not_reached_not_handed_in']}"]
        if missed:
            out.append("  visible-to-due for those: " + ", ".join(
                f"{name} {self.windows[name]}" for name in [n for _, n in WINDOWS] + ["48h or more"]))
        return out


def gather(owner: Engine, since: datetime, until: datetime) -> Report:
    """Read every live student's assignments due in [since, until) and count them."""
    rep = Report()
    with owner.begin() as c:
        students = c.execute(text(
            "SELECT id, created_at FROM students WHERE state <> 'deleted' ORDER BY created_at")).all()
        for sid, joined in students:
            rows = c.execute(text(
                "SELECT payload FROM canvas_snapshots WHERE student_id = :s AND endpoint = 'assignments' "
                "AND (payload->>'due_at')::timestamptz >= :a AND (payload->>'due_at')::timestamptz < :b"),
                {"s": sid, "a": since, "b": until}).scalars().all()
            if not rows:
                continue
            rep.students += 1
            nights = [r for (r,) in c.execute(text(
                "SELECT started_at FROM runs WHERE student_id = :s AND kind = 'nightly' "
                "AND status IN ('ok', 'partial') ORDER BY started_at"), {"s": sid})]
            agent = [r for (r,) in c.execute(text(
                "SELECT at FROM agent_calls WHERE student_id = :s AND tool = 'get_item' AND ok ORDER BY at"),
                {"s": sid})]
            drafts = dict(c.execute(text(
                "SELECT w.brief->>'canvas_url', min(x.created_at) FROM work_items w "
                "JOIN submissions x ON x.item_id = w.id "
                "WHERE w.student_id = :s AND w.kind = 'homework' AND w.brief ? 'canvas_url' "
                "GROUP BY 1"), {"s": sid}).all())
            for a in rows:
                rep.add(classify(a, _ts(joined), nights, agent, drafts.get(a.get("html_url"))))
    return rep


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Count deadlines that beat the night run.")
    ap.add_argument("--since", help="first due date counted, YYYY-MM-DD (default: 60 days ago)")
    args = ap.parse_args(list(argv) if argv is not None else None)
    until = datetime.now(timezone.utc)
    since = (datetime.fromisoformat(args.since).replace(tzinfo=timezone.utc) if args.since
             else until - timedelta(days=60))
    from studybuddy_server.db import migrate_engine
    for line in gather(migrate_engine(), since, until).lines(since, until):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
