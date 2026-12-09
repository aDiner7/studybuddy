"""A student read by the Canvas extension whose Chrome has gone quiet (Ari, 2026-11-09): whoami tells the agent
when the last listing came, and asks it to tell the student once per quiet stretch, after 48 hours."""
from sqlalchemy import text

from studybuddy_server import extension, tools
from tests.server.test_extension import _cid, _snapshot, _student


def _send(app_engine, sid, cid, ticket=1):
    extension.take_snapshot(app_engine, sid, _snapshot(cid).model_copy(update={"ticket": ticket}))


def _age(owner_engine, sid, hours):
    with owner_engine.begin() as c:
        c.execute(text("UPDATE canvas_snapshots SET fetched_at = now() - make_interval(hours => :h) "
                       "WHERE student_id = :s AND endpoint = :e"), {"h": hours, "s": sid, "e": extension.SYNC_ENDPOINT})


def test_a_fresh_listing_is_not_quiet(owner_engine, app_engine):
    sid = _student(owner_engine)
    _send(app_engine, sid, _cid())
    sync = tools.whoami(app_engine, sid)["canvas_sync"]
    assert sync["last_sent_at"] and sync["hours_ago"] == 0 and sync["stale"] is False and sync["ask"] is False


def test_47_hours_is_not_quiet_and_49_is(owner_engine, app_engine):
    sid = _student(owner_engine)
    _send(app_engine, sid, _cid())
    _age(owner_engine, sid, 47)
    assert tools.whoami(app_engine, sid)["canvas_sync"]["stale"] is False
    _age(owner_engine, sid, 49)
    sync = tools.whoami(app_engine, sid)["canvas_sync"]
    assert sync["stale"] is True and sync["hours_ago"] == 49 and sync["ask"] is True


def test_the_agent_is_asked_once_per_quiet_stretch(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    _send(app_engine, sid, cid)
    _age(owner_engine, sid, 60)
    assert tools.whoami(app_engine, sid)["canvas_sync"]["ask"] is True
    second = tools.whoami(app_engine, sid)["canvas_sync"]
    assert second["stale"] is True and second["ask"] is False       # still quiet, already asked
    _send(app_engine, sid, cid, ticket=2)                            # Chrome is back
    assert tools.whoami(app_engine, sid)["canvas_sync"]["stale"] is False
    # And quiet again for 50 hours: a new stretch. Time moves the earlier ask back with it, before this listing.
    _age(owner_engine, sid, 50)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET chrome_nudged_at = now() - interval '70 hours' WHERE id = :s"), {"s": sid})
    assert tools.whoami(app_engine, sid)["canvas_sync"]["ask"] is True


def test_no_listing_or_a_token_means_no_canvas_sync(owner_engine, app_engine):
    never = _student(owner_engine)
    assert "canvas_sync" not in tools.whoami(app_engine, never)
    token = _student(owner_engine)
    _send(app_engine, token, _cid())
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO student_secrets (student_id, canvas_token) VALUES (:s, :t) "
                       "ON CONFLICT (student_id) DO UPDATE SET canvas_token = :t"), {"s": token, "t": b"x"})
    _age(owner_engine, token, 100)
    assert "canvas_sync" not in tools.whoami(app_engine, token)     # the night reads Canvas itself


def test_the_rule_tells_the_agent_what_to_say(owner_engine, app_engine):
    sid = _student(owner_engine)
    _send(app_engine, sid, _cid())
    _age(owner_engine, sid, 72)
    sync = tools.whoami(app_engine, sid)["canvas_sync"]
    assert "Chrome" in sync["rule"] and "once" in sync["rule"]


def test_a_quiet_stretch_is_asked_again_after_three_days(owner_engine, app_engine):
    """An ask the agent never passed on is not the last word (Codex, 2026-11-09)."""
    sid = _student(owner_engine)
    _send(app_engine, sid, _cid())
    _age(owner_engine, sid, 200)
    assert tools.whoami(app_engine, sid)["canvas_sync"]["ask"] is True

    def asked(hours):
        with owner_engine.begin() as c:
            c.execute(text("UPDATE students SET chrome_nudged_at = now() - make_interval(hours => :h) WHERE id = :s"),
                      {"h": hours, "s": sid})
        return tools.whoami(app_engine, sid)["canvas_sync"]["ask"]
    assert asked(71) is False
    assert asked(73) is True
    assert tools.whoami(app_engine, sid)["canvas_sync"]["ask"] is False


