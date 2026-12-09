"""Study blocks planned backwards from an assessment.

The point is not "put some study in the calendar". It is to place the RIGHT
amount of time, spread the way retention actually works, on days Ari can
actually use.

Three rules are load-bearing and none of them is cosmetic:

  1. Hours come from the assessment's GRADE WEIGHT, never from a guess at how
     hard it looks. The tool has no way to judge difficulty and inventing a
     number would be a confident lie. An assessment whose weight is unknown is
     REFUSED rather than planned against a made-up figure.
  2. Sessions are spread at expanding intervals before the date, not stacked
     the night before. Massed practice is what this exists to prevent.
  3. Observance days are never scheduled. `data/yu-no-class-days.json` is
     mostly Yom Kippur, Sukkot and the fasts -- a study block on Yom Kippur is
     not a scheduling bug, it is an offensive one. Sessions shift EARLIER
     rather than being silently dropped.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

# Days before the assessment to place sessions, furthest first. Expanding
# intervals: the spacing effect is the whole reason for planning backwards
# rather than blocking out the preceding evening.
INTERVALS = (14, 7, 3, 1)

# Hours of study per percentage point of final grade. Deliberately a single
# tunable rather than per-course cleverness: one number Ari can raise or lower
# once he sees whether the plan is too much or too little.
HOURS_PER_WEIGHT_POINT = 0.15

MIN_SESSION = timedelta(minutes=45)
MAX_SESSION = timedelta(hours=2)

# When in the day study is placed: (first start hour, latest start hour).
# "evening" is None on purpose: it resolves to the two hour keys the
# preferences file has always carried, so a file that never named a window
# plans exactly as it did before windows existed. Three presets, not free
# hours -- three buttons fit the board, and anyone who wants 06:30 edits the
# JSON as they always could.
STUDY_WINDOWS: dict[str, tuple[int, int] | None] = {
    "morning": (7, 12), "afternoon": (13, 18), "evening": None}


def window_name(prefs: dict) -> str:
    """The window the preferences name, or "evening" when they name nothing
    usable. A hand-edited typo, a list, a number: the daily job must still
    plan something, so anything that is not one of the three keys is the
    default rather than a refusal."""
    name = prefs.get("study_window", "evening")
    return name if isinstance(name, str) and name in STUDY_WINDOWS else "evening"


def window_hours(prefs: dict) -> tuple[int, int]:
    """(start_hour, latest) for the window the preferences name."""
    hours = STUDY_WINDOWS[window_name(prefs)]
    if hours is None:
        return prefs["evening_start_hour"], prefs["latest_start_hour"]
    return hours


@dataclass(frozen=True)
class Assessment:
    course: str
    title: str
    on: date
    weight_pct: float | None      # None means unknown -- planning is refused


# Evening study runs from here. Sessions for different assessments on the same
# night are laid end to end from this hour rather than all starting at it.
EVENING_START = 20
EVENING_LATEST = 23          # nothing begins after this


@dataclass(frozen=True)
class StudySession:
    course: str
    title: str
    start: datetime
    end: datetime
    days_before: int

    @property
    def summary(self) -> str:
        return f"Study: {self.course} — {self.title}"


def total_hours(weight_pct: float | None,
                per_point: float = HOURS_PER_WEIGHT_POINT) -> float | None:
    """Study hours for an assessment, or None when its weight is unknown.

    Refusing is the point. A plan built on an invented weight looks exactly as
    confident as one built on a real one.
    """
    if weight_pct is None or weight_pct <= 0:
        return None
    return round(weight_pct * per_point, 2)


def _shift_off_blocked(day: date, blocked: set[str], floor: date) -> date | None:
    """Move a session EARLIER off an observance day, or None if it cannot.

    Earlier rather than later: later eats into the days nearer the exam, and
    past `floor` there is no room left at all.
    """
    while day.isoformat() in blocked:
        day -= timedelta(days=1)
        if day < floor:
            return None
    return day


def session_days(on: date, today: date, blocked: set[str],
                 intervals=INTERVALS) -> list[tuple[date, int]]:
    """(day, days_before) for each session that still fits before `on`.

    Intervals already past are dropped -- planning a session for last Tuesday
    helps nobody -- and observance days are shifted earlier.
    """
    planned: list[tuple[date, int]] = []
    used: set[date] = set()
    for gap in sorted(intervals, reverse=True):
        day = on - timedelta(days=gap)
        if day < today:
            continue
        moved = _shift_off_blocked(day, blocked, floor=today)
        if moved is None or moved in used:
            continue
        used.add(moved)
        planned.append((moved, (on - moved).days))
    return planned


def _shabbat_end_after(moment: datetime) -> datetime | None:
    """When the Shabbat covering `moment` ends, or None if it is not Shabbat."""
    from .shabbat import shabbat_window

    for offset in (0, -7):
        start, end = shabbat_window(moment.date() + timedelta(days=offset))
        if start <= moment <= end:
            return end
    return None


def _first_free(day: date, length: timedelta, busy, start_hour: int,
                latest: int, study_on_shabbat: bool):
    """Earliest slot on `day` that clashes with nothing, or None.

    `busy` is any iterable of objects with .start and .end, already expanded
    by busy_blocks(). It used to say here that class blocks come straight from
    calendar_sync so a study session can never land on a lecture; that was
    wrong, because a block out of calendar_sync is a recurring master and the
    clash test below reads only its first occurrence.
    """
    return free_from(datetime.combine(day, time(hour=start_hour)), length,
                     busy, latest, study_on_shabbat)


def free_from(begins: datetime, length: timedelta, busy, latest: int,
              study_on_shabbat: bool):
    """Earliest slot at or after `begins` on its day that clashes with
    nothing, or None. deconflict() searches from a pushed start with this,
    so a block it moves is held to the same rules as one plan() places.

    The guard bounds the block's END, not only its start. `latest` alone
    bounded the start, so a two-hour block pushed to 22:30 was placed
    22:30-00:30 and the search then carried on into the small hours of the
    next day with `begins.hour` back at 0. A block that cannot finish before
    midnight is refused, which is what "nothing begins after `latest`" was
    always meant to mean.
    """
    from .shabbat import overlaps_shabbat

    day = begins.date()
    midnight = datetime.combine(day, time.min) + timedelta(days=1)
    while begins.date() == day and begins.hour < latest:
        ends = begins + length
        if ends > midnight:
            return None
        clash = next((b for b in busy if begins < b.end and ends > b.start), None)
        if clash is not None:
            begins = clash.end                     # jump past it, do not inch
            continue
        if not study_on_shabbat and overlaps_shabbat(begins, ends):
            # Shabbat ends on Saturday evening, so a Saturday slot can often be
            # moved past nightfall rather than lost. On a Friday it cannot --
            # the window runs to the next night -- and the hour guard below
            # ends the search.
            after = _shabbat_end_after(begins)
            if after is None or after.date() != day:
                return None
            begins = after
            continue
        return begins
    return None


def busy_blocks(busy, start: date, end: date) -> list:
    """`busy` as concrete blocks between `start` and `end`.

    A class block out of calendar_sync is a RECURRING event: one object whose
    .start is the term's first meeting and whose rule carries the rest. Read
    literally -- which is what the clash test below does -- a Monday/Wednesday
    lecture blocked exactly one Wednesday in August and nothing after it, so
    the planner booked study on top of every later meeting of it. Expanding
    here rather than in each caller means no caller can forget.

    Anything without a rule is passed straight through, so a caller's own
    plain start/end objects still work -- but a duck-typed object that DOES
    carry a rule must be a real CalendarEvent, because expanding one means
    copying it. Every caller today passes either calendar_sync's own events
    or plain objects that never set .rrule.
    """
    from .calendar_sync import occurrences

    out = []
    for block in busy:
        if getattr(block, "rrule", None):
            out.extend(occurrences([block], start, end))
        else:
            out.append(block)
    return out


def _nearest_free(day: date, today: date, length: timedelta, busy,
                  start_hour: int, latest: int, study_on_shabbat: bool,
                  blocked: set[str], taken: set[date]
                  ) -> tuple[datetime, date] | None:
    """The intended evening, or the closest free one BEFORE it.

    A session used to be dropped when its evening had no room -- which is what
    happened to every Friday block once Shabbat was switched off: the hours
    simply vanished rather than moving. Ari asked for the alternatives to be
    found, so this walks back a day at a time.

    Backwards, never forwards: a later day is closer to the assessment, eats
    the lead time the spacing exists to create, and can run past the
    assessment entirely.
    """
    candidate = day
    while candidate >= today:
        if candidate not in taken and candidate.isoformat() not in blocked:
            begins = _first_free(candidate, length, busy, start_hour, latest,
                                 study_on_shabbat)
            if begins is not None:
                return begins, candidate
        candidate -= timedelta(days=1)
    return None


def plan(assessment: Assessment, today: date, blocked: set[str],
         start_hour: int = EVENING_START, per_point: float = HOURS_PER_WEIGHT_POINT,
         busy=(), study_on_shabbat: bool = True, latest: int = EVENING_LATEST
         ) -> list[StudySession]:
    """Study sessions for one assessment. Empty when it cannot be planned honestly."""
    hours = total_hours(assessment.weight_pct, per_point)
    if hours is None or assessment.on <= today:
        return []

    days = session_days(assessment.on, today, blocked)
    if not days:
        return []
    busy = busy_blocks(busy, today, assessment.on)

    each = timedelta(hours=hours / len(days))
    each = max(MIN_SESSION, min(MAX_SESSION, each))

    sessions: list[StudySession] = []
    taken: set[date] = set()
    for day, _ in days:
        found = _nearest_free(day, today, each, busy, start_hour, latest,
                              study_on_shabbat, blocked, taken)
        if found is None:
            continue            # nowhere free at all; the other sessions stand
        begins, landed = found
        taken.add(landed)
        sessions.append(StudySession(
            course=assessment.course, title=assessment.title,
            start=begins, end=begins + each,
            days_before=(assessment.on - landed).days))
    return sessions


def deconflict(sessions: list[StudySession],
               latest: int = EVENING_LATEST, busy=(),
               study_on_shabbat: bool = True) -> list[StudySession]:
    """Lay same-night sessions end to end instead of all at once.

    Each assessment is planned independently, so two exams in the same week
    both want 20:00 on the same evenings. Blocks that overlap are worse than no
    blocks: they are visibly wrong, and a calendar Ari stops trusting stops
    being used. Anything that would start past `latest` is DROPPED and
    reported, rather than scheduled at 1am where it will not happen.

    A day's first block keeps the start plan() gave it: that start already
    steps past a class, and snapping it back to the window's opening hour
    put the block on top of the class it had dodged. A block pushed later is
    searched forward past classes and Shabbat exactly as plan() searched its
    first start: laid at the previous block's end with no second look, an
    afternoon block on a Friday ran into candle lighting, and a morning one
    landed on a lecture. Same-day blocks go in order of the start plan()
    gave them, so a block placed early is not pushed behind a later one.
    """
    kept: list[StudySession] = []
    by_day: dict[date, datetime] = {}
    if sessions:
        busy = busy_blocks(busy, min(s.start.date() for s in sessions),
                           max(s.end.date() for s in sessions))
    for session in sorted(sessions,
                          key=lambda s: (s.start.date(), s.start, -s.days_before)):
        day = session.start.date()
        floor = max(by_day.get(day, session.start), session.start)
        if floor >= datetime.combine(day, time(hour=latest)):
            continue                       # no room left tonight
        length = session.end - session.start
        begins = free_from(floor, length, busy, latest, study_on_shabbat)
        if begins is None:
            continue                       # nothing free before `latest`
        kept.append(StudySession(course=session.course, title=session.title,
                                 start=begins, end=begins + length,
                                 days_before=session.days_before))
        by_day[day] = begins + length
    return kept


def dropped_for_space(planned: list[StudySession],
                      after: list[StudySession]) -> int:
    """How many sessions deconflict() could not fit. Reported, never silent."""
    return len(planned) - len(after)


def weight_of(extract, title: str) -> float | None:
    """The grade weight for a named assessment, matched leniently on the
    component name. None when there is no match -- plan() then refuses, which
    is the intended behaviour rather than inventing a weight."""
    wanted = (title or "").lower()
    for component in getattr(extract, "components", None) or []:
        name = (component.name or "").lower()
        if name and (name in wanted or wanted in name):
            return component.weight_pct
    return None


def merge_assessments(syllabus: list["Assessment"],
                      canvas: list["Assessment"]) -> list["Assessment"]:
    """One row per deadline when the syllabus and Canvas both carry it.

    A syllabus key_date and the Canvas assignment for it are the same
    deadline under two names, and planned twice it gets twice the study time
    -- the hour cost this tool exists to avoid. Canvas wins a collision on
    (course, date): it is the live source. The syllabus row is kept only for
    a date Canvas has not posted yet, which is the fallback it is there for.

    Two Canvas rows on one day are two assignments and are never merged.
    A weight the syllabus knew is carried onto the Canvas row when Canvas
    matched no component and the carry is unambiguous: an unknown weight
    refuses to plan, and the deadline is real either way.
    """
    by_day: dict[tuple[str, date], list["Assessment"]] = {}
    for item in syllabus:
        by_day.setdefault((item.course, item.on), []).append(item)
    canvas_per_day: dict[tuple[str, date], int] = {}
    for item in canvas:
        canvas_per_day[(item.course, item.on)] = canvas_per_day.get((item.course, item.on), 0) + 1
    claimed: set[tuple[str, date]] = set()
    merged: list["Assessment"] = []
    for item in canvas:
        key = (item.course, item.on)
        # Carry a syllabus weight only when it is the ONLY answer: one Canvas
        # row that day, and every weighed syllabus twin agrees. Two twins with
        # two weights, or two Canvas rows sharing one twin, would size the
        # wrong assignment, so the weight stays unknown and the planner
        # refuses rather than guesses.
        weights = {t.weight_pct for t in by_day.get(key, []) if t.weight_pct is not None}
        if item.weight_pct is None and len(weights) == 1 and canvas_per_day[key] == 1:
            item = Assessment(course=item.course, title=item.title, on=item.on,
                              weight_pct=weights.pop())
        claimed.add(key)
        merged.append(item)
    # Every syllabus row on a day Canvas did not claim, in its original order.
    merged.extend(a for a in syllabus if (a.course, a.on) not in claimed)
    return merged


def assessments_from_extracts(extract_dir, load) -> list["Assessment"]:
    """Dated assessments out of every syllabus extract.

    Lives here, not in the planner script, because the DASHBOARD needs the
    same list to show the same plan. Two copies of this would drift, and the
    board would then promise study time the planner never wrote.
    """
    from datetime import date as _date

    found = []
    for path in sorted(extract_dir.glob("*.json")):
        extract = load(path.stem)
        if extract is None:
            continue
        for entry in extract.key_dates or []:
            try:
                when = _date.fromisoformat(entry.date)
            except (ValueError, TypeError):
                continue        # a raw ambiguous string, not a date
            found.append(Assessment(course=path.stem, title=entry.title,
                                    on=when,
                                    weight_pct=weight_of(extract, entry.title)))
    return found
