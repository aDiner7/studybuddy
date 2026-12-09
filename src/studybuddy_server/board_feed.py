"""Careers watches public job boards (plan 2026-10-11, F1).

Once a night `sweep` reads each watched board, the seed list (companies whose
internships SimplifyJobs' public list links to a board StudyBuddy reads) and
every board `job_boards` already knows (on six vendors since 2026-10-19), and keeps the early-career postings
in the shared `board_postings`. Then `pull`, for one student and with no
request, turns the new ones that fit their search into leads with their
posting attached: at most PER_NIGHT a night and PER_MONTH a month, the
companies the student named first. From there a board lead takes the same
path as an alert's: the first cut, the fit, the pack, the fill, and the
student presses Submit (decision 2026-10-01).
"""
from __future__ import annotations

import json
import logging
import random
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import Engine, text

from studybuddy_server import boards, careers, events, scorer
from studybuddy_server.db import shared_scope, student_scope

log = logging.getLogger(__name__)

SEED_FILE = boards.SEED_FILE
PER_NIGHT = 20          # new board leads a student takes in a day: each may cost a first-cut call
PER_MONTH = 300         # and in a calendar month, so the first cut's bill has a ceiling
NEW_DAYS = 3            # a posting first seen this recently is new
GONE_DAYS = 7           # a posting no board has shown for this long is forgotten
READERS = 8             # boards read at once
SWEEP_SECONDS = 20 * 60  # after this no board is started: the sweep runs in the worker's loop, before the nights
LISTS_WITHOUT_WORDS = ("smartrecruiters", "bamboohr", "workday")   # boards whose list has no posting's words: one request each
NAMED_LOOKUPS = 100     # companies students named whose board is looked for in a night (decision 2026-10-20)
NAMED_RETRY_DAYS = 30   # a named company found to keep no board is looked for again after this
NAMED_SECONDS = SWEEP_SECONDS // 4   # the lookups' share of the sweep's time, before any board is read

_UPSERT = text(
    "INSERT INTO board_postings (url, vendor, slug, company, title, place, posting) "
    "VALUES (:u, :v, :g, :c, :t, :p, :x) ON CONFLICT (url) DO UPDATE SET title = EXCLUDED.title, "
    "place = EXCLUDED.place, posting = EXCLUDED.posting, last_seen = now()")


def _watched(engine: Engine, seed: list) -> list[tuple[str, str, str]]:
    """(vendor, slug, company) once each: the seed list and every board a company is known to keep."""
    with shared_scope(engine) as c:
        known = c.execute(text("SELECT vendor, slug, company_key FROM job_boards WHERE vendor IS NOT NULL")).all()
    got: dict[tuple[str, str], tuple[str, str]] = {}
    for vendor, slug, company in [*seed, *known]:
        if boards.valid(vendor, slug):
            # A SmartRecruiters company spelt two ways (WesternDigital, westerndigital) is one board, read once.
            got.setdefault((vendor, slug.lower() if vendor == "smartrecruiters" else slug), (slug, str(company)[:200]))
    # Shuffled the same way all night and another way the next (2026-10-19): a sweep cut off at SWEEP_SECONDS
    # leaves different boards unread each night, never the same last vendor in the sort.
    watch = [(v, s, c) for (v, _k), (s, c) in sorted(got.items())]
    random.Random(datetime.now(timezone.utc).date().toordinal()).shuffle(watch)
    return watch


