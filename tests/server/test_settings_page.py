"""Settings in six groups (decision 2026-09-29): Subscription, AI & connectors,
Schedule, Classes, Appearance & display, Account."""
from __future__ import annotations

import re
import uuid

from tests.server.test_billing import _link, _signed_in

SECTIONS = ["Subscription", "AI &amp; connectors", "Schedule", "Classes", "Appearance &amp; display", "Account"]
PREFS = ["theme", "text_size", "study_on_shabbat", "study_window", "agent", "agent_name", "goal", "run_tz", "run_hour",
         *[f"day{i}" for i in range(7)]]


def _settings_page(owner_engine, app_engine, billing_engine, migrated_db) -> str:
    client, _ = _signed_in(migrated_db, app_engine, billing_engine, f"s{uuid.uuid4().hex[:6]}@y.edu", agent=True)
    _link(client, app_engine)
    return client.get("/?tab=settings").text


def test_settings_is_six_groups_in_order_with_the_plan_first(owner_engine, app_engine, billing_engine, migrated_db):
    page = _settings_page(owner_engine, app_engine, billing_engine, migrated_db)
    heads = re.findall(r"<section data-page=settings[^>]*id=\w+><div class=shead><a href='/\?tab=settings' class=stback>"
                       r"&lsaquo; Settings</a><h2>([^<]+)</h2>", page)
    assert heads == SECTIONS
    sub = page.split("<h2>Subscription</h2>")[1].split("<h2>AI &amp; connectors</h2>")[0]
    assert "free trial until" in page and "Subscribe, $4.99 a month" in sub
    # Referrals left for the Earn tab (decision 2026-09-30); the plan keeps one line that opens it.
    assert "Refer a friend" not in sub and "name=reward" not in sub and "<label class=golab for=pg-earn>" in sub
    assert "Delete my account" in page.split("<h2>Account</h2>")[1] and "Delete my account" not in page.split("<h2>Account</h2>")[0]
    sched = page.split("<h2>Schedule</h2>")[1].split("<h2>Classes</h2>")[0]
    assert "Study on Shabbat" in sched and "Refresh from Canvas" in sched


def test_every_preference_is_in_one_form_and_on_the_page_once(owner_engine, app_engine, billing_engine, migrated_db):
    page = _settings_page(owner_engine, app_engine, billing_engine, migrated_db)
    assert page.count("<form id=prefs method=post action='/settings'") == 1
    for name in PREFS:
        fields = re.findall(rf"<(?:input|select)[^>]*\bname={name}\b[^>]*>", page)
        # Connect your agent, shown until one is connected, carries the wizard's own menu in its own form.
        fields = [f for f in fields if "data-pick-agent" not in f]
        if name == "theme":     # a segmented control: one radio a choice (2026-09-29)
            assert len(fields) == 3 and all("form=prefs" in f for f in fields), name
            continue
        assert len(fields) == 1 and "form=prefs" in fields[0], name
    for group in ("connectors", "schedule", "appearance"):     # a Save each, returning to its own tab
        assert page.count(f"<button form=prefs name=s value={group}>Save</button>") == 1, group


TABS = ["subscription", "connectors", "schedule", "syllabi", "appearance", "account"]


def test_settings_is_a_category_list_and_one_category_like_system_settings(owner_engine, app_engine, billing_engine,
                                                                          migrated_db):
    """Ari, 2026-09-29: "the way Apple does their settings". A list of
    categories with icons and one category beside it; nothing picked is
    st-home (the list on a phone, the first category on a wide screen); ?s=
    opens one. Radios the stylesheet reads, as the dashboard's own pages are."""
    client, _ = _signed_in(migrated_db, app_engine, billing_engine, f"t{uuid.uuid4().hex[:6]}@y.edu")
    _link(client, app_engine)
    page = client.get("/?tab=settings").text
    bar = page.split("class='ph-no-capture stabs'")[1].split("</section>")[0]
    assert re.findall(r"id=st-(\w+)", bar) == ["home", *TABS]
    assert re.findall(r"id=st-(\w+) class=stin(?: tabindex=-1)? checked", bar) == ["home"] and "id=st-home class=stin tabindex=-1" in bar
    assert re.search(r"<label for=st-connectors><svg class=tico[^>]*>.*?</svg><span>AI &amp; connectors</span></label>", bar)
    # A real link back, not a label: the list and its radios are display:none on a phone
    # once a category is open, so a label for st-home was no way back by keyboard (Codex, 2026-09-29).
    assert page.count("<a href='/?tab=settings' class=stback>&lsaquo; Settings</a>") == len(TABS)
    page = client.get("/?tab=settings&s=account").text
    assert re.findall(r"id=st-(\w+) class=stin(?: tabindex=-1)? checked", page) == ["account"]
    assert re.findall(r"id=st-(\w+) class=stin(?: tabindex=-1)? checked", client.get("/?tab=settings&s=nope").text) == ["home"]
    assert re.search(r"<label class=switch>Study on Shabbat <input type=checkbox role=switch name=study_on_shabbat", page)


