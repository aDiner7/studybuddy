"""Muse, ChatGPT and Claude are equal (decision 2026-11-22), so nobody is told to move: whoami carries no
move_to_muse for any agent, and the signed-in page shows no move section and no link to a StudyBuddy page. What the
2026-11-11 move left behind stays: Muse takes over a setup left unfinished elsewhere, and each agent counts its
own nights."""
import pytest

from tests.server.test_account_page import _account, _page
from tests.server.test_connector import _connect, _tool
from tests.server.test_dashboard import client  # noqa: F401
from tests.server.test_onboarding_in_claude import _fresh
from tests.server.test_onboarding_in_muse import MUSE_REDIRECT, _canvas


def _whoami(client, app_engine, name, redirect=None):
    _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, name, redirect) if redirect else _connect(client, name)
    who, err = _tool(client, tok["access_token"], "whoami")
    assert not err
    return who


@pytest.mark.parametrize("name,redirect", [("Claude", None), ("Anthropic", None), ("Muse", MUSE_REDIRECT),
                                           ("ChatGPT", "https://chatgpt.com/connector_platform_oauth_redirect")])
def test_no_agent_is_told_to_move(client, app_engine, name, redirect):
    assert "move_to_muse" not in _whoami(client, app_engine, name, redirect)


@pytest.mark.parametrize("agent", ["Claude", "ChatGPT", "Muse", ""])
def test_the_page_shows_no_move_and_no_studybuddy_page(agent):
    page = _page(_account(agent=agent))
    assert "moving to Muse" not in page and "Open Muse" not in page
    assert "href='/open'" not in page, "no page in any chat (decision 2026-11-22)"


def test_a_muse_call_is_logged_as_muse_whatever_it_calls_itself():
    from studybuddy_server import calls
    assert calls._label({"name": "Meta AI", "muse": True}) == "Muse"


def test_muse_takes_over_a_setup_left_unfinished_in_claude(client, app_engine):
    """Codex, 2026-11-11: a Claude student who had not finished setup and moves is set up by Muse, not left
    without steps. This replaces train 50's rule that Muse never takes over a Claude student's setup."""
    from studybuddy_server import tools
    _fresh(client, app_engine)
    _canvas(client)
    _connect(client, "Claude")
    _, tok = _connect(client, "Muse", MUSE_REDIRECT)
    who, err = _tool(client, tok["access_token"], "whoami")
    assert not err and who["setup"]["next"] == tools.SETUP_NEXT


