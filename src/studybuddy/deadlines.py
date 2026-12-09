"""Assignment due dates as all-day calendar events.

The subtle part is the timezone. Canvas returns `due_at` in UTC, so a deadline
of 2026-09-10 23:59 America/New_York arrives as `2026-09-11T03:59:00Z`. Reading
the date off the UTC string puts the deadline a day LATE -- the direction that
costs marks. Every due date is converted to campus local time before its day is
taken.

Deadlines are all-day banners rather than timed blocks: a due date is a day, and
a timed event would collide with a schedule that already holds five classes a
day. The local due TIME is kept in the summary, because 09:00 and 23:59 are very
different deadlines.
"""
from __future__ import annotations

import html as _html
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .calendar_sync import CalendarEvent, TZID

CAMPUS = ZoneInfo(TZID)


def _parse(due_at: str) -> datetime:
    """Canvas sends `...Z`; fromisoformat wants an offset."""
    return datetime.fromisoformat(due_at.replace("Z", "+00:00"))


# `tz` is the campus's zone. The hosted server passes each student's
# (studybuddy_server/campus.py); the local build is one campus per clone and
# takes the default.

def due_local_date(due_at: str, tz: ZoneInfo = CAMPUS) -> date:
    """The campus-local DAY a deadline falls on."""
    return _parse(due_at).astimezone(tz).date()


def due_local_time(due_at: str, tz: ZoneInfo = CAMPUS) -> str:
    return _parse(due_at).astimezone(tz).strftime("%H:%M")


def due_local(due_at: str, tz: ZoneInfo = CAMPUS) -> str:
    """The deadline as a person reads it, with its zone named: what a brief
    hands the agent beside the raw UTC stamp, which read as 03:59 to one."""
    return _parse(due_at).astimezone(tz).strftime(f"%a %-d %b %Y %H:%M {tz.key}")


def bare_code(course_code: str) -> str:
    """`ECO-1010-261` -> `ECO-1010`. Canvas appends a SECTION to every code.

    Nothing else in this tool models sections: the tabs, the tints, the note
    folders and the syllabus extracts are all keyed on the bare code, so a
    deadline carrying the section suffix matches none of them.

    Takes the first two segments rather than dropping the last, because the
    latter is not idempotent -- `rsplit("-", 1)` turns an already-bare
    `JTH-1022` into `JTH`. Sections are not all numeric either (`JTH-1022-F10`
    is a real YU code), so this cannot test the suffix for digits.
    """
    return "-".join(course_code.split("-")[:2])


# A brief's own alternative deadline (spec 2026-11-08, item 5): the header's
# due_at is not always the whole story — the FYWR Exploratory Essay's brief
# says due Tue Nov 10, 18:45 and, in its body, "OR no later than Wed,
# Nov. 11, 6:45 PM, based on group's availability". Extraction is narrow on
# purpose: an explicit alternative-date stem, a month-name date, and the
# excerpt always travels with any parsed date, so a reader can check the
# words the date was read from. Anything weaker — a stem with no date, a
# date that is not after the primary — is carried as the excerpt alone,
# never as a parsed claim.
_FALLBACK_STRONG = ("or no later than", "no later than")
_FALLBACK_WEAK = ("or by", "or before", "or until")
_FALLBACK_DATE = re.compile(
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})"
    r"(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?"
    r"(?:,?\s+(?:at\s+)?(\d{1,2}):(\d{2})\s*([AP])[. ]?M\.?)?", re.I)
