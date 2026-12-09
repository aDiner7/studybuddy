"""The nightly job (hosted-behavior §4), one student at a time.

Steps run in order and each is recorded: a step that raises names itself
in the run row and the night goes on with what does not depend on it.
`run_all()` isolates students from each other; one student's failure is
one row, never a stalled queue. The queue with retries and the schedule
(the student's hour, decision 2026-09-17) live in `jobs` and `scheduler`;
this module is what they call.

    python -m studybuddy_server.nightly            # every linked student
"""
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable

from sqlalchemy import Engine, text

from studybuddy_server import (agentpath, auth, billing, board_feed, campus, careers, careers_form, emphasis, events, extension, extraction, google_mirror, ingest, jobs, srs, staging,
                          token_health, upload)
from studybuddy_server.crypto import MasterKeys
from studybuddy_server.db import shared_scope, student_scope
from studybuddy_server.textsafe import clean_json, clean_text

log = logging.getLogger(__name__)


@dataclass
class NightResult:
    run_id: uuid.UUID
    status: str = "ok"                 # ok | partial | failed
    failed_step: str | None = None
    changes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    extracted: int = 0
    staged: int = 0


def _open_run(engine: Engine, student_id: uuid.UUID, kind: str = "nightly") -> uuid.UUID:
    with student_scope(engine, student_id) as c:
        return c.execute(text(
            "INSERT INTO runs (student_id, kind) VALUES (:s, :k) RETURNING id"
        ), {"s": student_id, "k": kind}).scalar_one()


def _close_run(engine: Engine, student_id: uuid.UUID, r: NightResult, error: str | None) -> None:
    # A step's note or error can carry a NUL from a file's text (a bad PDF, a
    # transcript): a jsonb value and a text column both refuse it, so the close
    # itself threw and left the run 'running' (G7, live). Scrub at the boundary.
    with student_scope(engine, student_id) as c:
        c.execute(text(
            "UPDATE runs SET finished_at = now(), status = :st, failed_step = :step, "
            "changes = :ch, error = :err WHERE id = :id"
        ), {"st": r.status, "step": clean_text(r.failed_step) if r.failed_step else None,
            "ch": json.dumps(clean_json(r.changes + r.notes)),
            "err": clean_text(error) if error else None, "id": r.run_id})


def _active(engine: Engine, student_id: uuid.UUID) -> bool:
    with student_scope(engine, student_id) as c:
        return c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": student_id}).scalar() == "active"


