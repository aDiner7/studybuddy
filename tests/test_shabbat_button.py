"""The Shabbat button on the board: a control that keeps its state.

REBUILT 2026-09-02, second time. The first button forgot itself because the
artifact origin refuses every client-side store. The viewer now serves a
per-artifact document store (`claude.use("db")`), which survives reloads and
follows Ari between phone and laptop. The button writes ONE document,
`prefs/study`, and the page shows whichever of two baked plans that
document asks for. The calendar follows at the next republish, when the
document is read back into data/study-preferences.json.

EXTENDED 2026-09-06: the study-window control (#swctl) sits under the
button, writes `study_window` into the same document, and swaps between the
same baked plans -- now three windows times two Shabbat sides.

What these tests pin:
- every plan is baked, so a tick swaps the chips with no rebuild;
- the button exists but is hidden until the store answers -- opened from
  disk, the panel is exactly the command-and-file panel it was;
- the page never touches localStorage or sessionStorage again.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
from datetime import date

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_dashboard as bd  # noqa: E402


@pytest.fixture(scope="module")
def html(tmp_path_factory) -> str:
    from pagebuild import build_page
    return build_page(tmp_path_factory.mktemp("shabbat") / "dashboard.html")


def _plans(html: str) -> dict:
    found = re.search(r"window\.STUDY_PLANS=(\{.*?\});", html)
    assert found, "the generator does not bake window.STUDY_PLANS"
    return json.loads(found.group(1))


def test_every_plan_is_baked(html):
    from studybuddy.study import STUDY_WINDOWS
    plans = _plans(html)
    assert set(plans) == set(STUDY_WINDOWS)
    for sides in plans.values():
        assert set(sides) == {"off", "on"}
        for side in sides.values():
            assert set(side) >= {"chips", "count", "stance", "when"}
            assert isinstance(side["chips"], dict)
            assert isinstance(side["count"], int)


def test_the_baked_window_names_the_one_the_file_asked_for(html):
    found = re.search(r'window\.STUDY_WINDOW="(morning|afternoon|evening)";', html)
    assert found, "the generator does not bake window.STUDY_WINDOW"
    assert found.group(1) == bd.study_preferences()["study_window"]


def test_each_window_says_when_it_is(html):
    plans = _plans(html)
    assert "from 07:00" in plans["morning"]["off"]["when"]
    assert "from 13:00" in plans["afternoon"]["off"]["when"]
    assert "in the evening" in plans["evening"]["off"]["when"]


def test_the_baked_setting_names_the_plan_the_file_asked_for(html):
    found = re.search(r'window\.STUDY_SETTING="(on|off)";', html)
    assert found, "the generator does not bake window.STUDY_SETTING"
    expected = "on" if bd.study_preferences()["study_on_shabbat"] else "off"
    assert found.group(1) == expected


def test_study_chips_still_match_the_current_setting(html):
    """window.STUDY_CHIPS is what the live week grid re-attaches. It must be
    the chips of the setting in force, or the offline page and the live
    page disagree before anyone has touched the button."""
    plans = _plans(html)
    setting = re.search(r'window\.STUDY_SETTING="(on|off)";', html).group(1)
    window = re.search(r'window\.STUDY_WINDOW="(\w+)";', html).group(1)
    chips = json.loads(re.search(r"window\.STUDY_CHIPS=(\{[^;]*\});", html).group(1))
    assert chips == plans[window][setting]["chips"]


def test_the_two_stances_differ(html):
    plans = _plans(html)["evening"]
    assert plans["on"]["stance"] != plans["off"]["stance"]
    assert "Friday night" in plans["on"]["stance"]
    assert "candle lighting" in plans["off"]["stance"]


def test_the_button_is_in_the_panel_and_hidden_by_default(html):
    found = re.search(r"<button[^>]*id=sbbtn[^>]*>", html)
    assert found, "no #sbbtn in the page"
    tag = found.group(0)
    assert " hidden" in tag, "the button must stay hidden until the store answers"
    assert 'type=button' in tag or 'type="button"' in tag
    assert "aria-pressed" in tag


def test_the_button_is_there_even_with_nothing_to_plan():
    """Since 2026-09-07 the controls live on the Settings card, which does
    not depend on the plan at all."""
    assert "id=sbbtn" in bd.settings_panel()
    assert "id=swctl" in bd.settings_panel()
    assert "id=sbbtn" not in bd.study_panel([], date.today())


def test_the_window_control_is_hidden_with_three_segments_and_one_pressed(html):
    found = re.search(r"<div[^>]*id=swctl[^>]*>(.*?)</div>", html, re.S)
    assert found, "no #swctl in the page"
    assert " hidden" in found.group(0).split(">")[0]
    segments = re.findall(r"<button[^>]*class=swbtn[^>]*data-window=(\w+)[^>]*aria-pressed=(\w+)",
                          found.group(1))
    assert [name for name, _ in segments] == ["morning", "afternoon", "evening"]
    pressed = [name for name, on in segments if on == "true"]
    assert pressed == [bd.study_preferences()["study_window"]]


def test_the_hidden_control_is_actually_hidden(html):
    """.swctl is display:flex and #sbbtn inline-flex, and an id rule beats a
    plain [hidden] rule; only the !important form hides both. Offline, the
    segments were visible with no handler behind them."""
    assert "[hidden]{display:none!important}" in html


def test_a_malformed_window_in_the_file_does_not_break_the_panel(monkeypatch):
    prefs = {**bd.study_preferences(), "study_window": []}
    monkeypatch.setattr(bd, "study_preferences", lambda: prefs)
    html = bd.settings_panel()
    assert "data-window=evening aria-pressed=true" in html


def test_the_button_says_what_it_is(html):
    body = re.search(r"<button[^>]*id=sbbtn[^>]*>(.*?)</button>", html, re.S).group(1)
    assert "Shabbat" in body


def test_client_storage_is_only_ever_touched_inside_a_try(html):
    """The artifact origin refuses these, and the first Shabbat button died
    on them -- so the page did not touch them at all. RETRACTED in part,
    2026-09-04: the theme switch keeps its choice in localStorage, which is
    the only store a page opened from disk has. Every read and write is
    inside a try, so an origin that throws leaves the page on the device
    theme rather than dead. See
    decisions/2026-09-04-the-theme-switch-may-use-local-storage.md."""
    import re
    assert "sessionStorage" not in html
    for m in re.finditer(r"localStorage\.", html):
        head = html[max(0, m.start() - 200):m.start()]
        assert "try{" in head, html[m.start() - 60:m.start() + 40]


def test_the_page_asks_the_viewer_for_the_store(html):
    assert 'use("db")' in html
    assert '"prefs/study"' in html or "'prefs/study'" in html


def test_the_page_no_longer_names_the_command_or_the_phone_file(html):
    """RETRACTED 2026-09-07. This asserted the opposite: that the panel
    names `study_plan.py --shabbat`, `shabbat.txt` and `--window` as the
    path for a reader without the store. Ari asked for that text gone and
    the controls gathered on a Settings card. The CLI and the phone file
    still work; the page just stops advertising them. See
    decisions/2026-09-07-preferences-live-in-a-settings-card.md."""
    assert "study_plan.py --shabbat" not in html
    assert "shabbat.txt" not in html
