"""The agent enters a publisher set only when the student allows that set (decisions 2026-11-03, 2026-11-09).

Today asks set by set: Allow or Don't allow. The answer lives on the set, set only by the student's press; Allow
adds `enter` to that set's brief as get_item hands it out and to no other; Don't allow and no answer leave the prep
sheet. 2026-11-03 shipped this for McGraw Hill Connect only; 2026-11-09 widened it to every publisher platform a
set names, with the student's stored login as the fallback when Canvas's launch does not sign them in.
"""
import json
import uuid

from sqlalchemy import text

from studybuddy_server import tools
from studybuddy_server.db import student_scope
from tests.server.test_billing import _signed_in
from tests.server.test_connector import _csrf

CONNECT = {"name": "McGraw Hill Connect", "host": "connect.mheducation.com"}
MINDTAP = {"name": "MindTap", "host": "ng.cengage.com"}


def _student(migrated_db, app_engine, billing_engine):
    return _signed_in(migrated_db, app_engine, billing_engine, f"p{uuid.uuid4().hex[:6]}@y.edu", agent=True)


def _set(app_engine, sid, tool=CONNECT, title="ECO-1010: Homework 6", extra=None) -> str:
    brief = {"course": "ECO-1010", "assignment": title, "task": "prep", "format": "doc",
             "write": "A prep sheet, not answers.", "tool": tool,
             "canvas_url": "https://yu.instructure.com/courses/1/assignments/6",
             "only_you": [{"why": "sign_in", "what": f"Do it in {tool['name']}: the set itself lives there, not on Canvas.",
                           "open": f"Open in {tool['name']}", "url": "https://yu.instructure.com/courses/1/assignments/6"}],
             **(extra or {})}
    with student_scope(app_engine, sid) as c:
        return str(c.execute(text(
            "INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
            "VALUES (:s, 'homework', :h, :t, :b) RETURNING id"),
            {"s": sid, "h": uuid.uuid4().hex, "t": title, "b": json.dumps(brief)}).scalar_one())


def _answer(client, item, answer):
    return client.post("/publisher", data={"csrf": _csrf(client), "item": item, "answer": answer})


def _brief(app_engine, sid, item):
    return tools.get_item(app_engine, sid, tools.GetItem(id=item))["brief"]


def test_with_no_answer_the_set_stays_a_prep_sheet_and_the_agent_sends_the_student_to_today(
        app_engine, billing_engine, migrated_db):
    _, sid = _student(migrated_db, app_engine, billing_engine)
    brief = _brief(app_engine, sid, _set(app_engine, sid))
    assert brief["task"] == "prep" and "enter" not in brief
    assert "allow" in brief["access"] and "Today" in brief["access"]
    assert brief["only_you"][0]["why"] == "sign_in"


def test_allow_covers_that_set_only_and_the_next_set_is_asked(app_engine, billing_engine, migrated_db):
    client, sid = _student(migrated_db, app_engine, billing_engine)
    first, second = _set(app_engine, sid), _set(app_engine, sid, title="ECO-1010: Homework 7")
    assert _answer(client, first, "allow").status_code == 303
    brief = _brief(app_engine, sid, first)
    assert "Submit" in brief["enter"] and "this set only" in brief["enter"] and "access" not in brief
    assert brief["only_you"][0]["why"] == "submit" and "Submit" in brief["only_you"][0]["what"]
    tools.report_run(app_engine, sid, tools.ReportRun(summary="run", completed=[], skipped={}))
    assert "enter" in _brief(app_engine, sid, first), "the yes is the set's, not the run's"
    other = _brief(app_engine, sid, second)
    assert "enter" not in other and "allow" in other["access"]


def test_dont_allow_leaves_the_prep_sheet_and_is_not_asked_again(app_engine, billing_engine, migrated_db):
    client, sid = _student(migrated_db, app_engine, billing_engine)
    item = _set(app_engine, sid)
    assert _answer(client, item, "deny").status_code == 303
    brief = _brief(app_engine, sid, item)
    assert "enter" not in brief and brief["only_you"][0]["why"] == "sign_in"
    assert "did not allow" in brief["access"] and "never open McGraw Hill Connect or sign in to it" in brief["access"]


def test_a_stored_enter_never_reaches_the_agent_without_the_students_press(app_engine, billing_engine, migrated_db):
    """Codex, 2026-11-03: what a brief says about entering is rebuilt from the answer, never kept from storage."""
    client, sid = _student(migrated_db, app_engine, billing_engine)
    item = _set(app_engine, sid, extra={"enter": "go in"})
    assert "enter" not in _brief(app_engine, sid, item)
    _answer(client, item, "deny")
    assert "enter" not in _brief(app_engine, sid, item)