def run_night(engine: Engine, student_id: uuid.UUID, client: Any, api: Any,
              today: date | None = None, keys: MasterKeys | None = None,
              http: Any = None, google: tuple[str, str] | None = None,
              build: Any = None, paywall: bool = False) -> NightResult:
    # The scheduler and a pressed Refresh pass no date, and the server's own is UTC: tomorrow from 20:00 Eastern.
    today = today or campus.today(engine, student_id)
    r = NightResult(run_id=_open_run(engine, student_id))
    error: str | None = None

    def fail(step: str, exc: Exception) -> None:
        nonlocal error
        log.exception("nightly %s failed at %s", student_id, step)
        if r.failed_step is None:
            r.failed_step, error = step, f"{type(exc).__name__}: {exc}"
        r.status = "partial"

    # 0. An unticked class's strays go first, whatever the night does after (Codex pass 3, 2026-10-09).
    # Logged, not a failed step: it must not take the place of an ingest failure (Codex pass 4).
    try:
        with student_scope(engine, student_id) as c:
            staging.drop_unticked(c, student_id)
    except Exception:                                 # noqa: BLE001
        log.exception("nightly %s could not drop unticked strays", student_id)

    # 1. Token health: renew a token with a week left; a failure is a note.
    if keys is not None:
        try:
            status = token_health.check_and_renew(
                engine, keys, student_id, **({"http": http} if http else {}))
            if status.note:
                r.notes.append(status.note)
            if status.renewed:
                r.notes.append(f"Canvas token renewed; the new one expires {status.expires_on}")
                client = ingest.client_for(engine, keys, student_id)
        except Exception as exc:                      # noqa: BLE001
            fail("token", exc)

    # 2 + 3. Ingest and the change report.
    ingested = False
    try:
        report = ingest.ingest(engine, student_id, client)
        r.changes, r.notes = report.changes, r.notes + report.notes
        ingested = True
    except Exception as exc:                          # noqa: BLE001 - recorded, not raised
        fail("ingest", exc)

    # 4. Extraction, per active course, through the shared cache.
    # On the agent path (an opt-in test, decision 2026-10-02) the student's own agent reads each syllabus and the
    # server's model is not asked; everyone else is read by the server as before.
    # What the Canvas extension read is the student's own (decision 2026-10-12): read on the agent path, and
    # no syllabus of theirs is kept in the pooled materials.
    private = getattr(client, "private", False)
    agent = private or agentpath.is_on(engine, student_id)
    syllabi: dict[uuid.UUID, str] = {}      # an agent-path student's syllabus text, for their agent to read (step 7)
    if ingested:
        try:
            with student_scope(engine, student_id) as c:
                courses = c.execute(text(
                    "SELECT co.id, co.canvas_course_id FROM enrolments e "
                    "JOIN courses co ON co.id = e.course_id "
                    "WHERE e.student_id = :s AND e.active AND NOT e.dropped"), {"s": student_id}
                ).all()
            for co in courses:
                # One course at a time: a course that raises is recorded and
                # the rest are still read (student U's night, 2026-09-16).
                try:
                    if agent:
                        found = extraction.find_syllabus(engine, co.id, str(co.canvas_course_id), client)
                        if found:
                            if not private:     # the student's own syllabus is never pooled material
                                extraction.keep_material(engine, co.id, *found)
                            syllabi[co.id] = found[0]
                        continue
                    got = extraction.extract_course(engine, co.id, str(co.canvas_course_id), client, api)
                except Exception as exc:              # noqa: BLE001
                    fail("extract", exc)
                    continue
                if got is not None and not got.reused:
                    r.extracted += 1
        except Exception as exc:                      # noqa: BLE001
            fail("extract", exc)

    # The emphasis counts, before staging so tonight's briefs carry them.
    if ingested:
        try:
            emphasis.compute_for_student(engine, student_id, today)
        except Exception as exc:                      # noqa: BLE001
            fail("emphasis", exc)

    # With billing on, an account that has not started its free week is
    # read from Canvas and drafted nothing (decision 2026-09-25).
    drafting = not paywall or _active(engine, student_id)

    # 7. Staging for the student's Claude: homework briefs and notes items.
    if ingested and drafting:
        if agent:       # the syllabus first, so the agent reads it before the homework it governs
            try:
                r.staged += staging.stage_syllabus(engine, student_id, syllabi)
            except Exception as exc:                  # noqa: BLE001
                fail("stage_syllabus", exc)
        try:
            r.staged += staging.stage_homework(engine, student_id, client)
        except Exception as exc:                      # noqa: BLE001
            fail("stage", exc)
        try:
            count, notes = staging.stage_notes(engine, student_id, client)
            r.staged += count
            r.notes.extend(notes)
        except Exception as exc:                      # noqa: BLE001
            fail("stage_notes", exc)
        # The notes pass stored file text that step 4 did not have yet: on a
        # student's first night a syllabus named like nothing (student H's
        # IDS-3000, 2026-09-16) is only readable now. One more try for the
        # courses still without an extract; its brief waits for tomorrow.
        try:
            with student_scope(engine, student_id) as c:
                unread = c.execute(text(
                    "SELECT co.id, co.canvas_course_id FROM enrolments e "
                    "JOIN courses co ON co.id = e.course_id "
                    "WHERE e.student_id = :s AND e.active AND NOT e.dropped "
                    f"AND {extraction.READING_ID} IS NULL"), {"s": student_id}).all()
            later = {}
            for co in unread:
                try:
                    found = extraction.syllabus_from_materials(engine, co.id) or (
                        extension.syllabus_from_private(engine, student_id, co.id) if private else None)
                    if agent:
                        if found and co.id not in syllabi:
                            later[co.id] = found[0]
                        continue
                    got = found and extraction.ensure_extract(engine, co.id, found[0], found[1], api)
                except Exception as exc:              # noqa: BLE001
                    fail("extract", exc)
                    continue
                if got and not got.reused:
                    r.extracted += 1
            if later:
                r.staged += staging.stage_syllabus(engine, student_id, later)
        except Exception as exc:                      # noqa: BLE001
            fail("extract", exc)
        if drafting:
            try:
                r.staged += staging.stage_mock_exams(engine, student_id, today)
            except Exception as exc:                  # noqa: BLE001
                fail("stage_mock_exams", exc)

    # Cards from the quizzes written so far (decision 2026-09-07).
    try:
        made, gone = srs.build_cards(engine, student_id, today)
        if made or gone:
            r.notes.append(f"cards: {made} new, {gone} retired")
    except Exception as exc:                          # noqa: BLE001
        fail("cards", exc)

    # 6 and 9. The Google mirror, for a student who connected it.
    if keys is not None and google is not None:
        try:
            m = google_mirror.nightly(engine, keys, student_id, google[0], google[1],
                                      today, build)
            r.notes.extend(m.notes)
            if m.uploaded or m.read_back or m.calendar:
                r.notes.append(f"Google: {m.uploaded} Doc(s) written, {m.read_back} read back, "
                               f"calendar {m.calendar or {}}, {m.pruned} stale block(s) removed")
        except Exception as exc:                      # noqa: BLE001
            fail("google", exc)

    # Careers: the leads the web process did not get to are sorted here (decision 2026-10-01), except on the
    # agent path, where the student's own agent sorts them. A sorter that is down is not a failed school night:
    # it is logged and said, and tried again tomorrow.
    # The board postings the sweep kept that fit the search become leads first, so they are sorted tonight.
    try:
        board_feed.pull(engine, student_id)
    except Exception:                                 # noqa: BLE001
        log.exception("careers: could not take the board postings for %s", student_id)
    try:
        careers.score_new(engine, student_id, api, limit=careers.NIGHT_CAP, night=True)
    except Exception:                                 # noqa: BLE001
        log.exception("careers: could not sort the job leads for %s", student_id)
        r.notes.append("Careers: the job leads were not sorted tonight; they will be tomorrow.")
    try:
        careers.fetch_postings(engine, student_id)
    except Exception:                                 # noqa: BLE001
        log.exception("careers: could not look for full postings for %s", student_id)
        r.notes.append("Careers: the full postings were not looked for tonight; they will be tomorrow.")
    # A lead whose posting no board had is the student's own agent's to find, on the employer's own site.
    try:
        careers.stage_find(engine, student_id)
    except Exception:                                 # noqa: BLE001
        log.exception("careers: could not stage the postings to find for %s", student_id)
        r.notes.append("Careers: the missing postings were not staged for your agent tonight; they will be tomorrow.")
    # The second cut is the student's own agent's: each full posting is staged for it to read against the
    # resume, and what already passed is staged to be written for. The agent runs after the night.
    try:
        careers.stage_fit(engine, student_id)
    except Exception:                                 # noqa: BLE001
        log.exception("careers: could not stage the postings to read for %s", student_id)
        r.notes.append("Careers: the full postings were not staged for your agent tonight; they will be tomorrow.")
    # Each Greenhouse job's own questions, read before staging so the drafted answers can answer them (step 13).
    try:
        careers_form.read(engine, student_id)
    except Exception:                                 # noqa: BLE001
        log.exception("careers: could not read the application forms for %s", student_id)
    try:
        careers.stage(engine, student_id)
    except Exception:                                 # noqa: BLE001
        log.exception("careers: could not stage the applications for %s", student_id)
        r.notes.append("Careers: nothing new was staged for your agent tonight.")

    # 5 and 8 are read on demand today (feed, dashboard).

    # Housekeeping.
    try:
        auth.purge_expired(engine)
        upload.sweep(engine, student_id)      # what was uploaded and never filed (2026-09-30)
    except Exception as exc:                          # noqa: BLE001
        fail("housekeeping", exc)

    if r.failed_step == "ingest":
        r.status = "failed"
    _close_run(engine, student_id, r, error)
    return r


