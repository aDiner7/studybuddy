"""Is each account working (plan 00-inbox/2026-10-06-account-health-loop-plan.md).

Fixed rules over `admin_health` (migration 0121), no model: the same rows
give the same verdict. Red is a reason code the health loop acts on; amber is
a rule inside its grace window, such as a run whose last call was minutes
ago. An account is its id's first eight characters and counts, never an
email, a refusal's words or the work, so the verdicts can leave the server:

    python -m studybuddy_server.health
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import Engine, text

from studybuddy_server import careers
from studybuddy_server.alert import AGENT_QUIET, CLAIM_ABANDONED, STALLED
from studybuddy_server.db import shared_scope

SETUP_GRACE = timedelta(hours=24)    # a sign-up has a day to link Canvas and connect an agent
RUN_GRACE = timedelta(hours=2)       # a run whose last call is younger than this may still be going
REFUSALS = 3                         # refusals of one tool in a day that make a pattern



@dataclass
class Verdict:
    id8: str
    state: str                       # green, amber or red
    codes: list[str] = field(default_factory=list)
    stage: str = ""                  # the furthest milestone reached
    evidence: dict = field(default_factory=dict)


def _at(v) -> datetime | None:
    return datetime.fromisoformat(v) if isinstance(v, str) else v


def judge(r: dict, now: datetime) -> Verdict:
    ms = list(r.get("milestones") or [])
    offered = [q for q in r["queue"] if q["kind"] not in careers.KINDS or r["careers_on"]]
    waiting = sum(q["n"] for q in offered)
    entered = min((_at(q["oldest"]) for q in offered), default=None)          # the first still waiting went on the queue
    oldest = min((_at(q["idle"]) for q in offered if q["idle"]), default=None)  # ... and the first no live claim holds
    lapsed = min((_at(q["claim_until"]) for q in offered if q["status"] == "claimed" and q["claim_until"]), default=None)
    work, report, used = r["last_work"], r["last_report"], r["agent_used"]
    red: list[str] = []
    amber: list[str] = []

    if now - r["created_at"] > SETUP_GRACE:
        if "canvas_linked" not in ms or not (r["agents"] or "agent_connected" in ms):
            red.append("SETUP_STUCK")
    elif "canvas_linked" not in ms or not (r["agents"] or "agent_connected" in ms):
        amber.append("SETTING_UP")
    # A run that stopped before it said it was done, with work still offered: red until a run reports.
    # Only work that was on the queue when that run called: tonight's staging is not yesterday's cut run.
    if waiting and work and entered <= work and (report is None or report < work):
        code = "FIRST_RUN_CUT" if report is None else "RUN_CUT"
        (amber if now - work < RUN_GRACE else red).append(code)
    # Quiet is no run, read from the run's own calls: opening the dashboard stamps the token as used
    # (137044f7, 2026-10-15: green for days with a note waiting).
    ran = max((t for t in (work, report) if t), default=None)
    if oldest and now - oldest > AGENT_QUIET and (ran is None or now - ran > AGENT_QUIET) \
            and (r["agents"] or "agent_connected" in ms):
        red.append("QUIET")
    elif oldest and now - oldest > STALLED:
        red.append("QUEUE_AGING")
    if lapsed and now - lapsed > CLAIM_ABANDONED:
        red.append("CLAIM_STUCK")
    if any(n >= REFUSALS for n in r["refusals"].values()):
        red.append("REFUSING")
    if r["run_status"] in ("failed", "partial"):
        red.append("NIGHT_FAILED")

    def iso(t):
        return t.isoformat() if t else None
    evidence = {
        "account_state": r["state"], "agents": r["agents"], "agent_used": iso(used),
        "last_work_call": iso(work), "last_report_run": iso(report),
        "waiting": {f"{q['kind']}/{q['status']}": q["n"] for q in offered},
        "oldest_queued": iso(oldest), "refusals_24h": r["refusals"],
        "night": {"status": r["run_status"], "step": r["run_step"], "error_class": r["run_error"],
                  "finished": iso(r["run_finished_at"])},
    }
    return Verdict(str(r["id"])[:8], "red" if red else "amber" if amber else "green",
                   red or amber, ms[-1] if ms else "", evidence)


def verdicts(engine: Engine, now: datetime) -> list[Verdict]:
    """Every living account, one statement, through the billing role's door."""
    with shared_scope(engine) as c:
        rows = [dict(r) for r in c.execute(text("SELECT * FROM admin_health(:now)"), {"now": now}).mappings()]
    return [judge(r, now) for r in rows]


def as_json(vs: list[Verdict], now: datetime) -> str:
    counts = {k: sum(1 for v in vs if v.state == k) for k in ("green", "amber", "red")}
    return json.dumps({"at": now.isoformat(), "counts": counts,
                       "accounts": [asdict(v) for v in vs]}, indent=1)


def page(vs: list[Verdict], emails: dict[str, tuple[str, str]], hidden: str = "") -> str:
    """The admin's Health page: red first, then amber, then green. `emails` maps an id8 to the
    account's id and email, read through admin_accounts, so the page links each row."""
    from studybuddy_server.admin import esc, nav
    order = {"red": 0, "amber": 1, "green": 2}
    rows = "".join(
        f"<tr><td><span class='dot {v.state}' aria-label='{v.state}'>●</span> {v.state}</td>"
        f"<td><a href='/admin/accounts/{esc(emails.get(v.id8, ('', ''))[0])}'>{esc(emails.get(v.id8, ('', v.id8))[1])}</a></td>"
        f"<td>{esc(', '.join(v.codes))}</td><td>{esc(v.stage)}</td>"
        f"<td class=x>{esc(', '.join(f'{k} {n}' for k, n in v.evidence['waiting'].items()) or '-')}</td>"
        f"<td class=x>{esc((v.evidence['last_work_call'] or 'never')[:16])}</td>"
        f"<td class=x>{esc((v.evidence['last_report_run'] or 'never')[:16])}</td></tr>"
        for v in sorted(vs, key=lambda v: order[v.state]))
    counts = " · ".join(f"{sum(1 for v in vs if v.state == k)} {k}" for k in order)
    return (f"<div class=adm>{nav('/admin/health', hidden)}<h1>Health</h1><p class=dim>{counts}. "
            f"Fixed rules over counts, never the work; the health loop reads the same verdicts as JSON.</p>"
            "<table class=admlist><tr><th>State</th><th>Account</th><th>Why</th><th>Reached</th>"
            "<th class=x>Waiting</th><th class=x>Last work (UTC)</th><th class=x>Last report_run (UTC)</th></tr>"
            f"{rows}</table></div>")


def main() -> int:
    from datetime import timezone

    from studybuddy_server.db import migrate_engine
    now = datetime.now(timezone.utc)
    print(as_json(verdicts(migrate_engine(), now), now))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
