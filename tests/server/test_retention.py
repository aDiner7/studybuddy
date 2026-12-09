"""Retention deletes aged rows and keeps the right ones (G6 data safety).

The sweeps run over the whole table as the owner. Every other test seeds
canvas_snapshots and extension_files with the default `now()` timestamp, so
those rows are always inside the window and no sweep here touches them; the
only aged rows in the database are the ones these tests plant.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import Engine, text

from studybuddy_server import extension, ingest, retention

NOW = datetime(2026, 10, 22, 12, 0, tzinfo=timezone.utc)


def _snap(engine: Engine, sid: uuid.UUID, endpoint: str, canvas_id: int, age_days: int) -> None:
    with engine.begin() as c:
        c.execute(text(
            "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, payload, fetched_at) "
            "VALUES (:s, :e, :cid, '{}', :t)"),
            {"s": sid, "e": endpoint, "cid": canvas_id, "t": NOW - timedelta(days=age_days)})


def _rows(engine: Engine, sid: uuid.UUID) -> set[tuple[str, int]]:
    with engine.begin() as c:
        return {(r.endpoint, r.canvas_id) for r in c.execute(text(
            "SELECT endpoint, canvas_id FROM canvas_snapshots WHERE student_id = :s"), {"s": sid})}


def _ext(engine: Engine, sid: uuid.UUID, key: str) -> None:
    with engine.begin() as c:
        c.execute(text(
            "INSERT INTO extension_files (student_id, canvas_file_id, file_key) VALUES (:s, :cid, :k)"),
            {"s": sid, "cid": abs(hash(key)) % 1_000_000, "k": key})


def _ext_keys(engine: Engine, sid: uuid.UUID) -> set[str]:
    with engine.begin() as c:
        return set(c.execute(text(
            "SELECT file_key FROM extension_files WHERE student_id = :s"), {"s": sid}).scalars())


def test_cache_endpoints_match_the_writers() -> None:
    """The allowlist must stay in step with what ingest and the extension write,
    or retention would either miss a cache endpoint or risk a state one."""
    assert retention.SYNC_ENDPOINT == extension.SYNC_ENDPOINT
    operational = {extension.SYNC_ENDPOINT, extension.TICKET_ENDPOINT, ingest.WATCH_ENDPOINT}
    assert operational.isdisjoint(retention.CACHE_ENDPOINTS), "a state endpoint must never be a cache endpoint"


def test_snapshots_drop_old_cache_rows_but_keep_each_students_latest(owner_engine: Engine, two_students) -> None:
    a, b = two_students
    _snap(owner_engine, a, "courses", 1, age_days=200)       # old cache, not latest -> deleted
    _snap(owner_engine, a, "assignments", 2, age_days=150)   # old cache, not latest -> deleted
    _snap(owner_engine, a, "courses", 3, age_days=10)        # recent cache and latest -> kept
    _snap(owner_engine, b, "courses", 9, age_days=300)       # old but the only cache row -> kept as latest

    deleted = retention.sweep_snapshots(owner_engine, now=NOW, days=90)

    assert deleted == 2
    assert _rows(owner_engine, a) == {("courses", 3)}
    assert _rows(owner_engine, b) == {("courses", 9)}, "a dormant student keeps their last-known listing"


def test_snapshots_never_delete_operational_endpoints(owner_engine: Engine, two_students) -> None:
    a, _ = two_students
    # All old, and the state rows are the student's most recent by fetched_at:
    # retention must still keep every one and delete only the cache rows.
    _snap(owner_engine, a, "courses", 1, age_days=400)
    _snap(owner_engine, a, "assignments", 2, age_days=380)
    _snap(owner_engine, a, extension.SYNC_ENDPOINT, 0, age_days=200)
    _snap(owner_engine, a, extension.TICKET_ENDPOINT, 0, age_days=150)
    _snap(owner_engine, a, ingest.WATCH_ENDPOINT, 0, age_days=100)

    deleted = retention.sweep_snapshots(owner_engine, now=NOW, days=90)

    assert deleted == 1, "both cache rows are old; one is kept as the latest cache row"
    kept = _rows(owner_engine, a)
    assert (extension.SYNC_ENDPOINT, 0) in kept
    assert (extension.TICKET_ENDPOINT, 0) in kept
    assert (ingest.WATCH_ENDPOINT, 0) in kept
    assert sum(1 for e, _ in kept if e in ("courses", "assignments")) == 1


def test_snapshots_delete_in_batches(owner_engine: Engine, two_students) -> None:
    a, _ = two_students
    for cid in range(1, 6):                   # five old cache rows, not latest
        _snap(owner_engine, a, "assignments", cid, age_days=200)
    _snap(owner_engine, a, "courses", 99, age_days=1)    # the latest, kept
    deleted = retention.sweep_snapshots(owner_engine, now=NOW, days=90, batch=2)
    assert deleted == 5, "every doomed row goes, across several batches"
    assert _rows(owner_engine, a) == {("courses", 99)}


# The extension_files sweep runs over every student, and other tests leave
# extension_files behind (with no extension_sync row), so these assert on the
# two fresh students' own rows rather than on the global deleted count.
def test_extension_files_go_only_for_a_student_who_stopped_syncing(owner_engine: Engine, two_students) -> None:
    active, dormant = two_students
    # The active student synced yesterday; the dormant one, 60 days ago.
    _snap(owner_engine, active, extension.SYNC_ENDPOINT, 0, age_days=1)
    _snap(owner_engine, dormant, extension.SYNC_ENDPOINT, 0, age_days=60)
    for key in ("a", "b"):
        _ext(owner_engine, active, key)
    for key in ("c", "d"):
        _ext(owner_engine, dormant, key)

    retention.sweep_extension_files(owner_engine, now=NOW, days=30)

    assert _ext_keys(owner_engine, active) == {"a", "b"}, "a syncing student keeps every file, however old"
    assert _ext_keys(owner_engine, dormant) == set()


def test_extension_files_delete_in_batches(owner_engine: Engine, two_students) -> None:
    a, b = two_students
    for sid in (a, b):
        _snap(owner_engine, sid, extension.SYNC_ENDPOINT, 0, age_days=90)
        for i in range(3):
            _ext(owner_engine, sid, f"{sid.hex[:6]}-{i}")
    # batch = one dormant student per round, so clearing both needs the loop to iterate.
    retention.sweep_extension_files(owner_engine, now=NOW, days=30, batch=1)
    assert _ext_keys(owner_engine, a) == set()
    assert _ext_keys(owner_engine, b) == set()


def test_run_reads_the_windows_from_the_environment(owner_engine: Engine, two_students, monkeypatch) -> None:
    a, _ = two_students
    monkeypatch.setenv("STUDYBUDDY_RETENTION_SNAPSHOT_DAYS", "5")
    monkeypatch.setenv("STUDYBUDDY_RETENTION_EXTENSION_DAYS", "5")
    _snap(owner_engine, a, "courses", 1, age_days=10)    # older than 5 days, not latest -> deleted
    _snap(owner_engine, a, "courses", 2, age_days=1)     # latest -> kept
    _snap(owner_engine, a, extension.SYNC_ENDPOINT, 0, age_days=10)   # last sync 10 days ago -> files go
    _ext(owner_engine, a, "e-old")

    gone = retention.run(owner_engine, now=NOW)

    assert gone["snapshots"] == 1                     # only this student has an aged cache row
    assert _rows(owner_engine, a) == {("courses", 2), (extension.SYNC_ENDPOINT, 0)}
    assert _ext_keys(owner_engine, a) == set()


def test_a_bad_window_env_falls_back_to_the_default(owner_engine: Engine, two_students, monkeypatch) -> None:
    a, _ = two_students
    monkeypatch.setenv("STUDYBUDDY_RETENTION_SNAPSHOT_DAYS", "not-a-number")
    _snap(owner_engine, a, "courses", 1, age_days=200)   # older than the 90-day default, not latest
    _snap(owner_engine, a, "courses", 2, age_days=1)
    gone = retention.run(owner_engine, now=NOW)
    assert gone["snapshots"] == 1
    assert _rows(owner_engine, a) == {("courses", 2)}
