"""Data model behind the dashboard.

Rendering is dumb; the decisions are here. All pure functions over already-built
CalendarEvents so the interesting logic is testable without network or files.
"""
import json
from dataclasses import replace
from datetime import date, timedelta, datetime

from pathlib import Path

import pytest

from pagebuild import build_page

from studybuddy.calendar_sync import CalendarEvent
from studybuddy.dashboard import (
    credit_summary,
    day_schedule,
    next_up,
    upcoming_deadlines,
    week_schedule,
)


def cls(code, day, hour, minute=0, room="F301"):
    start = datetime(2026, 9, day, hour, minute)
    return CalendarEvent(uid=f"canvas-agent-{code.lower()}-block0-{start:%Y-%m-%d}@x",
                         summary=f"{code} — Course", start=start,
                         end=start.replace(hour=hour + 1), location=room)


def due(code, name, day):
    start = datetime(2026, 9, day)
    return CalendarEvent(uid=f"canvas-agent-due-{name}@x",
                         summary=f"DUE 23:59 — {code}: {name}",
                         start=start, end=start, all_day=True,
                         description="due 23:59; 40 points")


# --------------------------------------------------------------------- today

def test_today_shows_only_that_days_classes_in_time_order():
    events = [cls("PHY", 9, 16, 30), cls("JTH", 9, 9), cls("POL", 10, 15)]
    today = day_schedule(events, date(2026, 9, 9))
    assert [e.summary.split(" —")[0] for e in today] == ["JTH", "PHY"]


def test_today_is_empty_on_a_day_with_no_classes():
    assert day_schedule([cls("PHY", 9, 16)], date(2026, 9, 12)) == []


def test_deadlines_are_not_mixed_into_the_class_list():
    """An all-day deadline banner is not a class block."""
    events = [cls("PHY", 9, 16), due("PHY", "HW1", 9)]
    assert len(day_schedule(events, date(2026, 9, 9))) == 1


# ---------------------------------------------------------------------- week

def test_the_week_rolls_forward_from_today_not_from_monday():
    """Changed 2026-08-30. A Monday-start week is mostly history by Friday:
    the page is read to decide what to do NEXT, so every row should be ahead."""
    week = week_schedule([cls("PHY", 9, 16)], date(2026, 9, 9))   # a Wednesday
    assert len(week) == 7
    assert week[0][0] == date(2026, 9, 9)          # today first
    assert week[6][0] == date(2026, 9, 15)         # six days on


def test_the_window_never_shows_a_day_that_has_already_passed():
    for anchor in (date(2026, 9, 7), date(2026, 9, 12), date(2026, 9, 13)):
        assert all(day >= anchor for day, _ in week_schedule([], anchor))


def test_the_window_crosses_a_month_boundary_cleanly():
    week = week_schedule([], date(2026, 9, 28))
    assert [d.isoformat() for d, _ in week][-1] == "2026-10-04"


def test_the_window_crosses_a_year_boundary_cleanly():
    week = week_schedule([], date(2026, 12, 29))
    assert [d.isoformat() for d, _ in week][-1] == "2027-01-04"


def test_a_day_with_no_classes_still_appears_in_the_week():
    """An empty Friday is information -- it must not silently vanish."""
    week = week_schedule([cls("PHY", 9, 16)], date(2026, 9, 9))
    assert any(day == date(2026, 9, 11) and not items for day, items in week)


def test_today_is_the_first_row_whatever_the_weekday():
    """The whole point: this must hold on a Saturday as much as a Monday."""
    for offset in range(7):
        anchor = date(2026, 9, 7) + timedelta(days=offset)
        assert week_schedule([], anchor)[0][0] == anchor


# ----------------------------------------------------------------- deadlines

def test_only_future_deadlines_are_upcoming():
    events = [due("PHY", "old", 5), due("PHY", "soon", 20)]
    assert [e.summary for e in upcoming_deadlines(events, date(2026, 9, 10))] == \
           [f"DUE 23:59 — PHY: soon"]


def test_a_deadline_today_still_counts_as_upcoming():
    assert upcoming_deadlines([due("PHY", "now", 10)], date(2026, 9, 10))


def test_deadlines_come_back_soonest_first():
    events = [due("A", "late", 25), due("B", "early", 12)]
    got = [e.summary for e in upcoming_deadlines(events, date(2026, 9, 10))]
    assert "early" in got[0]


def test_class_blocks_are_never_reported_as_deadlines():
    assert upcoming_deadlines([cls("PHY", 20, 16)], date(2026, 9, 10)) == []


# ------------------------------------------------------------------- next up

def test_next_up_is_the_next_class_after_now():
    events = [cls("JTH", 9, 9), cls("PHY", 9, 16, 30)]
    nxt = next_up(events, datetime(2026, 9, 9, 12, 0))
    assert nxt and nxt.summary.startswith("PHY")


def test_next_up_rolls_to_tomorrow_when_the_day_is_done():
    events = [cls("JTH", 9, 9), cls("POL", 10, 15)]
    nxt = next_up(events, datetime(2026, 9, 9, 20, 0))
    assert nxt and nxt.summary.startswith("POL")


def test_next_up_is_never_a_study_or_a_flashcard_review_session():
    """Ari's live Today, 2026-09-30: with campus closed, tomorrow's "Review:"
    flashcard session came up as the next class. It is timed like a class and is not one."""
    at = lambda d, h: datetime(2026, 9, d, h, 0)  # noqa: E731
    events = [CalendarEvent(uid="r", summary="Review: FYWR-1020 The Personal Narrative (+4 more)", start=at(10, 13), end=at(10, 14)),
              CalendarEvent(uid="s", summary="Study: ECO-1010 — Exam 1", start=at(10, 15), end=at(10, 16)),
              CalendarEvent(uid="c", summary="JTH-1022 — Prayer Seminar", start=at(11, 9), end=at(11, 10))]
    assert next_up(events, at(9, 12)).uid == "c"


def test_next_up_is_none_when_the_term_is_over():
    assert next_up([cls("JTH", 9, 9)], datetime(2026, 12, 31, 9, 0)) is None


def test_next_up_skips_study_sessions():
    """A study block is timed like a class, but it is not one: Today's
    heading must name the next lecture, not the next hour at a desk."""
    study = replace(cls("JTH", 9, 14), summary="Study: JTH-1101 — Midterm")
    events = [study, cls("PHY", 9, 16, 30)]
    nxt = next_up(events, datetime(2026, 9, 9, 12, 0))
    assert nxt and nxt.summary.startswith("PHY")


# ------------------------------------------------------------------- rooms

def test_the_room_code_is_extracted_for_the_chip():
    """`Furst Hall F301` -> `F301`. The leading letter already names the
    building, so the short form stays unambiguous inside a chip."""
    from studybuddy.dashboard import short_room
    assert short_room("Furst Hall F301") == "F301"
    assert short_room("Belfer Hall B203") == "B203"
    assert short_room("Glueck Center G519") == "G519"


def test_different_buildings_keep_distinct_codes():
    """F301 and B203 must never collapse to the same thing -- they are a
    fifteen-minute walk apart."""
    from studybuddy.dashboard import short_room
    codes = {short_room(x) for x in
             ["Furst Hall F301", "Belfer Hall B203", "Glueck Center G519",
              "Glueck Center G517", "Furst Hall F306", "Furst Hall F215"]}
    assert len(codes) == 6


def test_a_missing_room_yields_an_empty_string_not_a_placeholder():
    """The caller omits the separator on "" -- a chip reading `JTH-1022 · `
    looks broken."""
    from studybuddy.dashboard import short_room
    for value in (None, "", "   "):
        assert short_room(value) == ""


# ------------------------------------------------------------------ credits

def test_the_heading_totals_credits_when_they_are_all_known():
    from studybuddy.dashboard import credit_summary
    assert credit_summary({"A": 3, "B": 4}, ["A", "B"]) == "2 classes · 7 credits"


def test_an_unknown_credit_is_reported_not_counted_as_zero():
    """A total that silently omits six courses reads as authoritative and is
    wrong. Credits are not in Canvas and only one syllabus states them."""
    got = credit_summary({"A": 3, "B": None, "C": None}, ["A", "B", "C"])
    assert "3+" in got and "2 not set" in got