def test_claudes_night_runs_do_not_stop_muse_offering_its_own(client, app_engine):
    """Codex, 2026-11-11: Claude's nightly report is no sign that Muse's night is scheduled."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from sqlalchemy import text

    from studybuddy_server.db import student_scope
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, claude = _connect(client, "Claude")
    _tool(client, claude["access_token"], "report_run", {"summary": "run"})
    now = datetime.now(ZoneInfo("America/New_York"))
    at = now.replace(hour=3, minute=10, second=0, microsecond=0)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE agent_calls SET at = :a WHERE student_id = :s AND tool = 'report_run'"),
                  {"a": at if at < now else at - timedelta(days=1), "s": sid})
    assert "nightly" not in _tool(client, claude["access_token"], "whoami")[0]
    _, muse = _connect(client, "Muse", MUSE_REDIRECT)
    assert "nightly" in _tool(client, muse["access_token"], "whoami")[0]


def test_only_a_proven_muse_is_logged_as_muse():
    """Codex pass 2, 2026-11-11: a client calling itself Muse lands in no one's night but Muse's otherwise."""
    from studybuddy_server import calls
    assert calls._label({"name": "Muse"}) == "unverified Muse"
    assert calls._label({"name": "Muse (sandbox)", "muse": True}) == "Muse"


def test_a_client_named_like_muse_counts_its_own_nights(client, app_engine):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from sqlalchemy import text

    from studybuddy_server.db import student_scope
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, tok = _connect(client, "Claude Muse")
    _tool(client, tok["access_token"], "report_run", {"summary": "run"})
    now = datetime.now(ZoneInfo("America/New_York"))
    at = now.replace(hour=3, minute=10, second=0, microsecond=0)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE agent_calls SET at = :a WHERE student_id = :s AND tool = 'report_run'"),
                  {"a": at if at < now else at - timedelta(days=1), "s": sid})
    assert "nightly" not in _tool(client, tok["access_token"], "whoami")[0]


def _queue(app_engine, sid, n):
    import uuid

    from sqlalchemy import text

    from studybuddy_server.db import student_scope
    with student_scope(app_engine, sid) as c:
        for _ in range(n):
            c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                           "VALUES (:s, 'notes', :h, 't', '{}', 'queued')"), {"s": sid, "h": uuid.uuid4().hex})


def test_muse_with_work_waiting_and_no_night_run_tells_the_student_and_offers(client, app_engine):
    """08257da9, 2026-11-14: a Muse routine the student made read whoami and list_work every evening and wrote
    nothing; whoami offered the nightly schedule only to a student in the chat, so no one heard of the work.
    Ari: tell the student, offer to do it now and to set up the overnight runs; nothing done unasked."""
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, muse = _connect(client, "Muse", MUSE_REDIRECT)
    assert "work_waiting" not in _tool(client, muse["access_token"], "whoami")[0], "nothing queued, nothing to say"
    _queue(app_engine, sid, 3)
    # During setup the script starts the run instead (decision 2026-11-16); this is a student set up already.
    assert "work_waiting" not in _tool(client, muse["access_token"], "whoami")[0]
    _tool(client, muse["access_token"], "studybuddy_write", {"what": "setup", "args": {"night": "yes", "gmail": "connected", "drive": "connected"}})
    who = _tool(client, muse["access_token"], "whoami")[0]
    told = who["work_waiting"]
    assert "3 items" in told and "notes 3" in told
    assert "tell the student" in told and "nightly.ask" in told and "until they say yes" in told
    assert "StudyBuddy run" in told, "a scheduled StudyBuddy night on its first night still does the work"


def test_muse_is_not_offered_work_list_work_will_not_give(client, app_engine):
    """Codex, 2026-11-14: staged is not offered; a prep sheet for a set already due is never in list_work."""
    from sqlalchemy import text

    from studybuddy_server.db import student_scope
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, muse = _connect(client, "Muse", MUSE_REDIRECT)
    _queue(app_engine, sid, 2)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET kind = 'homework', "
                       "brief = '{\"task\": \"prep\", \"due_at\": \"2020-01-01T00:00:00Z\"}' WHERE student_id = :s"),
                  {"s": sid})
    who = _tool(client, muse["access_token"], "whoami")[0]
    assert who["staged"] and "work_waiting" not in who


def test_muse_whose_night_ran_is_not_told_again(client, app_engine):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from sqlalchemy import text

    from studybuddy_server.db import student_scope
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, muse = _connect(client, "Muse", MUSE_REDIRECT)
    _tool(client, muse["access_token"], "report_run", {"summary": "run"})
    now = datetime.now(ZoneInfo("America/New_York"))
    at = now.replace(hour=3, minute=10, second=0, microsecond=0)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE agent_calls SET at = :a WHERE student_id = :s AND tool = 'report_run'"),
                  {"a": at if at < now else at - timedelta(days=1), "s": sid})
    _queue(app_engine, sid, 2)
    assert "work_waiting" not in _tool(client, muse["access_token"], "whoami")[0]


def test_claude_is_not_told_of_work_waiting(client, app_engine):
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, claude = _connect(client, "Claude")
    _queue(app_engine, sid, 2)
    assert "work_waiting" not in _tool(client, claude["access_token"], "whoami")[0]


def _blocks(client, token, name):
    """Every text block of a tool's answer, parsed: the answer itself first, anything StudyBuddy adds after it."""
    import json

    from tests.server.test_connector import _rpc
    res = _rpc(client, token, "tools/call", {"name": name, "arguments": {}}).json()["result"]
    assert not res["isError"], res
    return [json.loads(b["text"]) for b in res["content"]]


