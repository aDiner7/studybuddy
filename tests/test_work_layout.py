"""On a desktop the Week, Assignments, Review and Classes pages list the classes down the left of each
card and the items beside them, instead of a pill bar wrapping above the list.
The phone keeps the horizontal bar: nothing here applies under 720px."""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import build_dashboard as bd  # noqa: E402


def _desktop_css() -> str:
    start = bd.CSS.index("@media(min-width:720px)")
    return bd.CSS[start:bd.CSS.index("@media(min-width:1100px)")]


def test_the_assignments_card_is_a_sidebar_and_a_list_on_desktop():
    css = _desktop_css()
    assert re.search(r"#due,#rv,#nt,#week\{display:grid;grid-template-columns:\d+px minmax", css)
    assert "#due>.tabbar,#rv>.tabbar,#nt>.tabbar,#week>.tabbar{flex-direction:column" in css


def test_the_cards_take_the_full_row_so_the_list_has_room():
    assert "section[data-page=work],section[data-page=review],section:has(#week){\n    grid-column:1/-1}" in _desktop_css()
    assert "section:has(#week){grid-column:1/-1}" in bd.CSS.split("@media(min-width:1100px)")[1]


def test_the_phone_keeps_its_horizontal_bar():
    base = re.search(r"\n\.tabbar\{([^}]*)\}", bd.CSS).group(1)
    assert "display:flex" in base and "flex-direction:column" not in base


def test_the_review_card_carries_the_id_the_layout_keys_on():
    import build_dashboard as bd
    html = bd.review_section(
        [], __import__("datetime").date(2026, 9, 2), ["ECO-1010"],
        exams=[{"course": "ECO-1010", "title": "Exam 1", "date": "2026-10-21",
                "easy": "https://e", "moderate": "https://m", "hard": "https://h"}])
    assert html.count("<div class=card id=rv>") == 1
    assert "id=mx" not in html


def test_the_classes_card_keeps_its_sort_control_under_the_list():
    css = _desktop_css()
    assert "#nt>.tabbar .sortbtn{margin:10px 0 0" in css
    src = (pathlib.Path(__file__).resolve().parent.parent / "scripts"
           / "build_dashboard.py").read_text()
    assert '<div class=card id=nt>' in src


def test_the_week_filter_hides_chips_inside_the_days_not_the_days():
    """The week grid is rows of DAYS; a course's chips sit inside them. The
    direct-child rule the other cards use would hide whole days."""
    html = bd.tab_filter("wd", ["ECO-1010"], {"ECO-1010": 1},
                         ["<div class=dayrow><span class='chip c-ECO-1010'>x</span></div>"],
                         deep=True, list_class="week")
    assert "#wd-1:checked~.list .chip:not(.c-ECO-1010){display:none}" in html
    assert "<div class='list week'>" in html


def test_every_week_chip_carries_its_course():
    from datetime import datetime
    from studybuddy.calendar_sync import CalendarEvent
    due = CalendarEvent(uid="u", summary="ECO-1010 — HW 1",
                        start=datetime(2026, 9, 9), end=datetime(2026, 9, 10),
                        all_day=True, description="due 18:45")
    assert "c-ECO-1010" in bd.due_chip(due)
    # The live script builds the same chips; its two builders must carry
    # the class too, or the filter empties the moment the calendar answers.
    assert "'<span class=\"chip c-' + esc(c)" in bd.LIVE_JS
    assert "'<span class=\"chip due' + t + ' c-' + esc(c)" in bd.LIVE_JS


def test_the_classes_list_rows_are_a_grid_but_the_course_doc_row_stays_a_column():
    """The all-weeks Doc row carries .wk for the divider only; as a grid its
    link would land in the week column with its note beside it."""
    assert ".wk:not(.coursedoc){display:grid;grid-template-columns:" in bd.CSS
    assert not re.search(r"\n  \.wk\{display:grid", bd.CSS)


def test_the_open_reader_keeps_its_drawn_chevron():
    """The generic `details[open] summary::after{content:"−"}` would otherwise
    put a minus sign inside the masked chevron when the note opens."""
    rule = re.search(r"details\.rdr\[open\]>summary::after\{([^}]*)\}", bd.CSS).group(1)
    assert 'content:""' in rule and "rotate(90deg)" in rule


def test_the_all_tab_has_no_stray_hairline_above_its_first_visible_row():
    """The hidden course-doc rows are the list's real first children, so the
    first lecture row would otherwise keep a top rule nothing sits above."""
    assert ".sortin:not(:checked)~#nt-0:checked~.list>.coursedoc:first-child+.wk{border-top:0}" in bd.CSS