def test_every_settings_form_returns_to_its_own_tab(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_app import _csrf
    client, _ = _signed_in(migrated_db, app_engine, billing_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    _link(client, app_engine)
    r = client.post("/settings", data={"csrf": _csrf(client), "theme": "dark", "nights": "1", "s": "appearance"})
    # saved=1: the page says "Saved" once (decision 2026-09-29, motion); the script takes it off the address.
    assert r.headers["location"] == "/?tab=settings&s=appearance&saved=1"
    r = client.post("/settings", data={"csrf": _csrf(client), "theme": "dark", "nights": "1", "s": "<x>"})
    assert r.headers["location"] == "/?tab=settings&saved=1"
    # The reward and the payout handle live on Earn (decision 2026-09-30) under one Save, which says "Saved" too.
    r = client.post("/settings/earn", data={"csrf": _csrf(client), "reward": "month", "handle": "@me", "back": "settings"})
    assert r.headers["location"] == "/?tab=earn&saved=1"
    r = client.post("/feed/rotate", data={"csrf": _csrf(client), "back": "settings"})
    assert r.headers["location"] == "/?tab=settings&s=connectors"
    r = client.post("/onboarding/run", data={"csrf": _csrf(client), "back": "dashboard"})
    assert r.headers["location"] == "/?tab=settings&s=schedule"
    r = client.post("/settings/no-syllabus", data={"csrf": _csrf(client), "code": "NONE"})
    assert r.headers["location"].startswith("/?tab=settings&s=syllabi")


def test_the_theme_preview_finds_its_radios_outside_the_form():
    """Codex, 2026-09-29: the theme control sits in Appearance, tied to #prefs by
    form=, not inside a form.settings, so the preview must look it up page-wide.
    Since 2026-09-29 it is three radios, a segmented control."""
    import pathlib
    js = pathlib.Path("src/studybuddy_server/static/studybuddy.js").read_text()
    assert 'document.querySelectorAll("input[name=theme]")' in js and 'select[name=theme]' not in js


def test_the_text_size_slider_keeps_still_while_it_is_dragged():
    """Ari, 2026-10-01: the slider set the root size while it was dragged, so its track (in rem) and
    the Settings card (44rem wide) grew and moved it out from under the pointer. The size is applied
    when the slider is let go, and its width is in px."""
    import pathlib
    js = pathlib.Path("src/studybuddy_server/static/studybuddy.js").read_text()
    line = next(l for l in js.splitlines() if "size.addEventListener" in l)
    assert 'addEventListener("change"' in line and '"input"' not in line
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    rules = re.findall(r"section\[data-page=settings\] \.settings input\[type=range\]\{([^}]*)\}", css)
    assert any("width:192px" in r for r in rules) and not any("rem" in r for r in rules)


def test_the_goal_is_picked_in_settings_and_only_from_the_three(owner_engine, app_engine, billing_engine, migrated_db):
    """Decision 2026-10-04: maintain, improve or understand, in Settings, improve until picked."""
    from sqlalchemy import text
    from studybuddy_server.db import student_scope
    from tests.server.test_app import _csrf
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, f"g{uuid.uuid4().hex[:6]}@y.edu")
    _link(client, app_engine)
    page = client.get("/?tab=settings").text
    pick = re.search(r"<select name=goal form=prefs>(.*?)</select>", page).group(1)
    assert re.findall(r"value=(\w+)", pick) == ["maintain", "improve", "understand"]
    assert re.search(r"value=improve selected", pick)

    def goal():
        with student_scope(app_engine, sid) as c:
            return c.execute(text("SELECT goal FROM preferences WHERE student_id = :s"), {"s": sid}).scalar()

    before = goal()
    for sent, kept in (({"goal": "understand"}, "understand"), ({"goal": "everything"}, "understand"),
                       ({}, "understand"), ({"goal": "maintain"}, "maintain")):
        assert client.post("/settings", data={"csrf": _csrf(client), "s": "connectors", **sent}).status_code == 303
        assert goal() == kept, (sent, before)


def test_a_settings_save_before_setup_leaves_the_goal_unset(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex, 2026-10-04: a NULL goal keeps setup open, so a save before setup (no preferences
    row, or one with no goal) stores none, and setup still asks."""
    from sqlalchemy import text
    from studybuddy_server.db import student_scope
    from tests.server.test_app import _csrf
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, f"n{uuid.uuid4().hex[:6]}@y.edu")

    def goal():
        with student_scope(app_engine, sid) as c:
            return c.execute(text("SELECT goal FROM preferences WHERE student_id = :s"), {"s": sid}).scalar()

    for _ in range(2):          # the first save creates the row, the second updates it
        assert client.post("/settings", data={"csrf": _csrf(client), "goal": "understand"}).status_code == 303
        assert goal() is None
