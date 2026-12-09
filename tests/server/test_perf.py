"""Measure, then ratchet (00-inbox/2026-09-24-measure-then-ratchet-plan.md).
Every response says how long the server spent on it, and the dashboard's
query count may only go down: a count is the same on every run, so unlike
milliseconds it can fail a build."""
import datetime as dt
import logging
import re
import uuid

import pytest
from sqlalchemy import event, text

from studybuddy_server import agentpath, auth, helper, shared_notes, tools
from studybuddy_server.db import student_scope
from tests.server.test_connector import _connect, _stage, _tool
from tests.server.test_dashboard import NOW, _seed, client  # noqa: F401  (client is a fixture)

# Queries behind one signed-in load of "/", every tab included, on the
# fixture's Monday. The test wants it exact: when a change brings the count
# down, lower this; never raise it without saying why.
# 84 (2026-09-29): +1 for the Inbox's own messages (the messages table).
# 85 (2026-09-30): +1 for the Upload page's list (upload.listing): the files held
# for a check, the syllabi filed there and every lecture, in one statement.
DASHBOARD_QUERIES = 85

# The same rule for the other hot routes: the pages a student opens most and
# the connector calls the nightly agent makes on every run. Exact counts on
# the fixture's Monday; lower one when it drops, never raise one silently.
ROUTE_QUERIES = {
    # 25 (2026-09-30): +2 to read the saved theme and text size, which the card page wore the
    # machine's instead of (Ari saw dark on an account set to light). Every card after a
    # sitting's first is review_next: 7, since the day is assembled for the no-calendar-block
    # note on the first card only. Until then every card cost the first one's 23.
    # 27 and 9 (2026-10-10): +2 each, raised on purpose: the day is the campus's (campus.today, its own scope),
    # where it was Eastern for everyone (tasks/campus-timezone-plan.md, T3).
    "review": 27,
    "review_next": 9,
    "week": 3,
    # The member card (2026-10-04): the student, the look, and the invite's code read once it is made.
    "member_card": 7,
    # 15 (2026-10-01): +2, raised on purpose. Every run opens with whoami, and it now stages what
    # the student uploaded (one read of unstaged lectures, one of unstaged files), so an upload
    # does not wait for the 02:00 rebuild. Both reads return nothing on the ordinary run.
    # 16 (2026-10-09): +1, raised on purpose. Staging the uploads first drops an unticked class's
    # queued items (staging.drop_unticked), the lock-free cleanup Codex pass 2 left room for.
    # 18 (2026-11-23): +2, raised on purpose. whoami carries the standing instructions to every chat, as it did to
    # Muse alone: claude.ai passes on 4,095 of their 14,758 characters, so Claude never read "StudyBuddy has no page".
    # The text's reads are one statement in its scope (three before), which lowers Muse's whoami by two.
    # 17 (2026-11-23): -1. The schedule mark is earned by a finished run now, in report_run, not by whoami.
    "whoami": 17,
    "list_work": 9,
    "get_item": 9,
    # Every submit says what is still queued (Ari, 2026-10-04: ChatGPT stopped after one item with
    # eight waiting): one more read of the queue, two statements in its scope. And a doc's item kind, read in
    # a scope of its own before the store (81cd0e9, decision 2026-10-17: only homework is paraphrased), two
    # statements more, raised after the fact (decision 2026-10-17-submit-draft-ceiling-raised-after-the-fact).
    # 20 (2026-11-04): +1, raised on purpose: a stored submit appends its work.completed event in the
    # same scope (EVENTS.md), so an agent polling the feed wakes on it.
    "submit_draft": 21,               # +1 (2026-11-14): the first school work completes a referred friend's activation, in the store's transaction
    # get_today (plan 2026-10-02) is the dashboard's whole load (the page itself is DASHBOARD_QUERIES)
    # and the courses read again for the kept addresses, as get_grades is: it reuses Today's rules
    # rather than restate them, and pays for that here. A lighter read is its own change.
    "get_today": 69,
    # Notes written from what the student handed to Claude: the brief is one read of their classes;
    # the submit places the class, makes the item and files the note.
    "notes_brief": 9,
    "submit_handed_notes": 25,       # +1 (2026-11-14): first_work and the activation, one statement in the store's transaction; +2: what is still queued, said after the submit (2026-10-04); +1 (2026-11-04): the submit appends its work.completed event in the same transaction (EVENTS.md) — a named raise, per the speed rule
    # The shell's flashcards (slice 2): the due queue and its count; a grade and the count after it.
    # 13 (2026-10-05): +2, raised on purpose: every class's due count rides along (srs.due_by_course in its own
    # scope), because Finn read 20 of 59 due cards, saw no Econ and told the student none was due.
    # 15 and 14 (2026-10-10): +2 each, raised on purpose: "today" is the campus's (campus.tz, its own scope),
    # where it was Eastern for everyone; a Pacific student's cards fell due three hours early.
    "get_cards": 15,
    "grade_card": 14,
    # The doors (decision 2026-10-02): the named tool behind each, and nothing more.
    "studybuddy_read": 15,     # +2 (2026-10-05): it reads cards, which now carry every class's due count; +2 (2026-10-10): the campus's today
    # The Today page for the student's own Claude (plan 2026-10-02): the dashboard's load and
    # its Today body alone, drawn through the door.
    # StudyBuddy's own pages through the doors (plan 2026-10-02, every page in Claude): the home page's
    # route as the site serves it, plus the connector's short session; a grade sent as the form.
    "search": 9,          # course search (plan 2026-10-24): what every door read pays, then one select in the student scope
    # The setup page asks it every 20 s while a run is open or the agent has not called (page map
    # 2026-10-07): the setup page's own reads, without drawing it, where a meta refresh drew it all.
    "setup_stamp": 23,
    "send": 9,
    "report_bug": 11,
    # A chapter shared with the class (decision 2026-10-06), opened signed out: the one door, which counts the view.
    "shared_page": 1,     # a door write: the day's count of reports and the insert, each in the student scope (2026-10-04)
    # The Upload page (2026-09-30) replaces the paste route ("lecture": 9). Its first post reads
    # the day's classes to guess the one that ended last, which is most of its count; its
    # second is the paste route's nine plus reading the held rows, checking the same words are
    # not already under another class, and clearing the one filed.
    "upload": 27,
    "file": 17,
    # StudyBuddy Careers (spec 2026-10-08, S2): whoami is one read of the set-up; setup keeps a plan, turns Careers on
    # and says what is left; the week is the Careers page's own load, then the plan.
    # careers_week 11 (2026-10-09): +1, raised on purpose: the listings ever sent are read in full (Codex), since the
    # page's load stops at the newest 200 and an old application must still keep its repeats out of the week.
    # careers_whoami 13 (2026-10-09): +6, raised on purpose: it queues the agent's Careers work (stage_find, stage_fit,
    # stage), since the night runs only for a student with Canvas linked and a Careers-only student got nothing.
    # careers_whoami 16 (2026-10-11): +3, raised on purpose: it takes the new board postings first (board_feed.pull,
    # plan 2026-10-11 F1), for the same Careers-only student the night never reaches; with no search it stops after
    # the scope, the expiry of old board leads (which runs with Careers off too, Codex) and the search.
    # careers_whoami 17 (2026-10-19): +1, the Careers lock before board leads are written (Codex pass 7).
    "careers_whoami": 18,           # +1, raised on purpose: a weekday-morning call is kept as the sign the Careers check runs (2026-11-09)
    # The old /careers/mcp until it retires on 2026-12-22 (decision 2026-11-22; train 99 review P2: it kept no pin).
    "careers_whoami_old_route": 18,
    # careers_setup 13 (2026-10-12, step 9): +1, raised on purpose: Careers' first turn-on time is kept, inside
    # careers.switch's own transaction (14 when it had a scope of its own), for the funnel's minutes to set up.
    "careers_setup": 14,            # +1, the Careers lock first in careers.switch: it requeues or parks every item (Codex pass 8, 2026-10-19)
    # careers_week 16 (2026-10-12): +5, raised on purpose: the warm path (plan W1) reads, in a scope of its own, the
    # jobs' pairs, their messages, the questions asked, the companies with anyone known, and everyone not yet written
    # to there, once for the whole week, however many jobs (Codex, PR 204), to pair each application with a referral
    # ask and hold it up to HOLD_DAYS. 18: +2 (Codex, PR 204 pass 2): one read of a student's week at a time (a lock),
    # and which paired people are still there to write to.
    # 19 (Codex, PR 206): +1, raised on purpose: the company cap counts every send in 30 days from the database.
    # 20 (2026-10-12, step 6): +1, raised on purpose: the follow-up notes sent this week use the week's room, and quiet
    # applications are offered one (on a week with none, only the count is read).
    # 21 (step 14): +1, raised on purpose: the interviews' scheduling replies and thank-yous, first in the week, in
    # one statement.
    "careers_week": 21,
    # get_application_week (2026-10-12, step 4): the week as careers_week reads it (19) and one scope for the packs.
    # Pinned on the fixture's week, which has no fillable job; each pack adds its own reads, at most SITTING_MAX (10).
    # 22 (Codex, PR 207): +2, raised on purpose: Careers is checked, in a scope of its own, before the week is read.
    # 23 (step 11): +1, raised on purpose: the week ships dark, so the student's email is read to check for an admin.
    # 24 (step 6): +1, the week it reads counts the follow-up notes sent.
    # 25 (step 14): +1, the week it reads lists the interview emails.
    # 27 (decision 2026-11-22): +2, raised on purpose: measured on the one StudyBuddy connector, /mcp, where the school
    # path keeps the call in agent_calls (calls.record, a scope and an insert) as it always has there; the old
    # /careers/mcp logged nothing. Same work, the route students now use.
    "get_application_week": 27,
    # careers_results (2026-10-12, plan M1): the scope, the week's start, then for the week and the season each: the
    # sent jobs, their answers, the first message to each company, and the messages sent: 15.
    # 16 (Codex, PR 202 pass 2): +1, raised on purpose: the week starts on Monday on the student's campus, so its zone is read.
    # careers_results 18 (2026-10-12): +2, raised on purpose: the week and the season each count the "who do you know
    # at ...?" questions asked, a minute of the student's each (plan W1).
    # 20 (2026-10-12, step 5): +2, raised on purpose: the week and the season each read when each interview prep was
    # handed in, for offers per interview split by prep and for its reading time.
    # 22 (step 6): +2, the week and the season each read the follow-up notes sent, for their minutes and split.
    # 24 (step 7): +2, the week and the season each read the applications asked to move faster.
    # 16 (2026-10-12, step 10): -8, lowered: the week and the season are computed from one read of the data, not two.
    # 17 (step 14): +1, raised on purpose: the interview emails sent, read once with the rest, for their minutes and
    # offers per interview split by a thank-you.
    # 18 (plan 2026-10-19, T4): +1, raised on purpose: the postings marked not a fit and the partial fits, sent or
    # not, with the resume joined in, read once for the week and the season both, for the skills most often missing.
    "careers_results": 18,
    # careers_form_answer (2026-10-13, step 13): the student's answers to one job's own questions, checked against the
    # form StudyBuddy read ahead and kept on the job.
    "careers_form_answer": 8,
    # Hide a class from StudyBuddy and show it again (COAST-60, 2026-10-13): a door write that finds the class by code or name, sets
    # the student's own flag, drops its unstarted items and answers the hidden list; the read is that list alone.
    # 15 (2026-11-04): +1, raised on purpose: hiding or showing appends its courses.changed event in the
    # same scope (EVENTS.md).
    "hide_course": 15,
    "show_course": 15,
    "hidden_courses": 9,
}