def test_no_credits_known_says_so_rather_than_showing_zero():
    from studybuddy.dashboard import credit_summary
    assert credit_summary({"A": None}, ["A"]) == "1 class · credits not set"


def test_the_class_word_is_singular_for_one():
    from studybuddy.dashboard import credit_summary
    assert credit_summary({"A": 3}, ["A"]).startswith("1 class ·")


def test_no_courses_at_all_does_not_render_a_bare_zero():
    from studybuddy.dashboard import credit_summary
    assert credit_summary({}, []) == "none yet"


def _cls(start: str, end: str, summary: str = "JTH-1022 — Prayer Seminar"):
    return CalendarEvent(
        uid="u", summary=summary, start=datetime.fromisoformat(start),
        end=datetime.fromisoformat(end), location="F301", all_day=False)


def test_previous_class_is_the_last_one_that_finished():
    from studybuddy.dashboard import previous_class
    events = [_cls("2026-09-02T09:00", "2026-09-02T09:55"),
              _cls("2026-09-02T10:00", "2026-09-02T10:55"),
              _cls("2026-09-02T15:00", "2026-09-02T15:55")]
    got = previous_class(events, datetime(2026, 9, 2, 12, 0))
    assert got is not None and got.start.hour == 10


def test_the_previous_lecture_is_of_THAT_SUBJECT_not_whatever_ended_last():
    """Walking into Prayer Seminar, the refresher worth having is the last
    Prayer Seminar. The class that merely ended most recently is almost
    always a different course, which is no preparation at all."""
    from studybuddy.dashboard import previous_class
    events = [
        _cls("2026-09-01T09:00", "2026-09-01T09:55", "JTH-1022 — Prayer Seminar"),
        _cls("2026-09-02T10:00", "2026-09-02T10:55", "PHY-1021 — The Physical Universe"),
    ]
    got = previous_class(events, datetime(2026, 9, 2, 12, 0), course="JTH-1022")
    assert got is not None and got.start.day == 1


def test_an_earlier_block_of_the_same_course_counts_as_its_previous_lecture():
    """JTH-1101 runs two blocks a day; they are the same subject."""
    from studybuddy.dashboard import previous_class
    events = [_cls("2026-09-02T10:00", "2026-09-02T10:55",
                   "JTH-1101 — Survey of Jewish Thought I"),
              _cls("2026-09-02T11:00", "2026-09-02T12:55",
                   "JTH-1101 (second block) — Survey of Jewish Thought I")]
    got = previous_class(events, datetime(2026, 9, 2, 13, 0), course="JTH-1101")
    assert got is not None and got.start.hour == 11


def test_a_course_with_no_earlier_session_has_no_previous_lecture():
    """First session of term: there is nothing to catch up on, and the panel
    must say so rather than showing another subject."""
    from studybuddy.dashboard import previous_class
    events = [_cls("2026-09-02T10:00", "2026-09-02T10:55",
                   "PHY-1021 — The Physical Universe")]
    assert previous_class(events, datetime(2026, 9, 2, 12, 0),
                          course="JTH-1022") is None


def test_course_key_drops_the_block_qualifier():
    from studybuddy.dashboard import course_key
    ev = _cls("2026-09-02T11:00", "2026-09-02T12:55",
              "JTH-1101 (second block) — Survey of Jewish Thought I")
    assert course_key(ev) == "JTH-1101"


def test_a_class_in_progress_is_not_the_previous_one():
    """Sitting in a lecture, the summary worth showing is the one before it."""
    from studybuddy.dashboard import previous_class
    events = [_cls("2026-09-02T09:00", "2026-09-02T09:55"),
              _cls("2026-09-02T10:00", "2026-09-02T10:55")]
    got = previous_class(events, datetime(2026, 9, 2, 10, 30))
    assert got is not None and got.start.hour == 9


def test_no_previous_class_before_the_first_one_of_term():
    from studybuddy.dashboard import previous_class
    events = [_cls("2026-09-02T09:00", "2026-09-02T09:55")]
    assert previous_class(events, datetime(2026, 9, 1, 8, 0)) is None


def test_display_name_strips_the_code_and_falls_back_to_it():
    from studybuddy.dashboard import display_name
    assert display_name("Prayer Seminar (JTH 1022)", "JTH-1022") == "Prayer Seminar"
    assert display_name(None, "POL-1301") == "POL-1301"
    assert display_name("", "PHY-1021") == "PHY-1021"
    assert display_name("Data Structures", "COM-1320") == "Data Structures"


def test_a_second_block_keeps_its_qualifier_on_the_name():
    """JTH-1101 runs two blocks a day. The same name twice with nothing to
    tell them apart would be worse than the code was."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    import build_dashboard as bd
    bd.NAMES["JTH-1101"] = "Survey of Jewish Thought I (JTH 1101)"
    assert bd.named("JTH-1101 (second block)") == \
        "Survey of Jewish Thought I (second block)"
    assert bd.named("JTH-1101") == "Survey of Jewish Thought I"


def test_an_unknown_code_still_renders_as_itself():
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    import build_dashboard as bd
    assert bd.named("ZZZ-9999") == "ZZZ-9999"


def test_no_course_code_is_visible_anywhere_on_the_page(tmp_path):
    """Ari asked for names, twice. A code in the next-class subtitle sits
    directly above the Today heading and reads as part of it -- which is
    exactly where he kept seeing one. The code survives only as a tab hover
    title, which is enough to match against Canvas."""
    import re
    html = build_page(tmp_path / "dashboard.html")
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S)
    # Attribute values (the tab title) are not visible text.
    body = re.sub(r"<[^>]+>", "\n", body)
    # Any DEPT-NNNN, not a hand-listed set: the list omitted ECO, so the
    # Economics notes were never checked by the test that exists to catch
    # exactly this.
    codes = [l.strip() for l in body.splitlines()
             if re.search(r"\b[A-Z]{3,4}-\d{4}\b", l)]
    assert codes == [], f"course codes still visible: {codes[:3]}"


def _build_with_course_doc(tmp_path, entry: dict) -> str:
    """Build the page against a THROWAWAY registry.

    Never the real one: the first version of this helper wrote the tracked
    file and restored it from a copy, and an interrupted run left the fixture
    behind and destroyed its documented contents.
    """
    import json
    reg = tmp_path / "course-docs.json"
    reg.write_text(json.dumps({"docs": entry}))
    return build_page(tmp_path / "dashboard.html", {"COURSE_DOCS_PATH": str(reg)})


def test_the_combined_doc_button_appears_for_a_course_that_has_one(tmp_path):
    html = _build_with_course_doc(
        tmp_path, {"POL-1101": "https://docs.google.com/document/d/ALL/edit"})
    assert "All lectures in one doc" in html
    assert "https://docs.google.com/document/d/ALL/edit" in html


def test_the_combined_doc_button_is_hidden_on_the_all_tab(tmp_path):
    """Eight of them on All would be noise rather than an offer."""
    html = _build_with_course_doc(
        tmp_path, {"POL-1101": "https://docs.google.com/document/d/ALL/edit"})
    assert "#nt-0:checked~.list>.coursedoc{display:none}" in html


def test_a_course_without_a_combined_doc_shows_no_button(tmp_path):
    html = _build_with_course_doc(tmp_path, {})
    assert "All lectures in one doc" not in html


def _stub_note(week="2026-02-09", posted=""):
    from studybuddy.notes import parse_note
    extra = f"posted: {posted}\n" if posted else ""
    return parse_note(f"---\ncourse: C\nweek: {week}\ntitle: T\nkind: notes\n"
                      f"{extra}---\n\n## NOTES\n\nProse.\n")


def test_the_lecture_label_is_the_day_the_slides_went_up():
    """`wk 02-09` was the Monday of the week -- the bucket the material digest
    groups by, and not a date anything actually happened."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    from build_dashboard import posted_label
    assert posted_label(_stub_note(posted="2026-02-10")) == "posted 10 Feb"


