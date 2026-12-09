"""Class blocks and deadlines as calendar events.

Calendar inversion: business deep-work and soccer are immovable. Class blocks are
fixed. Study blocks are flexible and sized by study.py -- never by how much
material exists.

Meeting times are absent from the Canvas API (docs/api-findings.md §6), but 1 of
6 readable syllabi carries them in full, so class blocks come from the syllabus
extract and the user is asked only for what is missing.

This module builds events and writes .ics. It does NOT talk to Google: that needs
an OAuth client (credentials.json) that only the user can create, and building an
untestable API writer ahead of those credentials buys nothing. An .ics import
reaches the same calendar today.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .extract.syllabus import SyllabusExtract
from .roster import dropped_codes

TZID = "America/New_York"
# RFC 5545 BYDAY codes in Python's weekday() order (Monday = 0).
WEEKDAY_CODES = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]

# How far ahead to schedule a course whose term end is unknown. The daily job
# re-runs and extends the window, so this is a horizon, not a guess at a
# semester length -- and because sync is idempotent, extending costs nothing.
PROVISIONAL_WEEKS = 12


@dataclass(frozen=True)
class CalendarEvent:
    uid: str
    summary: str
    start: datetime
    end: datetime
    rrule: str | None = None
    location: str | None = None
    description: str | None = None
    # Deadlines are all-day banners rather than timed blocks: a due date is a
    # day, and a timed event would collide with a schedule already holding five
    # classes a day.
    all_day: bool = False


def _parse_hhmm(value: str) -> tuple[int, int]:
    hour, minute = value.split(":")
    return int(hour), int(minute)


def _first_occurrence(term_start: date, days: list[str]) -> date:
    """The first date on or after term_start that the class actually meets.

    Without this a Tuesday/Thursday class whose term starts on a Wednesday would
    emit its first block on that Wednesday -- a meeting that does not exist.
    """
    wanted = {WEEKDAY_CODES.index(d) for d in days}
    for offset in range(7):
        candidate = term_start + timedelta(days=offset)
        if candidate.weekday() in wanted:
            return candidate
    raise ValueError(f"no weekday in {days}")


def is_finished(extract: SyllabusExtract, today: date | None = None) -> bool:
    """True when the course's term has already ended.

    A finished course keeps its extract -- the grading data stays useful -- but
    must never reach the calendar. MAT-1160 ended in Fall 2025 and still had
    complete meeting times, so the fill cheerfully wrote a dead class onto a
    2026 calendar.

    A missing term_end is NOT treated as finished: unknown is not over.
    """
    if not extract.term_end:
        return False
    return date.fromisoformat(extract.term_end) < (today or date.today())


def in_term(extract: SyllabusExtract, today: date | None = None) -> bool:
    """True for a course whose term is dated and not yet over.

    The dashboard's class list was "every extract that produced a calendar
    block", which silently left out a registered course the registrar
    publishes no meeting times for (HES-1040, 2026-09-05). A dated,
    unfinished term is what makes a class current; a block is not required.
    An extract with no term dates -- the syllabus-only ones from past terms
    -- is not current.
    """
    return bool(extract.term_start and extract.term_end) and not is_finished(extract, today)


class CurrentCourse:
    """The one rule for "this student is taking this course".

    The dashboard tabs and the Drive folders both ask it, so a course the
    board shows cannot be missing its folders. A dated unfinished term
    counts even when the registrar published no meeting times; a finished
    term does not.
    """

    @staticmethod
    def listed(extract, code: str, today: date | None = None,
               events: list | None = None) -> bool:
        found = class_events(extract, code, today) if events is None else events
        return bool(found or in_term(extract, today))


def class_events(
    extract: SyllabusExtract, course_code: str, today: date | None = None
) -> list[CalendarEvent]:
    """One recurring event per meeting block. Skips what it cannot know.

    Returns [] rather than guessing when clock times or term bounds are missing,
    and [] for a course whose term has already ended. A block on the wrong day at
    an invented hour is worse than no block: it gets trusted, and it is silently
    wrong every week for a semester.
    """
    if not extract.term_start:
        return []
    if is_finished(extract, today):
        return []

    now = today or date.today()
    term_start = date.fromisoformat(extract.term_start)
    provisional = extract.term_end is None
    if provisional:
        # Unknown end: schedule a bounded window and let the daily job push it
        # forward. Emitting nothing is useless; inventing an end asserts classes
        # that may not happen.
        term_end = max(now, term_start) + timedelta(weeks=PROVISIONAL_WEEKS)
    else:
        term_end = date.fromisoformat(extract.term_end)
    events: list[CalendarEvent] = []

    for index, meeting in enumerate(extract.meeting_times):
        if not meeting.is_complete:
            continue
        start_h, start_m = _parse_hhmm(meeting.start)      # type: ignore[arg-type]
        end_h, end_m = _parse_hhmm(meeting.end)            # type: ignore[arg-type]
        label = f" ({meeting.label})" if meeting.label else ""
        summary = f"{course_code}{label} — {extract.course_name}"
        description = extract.attendance_policy
        if provisional:
            note = (f"PROVISIONAL: term end unknown, scheduled to "
                    f"{term_end:%Y-%m-%d} and extended on each run. "
                    "Holiday gaps are not known -- delete individual "
                    "occurrences, or supply the real class dates.")
            description = f"{description}\n\n{note}" if description else note

        def _at(day: date, hour: int, minute: int) -> datetime:
            return datetime.combine(day, datetime.min.time()).replace(hour=hour, minute=minute)

        if meeting.dates:
            # Explicit dates win. A weekly rule over the same span would invent
            # classes on every holiday the syllabus skips.
            for iso in sorted(meeting.dates):
                day = date.fromisoformat(iso)
                events.append(CalendarEvent(
                    uid=f"canvas-agent-{course_code.lower()}-block{index}-{iso}@localhost",
                    summary=summary,
                    start=_at(day, start_h, start_m),
                    end=_at(day, end_h, end_m),
                    location=meeting.room,
                    description=description,
                ))
            continue

        # A block with its own range recurs inside it, never past the term.
        block_start = term_start
        block_end = term_end
        if meeting.first_day:
            block_start = max(term_start, date.fromisoformat(meeting.first_day))
        if meeting.last_day:
            block_end = min(term_end, date.fromisoformat(meeting.last_day))
        if block_end < block_start:
            continue
        first = _first_occurrence(block_start, meeting.days)
        events.append(CalendarEvent(
            # Stable by construction so a re-import updates instead of duplicating.
            uid=f"canvas-agent-{course_code.lower()}-block{index}@localhost",
            summary=summary,
            start=_at(first, start_h, start_m),
            end=_at(first, end_h, end_m),
            rrule=f"FREQ=WEEKLY;BYDAY={','.join(meeting.days)};UNTIL={block_end:%Y%m%d}T235959Z",
            location=meeting.room,
            description=description,
        ))
    return events


# Everything _weekly_rule knows how to honour. A rule carrying anything else
# -- INTERVAL, COUNT, BYSETPOS -- is refused rather than half-read: reading
# BYDAY off `FREQ=WEEKLY;BYDAY=TU;INTERVAL=2` marks a fortnightly lab busy
# every week, and the planner then refuses Tuesdays it could have used.
_HONOURED = {"FREQ", "BYDAY", "UNTIL", "WKST"}


def _weekly_rule(rule: str) -> tuple[set[int], date | None] | None:
    """(weekdays, last day) for a rule in the one shape class_events writes,
    or None for any other. Unknown rules are not guessed at."""
    parts = dict(p.split("=", 1) for p in rule.split(";") if "=" in p)
    if parts.get("FREQ") != "WEEKLY" or "BYDAY" not in parts:
        return None
    if parts.keys() - _HONOURED:
        return None
    try:
        days = {WEEKDAY_CODES.index(d) for d in parts["BYDAY"].split(",")}
        # UNTIL is written above as `<local last day>T235959Z` -- a UTC
        # instant, so a conforming client drops a class starting after 19:00
        # local on that day while this reads the date and keeps it. One
        # evening a term, and this side is the one that matches the intent;
        # named here because the two readers genuinely disagree.
        until = (datetime.strptime(parts["UNTIL"][:8], "%Y%m%d").date()
                 if "UNTIL" in parts else None)
    except ValueError:
        return None
    return days, until


def occurrences(events: list[CalendarEvent], start: date,
                end: date) -> list[CalendarEvent]:
    """Every occurrence of `events` falling between `start` and `end`, as
    concrete blocks with no RRULE.

    A weekly class is ONE event carrying a rule, so anything that reads
    .start/.end straight off it sees only the term's FIRST meeting. That is
    how the study planner came to book blocks on top of every later lecture:
    the busy list it was handed described one Wednesday in August. Callers
    that need to ask "is this hour free" must expand first.

    An event whose rule is in any other shape is passed through unexpanded
    rather than guessed at -- no worse than the single occurrence the caller
    had before, and it does not invent meetings.
    """
    out: list[CalendarEvent] = []
    for event in events:
        rule = _weekly_rule(event.rrule) if event.rrule else None
        if rule is None:
            if start <= event.start.date() <= end:
                out.append(event)
            continue
        days, until = rule
        length = event.end - event.start
        day = max(start, event.start.date())
        last = min(end, until) if until is not None else end
        while day <= last:
            if day.weekday() in days:
                begins = datetime.combine(day, event.start.time())
                out.append(replace(event, start=begins, end=begins + length,
                                   rrule=None))
            day += timedelta(days=1)
    return out


def _escape(text: str) -> str:
    """RFC 5545 escaping. An unescaped comma silently truncates a field."""
    text = text.replace("\r\n", "\n").replace("\r", "")   # a bare CR is a line end to some parsers
    return text.replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")


def to_ics(events: list[CalendarEvent], tzid: str = TZID) -> str:
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0",
        "PRODID:-//studybuddy//EN", "CALSCALE:GREGORIAN",
    ]
    for event in events:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{event.uid}",
            f"DTSTART;TZID={tzid}:{event.start:%Y%m%dT%H%M%S}",
            f"DTEND;TZID={tzid}:{event.end:%Y%m%dT%H%M%S}",
            f"SUMMARY:{_escape(event.summary)}",
        ]
        if event.rrule:
            lines.append(f"RRULE:{event.rrule}")
        if event.location:
            lines.append(f"LOCATION:{_escape(event.location)}")
        if event.description:
            lines.append(f"DESCRIPTION:{_escape(event.description)}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# --------------------------------------------------------------- Google sync

# calendar.events, chosen deliberately over the narrower calendar.app.created.
#
# app.created can only touch calendars this app made itself -- safer, but it
# CANNOT write to `primary`, and school blocks on the main calendar is what was
# asked for. The cost, stated plainly: this token can edit events on every
# calendar Ari owns, not only school ones. Mitigated by sync_events() never
# deleting, and by every event carrying a canvas_agent_uid tag so a re-run
# touches only events this agent created.
GOOGLE_SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
UID_PROPERTY = "canvas_agent_uid"


def to_google_event(event: CalendarEvent, tzid: str = TZID) -> dict:
    """A CalendarEvent as Google's insert/update body.

    timeZone is set explicitly on both ends. A naive dateTime makes Google fall
    back to the calendar's default zone, which silently shifts every class the
    moment the calendar's zone differs from the campus's.
    """
    if event.all_day:
        # Google's all-day end date is EXCLUSIVE. Sending the same date renders a
        # zero-length event that vanishes from the calendar.
        when = {
            "start": {"date": event.start.date().isoformat()},
            "end": {"date": (event.start.date() + timedelta(days=1)).isoformat()},
        }
    else:
        when = {
            "start": {"dateTime": f"{event.start:%Y-%m-%dT%H:%M:%S}", "timeZone": tzid},
            "end": {"dateTime": f"{event.end:%Y-%m-%dT%H:%M:%S}", "timeZone": tzid},
        }
    body: dict = {
        "summary": event.summary,
        **when,
        # Idempotency tag. Google generates its own ids, so re-runs are matched
        # on this instead -- otherwise every run double-books the semester.
        "extendedProperties": {"private": {UID_PROPERTY: event.uid}},
    }
    if event.rrule:
        body["recurrence"] = [f"RRULE:{event.rrule}"]
    if event.location:
        body["location"] = event.location
    if event.description:
        body["description"] = event.description
    return body


# A read timing out mid-sync took the whole 7am stage down with a raw traceback
# on 2026-08-29, after which the audit showed the calendar was actually fine.
# Transient, so it is retried; a real refusal (401/403/404) is not, because
# retrying a permission error just delays an honest failure.
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_ATTEMPTS = 4


def _is_transient(exc: Exception) -> bool:
    """OSError covers socket timeouts, resets, and ssl read timeouts.

    Google Calendar reports a rate limit as a 403, not a 429: the body says
    `reason: rateLimitExceeded` (or userRateLimitExceeded). A 403 for any
    other reason is a real permission failure and must not be retried.
    On 2026-09-02 two sweeps ran at once, one hit that 403 mid-sync and
    calendar_fill died on the first attempt.
    """
    if isinstance(exc, (TimeoutError, ConnectionError, OSError)):
        return True
    status = getattr(getattr(exc, "resp", None), "status", None)
    if status == 403:
        details = str(getattr(exc, "error_details", "")).lower()
        return "ratelimitexceeded" in details
    return status in RETRY_STATUSES


def with_retry(operation, *, attempts: int = MAX_ATTEMPTS, sleep=time.sleep,
               describe: str = "google call"):
    """Run `operation`, retrying transient failures with exponential backoff.

    Deliberately wraps a whole read-then-write operation rather than a single
    HTTP request. A write whose response is lost has still landed, so retrying
    the request alone would double it; retrying the operation re-reads first
    and finds what the lost response would have reported.
    """
    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except Exception as exc:
            if attempt == attempts or not _is_transient(exc):
                raise
            delay = 2 ** (attempt - 1)
            print(f"{describe} failed ({type(exc).__name__}), "
                  f"retrying in {delay}s (attempt {attempt}/{attempts - 1})")
            sleep(delay)


def _instant(when: dict) -> str:
    """A start/end as a comparable string, whichever shape it arrived in.

    Google returns a timed event as RFC 3339 with an offset
    (`2026-09-01T09:00:00-04:00`); the body sent is a naive local time plus
    a timeZone. Both are reduced to the same UTC instant so a re-run does
    not see every class as changed by its own offset.
    """
    from zoneinfo import ZoneInfo

    if "date" in when:
        return str(when["date"])
    stamp = datetime.fromisoformat(str(when.get("dateTime", "")))
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=ZoneInfo(when.get("timeZone", TZID)))
    return stamp.astimezone(ZoneInfo("UTC")).isoformat()


def _same(found: dict, body: dict) -> bool:
    """Whether the event Google holds already says what `body` says.

    Only the fields this tool writes are compared. Anything Google adds on
    its own (ids, etags, creator, reminders) is not a change.
    """
    try:
        if _instant(found.get("start", {})) != _instant(body["start"]):
            return False
        if _instant(found.get("end", {})) != _instant(body["end"]):
            return False
    except (ValueError, TypeError):
        return False
    for field in ("summary", "location", "description", "recurrence"):
        if (found.get(field) or None) != (body.get(field) or None):
            return False
    return True


def _upsert(service, calendar_id: str, event: CalendarEvent,
            dry_run: bool = False, tzid: str = TZID) -> str:
    """Create, update, or leave alone ONE event, keyed on its uid.

    Returns "inserted", "updated" or "unchanged". Idempotent by construction,
    which is what makes the retry above safe. With dry_run the lookup still
    happens, so the answer is real, but nothing is written.

    An event that already says what it should is NOT rewritten. Every sweep
    used to update all 296 class blocks, three times a day -- about 600
    calls a run for a calendar that had not changed -- which is how two
    overlapping sweeps reached Google's rate limit on 2026-09-02.
    """
    # Every page, until a match: Google may answer with an empty page and a
    # nextPageToken, and reading only the first inserted a copy every run
    # (227 duplicates on the real calendar, found 2026-09-29).
    found, page = [], None
    while True:
        resp = service.events().list(
            calendarId=calendar_id,
            privateExtendedProperty=f"{UID_PROPERTY}={event.uid}",
            showDeleted=False,
            pageToken=page,
        ).execute()
        found = resp.get("items", [])
        page = resp.get("nextPageToken")
        if found or not page:
            break

    body = to_google_event(event, tzid)
    if found and _same(found[0], body):
        return "unchanged"
    if dry_run:
        return "updated" if found else "inserted"
    if found:
        service.events().update(
            calendarId=calendar_id, eventId=found[0]["id"], body=body
        ).execute()
        return "updated"
    service.events().insert(calendarId=calendar_id, body=body).execute()
    return "inserted"


def sync_events(service, calendar_id: str, events: list[CalendarEvent],
                sleep=time.sleep, dry_run: bool = False, tzid: str = TZID) -> dict[str, int]:
    """Insert or update each event; leave a matching one alone.
    Never deletes, never duplicates.

    dry_run reports the same counts without writing. It used to be honoured
    only by prune_orphans(), so `--dry-run` still rewrote every event.

    Deletion is deliberately not implemented: an over-eager cleanup pass that
    mistakes a hand-edited event for a stale one destroys work that cannot be
    recovered. Stale blocks are removed by hand.
    """
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    for event in events:
        action = with_retry(
            lambda e=event: _upsert(service, calendar_id, e, dry_run=dry_run, tzid=tzid),
            sleep=sleep, describe=f"sync {event.uid}",
        )
        counts[action] += 1
    return counts


def google_service(
    credentials_path: str,
    token_path: str,
    scopes: list[str] | None = None,
    api: str = "calendar",
    version: str = "v3",
    login_hint: str | None = None,
):
    """Authorised Google client, running the consent flow on first use.

    Parameterised by scopes/api because school mail lives in a DIFFERENT Google
    account than the calendar, with its own token file. Merging them would mean
    one grant could both read mail and write the calendar.

    Opens a browser once and caches the grant in token_path, which is
    gitignored. Raises with the console steps rather than a stack trace when the
    OAuth client is missing, because that file is the only part a user must
    create by hand.
    """
    from pathlib import Path

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    scopes = scopes or GOOGLE_SCOPES
    token_file, client_file = Path(token_path), Path(credentials_path)
    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), scopes)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not client_file.exists():
                raise FileNotFoundError(
                    f"{client_file} not found. Create an OAuth client:\n"
                    "  1. console.cloud.google.com -> new project\n"
                    "  2. APIs & Services -> Library -> enable 'Google Calendar API'\n"
                    "  3. APIs & Services -> Credentials -> Create credentials\n"
                    "     -> OAuth client ID -> Desktop app\n"
                    "  4. Download the JSON, save it as this path.\n"
                    "If the consent screen asks, add yourself as a test user."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(client_file), scopes)
            # Without these, Google silently reuses whichever account the
            # browser is already signed into -- which authorised the personal
            # Gmail twice when the school account was wanted.
            extra = {"prompt": "select_account consent"}
            if login_hint:
                extra["login_hint"] = login_hint
            creds = flow.run_local_server(port=0, **extra)
        token_file.write_text(creds.to_json())

    return build(api, version, credentials=creds)



_BLOCK_UID = re.compile(r"^(canvas-agent-[a-z0-9-]+-block\d+)[-@]")


def prunable_uid_prefixes(extract_dir, produced_uids) -> tuple[str, ...]:
    """The uid prefixes a prune may delete under, one per class BLOCK.

    Two kinds, for two reasons. Every ARCHIVED extract -- roster_sync moves
    one there when Canvas stops serving the course -- gets its whole family
    (`canvas-agent-<code>-block`): a dropped course produces no events and its
    remaining blocks are exactly the orphans to remove. A LIVE extract gets
    only the blocks that produced an event this run, as `...-block<N>-` and
    `...-block<N>@` (the explicit-date and weekly-rule shapes): a live block
    that yields nothing (clock times removed, term date missing) is
    incomplete, not cancelled, and pruning under it would erase a
    still-enrolled class. It fails closed and stays on the calendar.

    A code that is both live and archived is live: a stale archived file must
    not make a re-enrolled course prunable.
    """
    prefixes = set(class_uid_prefixes(dropped_codes(extract_dir)))
    for uid in produced_uids:
        found = _BLOCK_UID.match(uid)
        if found:
            prefixes.add(found.group(1) + "-")
            prefixes.add(found.group(1) + "@")
    return tuple(sorted(prefixes))


def class_uid_prefixes(course_codes) -> tuple[str, ...]:
    """The uid prefix of every class block, one per course.

    Class-block uids embed the COURSE (`canvas-agent-eco-1010-block0-...`),
    so unlike the study and deadline families there is no single prefix that
    covers them -- which is exactly why `calendar_fill` was calling
    prune_orphans with no prefix at all, and sweeping up both other families.

    Built from the course codes the caller knows about rather than from the
    events it just generated: a course whose every date was cancelled produces
    NO events, and its stale blocks are precisely the orphans worth removing.
    """
    return tuple(f"canvas-agent-{code.lower()}-block" for code in sorted(course_codes))


def _starts_before(event: dict, day: date, tzid: str = TZID) -> bool:
    """Whether a Google event's own start falls before `day` (campus local).

    A start it cannot read counts as BEFORE, so the event is kept: this is a
    guard on a deletion, and an event it cannot date is not one to delete.
    """
    when = event.get("start") or {}
    try:
        if "date" in when:
            return date.fromisoformat(str(when["date"])) < day
        stamp = datetime.fromisoformat(str(when.get("dateTime", "")))
    except ValueError:
        return True
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=ZoneInfo(when.get("timeZone", tzid)))
    return stamp.astimezone(ZoneInfo(tzid)).date() < day


def _until_for(event: dict, day: date, tzid: str = TZID) -> str:
    """UNTIL for a rule ending before `day`, in DTSTART's value type.

    RFC 5545: UNTIL must match DTSTART -- a DATE for an all-day master, a UTC
    DATE-TIME for a timed one -- and it is INCLUSIVE, so the all-day form is
    the day before. Local midnight as UTC keeps a late class the evening
    before and drops everything from `day` on.
    """
    if "date" in (event.get("start") or {}):
        return (day - timedelta(days=1)).strftime("%Y%m%d")
    return (datetime.combine(day, datetime.min.time(), tzinfo=ZoneInfo(tzid))
            .astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ"))


def _rule_parts(rule: str) -> list[str]:
    return [p for p in rule[6:].split(";") if p]


def _until_ends(until: str) -> datetime | None:
    """The UTC instant after which an UNTIL admits no occurrence, or None
    when it cannot be read. A DATE is inclusive of its whole day."""
    try:
        if len(until) == 8:
            return datetime.strptime(until, "%Y%m%d").replace(
                tzinfo=ZoneInfo("UTC")) + timedelta(days=1)
        return datetime.strptime(until, "%Y%m%dT%H%M%SZ").replace(tzinfo=ZoneInfo("UTC"))
    except ValueError:
        return None


def _already_ends_by(recurrence: list[str], until: str) -> bool:
    """Whether every RRULE already ends no later than `until`, compared as
    instants. True means a previous run truncated this master: nothing to
    write. An UNTIL it cannot read counts as not ended, so it is rewritten."""
    rules = [r for r in recurrence if r.upper().startswith("RRULE:")]
    if not rules:
        return True
    floor = _until_ends(until)
    for rule in rules:
        existing = [p[6:] for p in _rule_parts(rule) if p.upper().startswith("UNTIL=")]
        ends = _until_ends(existing[0]) if existing else None
        if ends is None or floor is None or ends > floor:
            return False
    return True


def _truncated_rules(recurrence: list[str], until: str) -> list[str]:
    out = []
    for rule in recurrence:
        if rule.upper().startswith("RRULE:"):
            parts = [p for p in _rule_parts(rule)
                     if not p.upper().startswith(("UNTIL=", "COUNT="))]
            rule = "RRULE:" + ";".join(parts + [f"UNTIL={until}"])
        out.append(rule)
    return out


def _truncate_recurrence(service, calendar_id: str, event: dict, day: date,
                         sleep=time.sleep, tzid: str = TZID) -> bool:
    """Cut the master's rule at `day`. False when a previous run already did."""
    until = _until_for(event, day, tzid)
    if _already_ends_by(event["recurrence"], until):
        return False
    body = {"recurrence": _truncated_rules(event["recurrence"], until)}
    with_retry(
        lambda: service.events().patch(
            calendarId=calendar_id, eventId=event["id"], body=body
        ).execute(),
        sleep=sleep, describe=f"truncate {event['id']}",
    )
    return True


