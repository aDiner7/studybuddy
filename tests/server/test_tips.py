"""Tips (Ari, 2026-10-12): a tab of how-tos, first the Send to StudyBuddy shortcut for lecture
transcripts and the nightly scheduled run, and the write that lets the agent make the
shortcut's token, since the page in Claude cannot send the site's New token form."""
from __future__ import annotations

import html
import re

from studybuddy_server import dashboard, helper, mcp, tools
from studybuddy_server.db import student_scope
from sqlalchemy import text
from tests.server.test_dashboard import _seed, client  # noqa: F401


def _tips(page: str) -> str:
    return page.split("<section data-page=tips", 1)[1].split("</section>", 1)[0]


def test_tips_is_a_tab_in_the_menu_with_its_own_icon(client, app_engine, owner_engine):
    _seed(owner_engine, app_engine, client)
    page = client.get("/?tab=tips").text
    assert "id=pg-tips class=pgin checked" in page
    menu = page.split("<div class=menu>", 1)[1].split("</div>", 1)[0]
    assert "for=pg-tips" in menu and "<span>Tips</span>" in menu and menu.index("for=pg-tips") < menu.index("for=pg-settings")
    assert "tips" in dashboard.ICONS and "tips" in dashboard.TABS


def test_the_transcription_tip_links_the_shortcut_and_asks_the_agent_for_its_token(client, app_engine, owner_engine):
    _seed(owner_engine, app_engine, client)
    tips = _tips(client.get("/?tab=tips").text)
    assert "href='/helper/send-to-studybuddy.shortcut'" in tips
    assert f"data-copies='{dashboard.TOKEN_ASK}'" in tips
    assert "Voice Memos" in tips and "Copy Transcript" in tips
    assert re.search(r"<ol\b", tips), "numbered steps"


def test_the_schedule_tip_copies_the_servers_own_ask_and_names_the_free_plan(client, app_engine, owner_engine):
    _seed(owner_engine, app_engine, client)
    tips = _tips(client.get("/?tab=tips").text)
    ask = mcp.schedule_ask(mcp.night_times(2, "America/New_York", 1))
    assert f"data-copies='{html.escape(ask, quote=True)}'" in tips
    assert "free plan" in tips


def test_the_agent_makes_a_shortcut_token_that_sends_lectures(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    got = tools.call(app_engine, sid, "studybuddy_write", {"what": "helper_token"})
    assert got["shortcut"] == f"{tools.BASE_URL}/helper/send-to-studybuddy.shortcut"
    assert helper.bearer_student(app_engine, f"Bearer {got['token']}") == sid
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT label FROM helper_tokens WHERE student_id = :s"), {"s": sid}).scalar() == "shortcut"


def test_a_second_shortcut_token_ends_the_first_unless_it_was_used(client, app_engine, owner_engine):
    """Codex P2, 2026-10-12: a retry after a lost answer must not leave a pile of live tokens."""
    sid = _seed(owner_engine, app_engine, client)
    mint = lambda: tools.call(app_engine, sid, "studybuddy_write", {"what": "helper_token"})["token"]  # noqa: E731
    first, second = mint(), mint()
    assert helper.bearer_student(app_engine, f"Bearer {first}") is None
    assert helper.bearer_student(app_engine, f"Bearer {second}") == sid      # used now: the next mint keeps it
    third = mint()
    assert helper.bearer_student(app_engine, f"Bearer {second}") == sid
    assert helper.bearer_student(app_engine, f"Bearer {third}") == sid
    laptop = helper.issue(app_engine, sid)                                   # another label is never touched
    mint()
    assert helper.bearer_student(app_engine, f"Bearer {laptop}") == sid


def test_two_mints_at_once_leave_one_unused_token(client, app_engine, owner_engine):
    """Codex P2 pass 2: the replacement holds a per-student lock, so mints run one after the other.
    Both wait while the lock is held elsewhere, then exactly one unused shortcut token is live."""
    import threading
    sid = _seed(owner_engine, app_engine, client)
    lock = text("SELECT pg_advisory_lock(hashtextextended('studybuddy.helper_issue:' || CAST(:s AS text), 0))")
    with app_engine.connect() as held:
        held.execute(lock, {"s": sid})
        runs = [threading.Thread(target=tools.call, args=(app_engine, sid, "studybuddy_write", {"what": "helper_token"}))
                for _ in range(2)]
        for t in runs:
            t.start()
        for t in runs:
            t.join(0.5)
        assert all(t.is_alive() for t in runs), "each mint waits for the lock"
        held.execute(text("SELECT pg_advisory_unlock_all()"))
        held.commit()
    for t in runs:
        t.join(10)
    with student_scope(app_engine, sid) as c:
        live = c.execute(text("SELECT count(*) FROM helper_tokens WHERE student_id = :s AND label = 'shortcut' "
                              "AND NOT revoked AND last_used IS NULL"), {"s": sid}).scalar()
    assert live == 1


def test_each_agent_sees_only_its_own_steps(client, app_engine, owner_engine):
    """Ari, 2026-10-12: a ChatGPT student is shown ChatGPT's hourly runs and no Claude steps or free-plan
    note; a Claude student one run, the note, and no ChatGPT."""
    sid = _seed(owner_engine, app_engine, client)
    view = dashboard.load(app_engine, sid, dashboard.datetime.now(dashboard.CAMPUS))
    for agent, other, runs in (("claude", "ChatGPT", 1), ("chatgpt", "Claude", tools.CHATGPT_NIGHT_RUNS)):
        view.prefs.update(agent_path=True, agent=agent)
        tips = _tips(dashboard.render(view, view.now, "tips", "c"))
        ask = mcp.schedule_ask(mcp.night_times(2, "America/New_York", runs))
        assert f"data-copies='{html.escape(ask, quote=True)}'" in tips, agent
        assert other not in tips, agent
        assert ("free plan" in tips) == (agent == "claude"), agent


def test_the_bookmark_of_open_is_a_tip_for_each_agent(client, app_engine, owner_engine):
    """Ari, 2026-10-12: the Shortcut row moved into Tips."""
    sid = _seed(owner_engine, app_engine, client)
    view = dashboard.load(app_engine, sid, dashboard.datetime.now(dashboard.CAMPUS))
    for agent, goes in (("claude", "your latest StudyBuddy page"), ("chatgpt", "a new ChatGPT chat")):
        view.prefs.update(agent_path=True, agent=agent)
        tips = _tips(dashboard.render(view, view.now, "tips", "c"))
        assert "Save a shortcut to StudyBuddy" in tips and "href='/open'" in tips and "Add to Home Screen" in tips
        assert goes in tips, agent