def _timings(caplog) -> list[str]:
    return [m.getMessage() for m in caplog.records if m.getMessage().startswith("timing ")]


def test_every_response_carries_its_server_time_and_logs_no_student(client, caplog):
    with caplog.at_level(logging.INFO, logger="studybuddy_server.app"):
        health = client.get("/health")
        client.get("/privacy")
    assert re.fullmatch(r"app;dur=\d+\.\d", health.headers["Server-Timing"])
    # /health is polled every 30 s by Fly, so it carries the header but is not logged.
    lines = _timings(caplog)
    assert len(lines) == 1 and re.fullmatch(r"timing GET /privacy 200 \d+\.\d ms", lines[0])


def test_the_log_names_the_route_not_the_path(owner_engine, app_engine, client, caplog):
    """A path can carry a submission id; the route template cannot."""
    sub = uuid.uuid4()
    with caplog.at_level(logging.INFO, logger="studybuddy_server.app"):
        client.get(f"/chapter/{sub}")
    logged = " ".join(m.getMessage() for m in caplog.records)
    assert "/chapter/{submission_id}" in logged and str(sub) not in logged


def test_a_crash_is_still_timed_as_a_500(client, caplog, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr("studybuddy_server.legal.privacy_html", boom)
    with caplog.at_level(logging.INFO, logger="studybuddy_server.app"), pytest.raises(RuntimeError):
        client.get("/privacy")
    lines = _timings(caplog)
    assert len(lines) == 1 and re.fullmatch(r"timing GET /privacy 500 \d+\.\d ms", lines[0])


class _Monday(dt.datetime):
    """The fixture's Monday, so the count does not move with the calendar:
    after the last class of term the dashboard skips a transaction."""
    @classmethod
    def now(cls, tz=None):
        return NOW.replace(tzinfo=tz)


def _dashboard_queries(owner_engine, app_engine, client, monkeypatch) -> int:
    _seed(owner_engine, app_engine, client)
    monkeypatch.setattr(dt, "datetime", _Monday)     # home() imports datetime at call time
    queries: list[str] = []
    count = lambda *a: queries.append(a[2])     # noqa: E731  (conn, cursor, statement, ...)
    event.listen(app_engine, "before_cursor_execute", count)
    try:
        assert client.get("/").status_code == 200
    finally:
        event.remove(app_engine, "before_cursor_execute", count)
        monkeypatch.undo()
    return len(queries)


def test_the_dashboard_query_count_only_goes_down(owner_engine, app_engine, client, monkeypatch):
    ran = _dashboard_queries(owner_engine, app_engine, client, monkeypatch)
    assert ran <= DASHBOARD_QUERIES, f"the dashboard ran {ran} queries, over the ceiling of {DASHBOARD_QUERIES}"
    assert ran == DASHBOARD_QUERIES, f"the dashboard ran {ran} queries: lower DASHBOARD_QUERIES to {ran}"


def test_the_count_sees_one_more_query(owner_engine, app_engine, client, monkeypatch):
    """The ratchet is only a guard if an added query moves it."""
    from studybuddy_server import dashboard
    real = dashboard.load

    def one_more(engine, sid, *a, **k):
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return real(engine, sid, *a, **k)
    monkeypatch.setattr(dashboard, "load", one_more)
    assert _dashboard_queries(owner_engine, app_engine, client, monkeypatch) == DASHBOARD_QUERIES + 1


def _counted(app_engine, call) -> int:
    queries: list[str] = []
    count = lambda *a: queries.append(a[2])     # noqa: E731
    event.listen(app_engine, "before_cursor_execute", count)
    try:
        call()
    finally:
        event.remove(app_engine, "before_cursor_execute", count)
    return len(queries)


def test_the_hot_routes_query_counts_only_go_down(owner_engine, app_engine, client, monkeypatch):
    sid = _seed(owner_engine, app_engine, client)
    with owner_engine.begin() as c:                  # an admin, so get_application_week reads the week (step 11)
        monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", c.execute(text("SELECT email FROM students WHERE id = :s"),
                                                           {"s": sid}).scalar_one())
    _, tok = _connect(client)
    item = _stage(app_engine, sid)
    # One card due, so /review takes the branch that assembles the day, not
    # the "nothing due" page.
    with student_scope(app_engine, sid) as c:
        card = c.execute(text("INSERT INTO cards (student_id, item_id, card_hash, question, answer, due_on) "
                              "SELECT :s, id, 'perf', 'What is F?', 'ma', '2026-09-14' FROM work_items "
                              "WHERE student_id = :s AND kind = 'notes' LIMIT 1 RETURNING id"), {"s": sid}).scalar_one()
    monkeypatch.setattr(dt, "datetime", _Monday)     # routes import datetime at call time
    monkeypatch.setattr(tools, "datetime", _Monday)  # the tools bound it at import

    def member_card():
        with owner_engine.begin() as c:
            c.execute(text("WITH k AS (UPDATE member_counter SET n = n + 1 RETURNING n) UPDATE students "
                           "SET member_no = (SELECT n FROM k), referral_code = 'cperf' WHERE id = :s"), {"s": sid})
            # A number comes with the tips (0111), as claim_member_no gives them: without one, whoami would
            # count the one-time top-up a numbered student without tips gets, not an ordinary run's reads.
            c.execute(text("INSERT INTO messages (student_id, batch, body, link) "
                           "VALUES (:s, gen_random_uuid(), 'Tip', '/tips')"), {"s": sid})
        get("/member/card")

    def get(path):
        assert client.get(path).status_code == 200, path

    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))

    def upload():
        assert client.post("/upload", data={"csrf": csrf, "text": " ".join(["said"] * 200)}).status_code == 303

    def file():
        with student_scope(app_engine, sid) as c:
            held = c.execute(text("SELECT id FROM uploads WHERE state = 'pending'")).scalar_one()
        r = client.post("/upload/file", data={"csrf": csrf, f"kind-{held}": "lecture", f"course-{held}": "PHY-1021",
                                              f"day-{held}": "2026-09-14"})
        assert r.headers["location"].endswith("up=1"), "count the post that files"

    token = helper.issue(app_engine, sid, "phone")

    def send():
        r = client.post("/helper/lecture", json={"text": " ".join(["heard"] * 200), "course": "PHY-1021"},
                        headers={"Authorization": f"Bearer {token}"})
        assert r.json().get("filed") is True, "count the send that files"

    def tool(name, args=None):
        _, err = _tool(client, tok["access_token"], name, args)
        assert not err, name

    def careers_tool(name, args=None, path="/mcp"):
        r = client.post(path, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",       # one StudyBuddy connector
                                              "params": {"name": name, "arguments": args or {}}},
                        headers={"Authorization": f"Bearer {tok['access_token']}"})
        assert not r.json()["result"]["isError"], (name, r.text)
    def door(door: str, what: str, args: dict) -> int:      # on the agent path, the switch itself not counted
        agentpath.switch(app_engine, sid, True)
        return _counted(app_engine, lambda: tool(door, {"what": what, "args": args}))
    with student_scope(app_engine, sid) as c:
        note = c.execute(text("SELECT id FROM submissions WHERE kind = 'notes' LIMIT 1")).scalar_one()
    shared = shared_notes.share(app_engine, sid, note, False)
    with student_scope(app_engine, sid) as c:      # one job whose form StudyBuddy read ahead (step 13), not counted
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at, form, "
                       "posting_source, posting_url) VALUES (:s, 'perf:form', 'Analyst', 'Globex', 'board', now(), "
                       "CAST(:f AS jsonb), 'board', 'https://job-boards.greenhouse.io/globex/jobs/1')"),
                  {"s": sid, "f": '{"questions": [{"label": "Any relationships?", "kind": "student", "options": ["Yes", "No"]}]}'})
    ran = {
        "shared_page": _counted(app_engine, lambda: get(f"/n/{shared}")),
        "review": _counted(app_engine, lambda: get("/review")),
        "review_next": _counted(app_engine, lambda: get("/review?done=1")),
        "week": _counted(app_engine, lambda: get("/week/PHY-1021/2026-09-14")),
        "member_card": _counted(app_engine, lambda: member_card()),
        "whoami": _counted(app_engine, lambda: tool("whoami")),
        "list_work": _counted(app_engine, lambda: tool("list_work")),
        "get_item": _counted(app_engine, lambda: tool("get_item", {"id": item})),
        "submit_draft": _counted(app_engine, lambda: tool("submit_draft", {"id": item, "kind": "doc",
                                                                            "content": "Draft one."})),
        "get_today": _counted(app_engine, lambda: tool("get_today")),
        "notes_brief": _counted(app_engine, lambda: tool("notes_brief", {"course": "PHY-1021", "chapter": "Waves"})),
        "submit_handed_notes": _counted(app_engine, lambda: tool("submit_handed_notes", {
            "course": "PHY-1021", "chapter": "Waves",
            "notes_markdown": "## Takeaway\n\nWaves carry energy.\n\n## Core ideas\n\n### How?",
            "quiz": [{"question": f"What is fact {n} about waves?", "answer": "a"} for n in range(5)],
            "mermaid": ["flowchart TD\n  A[Source] --> B[Wave]"]})),
        "get_cards": _counted(app_engine, lambda: tool("get_cards")),
        "grade_card": _counted(app_engine, lambda: tool("grade_card", {"card_id": str(card), "grade": "good"})),
        "studybuddy_read": _counted(app_engine, lambda: tool("studybuddy_read", {"what": "cards"})),
        "upload": _counted(app_engine, lambda: upload()),
        "file": _counted(app_engine, lambda: file()),
        "send": _counted(app_engine, lambda: send()),
        "setup_stamp": _counted(app_engine, lambda: get("/stamp/setup")),
        "search": door("studybuddy_read", "search", {"q": "mass"}),
        "report_bug": door("studybuddy_write", "report_bug", {"summary": "The Today page drew no classes."}),
        "careers_whoami": _counted(app_engine, lambda: careers_tool("careers_whoami")),
        "careers_whoami_old_route": _counted(app_engine, lambda: careers_tool("careers_whoami", path="/careers/mcp")),
        "careers_setup": _counted(app_engine, lambda: careers_tool("careers_setup", {"plan": {"applications_week": 3}})),
        "careers_week": _counted(app_engine, lambda: careers_tool("careers_read", {"what": "week"})),
        "get_application_week": _counted(app_engine, lambda: careers_tool("get_application", {"week": True})),
        "careers_results": _counted(app_engine, lambda: careers_tool("careers_read", {"what": "results"})),
        "careers_form_answer": _counted(app_engine, lambda: careers_tool("careers_form_answer",
                                                                        {"lead_key": "perf:form", "answers": {"0": "No"}})),
        "hide_course": door("studybuddy_write", "hide_course", {"course": "PHY-1021"}),
        "hidden_courses": door("studybuddy_read", "hidden_courses", {}),
        "show_course": door("studybuddy_write", "show_course", {"course": "PHY-1021"}),
    }
    over = {k: (n, ROUTE_QUERIES[k]) for k, n in ran.items() if n > ROUTE_QUERIES[k]}
    assert not over, f"over the ceiling (ran, ceiling): {over}"
    assert ran == ROUTE_QUERIES, f"lower ROUTE_QUERIES to {ran}"


