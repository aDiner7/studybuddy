"""Assignment deadlines as calendar events.

The subtle part is the timezone. Canvas returns `due_at` in UTC, and a deadline
of 2026-09-10 23:59 America/New_York arrives as 2026-09-11T03:59:00Z. Reading
the date off the UTC string puts the deadline on the WRONG DAY -- a day late,
which is the direction that costs marks.
"""
import pytest

from studybuddy.deadlines import (deadline_events, due_local_date,
                                    split_source)
from studybuddy.calendar_sync import to_google_event


def asn(aid="1", name="HW1", due="2026-09-11T03:59:00Z", **kw):
    base = {"id": aid, "name": name, "due_at": due, "points_possible": 10,
            "submission": {}}
    base.update(kw)
    return base


# ---------------------------------------------------------------- timezone

def test_a_late_night_deadline_lands_on_the_local_day_not_the_utc_day():
    """23:59 Eastern is 03:59Z the NEXT day. The deadline is the 10th."""
    assert due_local_date("2026-09-11T03:59:00Z").isoformat() == "2026-09-10"


def test_a_daytime_deadline_is_unaffected():
    assert due_local_date("2026-09-10T16:00:00Z").isoformat() == "2026-09-10"


def test_a_winter_deadline_uses_est_not_edt():
    """After the November DST change the offset is -05:00."""
    assert due_local_date("2026-12-11T04:30:00Z").isoformat() == "2026-12-10"


def test_an_offset_form_is_handled_too():
    assert due_local_date("2026-09-10T23:59:00-04:00").isoformat() == "2026-09-10"


# ------------------------------------------------------------------ events

def test_an_undated_assignment_produces_no_event():
    assert deadline_events([asn(due=None)], "COM-1310") == []


def test_the_summary_carries_the_course_and_the_time_moves_to_the_description():
    """SUPERSEDES an earlier assertion that the local due time appears in the
    SUMMARY. It used to, as a `DUE 23:59 — ` prefix, and that prefix is what
    broke the dashboard's course parse -- so the time now lives only in the
    description. The time itself was never the problem and is still recorded.
    """
    ev = deadline_events([asn()], "COM-1310")[0]
    assert "COM-1310" in ev.summary and "HW1" in ev.summary
    assert "23:59" not in ev.summary
    assert "23:59" in ev.description


def test_a_deadline_is_an_all_day_event_on_the_local_due_date():
    ev = deadline_events([asn()], "COM-1310")[0]
    assert ev.all_day is True
    assert ev.start.date().isoformat() == "2026-09-10"


def test_uid_is_stable_and_distinct_from_a_class_block():
    a = deadline_events([asn(aid="55")], "COM-1310")[0]
    b = deadline_events([asn(aid="55")], "COM-1310")[0]
    assert a.uid == b.uid
    assert "due" in a.uid and "55" in a.uid


def test_a_moved_deadline_keeps_the_uid_so_the_event_moves_rather_than_duplicating():
    early = deadline_events([asn(aid="7", due="2026-09-11T03:59:00Z")], "X")[0]
    later = deadline_events([asn(aid="7", due="2026-09-18T03:59:00Z")], "X")[0]
    assert early.uid == later.uid
    assert early.start != later.start


def test_a_submitted_assignment_is_marked_but_still_shown():
    """Still worth seeing -- it is evidence the deadline passed, not noise."""
    ev = deadline_events([asn(submission={"submitted_at": "2026-09-09T12:00:00Z"})], "X")[0]
    assert "submitted" in (ev.description or "").lower()


def test_points_appear_in_the_description_so_weight_is_visible():
    ev = deadline_events([asn(points_possible=40)], "X")[0]
    assert "40" in (ev.description or "")


# ------------------------------------------------------- google event shape

def test_an_all_day_event_uses_date_not_datetime():
    """Google rejects an all-day event sent with dateTime, and a timed event
    sent with date silently becomes all-day."""
    body = to_google_event(deadline_events([asn()], "COM-1310")[0])
    assert body["start"] == {"date": "2026-09-10"}
    assert "dateTime" not in body["start"]


def test_an_all_day_end_date_is_exclusive():
    """Google's all-day end is exclusive; the same date would render as zero
    length and vanish from the calendar."""
    body = to_google_event(deadline_events([asn()], "COM-1310")[0])
    assert body["end"] == {"date": "2026-09-11"}


# ------------------------------------------------- the course code is the code