def test_two_whoamis_at_once_hand_the_ask_to_one(owner_engine, app_engine):
    """The claim is one conditional UPDATE: the second waits on the first's row lock, then finds the ask taken."""
    import threading
    from studybuddy_server.db import student_scope
    sid = _student(owner_engine)
    _send(app_engine, sid, _cid())
    _age(owner_engine, sid, 60)
    with student_scope(app_engine, sid) as c:
        at = c.execute(text("SELECT fetched_at FROM canvas_snapshots WHERE student_id = :s AND endpoint = :e"),
                       {"s": sid, "e": extension.SYNC_ENDPOINT}).scalar_one()
    got = {}
    first = student_scope(app_engine, sid)
    c1 = first.__enter__()
    got["first"] = tools._claim_nudge(c1, sid, at)          # holds the row lock, not committed

    def second():
        with student_scope(app_engine, sid) as c2:
            got["second"] = tools._claim_nudge(c2, sid, at)
    t = threading.Thread(target=second)
    t.start()
    t.join(0.5)
    assert t.is_alive(), "the second claim waits on the first's lock"
    first.__exit__(None, None, None)                         # commit
    t.join(5)
    assert got == {"first": True, "second": False}


def _origin(app_engine, sid):
    from studybuddy_server.db import student_scope
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT u.canvas_origin FROM students s JOIN universities u ON u.id = s.university_id "
                              "WHERE s.id = :s"), {"s": sid}).scalar_one()


def test_a_missed_daily_send_asks_the_agent_to_open_canvas(owner_engine, app_engine):
    """Open Canvas, no password (Ari, 2026-11-13): past one missed daily send, the agent opens the school's Canvas
    in the student's own Chrome, which signs them back in where their school still remembers them, and the
    extension sends the moment a Canvas page loads."""
    sid = _student(owner_engine)
    _send(app_engine, sid, _cid())
    _age(owner_engine, sid, 25)
    assert tools.whoami(app_engine, sid)["canvas_sync"]["open"] is False
    _age(owner_engine, sid, 27)
    sync = tools.whoami(app_engine, sid)["canvas_sync"]
    assert sync["open"] is True and sync["stale"] is False, "opening comes a day before telling the student"
    assert sync["canvas_url"] == _origin(app_engine, sid), "the school's Canvas from StudyBuddy's own record, never a page's"
    assert sync["canvas_url"].startswith("https://")


def test_canvas_is_opened_every_quiet_run_not_once(owner_engine, app_engine):
    sid = _student(owner_engine)
    _send(app_engine, sid, _cid())
    _age(owner_engine, sid, 100)
    assert tools.whoami(app_engine, sid)["canvas_sync"]["open"] is True
    assert tools.whoami(app_engine, sid)["canvas_sync"]["open"] is True, "harmless to open again; ask is the once"


def test_the_rule_says_open_it_and_never_sign_in():
    rule = tools.CHROME_RULE
    assert "canvas_url" in rule and "Muse in Chrome" in rule and "own Chrome" in rule
    assert "never type" in rule and "password" in rule
    assert "Read nothing" in rule and "submit" in rule
    # Codex, 2026-11-13: a sign-in page is told to the student through ask alone, so once per quiet stretch.
    assert "tell the student only as the next sentences say" in rule and "When stale is true and ask is true" in rule
    assert "had signed the student out" in rule, "a page load sends again only after a sign-out (background.js)"


def test_the_agent_rules_name_canvas_sync_as_the_other_exception():
    from studybuddy_server import mcp
    assert "canvas_sync" in mcp.INSTRUCTIONS and "one exception to never opening" not in mcp.INSTRUCTIONS