def run_ingest(engine: Engine, student_id: uuid.UUID, client: Any) -> NightResult:
    """The night's ingest step alone, for a Canvas extension send that lands after today's run (extension
    freshness spec v0.2 §0): the student's courses, grades and last-synced stamps move the same day, and
    nothing is staged or extracted. Its own run row, kind 'ingest', keeps its changes; every check that
    asks whether the night ran counts 'nightly' rows only."""
    r = NightResult(run_id=_open_run(engine, student_id, "ingest"))
    error: str | None = None
    try:
        report = ingest.ingest(engine, student_id, client)
        r.changes, r.notes = report.changes, report.notes
    except Exception as exc:                          # noqa: BLE001 - recorded, not raised
        log.exception("ingest-only %s failed", student_id)
        r.status, r.failed_step, error = "failed", "ingest", f"{type(exc).__name__}: {exc}"
    _close_run(engine, student_id, r, error)
    return r


def night_for(engine: Engine, student_id: uuid.UUID, keys: MasterKeys, api: Any,
              client_for: Callable[[Engine, MasterKeys, uuid.UUID], Any] = ingest.client_for,
              **kwargs: Any) -> NightResult:
    """The worker's night for a token-linked student. A client that cannot be
    built (a revoked token answers 401 to the licence check) is a night failed
    at ingest, written as a run, not a crashed job with no run (COAST-120)."""
    try:
        client = client_for(engine, keys, student_id)
    except Exception as exc:                          # noqa: BLE001 - recorded, not raised
        log.warning("nightly %s: no Canvas client: %s", student_id, type(exc).__name__)
        r = NightResult(run_id=_open_run(engine, student_id), status="failed", failed_step="ingest")
        _close_run(engine, student_id, r, f"{type(exc).__name__}: {exc}")
        return r
    return run_night(engine, student_id, client, api, keys=keys, **kwargs)


