"""Every campus keeps its own clock (tasks/campus-timezone-plan.md).

A deadline, a class time and "tonight" are the campus's facts, not the
student's and not the server's: the zone is `universities.timezone`, read
here and nowhere else. The server's own clock is UTC, so `date.today()` is
already tomorrow from 20:00 Eastern; ask `today` instead.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import Engine, text

from studybuddy_server.db import student_scope

DEFAULT = "America/New_York"     # a student who has linked no school yet has nothing time-bound to show


# A run in the student's night (2026-10-08, Codex: three copies of this had drifted apart): the four
# hours after the student's agent hour, which is an hour after their run hour. whoami, the Finn card and
# the night email read a schedule by it, so all three agree.
def night_sql(at: str, tz: str, hour: str) -> str:
    return f"(extract(hour FROM {at} AT TIME ZONE {tz})::int - {hour} + 23) % 24 < 4"


def in_night(local_hour: int, run_hour: int) -> bool:
    return (local_hour - run_hour + 23) % 24 < 4


class UnknownZone(ValueError):
    """A university's zone is not an IANA name. Never read as the default:
    a quiet Eastern clock on another studybuddy is the bug this module exists for."""


def tz(engine: Engine, student_id: uuid.UUID) -> ZoneInfo:
    with student_scope(engine, student_id) as c:
        name = c.execute(text("SELECT u.timezone FROM students s JOIN universities u ON u.id = s.university_id "
                              "WHERE s.id = :s"), {"s": student_id}).scalar()
    return zone(name)


def zone(name: str | None) -> ZoneInfo:
    """A university's `timezone` as read alongside other columns; None is a student with no school yet."""
    try:
        return ZoneInfo(name or DEFAULT)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise UnknownZone(f"university zone {name!r} is not an IANA time zone") from exc


def now(engine: Engine, student_id: uuid.UUID, at: datetime | None = None) -> datetime:
    return (at or datetime.now(timezone.utc)).astimezone(tz(engine, student_id))


def today(engine: Engine, student_id: uuid.UUID, at: datetime | None = None) -> date:
    return now(engine, student_id, at).date()


def default_today() -> date:
    """Today on the default campus clock, for what is no one student's: an admin's expiry date, as the admin
    pages show dates (dashboard.CAMPUS)."""
    return datetime.now(ZoneInfo(DEFAULT)).date()
