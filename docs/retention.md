# Retention

Two private stores grow every night and are cheap to rebuild from Canvas,
so Coast deletes rows once they age out (G6 data safety). The worker runs
the sweep as a daily clock task at 05:00 campus time, **only once today's
04:00 backup has been dumped** so nothing is deleted before it is saved
(with no backup configured there is nothing to wait for), claimed once per
campus date across restarts and workers (`scheduler.py`, `retention.run`).
A tick before the backup finishes retries rather than skipping the day.

## canvas_snapshots — keep the latest, and never the state rows

`canvas_snapshots` is overloaded. Most rows are the Canvas **ingest
cache** — `courses`, `assignments`, `assignment_groups`, `files`,
`modules`, `announcements` — refetched and reconciled every night. A few
rows at `canvas_id = 0` instead hold **operational state** keyed by
endpoint: `extension_sync` (the extension link that `uses_extension` and
`linked_students` read), `extension_ticket` (the send counter) and
`watch_state` (the nightly diff baseline).

Retention deletes only cache rows older than **90 days**, and keeps each
student's single latest cache row so a dormant account still has one. The
cache endpoints are an explicit allowlist, so the operational rows — and
any state endpoint added later — are never touched. Deleting one of those
would un-link an extension account or lose its diff baseline.

## extension_files — drop a dormant student's, keep an active one's

`extension_files` holds the bytes a student's Canvas extension posted. An
active student's listing already prunes these every sync: a file no longer
listed is deleted, a read file's bytes are nulled. A file still in the
listing keeps its row **without its timestamps moving**, so ageing a file
by its own `received_at`/`asked_at` would wrongly delete material still in
use.

Instead, a student's extension files are deleted only once the student has
not synced — no `extension_sync` listing — within **30 days**. A student
still syncing keeps a fresh listing and so keeps all their files; a dormant
account's bytes go, and the extension refetches them if the student
returns.

Account deletion still cascades from `students` and removes everything
regardless; retention only trims the long tail for live accounts.

## Why these numbers

90 days covers a full term with margin, and the keep-latest rule means even
a term-long absence never leaves an account with nothing to show. 30 days
for extension files is tighter because they are the heaviest rows (file
bytes); a month without a single sync is a safe signal the account is
dormant.

## Configuration

Windows and batch size are read from the environment, with the defaults
above:

- `COAST_RETENTION_SNAPSHOT_DAYS` (default `90`)
- `COAST_RETENTION_EXTENSION_DAYS` (default `30`)
- `COAST_RETENTION_BATCH` (default `1000`) — rows per `DELETE`

A non-positive or non-integer value falls back to the default. Deletes are
batched to at most `COAST_RETENTION_BATCH` rows per statement, each its own
transaction, so one nightly sweep never holds a long lock — including the
per-student file deletes, which re-take the student's row lock and recheck
dormancy each batch. A session advisory lock keeps two workers from sweeping
at once, and the day is marked done only after the sweep succeeds, so a
failed or crashed sweep is retried rather than skipped. The index added in
migration `0144` keeps the snapshot sweep off a full table scan.
