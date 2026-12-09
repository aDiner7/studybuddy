"""Backward-planned study blocks for every upcoming assessment.

    PYTHONPATH=src python scripts/study_plan.py            # show the plan
    PYTHONPATH=src python scripts/study_plan.py --write    # also write to Google Calendar
    PYTHONPATH=src python scripts/study_plan.py --shabbat on    # decide, replan, rebuild
    PYTHONPATH=src python scripts/study_plan.py --shabbat off
    PYTHONPATH=src python scripts/study_plan.py --window morning   # or afternoon, evening
    PYTHONPATH=src python scripts/study_plan.py --only-if-decided --write
        # the launchd watcher: act only if the phone file changed the decision

From the phone: edit iCloud Drive/StudyBuddy/shabbat.txt to say `on` or `off`
(Files app, or a one-tap Shortcut that writes it). launchd fires this script
the moment iCloud delivers the file, and the plan, the calendar and the board
follow within a minute. See scripts/install-decision-launchd.sh.

`--shabbat` is the switch. It writes the decision to data/study-preferences.json
-- the one file both this planner and the dashboard read -- then replans with
it and rebuilds the board so the suggested blocks on the page follow the
decision the moment it is made. Add --write and the calendar follows too;
otherwise the next sweep carries it there. `--window` is the same switch for
WHEN in the day blocks land: morning (07:00, last start 12:00), afternoon
(13:00, last start 18:00) or evening (the two hour keys in the file).

REBUILT 2026-09-02 as a command rather than a checkbox on the page. The
checkbox could not keep the decision: on the origin Ari reads the page from,
every client-side store is refused (localStorage and sessionStorage throw,
an assigned hash is discarded), and even when it held, it only switched which
of two baked previews was shown -- it never reached this planner. A decision
that has to change what gets scheduled has to land in the file the scheduler
reads, and a static page cannot write a file. This can.

Exit codes: 0 = nothing to plan, 10 = a plan was produced, 1 = error.

Assessments come from two places, and BOTH are needed: syllabi carry exam dates
that Canvas never sees, and Canvas carries assignment deadlines that syllabi
never list.

Writing to the calendar is opt-in. This proposes a plan; filling Ari's evenings
without being asked is the kind of automation that gets switched off.
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_dashboard import EXTRACT_DIR, class_events, load_extract  # noqa: E402
from studybuddy.study import (                          # noqa: E402
    STUDY_WINDOWS, window_hours, window_name,
    Assessment, assessments_from_extracts, deconflict, merge_assessments,
    dropped_for_space, plan, weight_of,
)

ROOT = Path(__file__).resolve().parents[1]
NO_CLASS = ROOT / "data" / "yu-no-class-days.json"
PREFS = ROOT / "data" / "study-preferences.json"

# The decision from the PHONE. A text file in iCloud Drive holding `on` or
# `off`, edited from the Files app or written by a Shortcut. Same channel the
# lecture recordings already arrive by, chosen for the same reason: a static
# page cannot reach this machine, but iCloud can, and launchd can fire the
# moment it does (see scripts/install-decision-launchd.sh).
#
# The file is a MIRROR, not a queue. Whenever the decision changes on either
# side, both the preferences file and this one end up saying the same thing,
# so "the two disagree" means exactly one thing: the phone just changed it.
PHONE_DIR = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs/StudyBuddy"
PHONE_DECISION = PHONE_DIR / "shabbat.txt"
_TRUE, _FALSE = ("on", "true", "yes", "1"), ("off", "false", "no", "0")


def preferences() -> dict:
    """Study preferences, with defaults if the file is missing or malformed.

    study_on_shabbat defaults to FALSE. Ari asked for the option and this is a
    Yeshiva University student: defaulting to scheduling over Shabbat would be
    the wrong way round to be wrong.
    """
    defaults = {"study_on_shabbat": False, "study_window": "evening",
                "evening_start_hour": 20, "latest_start_hour": 23,
                "hours_per_weight_point": 0.15}
    try:
        loaded = json.loads(PREFS.read_text())
    except (OSError, ValueError):
        return defaults
    return {k: loaded.get(k, v) for k, v in defaults.items()}


def _set_preference(key: str, value, path: Path) -> dict:
    """Rewrite ONE key of the preferences file and return what it holds.

    The file carries a `_comment` block written for a human and the other
    tunables; a save that dropped them to set one flag would be the kind of
    damage that is only noticed a month later.
    """
    try:
        current = json.loads(path.read_text())
    except (OSError, ValueError):
        current = {}
    if not isinstance(current, dict):
        current = {}
    current[key] = value
    path.write_text(json.dumps(current, indent=2) + "\n")
    return current


def set_shabbat(allowed: bool, path: Path = PREFS) -> dict:
    """Record the Shabbat decision in the preferences file."""
    return _set_preference("study_on_shabbat", bool(allowed), path)


def set_window(name: str, path: Path = PREFS) -> dict:
    """Record when in the day study is placed: morning, afternoon or evening."""
    if name not in STUDY_WINDOWS:
        raise ValueError(f"study window must be one of {sorted(STUDY_WINDOWS)}, got {name!r}")
    return _set_preference("study_window", name, path)


def phone_decision(path: Path = PHONE_DECISION) -> bool | None:
    """What the phone file says, or None when it is absent or says nothing.

    Reads the first word of the first line that is not blank or a comment,
    so the confirmation this script writes back ("# applied ...") never
    counts as a decision, and a stray note on line two does no harm.
    """
    try:
        text = path.read_text()
    except OSError:
        return None
    for line in text.splitlines():
        word = line.strip().split(" ")[0].lower() if line.strip() else ""
        if not word or word.startswith("#"):
            continue
        if word in _TRUE:
            return True
        if word in _FALSE:
            return False
        return None
    return None


def mirror_decision(allowed: bool, path: Path = PHONE_DECISION) -> bool:
    """Make the phone file say what the preferences file says. True if written.

    Written ONLY when it does not already agree. launchd watches this folder
    and fires on any change, including ours -- an unconditional write here
    would make each run trigger the next, forever. Creating the folder is
    deliberate: it is how the file first appears in the Files app for Ari to
    find and edit.
    """
    # Skip only when the file already says so AND already carries the
    # confirmation. A bare `on` the phone just wrote agrees with the decision
    # it caused, but Ari opening Files should see that it took -- and a
    # confirmed file is then left alone, which is what keeps the watcher from
    # re-triggering itself.
    try:
        confirmed = "# applied" in path.read_text()
    except OSError:
        confirmed = False
    if phone_decision(path) is allowed and confirmed:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"{'on' if allowed else 'off'}\n"
            f"# StudyBuddy: study on Shabbat. Change the first line to on or off.\n"
            f"# applied {datetime.now():%Y-%m-%d %H:%M}\n")
    except OSError as exc:
        print(f"could not mirror the decision to {path}: {exc}", file=sys.stderr)
        return False
    return True


def shabbat_flag(argv: list[str]) -> bool | None:
    """The decision `--shabbat on|off` carries, or None when it is absent.

    Raises ValueError on anything else -- `--shabbat yes`, `--shabbat` with
    nothing after it -- rather than guessing. A guessed "off" would silently
    clear a decision Ari thought he had just made.
    """
    if "--shabbat" not in argv:
        return None
    at = argv.index("--shabbat")
    value = argv[at + 1].lower() if at + 1 < len(argv) else ""
    if value in ("on", "true", "yes", "1"):
        return True
    if value in ("off", "false", "no", "0"):
        return False
    raise ValueError(f"--shabbat takes on or off, got {value!r}")


def window_flag(argv: list[str]) -> str | None:
    """The window `--window morning|afternoon|evening` names, or None when absent.

    Raises ValueError on anything else, for the same reason shabbat_flag()
    does: a guessed default would silently undo a choice just made.
    """
    if "--window" not in argv:
        return None
    at = argv.index("--window")
    value = argv[at + 1].lower() if at + 1 < len(argv) else ""
    if value in STUDY_WINDOWS:
        return value
    raise ValueError(f"--window takes morning, afternoon or evening, got {value!r}")


def class_blocks():
    """Every timed class session -- what a study block must never collide with."""
    blocks = []
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        extract = load_extract(path.stem)
        if extract:
            blocks.extend(class_events(extract, path.stem))
    return [b for b in blocks if not b.all_day]


def blocked_days() -> set[str]:
    """Observance and holiday days. Never scheduled over."""
    try:
        data = json.loads(NO_CLASS.read_text())
    except (OSError, ValueError):
        return set()
    return set(data.get("all_schools", {})) | set(data.get("uts_only", {}))


def assessments_from_syllabi() -> list[Assessment]:
    return assessments_from_extracts(EXTRACT_DIR, load_extract)


def assessments_from_canvas() -> list[Assessment]:
    """Canvas assignments with a due date. Weight comes from the syllabus
    component whose name the assignment matches, if any."""
    try:
        from studybuddy.canvas_client import CanvasClient
        client = CanvasClient()
    except Exception:
        return []
    found = []
    from studybuddy.deadlines import bare_code, due_local_date
    for course in client.active_courses():
        # The same bare, upper-case code the extracts are keyed on, or the
        # merge with the syllabus silently misses and plans twice.
        code = bare_code(course.get("course_code") or "?").upper()
        extract = load_extract(code)
        for item in client.assignments(course["id"]):
            due = item.get("due_at")
            if not due:
                continue
            try:
                # Campus-local day, not the host's: a 23:59 deadline read on
                # a UTC machine would land a day late and miss the merge.
                when = due_local_date(due)
            except ValueError:
                continue
            found.append(Assessment(
                course=code, title=item.get("name") or "assignment", on=when,
                weight_pct=weight_of(extract, item.get("name") or "") if extract else None))
    return found


STUDY_UID_PREFIX = "canvas-agent-study-"


def write_to_calendar(sessions) -> int:
    """Put the plan on Google Calendar, idempotently.

    Uses the same uid-tagged sync as class blocks, so re-running updates in
    place instead of duplicating.

    The uid carries the START TIME, so a session that MOVES gets a new uid, and
    `sync_events()` -- which never deletes -- would leave the old one sitting on
    the calendar. That was survivable while this was a command run by hand; on a
    sweep three times a day it would silt the evenings up with blocks for a plan
    that no longer exists. So the write is followed by a prune of our own
    family: every study block ahead of now that is not in the plan just written
    is removed.

    Scoped by STUDY_UID_PREFIX, and that scoping is load-bearing. Class blocks
    carry the same agent tag, so pruning on the tag alone -- holding only study
    uids as keepers -- would delete every class on the calendar.
    """
    import os
    from studybuddy.calendar_sync import (CalendarEvent, google_service,
                                            prune_orphans, sync_events)

    events = [
        CalendarEvent(
            uid=f"{STUDY_UID_PREFIX}{s.course}-{s.start:%Y%m%dT%H%M}".lower(),
            summary=s.summary, start=s.start, end=s.end,
            description=(f"Planned {s.days_before} day(s) before. "
                         "Created by StudyBuddy; edit or delete freely."))
        for s in sessions
    ]
    try:
        service = google_service(
            os.environ.get("GOOGLE_CREDENTIALS_PATH", "./credentials.json"),
            os.environ.get("GOOGLE_TOKEN_PATH", "./token.json"))
        calendar_id = os.environ.get("GOOGLE_CALENDAR_ID", "primary")
        counts = sync_events(service, calendar_id, events)
        # Forward of now only: a block already sat through is history, and
        # deleting it would rewrite what happened rather than what is planned.
        gone = prune_orphans(
            service, calendar_id, {e.uid for e in events},
            time_min=datetime.now().astimezone().isoformat(),
            uid_prefix=STUDY_UID_PREFIX)
    except Exception as exc:                  # noqa: BLE001
        print(f"\ncalendar write FAILED: {type(exc).__name__}: {exc}")
        return 1
    print(f"\nGoogle Calendar: {counts['inserted']} inserted, "
          f"{counts['updated']} updated, {counts['unchanged']} unchanged, "
          f"{gone} stale block(s) removed")
    return 10


def main() -> int:
    today = date.today()
    blocked = blocked_days()

    try:
        decision = shabbat_flag(sys.argv)
        window = window_flag(sys.argv)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    source = "command line"
    if decision is None:
        # No flag: has the phone decided? The file counts only when it
        # DISAGREES with the preferences -- when it agrees it is the mirror
        # of a decision already applied, not a new one.
        from_phone = phone_decision()
        if from_phone is not None and from_phone is not preferences()["study_on_shabbat"]:
            decision, source = from_phone, str(PHONE_DECISION)
    if decision is not None:
        set_shabbat(decision, PREFS)
        print(f"saved: study on Shabbat = {decision}  ({PREFS.relative_to(ROOT)}, "
              f"from {source})")
    if window is not None:
        set_window(window, PREFS)
        print(f"saved: study window = {window}  ({PREFS.relative_to(ROOT)})")
    # Either switch is a decision: the plan is redone and the board rebuilt.
    decided = decision is not None or window is not None
    # Both sides say the same thing after this, whichever side changed it.
    # Also seeds the file the first time, so it exists for the phone to edit.
    mirror_decision(preferences()["study_on_shabbat"])
    # The launchd watcher runs this on every change to the iCloud folder,
    # including iCloud's own metadata churn. With nothing decided there is
    # nothing to replan, and a full plan plus calendar write on every flicker
    # is the wrong price for a no-op.
    if not decided and "--only-if-decided" in sys.argv:
        return 0

    try:
        items = merge_assessments(assessments_from_syllabi(),
                                  assessments_from_canvas())
    except Exception as exc:                  # noqa: BLE001
        print(f"study plan FAILED: {type(exc).__name__}: {exc}")
        return 1

    upcoming = sorted((a for a in items if a.on > today), key=lambda a: a.on)
    if not upcoming:
        print("no upcoming assessments with a date -- nothing to plan\n"
              "  syllabi carry no key_dates yet, and Canvas has no dated assignments")
        # Still write on --write, with an empty plan. "Nothing to plan" and
        # "nothing should be on the calendar" are the same statement, and the
        # last assessment being marked or cancelled lands HERE, not below --
        # returning early would strand its blocks with nothing left to clear
        # them. The exit code stays 0: a successful clear is still "nothing to
        # plan", and 10 would claim a plan was produced.
        code = 0
        if "--write" in sys.argv:
            code = 0 if write_to_calendar([]) != 1 else 1
        # The decision still needs to reach the page, even with nothing to
        # plan: the panel states which way the plan is built.
        if decided and code != 1:
            from build_dashboard import main as rebuild
            rebuild()
        return code

    prefs = preferences()
    busy = class_blocks()
    start_hour, latest = window_hours(prefs)
    print(f"preferences: study on Shabbat = {prefs['study_on_shabbat']}, "
          f"{window_name(prefs)} blocks from {start_hour}:00 "
          f"(last start {latest}:00), avoiding {len(busy)} class sessions\n")

    planned, refused = [], []
    for item in upcoming:
        sessions = plan(item, today, blocked, busy=busy,
                        start_hour=start_hour, latest=latest,
                        per_point=prefs["hours_per_weight_point"],
                        study_on_shabbat=prefs["study_on_shabbat"])
        (planned if sessions else refused).append((item, sessions))

    # Each assessment is planned independently, so two exams in one week both
    # want the same evening. Lay them end to end before showing anything.
    everything = [s for _, ss in planned for s in ss]
    # The window's hours, not the defaults: with a morning window the
    # defaults dragged every 07:00 block to 20:00.
    laid = deconflict(everything, latest, busy=busy,
                      study_on_shabbat=prefs["study_on_shabbat"])
    dropped = dropped_for_space(everything, laid)
    by_key = {}
    for s in laid:
        by_key.setdefault((s.course, s.title), []).append(s)
    planned = [(item, by_key.get((item.course, item.title), []))
               for item, _ in planned]
    planned = [(i, ss) for i, ss in planned if ss]

    for item, sessions in planned:
        hours = sum((s.end - s.start).total_seconds() for s in sessions) / 3600
        print(f"\n{item.course} — {item.title}  ({item.on}, {item.weight_pct}% of grade)")
        print(f"  {len(sessions)} session(s), {hours:.1f}h total")
        for s in sessions:
            mins = int((s.end - s.start).total_seconds() / 60)
            print(f"    {s.start:%a %d %b %H:%M}  {mins} min  "
                  f"({s.days_before} day(s) before)")

    for item, _ in refused:
        why = ("no grade weight known -- refusing to plan against a guess"
               if item.weight_pct is None else "no free day left before it")
        print(f"\n{item.course} — {item.title} ({item.on}): NOT PLANNED, {why}")

    if dropped:
        print(f"\n{dropped} session(s) did not fit before {latest}:00 and were dropped "
              "rather than scheduled where they would not happen.")

    # `and laid` used to guard this, which was wrong the moment the write
    # started pruning: an exam that is cancelled or moved out of range leaves
    # NO plan, and skipping the write on an empty plan is exactly the case
    # where the stale blocks most need clearing. An empty plan is a real
    # answer -- write it.
    code = 10 if planned else 0
    if "--write" in sys.argv:
        code = write_to_calendar(laid)
    elif planned:
        print("\nRun again with --write to put these on your calendar.")

    # A decision was just made: the board must show the plan it produced, not
    # the one it was built with. Rebuilt here rather than left to the next
    # sweep, because "I changed it and the page still says the old thing" is
    # exactly the complaint that got the checkbox removed.
    if decided and code != 1:
        from build_dashboard import main as rebuild
        rebuild()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