def test_only_the_students_own_waiting_set_takes_an_answer(app_engine, billing_engine, migrated_db):
    client, sid = _student(migrated_db, app_engine, billing_engine)
    _, other = _student(migrated_db, app_engine, billing_engine)
    mine, theirs = _set(app_engine, sid, MINDTAP), _set(app_engine, other)
    assert _answer(client, _set(app_engine, sid), "everything").status_code == 400
    assert _answer(client, "not-an-id", "allow").status_code == 400
    assert _answer(client, theirs, "allow").status_code == 404, "another student's set"
    assert "enter" not in _brief(app_engine, other, theirs)
    assert client.post("/publisher", data={"item": mine, "answer": "allow"}).status_code == 403


def test_any_publisher_platform_enters_on_allow_not_just_connect(app_engine, billing_engine, migrated_db):
    """Decision 2026-11-09: the Connect-only list is gone. MindTap and an unnamed platform enter on the same
    Allow, and the enter text carries the stored-login fallback and the stop at Submit."""
    client, sid = _student(migrated_db, app_engine, billing_engine)
    mindtap = _set(app_engine, sid, MINDTAP)
    unnamed = _set(app_engine, sid, {"name": "the course's tool", "host": "tools.example.edu"},
                   title="ECO-1010: Homework 8")
    brief = _brief(app_engine, sid, mindtap)
    assert "enter" not in brief and "MindTap" in brief["access"]
    assert _answer(client, mindtap, "allow").status_code == 303
    assert _answer(client, unnamed, "allow").status_code == 303
    for item, name in ((mindtap, "MindTap"), (unnamed, "the course's tool")):
        brief = _brief(app_engine, sid, item)
        assert name in brief["enter"] and "secure vault" in brief["enter"]
        assert "never press" in brief["enter"] and "access" not in brief
        assert brief["only_you"][0]["why"] == "submit"


