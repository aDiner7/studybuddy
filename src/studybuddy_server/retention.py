"""Retention: delete private rows that age out (G6 data safety).

Two stores grow without bound and are cheap to refetch, so old rows are
not worth keeping. Both sweeps run as the owner (migration) role from the
worker's daily clock task (`scheduler`), the only engine that sees every
student's rows past row-level security, and only after the day's backup
(docs/retention.md). Deletes are batched so one sweep never holds a long
lock; the cascade from `students` still removes everything on account
deletion regardless.

`canvas_snapshots` is overloaded: most rows are the Canvas ingest cache,
refetched every night and reconciled per course, but a handful of rows at
`canvas_id = 0` hold operational state keyed by endpoint — the extension
link (`extension_sync`, which `uses_extension`/`linked_students` read), the
send counter (`extension_ticket`) and the nightly diff baseline
(`watch_state`). Retention touches *only* the cache endpoints, by an
explicit allowlist, so no operational row is ever deleted and a new one
added later is safe by default; among the cache rows it keeps each
student's latest so a dormant account still has one to show.

A third sweep deletes facts about people older than 12 months
(`person_facts`, decision 2026-10-24): no message may cite them and the
privacy page does not keep them.

`extension_files` holds the bytes a student's Canvas extension posted. An
active student's listing already prunes these every sync (files no longer
listed are deleted, read bytes are nulled), and a file still in the
listing keeps its row without its timestamps moving — so ageing a file by
its own `received_at`/`asked_at` would wrongly delete material still in
use. Instead a student's extension files are dropped only once the student
has not synced (no `extension_sync` listing) within the window; a dormant
account's bytes go, and the extension refetches them if the student
returns.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import Engine, text

log = logging.getLogger(__name__)

SNAPSHOT_DAYS = 90          # STUDYBUDDY_RETENTION_SNAPSHOT_DAYS
EXTENSION_FILE_DAYS = 30    # STUDYBUDDY_RETENTION_EXTENSION_DAYS
BATCH = 1000                # STUDYBUDDY_RETENTION_BATCH; rows per statement

# The refetchable Canvas ingest-cache endpoints (ingest._snapshot). An
# allowlist, not a denylist: an endpoint not named here is never deleted,
# so the operational canvas_id=0 rows (extension_sync, extension_ticket,
# watch_state) and any future state endpoint are preserved by default.
# test_retention asserts this stays in step with the writers.
# posted_files (staging.POSTED_ENDPOINT) is rewritten each night while its course is current.
CACHE_ENDPOINTS = ("courses", "assignments", "assignment_groups", "files", "modules", "announcements", "posted_files")
SYNC_ENDPOINT = "extension_sync"   # == extension.SYNC_ENDPOINT: a student's latest listing

# A cache snapshot is doomed when it is older than the cutoff and is not the
# most recent cache snapshot that student has. DISTINCT ON keeps one id per
# student. Operational endpoints are excluded from both halves.
_SNAPSHOTS = """
WITH keep AS (
    SELECT DISTINCT ON (student_id) id
    FROM canvas_snapshots
    WHERE endpoint = ANY(:cache)
    ORDER BY student_id, fetched_at DESC, id
),
doomed AS (
    SELECT id FROM canvas_snapshots
    WHERE endpoint = ANY(:cache) AND fetched_at < :cutoff AND id NOT IN (SELECT id FROM keep)
    LIMIT :batch
)
DELETE FROM canvas_snapshots WHERE id IN (SELECT id FROM doomed)
"""

# Students whose latest listing is older than the cutoff (or who have no
# listing at all) and still hold files: the dormant accounts whose files go.
# A batch of ids at a time; each student's files are then deleted under their
# own lock (below).
_DORMANT_WITH_FILES = """
SELECT DISTINCT ef.student_id FROM extension_files ef
WHERE NOT EXISTS (
    SELECT 1 FROM canvas_snapshots cs
    WHERE cs.student_id = ef.student_id AND cs.endpoint = :sync AND cs.fetched_at >= :cutoff
)
LIMIT :batch
"""
# Has the student synced since the cutoff? A returning sync between the scan
# and the lock (or between two batches) refreshes this, and then the rest of
# their files stay.
_SYNCED_SINCE = """
SELECT 1 FROM canvas_snapshots
WHERE student_id = :s AND endpoint = :sync AND fetched_at >= :cutoff
"""
# One batch of a student's files. ctid identifies the row within the one
# statement; the table's key is composite, so there is no single id column.
_DELETE_FILES_BATCH = """
DELETE FROM extension_files WHERE ctid IN (
    SELECT ctid FROM extension_files WHERE student_id = :s LIMIT :batch
)
"""


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        log.warning("%s is not an integer (%r); using %d", name, raw, default)
        return default
    return value if value > 0 else default


def _cutoff(now: datetime | None, days: int) -> datetime:
    return (now or datetime.now(tz=timezone.utc)) - timedelta(days=days)


def sweep_snapshots(engine: Engine, now: datetime | None = None,
                    days: int = SNAPSHOT_DAYS, batch: int = BATCH) -> int:
    """Delete cache canvas_snapshots older than `days`, keeping each student's
    latest and never touching an operational endpoint. Returns the number
    deleted. `engine` must be the owner's."""
    cutoff = _cutoff(now, days)
    total = 0
    while True:
        with engine.begin() as c:
            n = c.execute(text(_SNAPSHOTS),
                          {"cutoff": cutoff, "batch": batch, "cache": list(CACHE_ENDPOINTS)}).rowcount
        total += n
        if n < batch:
            return total