def test_the_summary_names_the_COURSE_before_the_dash_not_the_due_time():
    """`DUE 18:45 — ECO-1010-261: HW1` made the dashboard read the course as
    "DUE 18:45".

    Every other event this tool writes is `CODE — Title`, and the dashboard
    recovers the course by splitting on the first " — ". Putting the time
    there instead gave the deadline row a `c-DUE 18:45` class, which no class
    tab matches and no tab count includes: the row showed on All, vanished
    under its own course, and left the count reading zero.
    """
    event, = deadline_events([asn(name="Homework 1 Fall 2026")], "ECO-1010-261")
    assert event.summary.split(" — ")[0] == "ECO-1010"
    assert event.summary == "ECO-1010 — Homework 1 Fall 2026"


def test_the_section_suffix_is_dropped_because_the_tabs_are_keyed_bare():
    """Canvas says `ECO-1010-261`; every tab, tint and note folder says
    `ECO-1010`. The suffix identifies a section, which nothing else here
    models."""
    event, = deadline_events([asn()], "PHY-1021-241")
    assert event.summary.startswith("PHY-1021 — ")


def test_a_letter_section_is_dropped_too():
    """YU sections are not all numeric -- `JTH-1022-F10` is a real code."""
    event, = deadline_events([asn()], "JTH-1022-F10")
    assert event.summary.startswith("JTH-1022 — ")


def test_an_already_bare_code_survives_untouched():
    """Idempotent: `rsplit("-", 1)` would turn `JTH-1022` into `JTH`, so the
    normaliser has to be written in a form that can run twice."""
    event, = deadline_events([asn()], "JTH-1022")
    assert event.summary.startswith("JTH-1022 — ")


def test_the_due_time_is_still_recorded_just_not_in_the_title():
    """The time moved out of the summary, so the description must still carry
    it -- otherwise the fix loses information Ari reads."""
    event, = deadline_events([asn(due="2026-09-09T22:45:00Z")], "ECO-1010-261")
    assert "due 18:45" in event.description


# --- the link back to the assignment ------------------------------------

def _assignment(**over):
    base = {"id": 537342, "name": "Homework 1 Fall 2026",
            "due_at": "2026-09-09T22:45:00Z", "points_possible": 10,
            "html_url": "https://yu.instructure.com/courses/80138/assignments/537342"}
    base.update(over)
    return base


def test_a_deadline_carries_the_link_to_its_assignment():
    """A row reading "due 22:45; 10 points" and nothing else forces a hunt
    through Canvas for what the assignment actually asks for."""
    event, = deadline_events([_assignment()], "ECO-1010-261")
    text, url = split_source(event.description)
    assert text == "due 18:45; 10 points"
    assert url == "https://yu.instructure.com/courses/80138/assignments/537342"


def test_an_assignment_with_no_url_still_produces_its_deadline():
    event, = deadline_events([_assignment(html_url=None)], "ECO-1010-261")
    assert split_source(event.description) == ("due 18:45; 10 points", "")
    assert "\n" not in event.description


def test_a_non_https_url_is_refused_rather_than_linked():
    """Canvas is the only source here; anything else in that field is data of
    unknown origin and must not become a link the reader is invited to click."""
    event, = deadline_events(
        [_assignment(html_url="javascript:alert(1)")], "ECO-1010-261")
    assert split_source(event.description)[1] == ""


def test_an_event_written_before_links_existed_reads_unchanged():
    assert split_source("due 09:00; 5 points") == ("due 09:00; 5 points", "")
    assert split_source(None) == ("", "")


def test_the_dashboard_renders_the_link_and_escapes_it():
    # Skipped rather than deleted where the dashboard is absent. This file is
    # copied verbatim into the stripped YU build, which ships no dashboard --
    # and the alternative, editing the copy to drop this test, is precisely the
    # local exception that makes "verbatim" stop meaning anything. One skip
    # keeps the two files byte-identical and the sync check honest.
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    pytest.importorskip("build_dashboard",
                        reason="no dashboard in this build")
    from build_dashboard import due_where
    html = due_where("due 18:45; 10 points\n"
                     "https://yu.instructure.com/courses/80138/assignments/537342")
    assert "assignments/537342" in html
    assert "rel='noopener noreferrer'" in html
    assert ">on Canvas</a>" in html
    # No URL -> plain text, no anchor at all rather than an empty one.
    assert "<a" not in due_where("due 09:00; 5 points")