def learn_named(engine: Engine, get: Any, until: float, seeded: dict | None = None) -> dict:
    """Find the public board of each company a student named that StudyBuddy does not know yet (decision 2026-10-20),
    so tonight's sweep reads it and every night after: how many were looked for and found. At most NAMED_LOOKUPS a
    night; a company found to keep none is asked again after NAMED_RETRY_DAYS. A company whose vendors could not
    answer is left unrecorded, to be asked the next night. Names only: never who named them. A company the seed
    list watches is not looked for (2026-11-10)."""
    with shared_scope(engine) as c:
        names = list(c.execute(text("SELECT careers_named_companies()")).scalars())
        keys = {boards.key(n): n for n in names if boards.key(n)}
        fresh = set(c.execute(text(
            "SELECT company_key FROM job_boards WHERE company_key = ANY(:k) AND (vendor IS NOT NULL "
            "OR checked_at > now() - make_interval(days => :d))"), {"k": list(keys), "d": NAMED_RETRY_DAYS}).scalars())
    todo = [(k, n) for k, n in sorted(keys.items()) if k not in fresh and k not in (seeded or {})]
    # Shuffled another way each night, as the watch list is: companies whose vendors keep failing are not looked
    # for first every night, so they never starve the rest of the cap (review, 2026-10-20).
    random.Random(datetime.now(timezone.utc).date().toordinal()).shuffle(todo)
    todo = todo[:NAMED_LOOKUPS]

    def one(job: tuple[str, str]) -> tuple[str, tuple[str, str] | None, bool]:
        if time.monotonic() > until:
            return job[0], None, False
        try:
            got = boards.find(get, job[1], until=until, empty=True)
        except (boards.Unreachable, httpx.HTTPError, ValueError):
            return job[0], None, False
        return job[0], (got[0], got[1]) if got else None, True

    with ThreadPoolExecutor(READERS) as pool:
        answers = [a for a in pool.map(one, todo) if a[2]]
    if answers:
        with shared_scope(engine) as c:
            c.execute(text("INSERT INTO job_boards (company_key, vendor, slug) VALUES (:k, :v, :g) "
                           "ON CONFLICT (company_key) DO UPDATE SET vendor = EXCLUDED.vendor, slug = EXCLUDED.slug, "
                           "checked_at = now() WHERE job_boards.vendor IS NULL"),
                      [{"k": k, "v": b[0] if b else None, "g": b[1] if b else None} for k, b, _ in answers])
    return {"looked": len(answers), "found": sum(1 for _, b, _ in answers if b)}


def sweep(engine: Engine, get: Any = None, seed: list | None = None) -> dict:
    """Read every watched board once and keep its early-career postings: how
    many boards were read, postings kept, and boards that could not be
    reached. The requests are made outside any transaction; a board that
    cannot be reached is skipped tonight and its postings kept until GONE_DAYS."""
    get = get or boards.getter()
    seed = json.loads(SEED_FILE.read_text()) if seed is None else seed
    start = time.monotonic()
    named = learn_named(engine, get, start + min(NAMED_SECONDS, SWEEP_SECONDS), boards.seeded(seed))      # before the watch list: tonight reads what it finds
    watch = _watched(engine, seed)

    until = start + SWEEP_SECONDS

    with shared_scope(engine) as c:
        # A posting already kept from a board that lists jobs without their words is not asked for them again.
        known = set(c.execute(text("SELECT url FROM board_postings WHERE vendor = ANY(:v)"),
                              {"v": list(LISTS_WITHOUT_WORDS)}).scalars())

    def one(board: tuple[str, str, str]) -> tuple[tuple[str, str, str], list | None, list]:
        if time.monotonic() > until:
            return board, None, []
        try:
            postings = boards.read(get, board[0], board[1], until) or []
        except (boards.Unreachable, httpx.HTTPError, ValueError):
            return board, None, []
        early = [p for p in postings if p.url.startswith("https://") and scorer.early_title(p.title)]
        if board[0] not in LISTS_WITHOUT_WORDS:
            return board, [(p, p.text) for p in early], []
        # Words asked for one posting at a time, here on the reader's thread, and at most DETAILS a board a night:
        # the rest are asked for the next night.
        got = []
        for p in [p for p in early if p.url not in known][:boards.DETAILS]:
            if time.monotonic() > until:      # the sweep's limit holds inside a board too (review, 2026-10-19)
                break
            words = p.text
            if words:
                got.append((p, words))
        return board, got, [p.url for p in early if p.url in known]

    with ThreadPoolExecutor(READERS) as pool:
        answers = list(pool.map(one, watch))
    kept = unreachable = 0
    for (vendor, slug, company), postings, still in answers:
        if postings is None:
            unreachable += 1
            continue
        rows = [{"u": p.url, "v": vendor, "g": slug, "c": company, "t": p.title, "p": p.place, "x": words}
                for p, words in postings]
        if rows or still:
            with shared_scope(engine) as c:
                if rows:
                    c.execute(_UPSERT, rows)
                if still:
                    c.execute(text("UPDATE board_postings SET last_seen = now() WHERE url = ANY(:u)"), {"u": still})
            kept += len(rows) + len(still)
    with shared_scope(engine) as c:
        c.execute(text("DELETE FROM board_postings WHERE last_seen < now() - make_interval(days => :d)"), {"d": GONE_DAYS})
    log.info("board sweep: %d boards, %d postings kept, %d unreachable, %d named looked for, %d found", len(watch),
             kept, unreachable, named["looked"], named["found"])
    return {"boards": len(watch), "kept": kept, "unreachable": unreachable, "named": named}