# /careers as the admin, on the tabs' seed: jobs sent and not, an interview, the people found and a message to each,
# a company's note. Pinned on 2026-10-24 (plan careers-this-week, P0), before the This week panel reads the week
# onto the page; the same rule as the routes above.
# 47 (2026-10-24, P2): +39, raised on purpose: This week reads the week the agent reads (careers_mcp.week_view, the
# careers_week tool's reads, its own careers.load included) and interviews per hour (results_view, careers_results'),
# with targets set on the seed so the whole week is read. One builder for both was the point (plan decision 1).
# 50 (in-house review of P2): +4 for the emails drafted (2) and the campus day (2), -1 as the page's read of the week
# takes no lock (store False).
# 51 (follow-up to that review): +1, raised on purpose: the notes on quiet applications drafted and not sent
# (careers_people.note_drafts), read in the drafted emails' scope; the week stops offering a note once drafted.
# 52 (decision 2026-11-19, companies that just raised): +1, raised on purpose: the week reads the student's funded
# companies once (_raised), for the find_people items and each message's round; founder-first ordering is a subquery.
CAREERS_PAGE_QUERIES = 52


def test_the_careers_page_query_count_only_goes_down(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_careers_tabs import _seeded
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    with owner_engine.begin() as c:              # targets set, so This week reads the whole week (P2)
        c.execute(text("UPDATE preferences SET careers_plan = '{\"applications_week\": 5, \"messages_week\": 10}'::jsonb "
                       "WHERE student_id = :s"), {"s": sid})
    ran = _counted(app_engine, lambda: boss.get("/careers").raise_for_status())
    assert ran <= CAREERS_PAGE_QUERIES, f"/careers ran {ran} queries, over the ceiling of {CAREERS_PAGE_QUERIES}"
    assert ran == CAREERS_PAGE_QUERIES, f"/careers ran {ran} queries: lower CAREERS_PAGE_QUERIES to {ran}"


# Muse's whoami takes its own branch (setup next, work_waiting, lectures), which the Claude-client count above never
# reaches. 24 with the lecture check on: its student_scope adds two statements (train 74, codex-gate pass 1 P2).
# 22 (2026-11-23): -2, the standing text's three reads became one (mcp._told).
# 21 (2026-11-23): -1, the schedule mark left whoami for report_run.
MUSE_WHOAMI_QUERIES = 21


def test_muse_whoami_query_count_only_goes_down(client, app_engine):
    from tests.server.test_muse_lecture_nudge import _set_up
    _, tok = _set_up(client, app_engine)
    _tool(client, tok, "whoami")                     # the first call's one-time writes are not an ordinary call's
    ran = _counted(app_engine, lambda: _tool(client, tok, "whoami"))
    assert ran <= MUSE_WHOAMI_QUERIES, f"Muse whoami ran {ran} queries, over the ceiling of {MUSE_WHOAMI_QUERIES}"
    assert ran == MUSE_WHOAMI_QUERIES, f"Muse whoami ran {ran} queries: lower MUSE_WHOAMI_QUERIES to {ran}"


# Muse's list_work with work waiting and no night run carries the offer (2026-11-17): the night-report read and the
# queue it counts, 4 over a plain list_work. Paid on every call until the first Muse night run reports; a Claude
# or ChatGPT list_work never is.
MUSE_LIST_WORK_QUERIES = 13


def test_muse_list_work_with_the_offer_query_count_only_goes_down(client, app_engine):
    from tests.server.test_move_to_muse import _queue
    from tests.server.test_muse_lecture_nudge import _set_up
    sid, tok = _set_up(client, app_engine)
    _queue(app_engine, sid, 2)
    _tool(client, tok, "list_work")
    ran = _counted(app_engine, lambda: _tool(client, tok, "list_work"))
    assert ran <= MUSE_LIST_WORK_QUERIES, f"Muse list_work ran {ran} queries, over the ceiling of {MUSE_LIST_WORK_QUERIES}"
    assert ran == MUSE_LIST_WORK_QUERIES, f"Muse list_work ran {ran} queries: lower MUSE_LIST_WORK_QUERIES to {ran}"