def test_a_deadline_offers_a_prefilled_claude_code_session_to_start_it():
    """Ari asked for one tap from the deadline into Claude Code on the studybuddy
    repo, with the assignment already in the box. claude.ai/code?repo=&q=
    does both (checked live 2026-09-04; a plain chat cannot save to the
    repo, and a /project/<id> URL prefills nothing). The prompt names the
    staged brief, URL-encoded with !'() included."""
    import sys, pathlib
    from urllib.parse import parse_qs, urlsplit
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    pytest.importorskip("build_dashboard", reason="no dashboard in this build")
    from build_dashboard import chat_link, due_where
    url = "https://yu.instructure.com/courses/80120/assignments/560142"
    link = chat_link("Weekly Writing #1: Place & Memory (Ari's)!", "First Year Writing",
                     url, "FYWR-1020")
    assert link.startswith("https://claude.ai/code?repo=aDiner7/coast&q=")
    assert "Place%20%26%20Memory%20%28Ari%27s%29%21" in link, "URL-encoded, !'() included"
    # The whole prompt survives the round trip: title, class, Canvas page, brief.
    assert parse_qs(urlsplit(link).query)["q"] == [
        'Draft "Weekly Writing #1: Place & Memory (Ari\'s)!" for First Year Writing. '
        "The assignment is on Canvas at " + url + ". The staged brief is "
        "data/drafts/FYWR-1020-*-560142.md; write the draft under its ## Draft "
        "heading. If the brief is missing, draft from the assignment text below "
        "into that path. If it needs a decision from me first, ask before writing."]
    # With the assignment text in hand, it rides along after the instructions.
    with_text = chat_link("Essay", "FYWR", url, "FYWR-1020", "Due Tuesday. Write 250 words.")
    assert parse_qs(urlsplit(with_text).query)["q"][0].endswith(
        "ask before writing.\n\nThe assignment as posted on Canvas: Due Tuesday. "
        "Write 250 words.")
    # A row built from the calendar alone uses the bare link; one built
    # while Canvas was in hand uses the link that carries the text.
    html = due_where(f"due 18:45; 0 points\n{url}",
                     title="Weekly Writing #1: Place & Memory",
                     course="First Year Writing", code="FYWR-1020")
    assert ">on Canvas</a>" in html
    baked = due_where(f"due 18:45\n{url}", title="x", chat=with_text)
    assert f"href='{with_text.replace('&', '&amp;')}'" in baked


def test_the_start_link_also_carries_the_desktop_app_deep_link():
    """Ari clicked the link on his Mac and got the browser. The desktop app
    registers claude://, and code/new takes folder and q, so the same prompt
    can open on the local clone -- the one with the briefs and the token."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    pytest.importorskip("build_dashboard", reason="no dashboard in this build")
    from build_dashboard import app_link, chat_link, due_where
    url = "https://yu.instructure.com/courses/1/assignments/2"
    web = chat_link("Essay (Ari's)!", "FYWR", url, "FYWR-1020", "Write it.")
    app = app_link(web, "/Users/ari/projects/coast")
    assert app.startswith("claude://code/new?folder=%2FUsers%2Fari%2Fprojects%2Fcoast&q=")
    assert app.split("&q=", 1)[1] == web.split("&q=", 1)[1], "one prompt, two doors"
    html = due_where(f"due 18:45\n{url}", title="Essay", course="FYWR", code="FYWR-1020")
    assert "data-app='claude://code/new?folder=" in html
    assert ">start with Claude</a>" in html
    assert "href='https://claude.ai/code?repo=aDiner7/coast&amp;q=" in html
    # Without a title there is nothing to prefill, so no chat link either.
    assert "claude.ai" not in due_where(f"due 18:45\n{url}")


def test_a_campus_on_another_studybuddy_reads_its_own_day():
    """23:59 Thursday in Los Angeles is 02:59 Friday in New York and 06:59Z.
    The zone is the campus's (tasks/campus-timezone-plan.md); the default stays Eastern."""
    from datetime import date
    from zoneinfo import ZoneInfo

    from studybuddy.deadlines import deadline_events, due_local, due_local_date, due_local_time
    la, due = ZoneInfo("America/Los_Angeles"), "2026-09-11T06:59:00Z"
    assert (due_local_date(due), due_local_time(due)) == (date(2026, 9, 11), "02:59")
    assert (due_local_date(due, la), due_local_time(due, la)) == (date(2026, 9, 10), "23:59")
    assert due_local(due, la) == "Thu 10 Sep 2026 23:59 America/Los_Angeles"
    (event,) = deadline_events([{"id": 1, "name": "Essay", "due_at": due}], "ENG-1", tz=la)
    assert event.start.date() == date(2026, 9, 10) and "23:59" in (event.summary + (event.description or ""))
