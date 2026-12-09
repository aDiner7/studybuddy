"""Every campus keeps its own clock (tasks/campus-timezone-plan.md): the zone
is the university's, read through one door, and the date is that campus's
whatever the server's own clock says."""
import uuid
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import text

from studybuddy_server import campus
from tests.server.test_dashboard import client  # noqa: F401

# 00:30 Tuesday in New York, 21:30 Monday in Los Angeles, 04:30 Tuesday on the server.
INSTANT = datetime(2026, 9, 15, 4, 30, tzinfo=timezone.utc)


def student_at(owner_engine, zone: str | None) -> uuid.UUID:
    """A student at a university in `zone`; None for one who has linked no school yet."""
    with owner_engine.begin() as c:
        uni = None
        if zone is not None:
            uni = c.execute(text(
                "INSERT INTO universities (slug, name, canvas_origin, timezone) VALUES (:g, :g, :o, :z) RETURNING id"),
                {"g": "t-" + uuid.uuid4().hex[:10], "o": f"https://{uuid.uuid4().hex[:10]}.instructure.com", "z": zone}).scalar_one()
        return c.execute(text("INSERT INTO students (google_sub, email, university_id) VALUES (:g, :e, :u) RETURNING id"),
                         {"g": uuid.uuid4().hex, "e": f"{uuid.uuid4().hex[:8]}@y.edu", "u": uni}).scalar_one()


def test_the_zone_is_the_universitys(owner_engine, app_engine):
    assert campus.tz(app_engine, student_at(owner_engine, "America/Los_Angeles")).key == "America/Los_Angeles"
    assert campus.tz(app_engine, student_at(owner_engine, "America/New_York")).key == "America/New_York"


def test_a_student_with_no_school_yet_is_on_the_default(owner_engine, app_engine):
    assert campus.tz(app_engine, student_at(owner_engine, None)).key == campus.DEFAULT == "America/New_York"


def test_a_zone_that_is_not_one_is_an_error_not_eastern(owner_engine, app_engine):
    with pytest.raises(campus.UnknownZone):
        campus.tz(app_engine, student_at(owner_engine, "America/Atlantis"))


def test_today_is_the_campus_date_not_the_servers(owner_engine, app_engine):
    east, west = student_at(owner_engine, "America/New_York"), student_at(owner_engine, "America/Los_Angeles")
    assert campus.today(app_engine, east, INSTANT) == date(2026, 9, 15)
    assert campus.today(app_engine, west, INSTANT) == date(2026, 9, 14)
    assert campus.now(app_engine, west, INSTANT).hour == 21


# ---- the server's clock is UTC: a date nobody passed is the campus's, not date.today()

FAR = date(2031, 2, 3)          # a date no clock would give, so whichever date reaches the callee is known


def test_a_night_nobody_dated_runs_on_the_campus_date(owner_engine, app_engine, monkeypatch):
    """The scheduler's runner and a pressed Refresh call run_night with no
    date. After 20:00 Eastern the server's own date is tomorrow."""
    from studybuddy_server import nightly, srs
    from tests.server.test_nightly import FakeCanvas, _api, _keys, _linked
    sid = _linked(owner_engine, app_engine, _keys())
    seen = {}
    monkeypatch.setattr(campus, "today", lambda engine, s, at=None: FAR)
    monkeypatch.setattr(srs, "build_cards", lambda engine, s, today: seen.setdefault("cards", today) and (0, 0))
    # The extract cache is pooled by file: reading the fake syllabi here would leave test_nightly none to read.
    monkeypatch.setattr(nightly.extraction, "extract_course", lambda *a, **k: None)
    nightly.run_night(app_engine, sid, FakeCanvas(), _api(monkeypatch))
    assert seen["cards"] == FAR


def test_a_feed_nobody_dated_is_built_on_the_campus_date(owner_engine, app_engine, monkeypatch):
    """GET /feed passes no date: the study blocks and the end-of-term cut took the server's."""
    from studybuddy_server import feed, study_blocks
    sid = student_at(owner_engine, "America/Los_Angeles")
    seen = {}
    monkeypatch.setattr(campus, "today", lambda engine, s, at=None: FAR)
    monkeypatch.setattr(study_blocks, "sessions_for", lambda engine, s, day, busy=(): seen.setdefault("day", day) and [])
    feed.build_ics(app_engine, sid)
    assert seen["day"] == FAR


# ---- Yeshiva, pinned before any clock was moved: every later task must leave this as it is

