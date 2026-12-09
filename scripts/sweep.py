"""The scheduled sweep: every stage StudyBuddy runs without a person present.

    python scripts/sweep.py            # full sweep (the 07:00 job)
    python scripts/sweep.py --light    # skip the daily audit (the 20:00 job)

Until 2026-09-07 this was scripts/run-calendar-fill.sh, a zsh script launchd
ran. It is Python now so that Task Scheduler on Windows runs the very same
file; the shell script remains as a one-line wrapper for anything that still
names it. Stage order, exit codes and the log format are unchanged.

The scheduler hands a job a near-empty environment and an arbitrary working
directory, so everything here is absolute and nothing is assumed from a
login shell. Output goes to the log, appended, so a run can be read after
the fact and a hand-run one lands in the same place as a scheduled one.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.platform import DirLock, venv_python  # noqa: E402

LOG = Path(os.environ.get("STUDYBUDDY_SWEEP_LOG", ROOT / "data" / "cache" / "launchd.log"))
LOCK = Path(os.environ.get("STUDYBUDDY_SWEEP_LOCK", ROOT / "data" / "cache" / "sweep.lock"))
PYTHON = venv_python(ROOT)

EX_TEMPFAIL = 75      # another sweep owns the calendar right now: try later
EX_CONFIG = 78        # the repo is not set up: nothing to retry


def stamp() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def stage(log, script: str, *args: str) -> int:
    """Run one scripts/*.py with the venv's Python, output into the log."""
    log.flush()
    return subprocess.run(
        [str(PYTHON), str(ROOT / "scripts" / script), *args],
        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
        env={**os.environ, "PYTHONPATH": "src", "PYTHONUTF8": "1"}).returncode


def sweep(log, mode: str) -> int:
    say = lambda *a: print(*a, file=log, flush=True)  # noqa: E731
    say(f"=== {stamp()} run start ({mode}) ===")

    # Fail loudly and specifically. A silent 7am failure is worse than no job.
    for needed in (PYTHON, ROOT / "credentials.json", ROOT / "token.json"):
        if not needed.exists():
            say(f"MISSING {needed.relative_to(ROOT)} -- cannot run. See README/DECISIONS for setup.")
            say("=== run aborted ===")
            return EX_CONFIG

    # -1. Token: a student's Canvas token dies after 90 days here, and a dead
    #     token cannot mint its successor. Renew a week out, before anything
    #     else needs it. Failure leaves .env alone; the old token still works.
    say("--- canvas token ---")
    if stage(log, "rotate_token.py") == 1:
        say("WARNING: canvas token rotation failed -- running on the old token")

    # 0. Enrolment first: a class added or dropped changes what every later
    #    stage should be doing, so notice it before filling a calendar from a
    #    course list that is out of date.
    say("--- canvas watch ---")
    say("--- roster ---")
    roster_rc = stage(log, "roster_sync.py")
    if roster_rc == 1:
        say("WARNING: roster sync errored")
    if roster_rc == 10:
        say("NOTE: enrolment changed -- a new course needs an extract written")

    # 1. Watch: the half that can tell me something new. Exit 10 means
    #    "changes found", which is information, not failure.
    watch_rc = stage(log, "canvas_watch.py", "--notify")
    if watch_rc == 1:
        say("WARNING: canvas watch errored")

    # 0b. Registrar. Canvas lags Banner by up to a day. This process cannot
    #     read Banner (CAS sign-on lives in the browser), so it only says when
    #     the snapshot is a week old or Canvas just moved; the scheduled
    #     Claude session, which has the browser, does the re-read.
    say("--- registrar ---")
    reg_rc = stage(log, "registrar_check.py",
                   *(["--roster-changed"] if roster_rc == 10 else []))
    if reg_rc == 1:
        say("WARNING: registrar check errored")
    if reg_rc == 10:
        say("NOTE: registrar snapshot needs a re-read -- the scheduled Claude session does it")

    # 1b. Grade weights -- only when something on Canvas changed. A syllabus
    #     is read once; after that this is a no-op.
    if roster_rc == 10 or watch_rc == 10:
        say("--- grade weights ---")
        weights_rc = stage(log, "extract_weights.py")
        if weights_rc == 1:
            say("WARNING: weight extraction errored")
        if weights_rc == 10:
            say("NOTE: grade weights pending or filled -- see above")

    # 2. School mail. Reports only, never acts -- a misread email must not
    #    rewrite the calendar.
    say("--- school mail ---")
    mail_rc = stage(log, "mail_watch.py", "--notify")
    if mail_rc == 1:
        say("WARNING: mail watch errored")

    # 3. Calendar fill. --prune so a dropped course's remaining blocks and a
    #    cancelled date leave the calendar on their own; scoped to this
    #    agent's class blocks from today on.
    say("--- calendar fill ---")
    rc = stage(log, "calendar_fill.py", "--google", "--prune")

    # 4. Standing audit. Two silent failures already happened: a uid-shape
    #    change doubled every Zman class, and a schedule swap scheduled a
    #    full day of classes that do not meet.
    audit_rc = 0
    if mode == "full":
        say("--- calendar audit ---")
        audit_rc = stage(log, "audit_calendar.py")
        if audit_rc != 0:
            say("WARNING: calendar does not match the extracts (see above)")
    else:
        say("--- calendar audit --- skipped (daily is enough for a standing sweep)")

    # 5. Transcribe any lecture recordings dropped in data/recordings/.
    say("--- transcribe lectures ---")
    tr_rc = stage(log, "transcribe_lectures.py")
    if stage(log, "pending_notes.py") == 10:
        say("NOTE: weeks above need notes -- the scheduled Claude session writes them")
    if tr_rc == 1:
        say("WARNING: transcription errored")

    # 6b. Mock exams: a brief for every exam inside the next week.
    say("--- mock exams ---")
    exam_rc = stage(log, "exam_prep.py")
    if exam_rc == 10:
        say("NOTE: exam briefs above need papers -- the scheduled Claude session writes them")
    if exam_rc == 1:
        say("WARNING: exam staging errored")

    # 6. NotebookLM queue. Computes only -- the upload needs MCP.
    say("--- notebook queue ---")
    nb_rc = stage(log, "notebook_queue.py")
    if nb_rc == 1:
        say("WARNING: notebook queue errored")

    # 7. Documents: regenerate from the notes, then push to Drive.
    say("--- course documents ---")
    stage(log, "build_note_docs.py")
    docs_rc = stage(log, "upload_note_docs.py")
    if docs_rc == 1:
        say("WARNING: document upload errored -- see above")

    # 8. Learn from the student's edits to the staged drafts.
    say("--- learning from draft edits ---")
    learn_rc = stage(log, "learn_from_edits.py")
    if learn_rc == 1:
        say("WARNING: edit learner errored")
    if learn_rc == 10:
        say("NOTE: edits awaiting analysis -- run scripts/analyse_edits.py --list")

    # 9. Study blocks onto the calendar. Every sweep, before the dashboard,
    #    so the board describes the calendar as it now is.
    say("--- study plan ---")
    study_rc = stage(log, "study_plan.py", "--write")
    if study_rc == 1:
        say("WARNING: study plan write errored -- calendar unchanged")

    # 10. Dashboard: rebuilt from the data every run so it cannot drift.
    say("--- dashboard ---")
    dash_rc = stage(log, "build_dashboard.py")

    say(f"=== run end (fill {rc}, watch {watch_rc}, registrar {reg_rc}, mail {mail_rc}, "
        f"audit {audit_rc}, transcribe {tr_rc}, exams {exam_rc}, notebooks {nb_rc}, "
        f"docs {docs_rc}, learn {learn_rc}, study {study_rc}, dashboard {dash_rc}) ===")
    return rc


def main(argv: list[str]) -> int:
    # --light skips the one stage that only earns its keep once a day: the
    # standing audit. --evening is the old name for the same thing, kept
    # working because the installed 20:00 job passes it.
    mode = "light" if argv[:1] in (["--light"], ["--evening"]) else "full"
    os.chdir(ROOT)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as log:
        lock = DirLock(LOCK, out=log)
        other = lock.acquire()
        if other:
            who = other if other > 0 else 'unknown'
            print(f"=== {stamp()} another sweep is running (pid {who}) -- not starting ===",
                  file=log, flush=True)
            return EX_TEMPFAIL
        try:
            return sweep(log, mode)
        finally:
            lock.release()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