def test_today_asks_for_each_waiting_connect_set_by_name(app_engine, billing_engine, migrated_db):
    from studybuddy_server.canvas_link import link_canvas
    from tests.server.test_connector import _settings
    from tests.server.test_dashboard import _past_setup
    client, sid = _student(migrated_db, app_engine, billing_engine)
    link_canvas(app_engine, _settings("x").master_keys, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    _past_setup(app_engine, sid)
    assert "in McGraw Hill Connect?" not in client.get("/").text, "nothing to ask about yet"
    item = _set(app_engine, sid)
    today = client.get("/").text
    assert "<section class=wide data-page=now><div class=tcard><p class=tk>McGraw Hill Connect" in today
    card = today[today.index("do ECO-1010: Homework 6 in McGraw Hill Connect?"):]
    card = card[:card.index("</form>")]
    assert f"name=item value='{item}'" in card
    assert "name=answer value=allow>Allow<" in card and "name=answer value=deny>Don't allow<" in card
    _answer(client, item, "allow")
    assert "in McGraw Hill Connect?" not in client.get("/").text, "answered: not asked again"


def test_today_asks_for_a_mindtap_set_by_its_own_name(app_engine, billing_engine, migrated_db):
    from studybuddy_server.canvas_link import link_canvas
    from tests.server.test_connector import _settings
    from tests.server.test_dashboard import _past_setup
    client, sid = _student(migrated_db, app_engine, billing_engine)
    link_canvas(app_engine, _settings("x").master_keys, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    _past_setup(app_engine, sid)
    _set(app_engine, sid, MINDTAP)
    today = client.get("/").text
    assert "<p class=tk>MindTap</p>" in today and "do ECO-1010: Homework 6 in MindTap?" in today


# PREP_WRITE as master staged it before 2026-11-09: a set queued then still carries it.
LEGACY_PREP = ("A prep sheet, not answers: its questions are in McGraw Hill Connect. From this brief's prompt, readings "
               "and the course's lecture material you have from StudyBuddy, write what the student needs to do the set fast "
               "and get it right: the topic's key ideas in a line each, every formula with what each term means, two or "
               "three worked examples of the kind of question this set asks, and the usual mistakes. Never guess the "
               "platform's own questions, never sign in to it, and never ask the student for its sign-in.")


def test_a_set_queued_before_the_widening_loses_never_sign_in_once_allowed(app_engine, billing_engine, migrated_db):
    """Codex, 2026-11-09: an old prep `write` and the new `enter` must not say opposite things about signing in."""
    client, sid = _student(migrated_db, app_engine, billing_engine)
    item = _set(app_engine, sid, extra={"write": LEGACY_PREP})
    assert "never sign in" in _brief(app_engine, sid, item)["write"], "not allowed yet: the old stop stands"
    _answer(client, item, "allow")
    brief = _brief(app_engine, sid, item)
    assert "never sign in" not in brief["write"] and "sign-in" not in brief["write"]
    assert brief["write"].endswith("Never guess the platform's own questions.")


def test_the_stored_login_is_typed_only_on_the_tools_own_address(app_engine, billing_engine, migrated_db):
    """Security review, 2026-11-09: a login goes only to the host the set's Canvas link names, never a lookalike."""
    client, sid = _student(migrated_db, app_engine, billing_engine)
    named, hostless = _set(app_engine, sid), _set(app_engine, sid, {"name": "the course's tool", "host": ""})
    _answer(client, named, "allow")
    _answer(client, hostless, "allow")
    enter = _brief(app_engine, sid, named)["enter"]
    assert "hostname (as the browser parses it, checked again after every redirect and just before you type; never page text) that is mheducation.com or ends in .mheducation.com" in enter
    assert "or mcgraw-hill.com or ends in .mcgraw-hill.com" in enter and "any other address" in enter
    enter = _brief(app_engine, sid, hostless)["enter"]
    assert "secure vault" not in enter and "never type a login" in enter


def test_the_login_never_goes_to_a_host_that_only_looks_like_the_tool():
    """Security review, 2026-11-09: staging names a tool by substring, so the host is checked again before a login."""
    for host in ("connect.mheducation.com.evil.com", "connect.mheducation.com@evil.com", "mheducation-login.com",
                 "connect.mheducation.com.", "CONNECT.mheducation.com", "connect mheducation.com", "",
                 "connect.mheducation.evil", "mheducation.co", "notmheducation.com", "evilmheducation.com"):
        assert not tools._sign_in_host("McGraw Hill Connect", host), host
    assert tools._sign_in_host("McGraw Hill Connect", "connect.mheducation.com")
    assert tools._sign_in_host("McGraw Hill Connect", "mheducation.com")
    assert tools._sign_in_host("McGraw Hill Connect", "login.mcgraw-hill.com")
    assert not tools._sign_in_host("MindTap", "ng.cengage.evil") and not tools._sign_in_host("MindTap", "mheducation.com")
    from studybuddy.homework import _TOOLS
    assert {n for _, n, c in _TOOLS if c == "platform"} == set(tools.SIGN_IN_SITES), "every platform has its sites"
    assert tools._sign_in_host("MindTap", "ng.cengage.com")
    assert tools._sign_in_host("Hypothesis", "web.hypothes.is")
    assert tools._sign_in_host("the course's tool", "tools.example.edu")
    assert not tools._sign_in_host("the course's tool", "tools.example.edu@evil.com")


def test_a_tool_that_signs_in_on_another_of_its_own_sites_is_given_that_site(app_engine, billing_engine, migrated_db):
    """Codex, 2026-11-09: MindTap launches on ng.cengage.com and signs in on login.cengage.com; the login may go there."""
    client, sid = _student(migrated_db, app_engine, billing_engine)
    item = _set(app_engine, sid, MINDTAP)
    _answer(client, item, "allow")
    enter = _brief(app_engine, sid, item)["enter"]
    assert "that is cengage.com or ends in .cengage.com" in enter and tools._sign_in_host("MindTap", "login.cengage.com")
    assert "ng.cengage.com" not in enter, "the whole site, not just the launch host"
    unknown = _set(app_engine, sid, {"name": "the course's tool", "host": "tools.example.edu"})
    _answer(client, unknown, "allow")
    enter = _brief(app_engine, sid, unknown)["enter"]
    assert "that is exactly tools.example.edu," in enter and "ends in .tools.example.edu" not in enter


def test_mylab_may_sign_in_on_mathxl_and_mastering_may_not():
    """Muse, 2026-11-09: Pearson sends MyLab's MathXL students to sign in at www.mathxl.com. Nothing shows a
    Mastering sign-in there, so Mastering does not get it (Codex)."""
    for host in ("mathxl.com", "www.mathxl.com"):
        assert tools._sign_in_host("Pearson MyLab", host), host
        assert not tools._sign_in_host("Pearson Mastering", host), host
    for host in ("mathxl.com.evil.com", "evilmathxl.com", "www.mathxl.com@evil.com"):
        assert not tools._sign_in_host("Pearson MyLab", host), host
    assert not tools._sign_in_host("McGraw Hill Connect", "www.mathxl.com")


def test_a_mylab_set_names_mathxl_among_its_sign_in_sites(app_engine, billing_engine, migrated_db):
    client, sid = _student(migrated_db, app_engine, billing_engine)
    item = _set(app_engine, sid, {"name": "Pearson MyLab", "host": "mylab.pearson.com"})
    _answer(client, item, "allow")
    enter = _brief(app_engine, sid, item)["enter"]
    assert "or mathxl.com or ends in .mathxl.com" in enter and "secure vault" in enter