def test_without_a_posted_date_the_week_is_labelled_as_a_week():
    """A concluded course drops out of the Canvas API, taking its upload
    timestamps with it. Showing the Monday unlabelled would read as the day."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    from build_dashboard import posted_label
    assert posted_label(_stub_note()) == "week of 9 Feb"


def test_a_malformed_posted_date_falls_back_rather_than_crashing():
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    from build_dashboard import posted_label
    assert posted_label(_stub_note(posted="not-a-date")).startswith("week of")


def test_every_section_belongs_to_a_page(tmp_path):
    """A section with no page vanishes on a phone: the mobile rules hide
    everything that is not the selected page, so an untagged section is hidden
    on all five and reachable on none."""
    import re
    html = build_page(tmp_path / "dashboard.html")
    total = len(re.findall(r"<section[ >]", html))
    tagged = len(re.findall(r"<section data-page=", html))
    assert total == tagged, f"{total - tagged} section(s) belong to no page"


def test_the_paging_applies_at_every_width():
    """RETRACTED: this asserted paging was phone-only, on the argument that
    the desktop two-column layout already worked. It did not -- it was one
    long scroll of unrelated cards in two ragged columns. Ari asked for the
    desktop to page too, so the rules must NOT sit behind a phone query."""
    import re
    html = _page_html()
    css = html[html.index("<style>"):html.index("</style>")]
    hide = "#pg-now:checked~.cols section:not([data-page=now])"
    assert hide in css
    # The paging rule must not be inside any max-width block.
    for block in re.findall(r"@media\(max-width:[^)]*\)\{.*?\n\}", css, re.S):
        assert hide not in block, "paging is still confined to narrow screens"


def test_the_desktop_lays_a_page_out_in_two_columns():
    """A page holds two or three sections; one narrow column wastes a desktop
    screen. Classes spans both because its reader sets its own measure."""
    html = _page_html()
    assert "grid-template-columns:repeat(2,minmax(0,1fr))" in html
    # The nav is fixed to the screen's left edge since 2026-09-16, so the grid no longer places it.
    assert "header,section[data-page=classes]{grid-column:1/-1}" in html
    # The nav is no longer hidden outside a phone query -- it is the desktop
    # navigation now, so a display:none default would blank it.
    assert ".pgnav{display:none}" not in html


def test_on_a_phone_the_nav_is_a_bottom_bar_of_icons_and_names():
    """Ari, 2026-09-15: the nav belongs at the bottom of a phone screen where
    a thumb is, icons over names. Every button carries an icon, the bar is
    fixed to the bottom under 720px, and the page reserves its height -- a
    fixed bar over an unpadded page hides the last rows."""
    import re
    html = _page_html()
    icons = re.findall(r"<label class=pgbtn for=pg-(\w+)><svg class=tico", html)
    assert icons == ["now", "week", "work", "review", "classes", "status"]
    phone = re.search(r"@media\(max-width:719px\)\{\s*\.pgnav,\.pgnav\.scrolled\{display:contents\}[^\n]*\n\s*\.pgnav \.tabs\{([^}]+)\}", html)
    assert phone and "position:fixed" in phone.group(1) and "bottom:0" in phone.group(1)
    assert ".tico{display:block" in html
    assert "padding-bottom:calc(84px + env(safe-area-inset-bottom))" in html


def test_on_a_desktop_the_nav_is_a_rail_down_the_left():
    """Ari, 2026-09-16, after Canvas: above 720px the nav is a rail fixed to
    the left edge, the brand at its top (the header's h1 hides), and the
    page keeps clear of it with its left padding. The nav stays a sibling of
    the radios so the `~` highlight rules still reach it."""
    import re
    html = _page_html()
    assert "<nav class=pgnav aria-label=Sections><span class=brand>StudyBuddy</span><div class=tabs>" in html
    desk = re.search(r"@media\(min-width:720px\)\{\s*:root\{--railw:80px\}(.*?)\n\}", html, re.S)
    assert desk, "no rail block"
    rail = re.search(r"\.pgnav,\.pgnav\.scrolled\{([^}]+)\}", desk.group(1)).group(1)
    assert "position:fixed" in rail and "left:0" in rail and "top:0" in rail and "bottom:0" in rail
    assert "header .hrow{display:none}" in desk.group(1)
    assert ".wrap{max-width:1440px;margin-left:max(calc(var(--railw) + env(safe-area-inset-left)),calc((100vw + var(--railw) + env(safe-area-inset-left) - 1440px) / 2));margin-right:0" in desk.group(1)   # centred right of the rail
    assert "overflow-y:auto" in rail                     # a short screen scrolls the rail
    assert "@media(max-width:719px){\n  .pgnav,.pgnav.scrolled{display:contents}" in html   # no zero-height item in .wrap's gap


def test_a_page_exists_for_every_nav_button():
    import re
    html = _page_html()
    buttons = re.findall(r"<label class=pgbtn for=pg-(\w+)>", html)
    pages = set(re.findall(r"<section data-page=(\w+)", html))
    assert set(buttons) == pages, f"buttons {buttons} vs pages {sorted(pages)}"


def test_the_page_declares_a_viewport():
    """Without it a phone lays the page out at 980px and zooms out, so the
    paging never engages -- the artifact wrapper supplies one, but this file
    is opened directly too."""
    html = _page_html()
    assert 'name=viewport content="width=device-width' in html


_PAGE_HTML: str | None = None


def _page_html() -> str:
    """The page with no overrides, built once per run into its own file for
    the tests that only read it."""
    global _PAGE_HTML
    if _PAGE_HTML is None:
        import tempfile
        _PAGE_HTML = build_page(Path(tempfile.mkdtemp()) / "dashboard.html")
    return _PAGE_HTML


def test_the_viewport_opts_into_the_safe_area():
    """env(safe-area-inset-*) is ZERO without viewport-fit=cover. Every bit of
    safe-area padding in the stylesheet was doing nothing on the iPhone, which
    is why the bar sat in the home-indicator swipe zone."""
    assert 'viewport-fit=cover' in _page_html()


def test_the_nav_sits_at_the_top_under_the_status_line():
    """RETRACTED: this asserted the bar cleared the home indicator at the
    BOTTOM. Ari moved it to the top, so the swipe zone no longer applies and
    that assertion described a design that is gone."""
    html = _page_html()
    stamp = html.index("id=stamp")
    nav = html.index("<nav class=pgnav")
    assert stamp < nav, "the nav must render after the status line"
    assert "position:sticky;top:0" in html


def test_the_nav_buttons_meet_the_minimum_touch_size():
    """44px is Apple's minimum comfortable target; these were ~30px with 11px
    type, which is what made them hard to hit."""
    html = _page_html()
    assert "min-height:44px" in html
    assert "font-size:11px;letter-spacing:.04em;color:var(--dim)" not in html


def test_no_dead_space_is_reserved_for_a_bar_that_moved():
    """RETRACTED: 96px was reserved at the bottom for the old fixed bar. With
    the bar at the top that is a blank gap under the last card."""
    assert "padding-bottom:calc(96px + env(safe-area-inset-bottom))" \
        not in _page_html()


def test_the_nav_is_not_inside_the_header():
    """A sticky element only sticks within its containing block. Inside the
    header -- which ends right after it -- the bar scrolled away after about
    100px, verified in a phone-width browser. As a sibling its container is
    .wrap, which spans the page."""
    html = _page_html()
    nav = html.index("<nav class=pgnav")
    assert html.index("</header>") < nav


def test_the_side_insets_are_honoured_too():
    """viewport-fit=cover runs the page under the notch, so a landscape iPhone
    clips the first characters of every line unless the insets are padded."""
    assert "max(18px,env(safe-area-inset-left))" in _page_html()


def test_the_page_has_its_own_theme_switch():
    """Ari, 2026-09-04: "why is there no button to select light/dark?" The
    palette already keyed on data-theme, but only the artifact viewer ever
    set it; opened from disk the page could only follow the device. The
    switch stamps the same attribute, saves the choice, and the boot script
    restores it BEFORE the stylesheet so the page never paints in the other
    theme first."""
    html = _page_html()
    assert html.index("localStorage.getItem('theme')") < html.index("<style>")
    for choice in ("system", "light", "dark"):
        assert f"class=tbtn data-set={choice}" in html
    assert "document.documentElement.dataset.theme=t" in html
    assert "localStorage.setItem('theme',t)" in html


def test_every_font_size_is_in_rem():
    """Ari, 2026-09-07: text size is a preference, after Apple's Dynamic
    Type. One multiplier on the root scales every role together, which only
    works if no size is pinned in px. The floor is Apple's 11px: the small
    roles are wrapped in max() so xSmall never drops a caption under it."""
    import re
    bd = _bd()
    sheet = bd.CSS.replace("max(11px,", "")     # the floor is the one px allowed
    assert not re.search(r"font(-size)?:[^;}]*\d+px", sheet), "a px font-size survives"
    assert "html{font-size:calc(100% * var(--type,1))" in bd.CSS
    for m in re.finditer(r"font-size:\s*(\.\d+|\d+\.\d+)rem", bd.CSS):
        assert float(m.group(1)) >= .75, m.group(0)
    assert "max(11px," in bd.CSS


def test_the_text_size_is_restored_before_the_stylesheet():
    """Same rule as the theme: read back before <style>, inside a try, so
    the page never paints at the other size first. Seven steps, Apple's
    xSmall to xxxLarge, as multipliers of Large."""
    html = _page_html()
    boot = html.index("localStorage.getItem('type-size')")
    assert boot < html.index("<style>")
    for step in (".824", ".882", ".941", "1,", "1.118", "1.235", "1.353"):
        assert step in html[boot:boot + 400], step


def test_the_settings_card_holds_every_preference():
    """One place for every adjustment: appearance, text size, Shabbat, study
    time. The theme switch leaves the header for it."""
    html = _page_html()
    start = html.index("<section data-page=status id=settings>")
    card = html[start:html.index("</section>", start)]
    assert "<h2>Settings</h2>" in card
    for piece in ("class=theme", "id=tsize type=range min=0 max=6",
                  "id=sbbtn", "id=swctl"):
        assert piece in card, piece
    header = html[html.index("<header>"):html.index("</header>")]
    assert "class=theme" not in header
    # The wide-screen rule keys on the section's own id: `:has(#settings)`
    # never matched, because :has() looks at descendants and the id is on
    # the section itself, so the card stacked instead of sitting beside
    # the grades table (review, 2026-09-07).
    assert "#settings{grid-column:span 1;align-self:start" in html
    assert "aria-valuetext" in html


def test_the_study_plan_card_is_count_and_stance_only():
    """The rule paragraph above the controls and the CLI footer below them
    are gone with the controls; what stays is the count and the one line
    the Shabbat button rewrites."""
    from datetime import date
    bd = _bd()
    html = bd.study_panel([], date.today())
    for gone in ("sbrule", "sbfoot", "sbbtn", "swctl", "study_plan.py"):
        assert gone not in html, gone
    assert "sbwhy" in html and "sbnum" in html


def test_a_week_item_is_a_row_not_a_pill():
    """Ari, 2026-09-04: the week was too much to look at and too small --
    seven inline mono pills per day at 11.5px, every one filled, bordered
    and rounded. An item is now a full-width row, time | name | room, with
    the name in 15px sans. The tests that pinned the two-column grid with
    display:contents rows are retracted with it: there is no label column
    to align any more, the day label is a heading above its rows."""
    html = _page_html()
    assert ".chip{display:grid;grid-template-columns:" in html
    assert ".chip .n{font-size:.9375rem" in html   # 15px, in rem since 2026-09-07
    assert "border-radius:7px;padding:2px 7px" not in html
    assert ".dayrow{display:contents}" not in html


def test_the_day_heading_sits_above_its_rows():
    """Full-width heading, so a phone gives the rows the whole card rather
    than the 65% left beside a label column."""
    html = _page_html()
    assert ".week,.list.week{display:block}" in html
    assert "grid-template-columns:max-content minmax(0,1fr);\n  column-gap:0" not in html


def test_empty_days_collapse_into_one_run():
    """Four of seven days said "no classes" on a row each, and the busy days
    wrapped. A run of free days is one row; a lone free day keeps its label;
    a run holding today is marked today."""
    from datetime import date, timedelta
    bd = _bd()
    today = date(2026, 9, 4)                                    # a Friday
    days = [today + timedelta(days=i) for i in range(7)]
    chips = ["", "", "", "", "<span class=chip>x</span>", "",
             "<span class=chip>y</span>"]
    rows = bd.week_rows(list(zip(days, chips)), today)
    assert len(rows) == 4
    assert "class='dayrow today free'" in rows[0]
    assert "data-days='2026-09-04,2026-09-05,2026-09-06,2026-09-07'" in rows[0]
    assert "<div class=dname>Today – Mon 7</div>" in rows[0]
    assert "nothing scheduled" in rows[0]
    assert "<div class=dname>Tue 8 Sep</div>" in rows[1]
    assert "class='dayrow free' data-day=2026-09-09>" in rows[2]     # lone day
    assert "data-days" not in rows[2]
    assert "<div class=dname>Wed 9 Sep</div>" in rows[2]
    # Today with something in it names the date beside the word.
    busy = bd.week_rows([(today, "<span class=chip>x</span>")], today)
    assert "<div class=dname>Today · Fri 4 Sep</div>" in busy[0]


def test_both_renderers_write_the_same_day_label():
    """Python padded the day and the live re-render did not, so the label
    silently changed shape the moment calendar data arrived -- and the padding
    cost a character of the column Ari asked to shrink."""
    import pathlib, re
    gen = (pathlib.Path(__file__).resolve().parent.parent
           / "scripts/build_dashboard.py").read_text()
    assert "{day:%a} {day.day} {day:%b}" in gen
    assert "{day:%a %d %b}" not in gen
    # The JS builds it from getDate(), which never pads.
    assert 'DAY[d.getDay()] + " " + d.getDate() + " " + MON[d.getMonth()]' in gen


def test_the_all_tab_equals_the_sum_of_the_class_tabs(tmp_path):
    """All read 3 against per-class tabs totalling 2: the list also carries
    rows that are not items -- the per-course "all lectures" button -- and
    len(items) counted one. Summing what the tabs show makes them agree by
    construction, whatever non-item rows get added later."""
    import re
    html = build_page(tmp_path / "dashboard.html")
    for sid in ("nt", "dn", "rv"):
        found = re.search(rf"for={sid}-0>All<span class=tabn>(\d+)", html)
        if not found:
            continue                      # that section has no tab bar today
        per = [int(n) for n in re.findall(
            rf"for={sid}-[1-9]\d*[^>]*>[^<]*<span class='?tabn[^>]*>(\d+)", html)]
        assert int(found.group(1)) == sum(per), (
            f"{sid}: All={found.group(1)} but tabs sum to {sum(per)}")


def test_the_shabbat_switch_is_back_as_a_stored_button():
    """REMOVED 2026-09-02 and REBUILT the same evening. The first switch
    promised a choice it could not keep: every client-side store on the
    artifact origin throws, so it forgot being ticked. The viewer now serves
    a per-artifact document store, and the button keeps its state there --
    see tests/test_shabbat_button.py. This test only guards the two things
    that killed the first one: no client storage, and a control that hides
    itself when nothing can remember it."""
    import re
    html = _page_html()
    # RETRACTED in part, 2026-09-04: the theme switch keeps its choice in
    # localStorage, every access inside a try -- see
    # tests/test_shabbat_button.py::test_client_storage_is_only_ever_touched_inside_a_try.
    # The Shabbat decision itself still lives in the viewer's store.
    # The button's OWN script: the block that wires #sbbtn touches no client
    # store at all, because that is what killed the first switch.
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    wiring = [b for b in scripts if 'getElementById("sbbtn")' in b]
    assert wiring, "no script wires #sbbtn"
    for block in wiring:
        assert "localStorage" not in block and "sessionStorage" not in block
    assert re.search(r"<button[^>]*id=sbbtn[^>]*hidden", html), (
        "the Shabbat button must be hidden until the store answers")


def test_the_study_panel_still_states_what_it_does_about_shabbat():
    """Removing the control must not remove the ANSWER. The page should still
    say which way the plan was built, since that is what the reader needed the
    switch to tell them. Still true on 2026-09-07, when the controls moved to
    the Settings card: the stance line stays on the Study plan card."""
    html = _page_html()
    assert "data/study-preferences.json" in html
    assert ("candle lighting" in html or "Friday night" in html),         "the panel no longer says what it does about Shabbat"


def _bd():
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    import build_dashboard as bd
    return bd


def test_an_empty_today_card_gives_up_its_column():
    """On an iPad the Today card, stretched to the left stack's height,
    was a tall box holding one line of text and nothing else. With no
    class rows it becomes a full-width strip and the stack takes the row."""
    import pathlib
    gen = (pathlib.Path(__file__).resolve().parent.parent
           / "scripts/build_dashboard.py").read_text()
    assert ("section:has(#today):not(:has(#today .crow)){grid-column:1/-1;"
            in gen)
    assert ".wrap:has(#today):not(:has(#today .crow)) .nowleft{order:2;" in gen


def _registry(tmp_path, drafts):
    import json
    path = tmp_path / "homework-docs.json"
    path.write_text(json.dumps({"drafts": drafts}))
    return path


def _row(**kw):
    base = {"course": "ECO-1010", "title": "Homework 1",
            "doc": "https://docs.google.com/document/d/abc/edit",
            "canvas": "https://yu.instructure.com/courses/1/assignments/2",
            "due": "2026-09-09 18:45 campus local (Wednesday)",
            "due_iso": "2026-09-09T18:45:00"}
    base.update(kw)
    return base


def _draft(**kw):
    """The registry row as drafts_by_canvas() hands it to the row builders."""
    return next(iter(_bd().drafts_by_canvas([_row(**kw)]).values()))


def _deadline(url="https://yu.instructure.com/courses/1/assignments/2",
              text="due 18:45; 10 points"):
    start = datetime(2026, 9, 9)
    return CalendarEvent(uid="canvas-agent-due-2@x", summary="ECO-1010 — Homework 1",
                         start=start, end=start, all_day=True,
                         description=f"{text}\n{url}")


def test_a_drafted_deadline_says_so_and_links_the_draft_first():
    """One row per assignment. The deadline row carries the draft: the mark
    after the title, and the Doc before the Canvas link, because "open what
    was written" is the next action once a draft exists."""
    url = "https://yu.instructure.com/courses/1/assignments/2"
    html = _bd().deadline_row(_deadline(url), date(2026, 9, 1), {}, {}, {}, _draft())
    assert "Draft ready" in html
    assert "docs.google.com/document/d/abc/edit" in html
    assert html.index("open draft") < html.index("on Canvas") < html.index("start with Claude")
    assert "due 18:45; 10 points" in html


def test_an_undrafted_deadline_row_is_unchanged():
    """No draft, no mark, no link, no stray separator: the where column
    still opens with the facts exactly as it did before drafts joined."""
    html = _bd().deadline_row(_deadline(), date(2026, 9, 1), {}, {}, {}, {})
    assert "drafted" not in html and "draft'" not in html
    assert "<div class=where>due 18:45; 10 points <a" in html


def test_a_registry_row_waiting_on_ari_is_not_a_draft():
    """A proposal that asks what Ari wants to research has no Doc. It is not
    a draft: its note comes from needs_you_by_canvas() on the deadline row."""
    assert _bd().drafts_by_canvas([_row(doc="", needs="pick a topic")]) == {}


def test_a_draft_with_no_canvas_link_still_renders_its_doc():
    """Briefs staged before the link existed have none. Keyed on the Doc, so
    it never matches a deadline and renders as its own row."""
    drafts = _bd().drafts_by_canvas([_row(canvas="")])
    assert list(drafts) == ["https://docs.google.com/document/d/abc/edit"]
    html = _bd().draft_row(_draft(canvas=""))
    assert "docs.google.com" in html
    assert "on Canvas" not in html


def test_an_orphan_draft_row_carries_both_the_doc_and_the_canvas_page():
    """The pair IS the feature. The Doc alone is a wall of text with no way to
    check it against what was asked; the Canvas link alone is what Ari already
    had before any of this."""
    html = _bd().draft_row(_draft())
    assert "docs.google.com/document/d/abc/edit" in html
    assert "yu.instructure.com/courses/1/assignments/2" in html
    assert "Draft ready" in html


def test_the_draft_date_reads_like_the_deadline_date():
    """`Wed 09 Sep`, not an ISO timestamp: one row shape, one date format."""
    html = _bd().draft_row(_draft())
    assert "Wed 09 Sep" in html
    assert "2026-09-09T18:45" not in html


def test_an_undated_draft_says_so_rather_than_showing_an_empty_column():
    """A blank date cell reads as a bug. Four of five live Canvas items have
    no due date, so this is the common case, not the edge."""
    assert "no date" in _bd().draft_row(_draft(due_iso=""))


def test_a_spreadsheet_draft_links_to_its_workbook():
    """On a spreadsheet assignment the workbook IS the submission; the Doc
    beside it is only the working and the caveats. It is listed first."""
    html = _bd().draft_row(_draft(sheet="https://drive.google.com/file/d/xyz/view"))
    assert "drive.google.com/file/d/xyz/view" in html
    assert html.index("workbook") < html.index("open draft") < html.index("on Canvas")


def test_a_latex_draft_links_to_its_pdf_first():
    """On a maths assignment the PDF IS the submission, like the workbook."""
    html = _bd().draft_row(_draft(pdf="https://drive.google.com/file/d/pqr/view"))
    assert "drive.google.com/file/d/pqr/view" in html
    assert html.index("PDF") < html.index("open draft")


def test_a_latex_draft_links_to_its_source_after_the_pdf():
    """Where Canvas takes tex and not pdf, the source is the submission."""
    html = _bd().draft_row(_draft(pdf="https://drive.google.com/file/d/pqr/view",
                                  tex="https://drive.google.com/file/d/stu/view"))
    assert html.index("PDF") < html.index(".tex") < html.index("open draft")


def test_a_code_draft_links_to_its_source_file_by_name():
    """On a code assignment the file IS the submission; its label is the
    name it is handed in under, so hw1.py reads as hw1.py."""
    html = _bd().draft_row(_draft(source="https://drive.google.com/file/d/src/view",
                                  source_name="hw1.py"))
    assert "drive.google.com/file/d/src/view" in html
    assert html.index("hw1.py") < html.index("open draft")


def test_a_prose_draft_shows_no_pdf_link():
    assert "PDF" not in _bd().draft_links(_draft())


def test_a_prose_draft_shows_no_workbook_link():
    """Most assignments are prose. A dead 'workbook' label on every row would
    make the one that has one invisible."""
    assert "workbook" not in _bd().draft_links(_draft())


def test_due_where_with_no_facts_has_no_leading_space():
    """An orphan draft's row has a Canvas link and nothing to say before it."""
    assert _bd().due_where("\nhttps://yu.instructure.com/x").startswith("<a")


def _page_with(tmp_path, drafts):
    html = build_page(tmp_path / "dashboard.html",
                      {"HOMEWORK_DOCS_PATH": str(_registry(tmp_path, drafts))})
    seg = html[html.find("id=due"):]
    return seg[:seg.find("</section>")]


def test_the_card_says_plainly_that_nothing_was_submitted(tmp_path):
    """A list of finished homework, one tap from Canvas, must not be
    mistakable for having handed it in. Present only when a draft is."""
    # Undated, so the row cannot age out of the list and fail this later.
    assert "not submissions" in _page_with(tmp_path, {"a": _row(due_iso="")}).lower()


def test_no_uploaded_drafts_leaves_no_draft_trace(tmp_path):
    """No drafts: no marks, no footer. The card is the deadline list it was."""
    seg = _page_with(tmp_path, {})
    assert "class=drafted" not in seg
    assert "not submissions" not in seg.lower()


def test_a_deadline_that_waits_on_ari_is_found_by_its_canvas_url(tmp_path, monkeypatch):
    """Due next is built from calendar events, which know nothing about
    briefs. The one field both carry is the Canvas URL, so that is the key."""
    (tmp_path / "PHY-1021-241-1.md").write_text(
        "# PHY-1021-241: project proposal\n\n- **Due:** x\n- **Worth:** 100 points\n"
        "- **Canvas id:** 1\n- **Canvas:** https://yu.instructure.com/courses/9/assignments/1\n"
        "- **Needs you:** pick a topic\n\n## Draft\n\nwritten\n")
    (tmp_path / "ECO-1010-261-2.md").write_text(
        "# ECO-1010-261: Homework 1\n\n- **Due:** x\n"
        "- **Canvas:** https://yu.instructure.com/courses/9/assignments/2\n\n## Draft\n")
    monkeypatch.setenv("HOMEWORK_DRAFT_DIR", str(tmp_path))
    assert _bd().needs_you_by_canvas() == {
        "https://yu.instructure.com/courses/9/assignments/1": "pick a topic"}


def test_a_staged_brief_with_no_draft_and_no_reason_is_reported(tmp_path, monkeypatch):
    """Three FYWR briefs sat staged for a day with no draft and no note, and
    the dashboard showed their deadlines as if nothing was owed. An undrafted
    brief is never silent: with no reason recorded, the row says so."""
    url = "https://yu.instructure.com/courses/9/assignments/%s"
    (tmp_path / "FYWR-1020-361-1.md").write_text(
        f"# FYWR-1020-361: Place Memory\n\n- **Canvas:** {url % 1}\n\n"
        "## Draft\n\n_Written in-session by Claude Code. Everything above is context._\n")
    (tmp_path / "PHY-1021-241-2.md").write_text(
        f"# PHY-1021-241: proposal\n\n- **Canvas:** {url % 2}\n"
        "- **Needs you:** pick a topic\n\n## Draft\n\n_Written in-session by Claude Code. Everything above is context._\n")
    (tmp_path / "ECO-1010-261-3.md").write_text(
        f"# ECO-1010-261: Homework 1\n\n- **Canvas:** {url % 3}\n\n## Draft\n\nwritten\n")
    monkeypatch.setenv("HOMEWORK_DRAFT_DIR", str(tmp_path))
    assert _bd().not_drafted_by_canvas({}) == {
        url % 1: _bd().NO_REASON_RECORDED}


def test_a_reason_canvas_gave_is_not_buried_by_the_generic_one(tmp_path, monkeypatch):
    """homework_prep leaves an earlier run's brief staged when the assignment
    turns undraftable. The Canvas reason is the true one and must survive
    the merge; the first version overwrote it with "no reason recorded"."""
    url = "https://yu.instructure.com/courses/9/assignments/1"
    (tmp_path / "JUD-2640-F42-1.md").write_text(
        f"# JUD-2640-F42: Roll Call\n\n- **Canvas:** {url}\n\n"
        "## Draft\n\n_Written in-session by Claude Code. Everything above is context._\n")
    monkeypatch.setenv("HOMEWORK_DRAFT_DIR", str(tmp_path))
    assert _bd().not_drafted_by_canvas({url: "not graded, nothing to hand in"}) == {
        url: "not graded, nothing to hand in"}


def test_the_not_drafted_note_names_the_reason():
    html = _bd().not_drafted_note("not graded, nothing to hand in")
    assert "Not drafted: not graded, nothing to hand in." in html
    assert "class=needs" in html


def test_the_due_next_note_says_it_needs_ari_to_begin():
    html = _bd().needs_note("pick a topic")
    assert "Needs you to begin: pick a topic." in html
    assert "class=needs" in html


def test_undated_drafts_sort_after_dated_ones(tmp_path, monkeypatch):
    """`no due date set in Canvas` must not sort above a real deadline just
    because 'n' precedes a digit in some orderings."""
    bd = _bd()
    monkeypatch.setenv("HOMEWORK_DOCS_PATH", str(_registry(tmp_path, {
        "b": _row(course="JUD-2640", due="no due date set in Canvas", due_iso=""),
        "a": _row(course="ECO-1010", due_iso="2026-09-09T18:45:00"),
    })))
    assert [r["course"] for r in bd.homework_drafts()] == ["ECO-1010", "JUD-2640"]


def test_a_missing_registry_is_not_an_error(tmp_path, monkeypatch):
    """The dashboard is built on machines that have never uploaded a draft."""
    bd = _bd()
    monkeypatch.setenv("HOMEWORK_DOCS_PATH", str(tmp_path / "nope.json"))
    assert bd.homework_drafts() == []


def test_an_orphan_draft_row_has_the_same_shape_as_a_deadline_row(tmp_path):
    """One list, one row shape. Asserted against the ACTUAL built page: an
    undated draft joins the calendar rows at the bottom, and its fields --
    when, what, who, where -- are the deadline row's, in that order."""
    import re
    seg = _page_with(tmp_path, {"a": _row(title="Undated thing", due_iso="")})
    seg = re.sub(r"<div class=needs>.*?</div>", "", seg, flags=re.S)
    rows = re.findall(r"<div class='row c-[^']*'>(.*?)</div></div>", seg, re.S)
    assert rows and "Undated thing" in rows[-1] and "no date" in rows[-1]
    # The calendar rows come from the live data/ (retired local build); a week with none has nothing to compare.
    if len(rows) < 2:
        pytest.skip("the live calendar has no deadline row beside the draft this week")
    shape = lambda r: [c for c in re.findall(r"<div class=(\w+)", r) if c != "cd"]
    assert shape(rows[0]) == shape(rows[-1]) == ["when", "what", "who", "where"]


def test_an_orphan_draft_is_counted_in_its_class_tab(tmp_path):
    """`what does this class want from me` is the question asked of the tab
    bar, and a draft with no deadline is still an answer to it."""
    import re
    seg = _page_with(tmp_path, {"a": _row(course="ECO-1010", due_iso="")})
    rows = len(re.findall(r"<div class='row c-", seg))
    counts = dict(re.findall(r"title='([^']*)'>[^<]*<span class='tabn[^']*'>(\d+)<", seg))
    assert int(counts.get("ECO-1010", 0)) >= 1
    total = re.search(r"for=dn-0>All<span class=tabn>(\d+)<", seg).group(1)
    assert int(total) == rows, "All must equal the rows on screen"


def test_the_due_tab_is_called_assignments_and_review_has_its_own_tab():
    """Ari: the tab said Due; it holds assignments. Mock exams and the
    weekend review are revision, not deadlines, so they live on a Review tab."""
    import re
    html = _page_html()
    # The icon comes first in the label now (the phone's bottom bar), so the
    # name is the span after it.
    buttons = re.findall(r"<label class=pgbtn for=pg-(\w+)><svg class=tico.*?</svg><span>([^<]+)</span>", html)
    assert buttons == [("now", "Today"), ("week", "Week"), ("work", "Assignments"),
                       ("review", "Review"), ("classes", "Classes"),
                       ("status", "Status")]
    on = {h: p for p, h in re.findall(r"<section data-page=(\w+)[^>]*><h2>([^<]+)", html)}
    # One card on that page: the exams and the weekend quiz share a class
    # list, instead of two sidebars stacked for one row each.
    assert on["Review"] == "review"
    assert html.count("<section data-page=review>") == 1
    assert on["Assignments"] == "work"
    # Both paging rules know the new page: hide-others and highlight-tab.
    assert "#pg-review:checked~.cols section:not([data-page=review])" in html
    assert "#pg-review:checked~.pgnav .pgbtn:nth-of-type(4)" in html
    assert "id=pg-review" in html


def test_the_baked_red_block_carries_its_tier():
    """Every urgent row names its tier beside .soon, and the page defines a
    colour for each tier -- red for today, fading to orange over the week."""
    import re
    html = _page_html()
    for cls in re.findall(r"<div class='row c-[A-Z0-9-]+ soon([^']*)'", html):
        assert re.fullmatch(r" due-(now|near|week)", cls), cls
    for tier in ("near", "week"):          # due-now keeps the base red
        assert f".row.soon.due-{tier}" in html, f"no colour for due-{tier}"


def test_the_week_grid_chips_carry_the_same_tier_as_due_next():
    """Ari, 2026-09-02: the week grid's due chips follow the same red-to-
    orange sequence as Assignments. Every baked chip names a tier, and the
    chip's tier is the tier its row in Due next would get."""
    import re
    from datetime import date, datetime
    from studybuddy.calendar_sync import CalendarEvent
    bd = _bd()
    due = CalendarEvent(uid="x", summary="ECO-1010 — Homework 1",
                        start=datetime(2026, 9, 9), end=datetime(2026, 9, 10),
                        all_day=True, description="due 18:45")
    assert "chip due due-week" in bd.due_chip(due, date(2026, 9, 2))
    assert "chip due due-now" in bd.due_chip(due, date(2026, 9, 9))
    assert "chip due c-ECO-1010'" in bd.due_chip(due)
    # The week grid is built from the live data/ (retired local build); a week with nothing due bakes no chip.
    chips = re.findall(r"<span class='chip due([^']*)'", _page_html())
    if not chips:
        pytest.skip("the live week has nothing due to bake a chip for")
    for cls in chips:
        # The trailing class is the course, for the week's class filter.
        assert re.fullmatch(r" due-(now|near|week) c-[A-Z]+-\d+", cls), cls


def test_the_today_card_leads_with_a_red_row_for_a_deadline_due_today():
    """Ari, 2026-09-02: today's calendar shows a due assignment as a red
    block with the hour it is due and a link to the Canvas submit page. The
    row keeps the class row's child order (when, where, what) so the card
    has one shape."""
    import re
    from datetime import date, datetime
    from studybuddy.calendar_sync import CalendarEvent
    bd = _bd()
    bd.NAMES["ECO-1010"] = "Principles of Economics"
    today = date(2026, 9, 2)
    cls = CalendarEvent(uid="c@x", summary="ECO-1010 — Principles of Economics",
                        start=datetime(2026, 9, 2, 18, 45), end=datetime(2026, 9, 2, 20),
                        all_day=False, location="B807")
    due = CalendarEvent(uid="d@x", summary="ECO-1010 — Homework 2",
                        start=datetime(2026, 9, 2), end=datetime(2026, 9, 3), all_day=True,
                        description="due 19:30; 2 points\nhttps://yu.instructure.com/courses/1/assignments/2")
    html = bd.today_card([cls, due], today)
    rows = re.findall(r"<div class='?\"?crow([^'\">]*)", html)
    assert rows[0].strip() == "drow due-now" and rows[1].strip() == "", rows
    row = html[:html.index("<div class=crow>")]
    assert "due 19:30" in row
    assert "href='https://yu.instructure.com/courses/1/assignments/2'" in row
    assert "submit on Canvas" in row
    assert "Homework 2" in row and "Principles of Economics" in row
    assert re.findall(r"<div class=(when|where|what)", row) == ["when", "where", "what"]
    # No link, no dangling anchor; no hour, "due today".
    bare = CalendarEvent(uid="e@x", summary="ECO-1010 — Essay", start=datetime(2026, 9, 2),
                         end=datetime(2026, 9, 3), all_day=True, description="10 points")
    html = bd.today_card([bare], today)
    assert "<a " not in html and "due today" in html
    assert "No classes today." in html


# ---------------------------------------------------------------- token alarm

def _token_status(tmp_path, **fields):
    import json
    p = tmp_path / "canvas-token.json"
    p.write_text(json.dumps({"checked_at": "2026-09-05T12:00:00+00:00",
                             "expires_at": None, "error": None, **fields}))
    return p


def test_no_token_status_file_means_no_alarm(tmp_path):
    assert _bd().token_notice(date(2026, 9, 5), tmp_path / "missing.json") == ""


def test_a_healthy_token_is_silent(tmp_path):
    p = _token_status(tmp_path, expires_at="2026-11-05T05:00:00Z")
    assert _bd().token_notice(date(2026, 9, 5), p) == ""


def test_a_token_inside_the_week_with_a_failed_renewal_is_an_alarm(tmp_path):
    """Renewal runs first every day from seven days out, so a token still
    inside the week means renewal is failing; the page says so, with the
    reason and the fix, before anything else."""
    p = _token_status(tmp_path, expires_at="2026-09-08T05:00:00Z",
                      error="TokenRotationError: token create returned 403")
    html = _bd().token_notice(date(2026, 9, 5), p)
    assert "class='note alarm'" in html and "role=alert" in html
    assert "expires in 3 days (2026-09-08)" in html
    assert "token create returned 403" in html
    assert "set_canvas_token.sh" in html


def test_an_expired_token_says_so(tmp_path):
    p = _token_status(tmp_path, expires_at="2026-09-01T05:00:00Z")
    html = _bd().token_notice(date(2026, 9, 5), p)
    assert "expired on 2026-09-01" in html and "set_canvas_token.sh" in html


def test_a_failed_check_with_no_expiry_still_warns(tmp_path):
    p = _token_status(tmp_path, error="TokenRotationError: 0 active tokens match")
    html = _bd().token_notice(date(2026, 9, 5), p)
    assert "check failed" in html and "0 active tokens match" in html


def test_an_unreachable_canvas_is_a_note_not_an_alarm(tmp_path):
    """A DNS blip during the sweep is not a dead token. The page says Canvas
    was out of reach and the data is cached; it does not tell the student to
    paste a new token, and it does not shout."""
    p = _token_status(tmp_path, expires_at="2026-11-05T05:00:00Z",
                      unreachable="ConnectionError: Failed to resolve 'yu.instructure.com'")
    html = _bd().token_notice(date(2026, 9, 5), p)
    assert "class='note'" in html and "alarm" not in html
    assert "unreachable" in html and "cached" in html
    assert "set_canvas_token.sh" not in html and "check failed" not in html


def test_an_unreachable_canvas_inside_the_week_still_alarms(tmp_path):
    p = _token_status(tmp_path, expires_at="2026-09-08T05:00:00Z",
                      unreachable="ConnectionError: boom")
    html = _bd().token_notice(date(2026, 9, 5), p)
    assert "class='note alarm'" in html and "expires in 3 days" in html
    assert "could not renew it: ConnectionError: boom" in html


def test_a_submitted_deadline_is_no_longer_upcoming():
    """Once the work is handed in, Due next has nothing left to ask. The
    calendar event stays -- deadline_events() marks it `already submitted`
    -- but the list that says what is owed drops it."""
    from dataclasses import replace
    done = replace(due("PHY", "done", 20),
                   description="due 23:59; 40 points; already submitted")
    events = [done, due("PHY", "open", 21)]
    assert [e.summary for e in upcoming_deadlines(events, date(2026, 9, 10))] == \
           ["DUE 23:59 — PHY: open"]


def test_a_past_due_draft_clears_itself(tmp_path, monkeypatch):
    """A draft for last week's homework is not work to do. It clears on the
    day after the deadline, the same day Due next stops showing it; due
    today still counts, and an undated draft has no deadline to pass."""
    bd = _bd()
    monkeypatch.setenv("HOMEWORK_DOCS_PATH", str(_registry(tmp_path, {
        "old": _row(title="old", due_iso="2026-09-09T18:45:00"),
        "today": _row(title="today", due_iso="2026-09-10T18:45:00"),
        "open": _row(title="open", due_iso="2026-09-12T18:45:00"),
        "undated": _row(title="undated", due="no due date set in Canvas", due_iso=""),
    })))
    got = [r["title"] for r in bd.homework_drafts(today=date(2026, 9, 10))]
    assert got == ["today", "open", "undated"]


def test_a_submitted_draft_clears_itself(tmp_path, monkeypatch):
    """Submitted on Canvas means the draft did its job. Keyed on the Canvas
    URL, the one field the registry and the assignment both carry."""
    bd = _bd()
    url = "https://yu.instructure.com/courses/1/assignments/%s"
    monkeypatch.setenv("HOMEWORK_DOCS_PATH", str(_registry(tmp_path, {
        "in": _row(title="in", canvas=url % 1),
        "out": _row(title="out", canvas=url % 2),
    })))
    got = [r["title"] for r in bd.homework_drafts(today=date(2026, 9, 1),
                                                  submitted={url % 1})]
    assert got == ["out"]


def _unlinked(title="Homework 1", day=9, uid="x"):
    return CalendarEvent(uid=uid, summary=f"ECO-1010 — {title}",
                         start=datetime(2026, 9, day), end=datetime(2026, 9, day),
                         all_day=True, description="due 18:45")


def test_a_deadline_with_no_canvas_link_still_claims_its_draft_by_name_and_date():
    """An event written before links existed carries no URL. The same course,
    title and due date claim the draft, so the assignment renders once, not
    as a deadline and again as an orphan -- and the row borrows the draft's
    Canvas link, so it still offers the page."""
    bd = _bd()
    url = "https://yu.instructure.com/courses/1/assignments/2"
    drafts = {url: _draft()}                         # due 2026-09-09
    assert bd.claim_drafts([_unlinked()], drafts) == {"x": url}
    html = bd.deadline_row(_unlinked(), date(2026, 9, 1), {}, {}, {}, drafts[url])
    assert "Draft ready" in html and "on Canvas" in html and url in html


def test_the_name_fallback_never_hands_over_another_assignment_s_draft():
    """Two "Reading Due" items in one course differ in date, or not even
    that. Title alone would give one the other's Doc, so: a different date
    claims nothing; an event with its own URL and no draft under it claims
    nothing; a draft an exact-URL event already holds is not up for grabs;
    and two same-day candidates leave the row undrafted rather than guess."""
    bd = _bd()
    url = "https://yu.instructure.com/courses/1/assignments/%s"
    drafts = {url % 2: _draft(title="Reading Due")}   # due 2026-09-09
    assert bd.claim_drafts([_unlinked("Reading Due", day=12)], drafts) == {}
    assert bd.claim_drafts([_deadline(url % 9, "due 18:45")], drafts) == {}
    linked = CalendarEvent(uid="l", summary="ECO-1010 — Reading Due",
                           start=datetime(2026, 9, 9), end=datetime(2026, 9, 9),
                           all_day=True, description=f"due 18:45\n{url % 2}")
    assert bd.claim_drafts([_unlinked("Reading Due"), linked], drafts) == {"l": url % 2}
    two = {url % 2: _draft(title="Reading Due"), url % 3: _draft(title="Reading Due")}
    assert bd.claim_drafts([_unlinked("Reading Due")], two) == {}
    # One draft, two unlinked twins on one day: neither claims it, and the
    # draft renders as its own row instead of on whichever came first.
    assert bd.claim_drafts([_unlinked("Reading Due", uid="a"),
                            _unlinked("Reading Due", uid="b")], drafts) == {}


def test_a_draft_is_claimed_over_every_upcoming_deadline_not_the_ten_shown(tmp_path):
    """The card shows ten rows. An owner past the tenth still owns its
    draft: an unlinked twin on screen must not take it, and the draft still
    appears, as its own row, so nothing uploaded is hidden."""
    import re
    from studybuddy.dashboard import upcoming_deadlines
    url = "https://yu.instructure.com/courses/1/assignments/2"
    twin = _unlinked("Homework 1", uid="twin")
    filler = [CalendarEvent(uid=f"f{i}", summary=f"PHY-1021 — Filler {i}",
                            start=datetime(2026, 9, 9), end=datetime(2026, 9, 9),
                            all_day=True, description=f"due 18:45\nhttps://yu.instructure.com/courses/1/assignments/{100 + i}")
              for i in range(9)]
    owner = CalendarEvent(uid="owner", summary="ECO-1010 — Homework 1",
                          start=datetime(2026, 9, 9), end=datetime(2026, 9, 9),
                          all_day=True, description=f"due 18:45\n{url}")
    events = [twin, *filler, owner]
    assert len(upcoming_deadlines(events, date(2026, 9, 1))) == 10
    assert _bd().claim_drafts(upcoming_deadlines(events, date(2026, 9, 1), limit=None),
                              {url: _draft()}) == {"owner": url}


def test_drafts_never_hide_the_canvas_unreachable_warning(tmp_path):
    """With Canvas down there are no deadlines, and the drafts alone can fill
    the list. The reader still has to be told the deadlines may be missing."""
    html = build_page(tmp_path / "dashboard.html", {
        "CANVAS_BASE_URL": "https://127.0.0.1:9",
        "HOMEWORK_DOCS_PATH": str(_registry(tmp_path, {"a": _row(due_iso="")}))})
    seg = html[html.find("id=due"):]
    seg = seg[:seg.find("</section>")]
    assert "Draft ready" in seg
    assert "Canvas unreachable" in seg


def test_the_week_heading_links_to_google_calendar():
    """Ari, 2026-09-07: the week grid is seven days of one calendar. A link
    beside the heading opens the whole thing in Google Calendar for the
    days past the grid, in a new tab so the dashboard stays put."""
    html = _page_html()
    assert ("<a class='src cal' href='https://calendar.google.com/calendar/r/week' "
            "target=_blank rel='noopener noreferrer'>Google Calendar</a>") in html


# --- lectures of the week on the Review tab --------------------------------

class LectureFixture:
    """Two weeks of one class, with a term start so the titles are numbered.

    The review rows used to come from the author's untracked notes. A clone
    has none, and "Lectures of week N" plus "Past weeks" need both weeks and
    a term start or the page honestly says there is nothing to review.
    """

    @staticmethod
    def env(tmp_path) -> dict:
        import json
        notes = tmp_path / "notes"
        notes.mkdir(exist_ok=True)
        for week, title in (("2026-08-31", "Supply"), ("2026-09-07", "Demand")):
            (notes / f"{week}.md").write_text(
                f"---\ncourse: POL-1101\nweek: {week}\ntitle: {title}\n"
                f"kind: notes\n---\n\n## NOTES\n\nProse.\n")
        extracts = tmp_path / "extracts"
        extracts.mkdir(exist_ok=True)
        (extracts / "POL-1101.json").write_text(json.dumps({
            "course_name": "Political Science",
            "components": [{"name": "Exam", "weight_pct": 100}],
            "key_dates": [],
            "term_start": "2026-08-24",
            "term_end": "2026-12-20",
            "meeting_times": [{"days": ["MO", "WE"], "start": "10:00", "end": "11:15"}],
        }))
        return {"STUDYBUDDY_NOTES_DIR": str(notes), "STUDYBUDDY_EXTRACT_DIR": str(extracts)}


def _build_with_week_doc(tmp_path, entry: dict, extra: dict | None = None) -> str:
    import json
    reg = tmp_path / "week-docs.json"
    reg.write_text(json.dumps({"docs": entry}))
    env = {"WEEK_DOCS_PATH": str(reg), **(extra or {})}
    return build_page(tmp_path / "dashboard.html", env)


def _review_page(html: str) -> str:
    start = html.index("<section data-page=review>")
    return html[start:html.index("</section>", start)]


def test_the_review_tab_lists_each_classs_lectures_of_the_week(tmp_path):
    """One row per class, its week's chapters under it, kept after the
    weekend rather than cleared with the quizzes."""
    import re
    html = _build_with_week_doc(tmp_path, {}, LectureFixture.env(tmp_path))
    review = _review_page(html)
    # Numbered from the term's first week, as a syllabus says it.
    assert re.search(r"Lectures of week \d+", review), review[:300]
    assert "Lectures of the week of" not in review
    assert "Past weeks" in review


def test_the_week_doc_link_appears_once_uploaded(tmp_path):
    url = "https://docs.google.com/document/d/WEEK1/edit"
    env = LectureFixture.env(tmp_path)
    html = _build_with_week_doc(tmp_path, {"POL-1101/2026-08-31": url}, env)
    assert url in _review_page(html)
    assert url not in _review_page(_build_with_week_doc(tmp_path, {}, env))


def test_script_payloads_cannot_close_their_own_script_tag():
    """json.dumps leaves `</` alone, so a course name or room holding
    `</script>` would end the inline block and run as markup (security
    review 2026-09-11). Every window.X payload goes through js_json."""
    import re
    bd = _bd()
    out = bd.js_json({"room": "Furst 501</script><script>alert(1)</script>",
                      "s": "a b c"})
    assert "</" not in out and " " not in out and " " not in out
    assert json.loads(out) == {"room": "Furst 501</script><script>alert(1)</script>",
                               "s": "a b c"}
    gen = (Path(__file__).resolve().parent.parent
           / "scripts/build_dashboard.py").read_text()
    inline = [ln for ln in gen.splitlines() if "json.dumps(" in ln
              and ("<script>" in ln or ";window." in ln or "+ json.dumps" in ln)]
    assert inline == [], inline