_MONTHS = {name: n for n, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _plain(description: str) -> str:
    """A brief's body as text: tags out, entities read, whitespace single."""
    return " ".join(_html.unescape(re.sub(r"<[^>]+>", " ", description)).split())


def due_fallback(description: str | None, due_at: str | None,
                 tz: ZoneInfo = CAMPUS) -> dict | None:
    """The alternative deadline an assignment's own brief states, or None.

    Returns {"text": the brief's clause, "date": a UTC stamp in due_at's
    shape, or None}. `date` is set only when the clause names a month-name
    date (a year is the primary's when the brief omits it, a missing time
    is the primary due's campus time) that falls strictly after the
    primary due; a clause restating the primary exactly is no fallback
    and returns None. The weak stems ("or by" and kin) count only with a
    date in the clause; "no later than" carries its clause regardless,
    since the clause itself is the condition ("no later than the end of
    the week"). A fallback needs a primary, so an undated assignment
    returns None — undated work is surfaced as undated, never backfilled
    from a clause.
    """
    if not description or not due_at:
        return None
    try:
        primary = _parse(due_at)
    except ValueError:
        return None
    body = _plain(description)
    low = body.lower()
    found: tuple[int, str, bool] | None = None     # (start, stem, strong)
    for stem in _FALLBACK_STRONG + _FALLBACK_WEAK:
        at = low.find(stem)
        if at >= 0 and (found is None or at < found[0]
                        or (at == found[0] and len(stem) > len(found[1]))):
            found = (at, stem, stem in _FALLBACK_STRONG)
    if found is None:
        return None
    start, _, strong = found
    # The clause runs to its sentence's end; a period inside it (the one in
    # "Nov. 11", a decimal) is not the end.
    end = len(body)
    for i in range(start, len(body)):
        if body[i] in "!?":
            end = i
            break
        if body[i] == "." and body[i + 1:i + 2] in ("", " ") \
                and body[max(0, i - 3):i].lower() not in _MONTHS \
                and body[max(0, i - 4):i].lower() != "sept":
            end = i
            break
    clause = body[start:min(end, start + 200)].strip()
    m = _FALLBACK_DATE.search(clause)
    if m is None:
        return {"text": clause, "date": None} if strong else None
    month = _MONTHS[m.group(1).lower()[:3]]
    local = primary.astimezone(tz)
    try:
        if m.group(4) is not None:
            hour = int(m.group(4)) % 12 + (12 if m.group(6).upper() == "P" else 0)
            minute = int(m.group(5))
        else:
            hour, minute = local.hour, local.minute
        when = datetime(int(m.group(3)) if m.group(3) else local.year, month,
                        int(m.group(2)), hour, minute, tzinfo=tz)
    except ValueError:                            # a date that is not one (Feb 30)
        return {"text": clause, "date": None} if strong else None
    if when == primary:
        return None                               # the brief restating its own deadline
    stamp = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if when > primary else None
    return {"text": clause, "date": stamp}


def deadline_events(assignments: list[dict], course_code: str, tz: ZoneInfo = CAMPUS) -> list[CalendarEvent]:
    """One all-day event per dated assignment.

    Undated assignments produce nothing: Canvas genuinely has none for them, and
    inventing a date would be the same failure as inventing a class time.
    """
    events: list[CalendarEvent] = []
    for assignment in assignments:
        due_at = assignment.get("due_at")
        if not due_at:
            continue

        day = due_local_date(due_at, tz)
        at = due_local_time(due_at, tz)
        points = assignment.get("points_possible")
        submission = assignment.get("submission") or {}

        parts = [f"due {at}"]
        if points is not None:
            parts.append(f"{points:g} points")
        if submission.get("submitted_at"):
            parts.append("already submitted")
        elif submission.get("missing"):
            parts.append("MISSING")

        events.append(CalendarEvent(
            # Distinct from a class block's uid so the two never collide, and
            # stable across a moved deadline so the event moves rather than
            # duplicating.
            uid=f"canvas-agent-due-{assignment['id']}@localhost",
            # `CODE — Title`, the same shape as every class block, because
            # the dashboard recovers the course by splitting on the first
            # " — ". This once read `DUE {at} — {code}: {name}`, which made
            # the course parse as "DUE 18:45": the row then matched no class
            # tab and was counted in none. The time is not lost -- it is in
            # the description below, where it always was.
            summary=f"{bare_code(course_code)} — {assignment.get('name')}",
            start=datetime.combine(day, datetime.min.time()),
            end=datetime.combine(day, datetime.min.time()) + timedelta(days=1),
            all_day=True,
            # The Canvas link goes on its OWN LINE after the facts. The
            # dashboard splits on that newline to render "on Canvas" as a
            # link, and Google Calendar makes a bare URL clickable by itself,
            # so the same string works in both places without a second field.
            description=source_description(parts, assignment.get("html_url")),
        ))
    return events


def source_description(parts: list[str], html_url: str | None) -> str:
    """The facts, then the assignment's Canvas URL on its own line.

    A deadline row that says "due 22:45; 10 points" and nothing else forces a
    hunt through Canvas for what the assignment actually asks for. The URL is
    the shortest path back to the requirements, and Canvas is authoritative:
    copying the text elsewhere would go stale the moment the professor edits
    it.
    """
    text = "; ".join(parts)
    url = (html_url or "").strip()
    if not url.startswith("https://"):
        return text
    return f"{text}\n{url}"


def split_source(description: str | None) -> tuple[str, str]:
    """`("due 22:45; 10 points", "https://...")` -- the inverse of the above.

    Anything that is not an https URL on the second line is treated as part
    of the text, so an older event written before links existed still renders
    exactly as it did.
    """
    text, _, rest = (description or "").partition("\n")
    url = rest.strip()
    return text.strip(), url if url.startswith("https://") else ""
