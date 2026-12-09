"""The fifty-label test (decision 2026-10-01, Jev scores job postings on the
server): does Jev agree with the student's own Right for me / Not for me at
least as often as Haiku does. Run where the leads are:

    python -m studybuddy_server.scorer_compare <email>

Both are asked afresh about every labelled lead, since the stored answer is
whichever sorted it. A sorter agrees with a yes when it does not hide the
job, and with a no when it hides it. Nothing is stored. Admins only: it is
the owner's test on their own labels, so anyone else is refused before a
request is made.
"""
from __future__ import annotations

import os
import sys
import uuid
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.engine import Engine

from studybuddy_server import careers, jev, scorer
from studybuddy_server.db import student_scope

PER_MILLION_IN = 0.042          # TypeSafe's list price, 2026-10-01; output is free


def compare(engine: Engine, sid: uuid.UUID, client: jev.Jev, api: Any, admins: tuple[str, ...]) -> dict:
    """Print each labelled lead with both sorters' bands, then who agreed how
    often and what the run cost. Returns the counts as (agreed, answered)."""
    with engine.connect() as c:
        email = c.execute(text("SELECT email FROM students WHERE id = :s"), {"s": sid}).scalar()
    if (email or "").lower() not in admins:
        raise SystemExit("not an admin's account: the comparison is an admin's own")
    with student_scope(engine, sid) as c:
        raw = c.execute(text("SELECT careers_profile FROM preferences WHERE student_id = :s"), {"s": sid}).scalar()
        rows = c.execute(text(
            "SELECT title, company, place, left(posting, :t) AS text, label FROM job_leads "
            "WHERE student_id = :s AND label IS NOT NULL ORDER BY received_at"), {"s": sid, "t": careers.TEXT_SENT}).all()
    profile = careers._profile(raw)
    if profile is None:
        raise SystemExit("no search saved on /careers: there is nothing to sort against")
    jobs = [{"title": r.title, "company": r.company, "place": r.place, **({"text": r.text} if r.text else {})} for r in rows]
    theirs: list[dict | None] = []
    try:
        for start in range(0, len(jobs), scorer.BATCH):
            theirs.extend(scorer.haiku_leads(api, profile, jobs[start:start + scorer.BATCH], split=True))
    except Exception as exc:                                    # noqa: BLE001 - print what there is, not a traceback
        print(f"Haiku stopped: {type(exc).__name__}")
    theirs += [None] * (len(jobs) - len(theirs))
    haiku, ours, both, stopped = [0, 0], [0, 0], 0, None
    for r, job, their in zip(rows, jobs, theirs):
        if stopped is None:
            try:
                answer = jev.score_leads(client, profile, [job])[0]
            except jev.JevError as exc:
                answer = None
                if exc.status not in jev.REFUSED:                # a refusal is that lead's alone: the next is still asked
                    stopped = str(exc)
            except httpx.HTTPError as exc:                       # print what there is, not a traceback
                answer, stopped = None, f"TypeSafe did not answer ({type(exc).__name__})"
        else:
            answer = None
        bands = [scorer.verdict(score, profile.kinds)[0] if score else None for score in (their, answer)]
        if all(bands):                  # a lead only one of them answered says nothing about which is better
            both += 1
            for band, tally in zip(bands, (haiku, ours)):
                tally[1] += 1
                tally[0] += (band != "hide") == r.label
        bands = [b or "-" for b in bands]
        print(f"  {'yes' if r.label else 'no ':3}  haiku {bands[0]:5}  jev {bands[1]:5}  {r.title} at {r.company}")
    if stopped:
        print(f"stopped: {stopped}")
    print(f"{len(rows)} labelled lead(s); counted on the {both} lead(s) both answered")
    print(f"Haiku agreed with you on {haiku[0]} of {haiku[1]}")
    print(f"Jev agreed with you on {ours[0]} of {ours[1]}")
    print(f"Jev: {client.requests} request(s), {client.input_tokens} tokens in, "
          f"${client.input_tokens * PER_MILLION_IN / 1e6:.5f} at list price")
    return {"labelled": len(rows), "both": both, "haiku": tuple(haiku), "jev": tuple(ours)}


def main() -> int:
    from studybuddy_server.db import migrate_engine
    from studybuddy_server.settings import ServerSettings
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m studybuddy_server.scorer_compare <email>")
    key = os.environ.get("TYPESAFE_API_KEY", "")
    if not key:
        raise SystemExit("TYPESAFE_API_KEY is not set")
    import anthropic
    engine = migrate_engine()
    with engine.connect() as c:
        ids = c.execute(text("SELECT id FROM students WHERE lower(email) = :e"), {"e": sys.argv[1].lower()}).scalars().all()
    if len(ids) != 1:
        raise SystemExit(f"{len(ids)} accounts have that email; one is needed")
    compare(engine, ids[0], jev.Jev(key), anthropic.Anthropic(), ServerSettings.from_env().admin_emails)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