def linked_students(engine: Engine) -> list[uuid.UUID]:
    """Students whose night should run: an account that is not deleted or
    expired, with a Canvas token. Read through a door-less query on the
    owner side would bypass RLS; instead this lists ids via the pooled
    side of enrolments, which carries no private text."""
    with shared_scope(engine) as c:
        return list(c.execute(text("SELECT linked_students()")).scalars())


def run_all(engine: Engine, keys: MasterKeys, api: Any,
            client_for: Callable[[Engine, MasterKeys, uuid.UUID], Any] = ingest.client_for,
            today: date | None = None, google: tuple[str, str] | None = None,
            billing_db: Engine | None = None, paywall: bool = False,
            referrals: bool = True) -> dict[uuid.UUID, NightResult | str]:
    results: dict[uuid.UUID, NightResult | str] = {}
    try:
        # With billing off (decision 2026-10-03) no account runs out and none is purged.
        # A manual run passes no date: the scheduler's own bookkeeping date, not the server's UTC one (Codex gate).
        day = today or jobs.due_on(datetime.now(timezone.utc))
        expired, purged = (billing.nightly_accounts(billing_db, day, paywall, referrals)
                           if billing_db is not None else (0, 0))
        if expired or purged:
            log.info("accounts: %d expired, %d purged", expired, purged)
    except Exception:                                 # noqa: BLE001
        log.exception("expiry pass failed")
    try:
        # Events past their 30 days go (EVENTS.md, 2026-11-04): the definer function does it
        # for every student at once, and a cursor it leaves behind answers resync_required.
        pruned_events = events.prune(engine)
        if pruned_events:
            log.info("events: %d pruned", pruned_events)
    except Exception:                                 # noqa: BLE001
        log.exception("event prune failed")
    for sid in linked_students(engine):
        if extension.uses_extension(engine, sid):
            # Read by the student's Canvas extension (decision 2026-10-12): no token to renew, nothing to mirror.
            try:
                results[sid] = run_night(engine, sid, extension.ReplayClient(engine, sid), api, today, paywall=paywall)
            except Exception as exc:                  # noqa: BLE001
                log.exception("nightly %s crashed outside its steps", sid)
                results[sid] = f"crashed: {type(exc).__name__}: {exc}"
            continue
        try:
            client = client_for(engine, keys, sid)
        except Exception as exc:                      # noqa: BLE001
            results[sid] = f"no client: {type(exc).__name__}: {exc}"
            continue
        try:
            results[sid] = run_night(engine, sid, client, api, today, keys=keys, google=google, paywall=paywall)
        except Exception as exc:                      # noqa: BLE001 - one student, one row
            log.exception("nightly %s crashed outside its steps", sid)
            results[sid] = f"crashed: {type(exc).__name__}: {exc}"
    return results


def main() -> int:
    import anthropic
    from studybuddy_server.db import app_engine, billing_engine
    from studybuddy_server.settings import ServerSettings

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = ServerSettings.from_env()
    results = run_all(app_engine(settings.database_url), settings.master_keys, anthropic.Anthropic(),
                      google=(settings.google_client_id, settings.google_client_secret),
                      billing_db=billing_engine(), paywall=bool(settings.payment_link),
                      referrals=settings.referrals)
    for sid, res in results.items():
        log.info("%s: %s", sid, res if isinstance(res, str) else f"{res.status} {res.failed_step or ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