def sweep_extension_files(engine: Engine, now: datetime | None = None,
                          days: int = EXTENSION_FILE_DAYS, batch: int = BATCH) -> int:
    """Delete the extension_files of students who have not synced within
    `days`. Each student's files are removed under that student's row lock —
    the same `SELECT ... FOR UPDATE` lock `extension.take_snapshot` takes — and
    only after rechecking the student is still dormant, so a returning sync and
    this deletion never interleave to strand a fresh listing. Returns the number
    deleted. Owner's engine."""
    cutoff = _cutoff(now, days)
    total = 0
    while True:
        with engine.begin() as c:
            sids = c.execute(text(_DORMANT_WITH_FILES),
                             {"cutoff": cutoff, "batch": batch, "sync": SYNC_ENDPOINT}).scalars().all()
        if not sids:
            return total
        for sid in sids:
            while True:                               # this student's files, a batch at a time
                with engine.begin() as c:
                    c.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": sid})
                    if c.execute(text(_SYNCED_SINCE), {"s": sid, "sync": SYNC_ENDPOINT, "cutoff": cutoff}).first():
                        n = 0                         # synced since; leave the rest of their files
                    else:
                        n = c.execute(text(_DELETE_FILES_BATCH), {"s": sid, "batch": batch}).rowcount
                        total += n
                if n < batch:
                    break


def sweep_person_facts(engine: Engine, now: datetime | None = None) -> int:
    """Delete the facts about people older than 12 months, which no message may cite and the privacy page does not
    keep (decision 2026-10-24), dormant students' included. Returns the number deleted. Owner's engine."""
    from studybuddy_server.careers_people import FACT_DAYS
    with engine.begin() as c:
        return c.execute(text("DELETE FROM person_facts WHERE fact_date < CAST(:cutoff AS date)"),
                         {"cutoff": _cutoff(now, FACT_DAYS).date()}).rowcount


def run(engine: Engine, now: datetime | None = None) -> dict[str, int]:
    """One retention pass over every store, with windows and batch size
    from the environment. Called by the worker's daily clock task."""
    batch = _int_env("STUDYBUDDY_RETENTION_BATCH", BATCH)
    snaps = sweep_snapshots(engine, now,
                            days=_int_env("STUDYBUDDY_RETENTION_SNAPSHOT_DAYS", SNAPSHOT_DAYS), batch=batch)
    files = sweep_extension_files(engine, now,
                                  days=_int_env("STUDYBUDDY_RETENTION_EXTENSION_DAYS", EXTENSION_FILE_DAYS), batch=batch)
    return {"snapshots": snaps, "extension_files": files, "person_facts": sweep_person_facts(engine, now)}