def test_yeshivas_clock_reads_as_it_did_before_campuses_had_their_own(owner_engine, app_engine, client):
    import re

    from studybuddy_server import dashboard, feed
    from tests.server.test_dashboard import NOW, _seed
    sid = _seed(owner_engine, app_engine, client)
    view = dashboard.load(app_engine, sid, NOW)
    for tab in ("now", "due"):
        page = dashboard.render(view, NOW, tab, "c")
        # "due tomorrow" since the Today redesign (2026-09-25) says when in words; lower case since
        # Do next carries it (decisions/2026-09-30-today-leads-with-what-to-do.md). The clock is the same.
        # "Wed 16 Sep" is the chapter written that day; the band's "Next class" date went
        # with decisions/2026-09-29-today-in-two-columns.md (the next item on the day).
        for said in ("10:00\u201311:15", "23:59", "Monday 14 Sep", "Today", "due tomorrow 23:59", "Tue 15 Sep", "Wed 16 Sep"):
            assert said in page, (tab, said)
    ics = feed.build_ics(app_engine, sid, NOW.date())
    assert sorted(set(re.findall(r"^(?:DTSTART|DTEND)[^\r\n]*", ics, re.M))) == [
        "DTEND;TZID=America/New_York:20260826T111500",
        "DTEND;TZID=America/New_York:20260916T000000",
        "DTEND;TZID=America/New_York:20261201T220000",
        "DTEND;TZID=America/New_York:20261208T220000",
        "DTEND;TZID=America/New_York:20261212T220000",
        "DTEND;TZID=America/New_York:20261214T220000",
        "DTSTART;TZID=America/New_York:20260826T100000",
        "DTSTART;TZID=America/New_York:20260915T000000",
        "DTSTART;TZID=America/New_York:20261201T200000",
        "DTSTART;TZID=America/New_York:20261208T200000",
        "DTSTART;TZID=America/New_York:20261212T200000",
        "DTSTART;TZID=America/New_York:20261214T200000",
    ]


@pytest.fixture
def move_west(owner_engine):
    """The dashboard seed's student, moved to a campus in Los Angeles: the same
    Canvas rows, read on another clock. Moved back after, since the night
    queue's tests take every linked student to be in New York."""
    moved = []
    yield lambda sid: moved.append(sid) or _move_west(owner_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET university_id = (SELECT id FROM universities WHERE slug = 'yu') "
                       "WHERE id = ANY(:k)"), {"k": moved})


def _move_west(owner_engine, sid) -> None:
    with owner_engine.begin() as c:
        uni = c.execute(text(
            "INSERT INTO universities (slug, name, canvas_origin, timezone) VALUES (:g, :g, :o, 'America/Los_Angeles') "
            "RETURNING id"), {"g": "t-" + uuid.uuid4().hex[:10], "o": f"https://{uuid.uuid4().hex[:10]}.instructure.com"}
        ).scalar_one()
        c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": uni, "s": sid})


def test_a_pacific_students_feed_and_today_read_on_their_own_clock(owner_engine, app_engine, client, move_west):
    import re

    from studybuddy_server import dashboard, feed
    from tests.server.test_dashboard import NOW, _seed
    sid = _seed(owner_engine, app_engine, client)
    move_west(sid)
    ics = feed.build_ics(app_engine, sid, NOW.date())
    assert set(re.findall(r"TZID=([^:;\r\n]+)", ics)) == {"America/Los_Angeles"}
    # Problem set 2 is due 03:59 UTC Wednesday: 23:59 Tuesday in New York, 20:59 in Los Angeles.
    assert "20:59" in ics or "T205900" in ics or "DTSTART;TZID=America/Los_Angeles:20260915T000000" in ics
    view = dashboard.load(app_engine, sid, NOW)
    page = dashboard.render(view, NOW, "due", "c")
    assert "20:59" in page and "23:59" not in page, re.findall(r"\d\d:\d\d", page)[:20]


def test_the_agents_calendar_is_on_the_campus_clock(owner_engine, app_engine, client, move_west):
    from studybuddy_server import tools
    from tests.server.test_dashboard import _seed
    sid = _seed(owner_engine, app_engine, client)
    move_west(sid)
    cal = tools.call(app_engine, sid, "get_calendar", {"days": 120})
    assert cal["timezone"] == "America/Los_Angeles"
    assert cal["events"] and all(e["start"][-6:] in ("-07:00", "-08:00") for e in cal["events"])


def test_a_homework_brief_gives_the_due_time_on_the_campus_clock(owner_engine, app_engine, client, move_west):
    from studybuddy_server import db, staging
    from tests.server.test_dashboard import _seed
    sid = _seed(owner_engine, app_engine, client)
    move_west(sid)
    staging.stage_homework(app_engine, sid)
    with db.student_scope(app_engine, sid) as c:
        said = c.execute(text("SELECT brief->>'due_local' FROM work_items WHERE student_id = :s AND kind = 'homework' "
                                 "AND brief->>'assignment' = 'Problem set 2'"),
                         {"s": sid}).scalars().all()
    # Problem set 2, due 03:59 UTC Wednesday: Tuesday 20:59 in Los Angeles.
    assert said == ["Tue 15 Sep 2026 20:59 America/Los_Angeles"], said


def test_the_study_plan_dates_a_deadline_on_the_campus_clock():
    from zoneinfo import ZoneInfo

    from studybuddy_server import study_blocks
    # 01:30 Friday in New York is 22:30 Thursday in Los Angeles.
    course = study_blocks.CourseData("PHY-1021", None, [{"name": "Lab", "due_at": "2026-10-16T05:30:00Z"}])
    east = study_blocks.assessments([course], ZoneInfo("America/New_York"))
    west = study_blocks.assessments([course], ZoneInfo("America/Los_Angeles"))
    assert [a.on for a in east] == [date(2026, 10, 16)] and [a.on for a in west] == [date(2026, 10, 15)]