def _named(profile: scorer.Profile) -> list[str]:
    return [w.strip().lower() for w in re.split(r"[;,]", profile.companies) if len(w.strip()) > 1]


def pull(engine: Engine, sid: uuid.UUID) -> int:
    """Turn the new board postings that fit the student's search into leads, with no request: how many."""
    with student_scope(engine, sid) as c:
        careers.careers_lock(c, sid)          # before a write to several leads: close writes several too (Codex pass 7)
        # A board lead the student never acted on goes as an alert's does, whether or not Careers is still on.
        c.execute(text("DELETE FROM job_leads l WHERE l.student_id = :s AND l.source = 'board' "
                       f"AND l.received_at < now() - make_interval(days => :d) AND {careers._NOT_KEPT}"),
                  {"s": sid, "d": careers.KEEP_DAYS})
        pref = c.execute(text("SELECT careers_on, careers_profile FROM preferences WHERE student_id = :s"), {"s": sid}).first()
        profile = careers._profile(pref.careers_profile) if pref is not None and pref.careers_on else None
        if profile is None:
            return 0
        # The night and a whoami may pull at once: one waits for the other, so the caps count what it wrote (Codex).
        c.execute(text("SELECT pg_advisory_xact_lock(hashtext('board_pull'), hashtext(CAST(:s AS text)))"), {"s": sid})
        day, month = c.execute(text(
            "SELECT count(*) FILTER (WHERE received_at >= now() - interval '1 day'), "
            "count(*) FILTER (WHERE received_at >= date_trunc('month', now())) "
            "FROM job_leads WHERE student_id = :s AND source = 'board'"), {"s": sid}).one()
        room = min(PER_NIGHT - day, PER_MONTH - month)
        if room <= 0:
            return 0
        rows = c.execute(text(
            "SELECT b.url, b.company, b.title, b.place, b.posting FROM board_postings b "
            "WHERE b.first_seen >= now() - make_interval(days => :d) AND NOT EXISTS (SELECT 1 FROM job_leads l "
            "WHERE l.student_id = :s AND (l.posting_url = b.url OR l.link = b.url)) ORDER BY b.first_seen DESC, b.url"),
            {"s": sid, "d": NEW_DAYS}).all()
        named = _named(profile)
        fit = [r for r in rows if scorer.early(profile, r.title, r.place)]
        fit.sort(key=lambda r: not any(n in r.company.lower() for n in named))      # stable: newest first within each
        now = datetime.now(timezone.utc)
        new = [{"s": sid, "k": "b:" + careers._hash(r.url), "t": r.title[:300], "c": r.company[:200], "p": r.place[:200],
                "u": r.url, "x": r.posting, "r": now} for r in fit[:room]]
        made = []
        if new:
            # RETURNING: a lead already held under this key (the same posting pulled twice) is not an arrival.
            # One statement per lead: an executemany of a text() INSERT ... RETURNING returns no rows
            # (ResourceClosedError, found in integration testing 2026-11-04), and a pull is bounded
            # by the night's room, so the loop costs little.
            stmt = text(
                "INSERT INTO job_leads (student_id, lead_key, title, company, place, link, source, posting, posting_url, "
                "posting_source, received_at) VALUES (:s, :k, :t, :c, :p, :u, 'board', :x, :u, 'board', :r) "
                "ON CONFLICT (student_id, lead_key) DO NOTHING RETURNING lead_key, title, company")
            made = [row for lead in new if (row := c.execute(stmt, lead).first()) is not None]
            if made:
                # One event for the pull (EVENTS.md): the feed is a knock, and the agent re-reads the leads.
                events.emit(c, sid, "careers.lead",
                            f"New job lead: {made[0].title} at {made[0].company}" if len(made) == 1
                            else f"{len(made)} new job leads from the boards",
                            ref=made[0].lead_key)
    return len(made)