def prune_orphans(
    service,
    calendar_id: str,
    keep_uids: set[str],
    dry_run: bool = False,
    time_min: str | None = None,
    time_max: str | None = None,
    uid_prefix: str | tuple[str, ...] | None = None,
    not_before: date | None = None,
    sleep=time.sleep,
    tzid: str = TZID,
) -> int:
    """Delete events this agent created that the current extracts no longer produce.

    `not_before` is a floor applied CLIENT-SIDE to each event's own start:
    anything starting before that day is kept, so a dropped course's past
    classes and a finished course's history survive. It is not `timeMin`,
    because what Google's timeMin does to a recurring master listed with
    singleEvents=False is unverified; a master's start is its first
    occurrence, so an old weekly rule is kept rather than guessed at.

    Deliberately narrow. `sync_events()` never deletes, which is right for a
    normal run -- but it leaves orphans whenever a uid changes shape, and
    switching a course from a weekly rule to explicit dates does exactly that.
    That doubled every Zman class on the real calendar.

    Google's `privateExtendedProperty` filter needs an exact `key=value` and
    cannot wildcard on the key, so the listing is unfiltered over a bounded
    window and the tag is checked client-side. Events without our tag are never
    considered, so the rest of the calendar is invisible here.

    `singleEvents=False` so a recurring series is seen once as its master --
    otherwise every expanded occurrence would be deleted individually.

    `uid_prefix` narrows it to ONE family of our own events, and accepts a
    TUPLE because the class-block family is per-course -- see
    class_uid_prefixes(). Without it the
    caller must pass every uid the agent still wants on the calendar, from
    every producer -- so a caller holding only its own uids would delete the
    other producers' events. Study blocks and class blocks are exactly that
    pair: both carry this tag, and each planner knows only its own. Pass the
    prefix and the other family is invisible, the same way the rest of the
    calendar already is.
    """
    removed = 0
    page_token = None
    while True:
        params = {
            "calendarId": calendar_id,
            "showDeleted": False,
            "maxResults": 2500,
            "pageToken": page_token,
            "singleEvents": False,
        }
        if time_min:
            params["timeMin"] = time_min
        if time_max:
            params["timeMax"] = time_max
        resp = with_retry(lambda: service.events().list(**params).execute(),
                          sleep=sleep, describe="list orphan page")
        for event in resp.get("items", []):
            uid = (event.get("extendedProperties", {})
                        .get("private", {})
                        .get(UID_PROPERTY))
            if not uid or uid in keep_uids:
                continue
            # `None` means unscoped; an EMPTY tuple means no family at all,
            # and `startswith(())` is False, so it prunes nothing. Treating
            # the two alike would turn a run with no class blocks into a
            # sweep of every study block and deadline this agent owns.
            if uid_prefix is not None and not uid.startswith(uid_prefix):
                continue
            if not_before and _starts_before(event, not_before, tzid):
                if event.get("recurrence"):
                    # An old weekly rule is neither kept nor deleted: its past
                    # occurrences happened, its future ones are the orphans.
                    # Truncating the rule at the floor leaves exactly that,
                    # once -- a master cut on an earlier run is not recounted.
                    if _already_ends_by(event["recurrence"],
                                        _until_for(event, not_before, tzid)):
                        continue
                    # Reported, not counted: the master stays, only its
                    # future occurrences go, and "removed" must stay true.
                    verb = "would cut" if dry_run else "cut"
                    print(f"    prune: {verb} weekly rule "
                          f"{event.get('summary', uid)!s:.60} at {not_before}")
                    if not dry_run:
                        _truncate_recurrence(service, calendar_id, event,
                                             not_before, sleep=sleep, tzid=tzid)
                continue
            removed += 1
            if not dry_run:
                # A lost response means the event is already gone, and Google
                # answers the retry with 410. That is the state this wanted,
                # so it counts as removed; every other error still surfaces.
                try:
                    with_retry(
                        lambda e=event: service.events().delete(
                            calendarId=calendar_id, eventId=e["id"]
                        ).execute(),
                        sleep=sleep, describe=f"delete {event['id']}",
                    )
                except Exception as exc:
                    if getattr(getattr(exc, "resp", None), "status", None) != 410:
                        raise
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return removed