def test_muse_list_work_and_get_today_carry_the_offer_whoami_carries(client, app_engine):
    """137044f7 and 7e476438, 2026-11-17: Muse in a chat reads list_work and get_today and rarely whoami, so the
    offer of 2026-11-14 reached one student once in three days. Ari: the same offer on both, with the request to
    schedule, since nightly.ask is otherwise whoami's alone."""
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, muse = _connect(client, "Muse", MUSE_REDIRECT)
    tok = muse["access_token"]
    _tool(client, tok, "studybuddy_write", {"what": "setup", "args": {"night": "no", "gmail": "connected", "drive": "connected"}})
    assert len(_blocks(client, tok, "list_work")) == 1, "nothing queued, nothing to say"
    assert "work_waiting" not in _blocks(client, tok, "get_today")[0]
    _queue(app_engine, sid, 3)
    listed, offer = _blocks(client, tok, "list_work")
    assert isinstance(listed, list) and len(listed) == 3, "the list itself is unchanged, first, as before"
    today = _blocks(client, tok, "get_today")[0]
    who = _tool(client, tok, "whoami")[0]
    for told in (offer, today):
        assert told["work_waiting"] == who["work_waiting"] and "3 items" in told["work_waiting"]
        assert told["nightly"]["ask"] == who["nightly"]["ask"], "the request travels with the offer"


def test_muse_whose_night_ran_is_not_offered_on_list_work_or_get_today(client, app_engine):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from sqlalchemy import text

    from studybuddy_server.db import student_scope
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, muse = _connect(client, "Muse", MUSE_REDIRECT)
    tok = muse["access_token"]
    _tool(client, tok, "report_run", {"summary": "run"})
    now = datetime.now(ZoneInfo("America/New_York"))
    at = now.replace(hour=3, minute=10, second=0, microsecond=0)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE agent_calls SET at = :a WHERE student_id = :s AND tool = 'report_run'"),
                  {"a": at if at < now else at - timedelta(days=1), "s": sid})
    _queue(app_engine, sid, 2)
    assert len(_blocks(client, tok, "list_work")) == 1
    assert "work_waiting" not in _blocks(client, tok, "get_today")[0]
    # Nor on whoami, though it now carries the request for a student who asks (2026-11-23): the night runs.
    who = _tool(client, tok, "whoami")[0]
    assert "work_waiting" not in who and "nightly" not in who and who["nightly_if_asked"]["ask"]


def test_claude_list_work_and_get_today_carry_no_offer(client, app_engine):
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, claude = _connect(client, "Claude")
    _queue(app_engine, sid, 2)
    assert len(_blocks(client, claude["access_token"], "list_work")) == 1
    assert "work_waiting" not in _blocks(client, claude["access_token"], "get_today")[0]


def test_muse_is_not_offered_work_its_account_cannot_have_drafted(app_engine, owner_engine, migrated_db):
    """Codex pass 1, 2026-11-17 (P2): with billing on, list_work refuses a student whose free week has not
    started, so get_today and whoami must not offer them the work either."""
    import uuid

    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from studybuddy_server import auth
    from studybuddy_server.app import Deps, create_app
    from tests.server.test_connector import _settings, _sid, _sign_in, _stage
    settings = _settings(migrated_db["app"])
    settings = settings.__class__(**{**settings.__dict__, "payment_link": "https://buy.stripe.com/test_abc",
                                     "payment_link_id": "plink_first"})
    deps = Deps(settings=settings, engine=app_engine, prove=lambda o, t: "4242", courses=lambda o, t, u: [],
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "w@y.edu", "W"))
    client = TestClient(create_app(deps), follow_redirects=False)
    _sign_in(client)
    _, muse = _connect(client, "Muse", MUSE_REDIRECT)
    tok = muse["access_token"]
    sid = _sid(client, app_engine)
    _stage(app_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'active', expires_on = current_date + 10 WHERE id = :s"),
                  {"s": sid})
        c.execute(text("INSERT INTO preferences (student_id, goal) VALUES (:s, 'improve') ON CONFLICT (student_id) "
                       "DO UPDATE SET goal = 'improve'"), {"s": sid})       # set up: no offer during setup
    assert "work_waiting" in _blocks(client, tok, "get_today")[0], "an active account is offered"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'waitlist' WHERE id = :s"), {"s": sid})
    assert "work_waiting" not in _blocks(client, tok, "get_today")[0]
    assert "work_waiting" not in _tool(client, tok, "whoami")[0]


def test_during_setup_list_work_and_get_today_carry_no_hold(client, app_engine):
    # The setup script says start the first run now; work_waiting says do nothing until a yes (decision 2026-11-16).
    sid = _fresh(client, app_engine)
    _canvas(client)
    _, muse = _connect(client, "Muse", MUSE_REDIRECT)
    tok = muse["access_token"]
    _queue(app_engine, sid, 3)
    assert len(_blocks(client, tok, "list_work")) == 1
    assert "work_waiting" not in _blocks(client, tok, "get_today")[0]
