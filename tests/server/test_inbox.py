"""The Inbox (decision 2026-09-29, the Inbox): a tab under Assignments that
holds what StudyBuddy says to the student and the school mail their agent
reported. StudyBuddy's messages are one-way and in-app only; the one thing a
student can do to one is mark it Done. Since 2026-09-30 (one Inbox) it is
one list, each line saying where it is from, each with Done, and the rail's
number is those lines."""
import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from studybuddy_server import dashboard, messages
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import NOW, _csrf, _only, _seed, client  # noqa: F401  (client is a fixture)


def _bodies(app_engine, sid) -> list[str]:
    return [m["body"] for m in dashboard.load(app_engine, sid, NOW).messages]


def _other(owner_engine, email: str) -> uuid.UUID:
    with owner_engine.begin() as c:
        return c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, :e) RETURNING id"),
                         {"g": uuid.uuid4().hex, "e": email}).scalar_one()


def test_a_message_to_one_student_reaches_only_them(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    email = f"one-{uuid.uuid4().hex[:8]}@y.edu"
    other = _other(owner_engine, email)
    assert messages.send(owner_engine, "Your free month ends Friday.", to=email) == 1
    assert "Your free month ends Friday." in _bodies(app_engine, other)
    assert "Your free month ends Friday." not in _bodies(app_engine, sid)
    with pytest.raises(LookupError):
        messages.send(owner_engine, "Hello", to="nobody-signed-in@y.edu")


def test_a_message_to_everyone_reaches_every_student_and_done_is_each_their_own(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    other = _other(owner_engine, f"all-{uuid.uuid4().hex[:8]}@y.edu")
    body = f"StudyBuddy now works with ChatGPT {uuid.uuid4().hex[:6]}"
    with owner_engine.begin() as c:
        living = c.execute(text("SELECT count(*) FROM students WHERE state <> 'deleted'")).scalar_one()
    assert messages.send(owner_engine, body, to="all") == living
    assert body in _bodies(app_engine, sid) and body in _bodies(app_engine, other)

    mid = next(m["id"] for m in dashboard.load(app_engine, sid, NOW).messages if m["body"] == body)
    r = client.post("/inbox/done", data={"csrf": _csrf(client), "id": str(mid)})
    assert r.status_code == 303 and r.headers["location"] == "/?tab=inbox#inboxlist"
    assert body not in _bodies(app_engine, sid) and body in _bodies(app_engine, other)
    assert client.post("/inbox/done", data={"csrf": "wrong", "id": str(mid)}).status_code == 403


def test_done_cannot_reach_another_students_message(owner_engine, app_engine, client):
    _seed(owner_engine, app_engine, client)
    email = f"theirs-{uuid.uuid4().hex[:8]}@y.edu"
    other = _other(owner_engine, email)
    messages.send(owner_engine, "Only theirs.", to=email)
    theirs = dashboard.load(app_engine, other, NOW).messages[0]["id"]
    assert client.post("/inbox/done", data={"csrf": _csrf(client), "id": str(theirs)}).status_code == 303
    assert "Only theirs." in _bodies(app_engine, other)
    # A malformed id is a no-op, not a 500.
    assert client.post("/inbox/done", data={"csrf": _csrf(client), "id": "not-a-uuid"}).status_code == 303


def test_a_message_goes_at_its_expiry(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    email = f"exp-{uuid.uuid4().hex[:8]}@y.edu"
    _other(owner_engine, email)
    messages.send(owner_engine, "Maintenance tonight.", to=email,
                  expires=datetime.now(timezone.utc) + timedelta(minutes=5))
    who = messages._student(owner_engine, email)
    assert "Maintenance tonight." in _bodies(app_engine, who)
    # At the instant and after it, gone; the row stays until the student's data goes.
    with owner_engine.begin() as c:
        c.execute(text("UPDATE messages SET expires_at = now() WHERE student_id = :s"), {"s": who})
    assert "Maintenance tonight." not in _bodies(app_engine, who)
    with pytest.raises(ValueError):
        messages.send(owner_engine, "Too late.", to=email, expires=datetime.now(timezone.utc) - timedelta(seconds=1))
    assert sid  # the seeded student is untouched by any of this
    assert "Maintenance tonight." not in _bodies(app_engine, sid)


def test_a_message_is_plain_text_between_one_and_two_thousand_characters(owner_engine, app_engine, client):
    _seed(owner_engine, app_engine, client)
    email = f"txt-{uuid.uuid4().hex[:8]}@y.edu"
    who = _other(owner_engine, email)
    for bad in ("", "   ", "x" * 2001):
        with pytest.raises(ValueError):
            messages.send(owner_engine, bad, to=email)
    messages.send(owner_engine, "<script>alert(1)</script> & more", to=email)
    page = dashboard.render(dashboard.load(app_engine, who, NOW), NOW, "inbox", "c")
    inbox = _only(page, "inbox")
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; more" in inbox and "<script>alert" not in page


def test_the_student_can_only_mark_a_message_done():
    """One-way (decision 2026-09-29): no route takes a message's text from a student.
    The admin's own route to send one (a258771, 2026-09-30) sits under /admin, which a
    student is refused (tests/server/test_admin.py); it is pinned apart, so a new
    message route anywhere still fails here until it is put on one list or the other."""
    from studybuddy_server.app import create_app
    from tests.server.test_dashboard import _settings
    from studybuddy_server.app import Deps
    app = create_app(Deps(settings=_settings("postgresql://x/y"), engine=None, verify=lambda code, uri: None))
    paths = {(m, r.path) for r in app.routes for m in getattr(r, "methods", set()) or set()
             if "inbox" in r.path or "message" in r.path}
    assert {p for p in paths if not p[1].startswith("/admin/")} == {("POST", "/inbox/done")}
    assert {p for p in paths if p[1].startswith("/admin/")} == {("POST", "/admin/message")}


def test_the_inbox_is_a_tab_under_assignments_with_one_labelled_list(owner_engine, app_engine, client, monkeypatch):
    # The seeded calendar's classes make "No notes yet" lines on some days and not others;
    # this test counts the message and the mail alone.
    monkeypatch.setattr(dashboard, "_lecture_gaps", lambda *a, **k: [])
    sid = _seed(owner_engine, app_engine, client)
    me = f"me-{uuid.uuid4().hex[:8]}@y.edu"       # every test client signs in as d@y.edu, so make this one findable
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET email = :e WHERE id = :s"), {"e": me, "s": sid})
    messages.send(owner_engine, "Welcome to the Inbox.", to=me)
    with student_scope(app_engine, sid) as c:
        c.execute(text(
            "INSERT INTO mail_reports (student_id, message_key, sender, subject, received_at, category, summary, action) "
            "VALUES (:s, 'new', 'Registrar <r@yu.edu>', 'Room change', now() - interval '3 hours', 'schedule', 'Moves.', "
            "'Add the room to my calendar.'), "
            "(:s, 'week', 'Dean <d@yu.edu>', 'Exam hall', now() - interval '6 days', 'exam', 'Hall B.', NULL), "
            "(:s, 'club', 'Clubs <c@yu.edu>', 'Meet and greet', now() - interval '1 day', 'other', 'Fri.', NULL)"),
            {"s": sid})
    page = client.get("/?tab=inbox").text
    assert "<input type=radio name=pg id=pg-inbox class=pgin checked>" in page
    # The rail: Today, Assignments, then Inbox, before the classes.
    rail = page[page.index("<nav class=rail"):page.index("</nav>")]
    assert rail.index(">Today<") < rail.index(">Assignments<") < rail.index("for=pg-inbox") < rail.index("<label class=rclsh for=clfold>Classes")
    # The count: every line, routine mail too (decision 2026-09-30, one Inbox).
    assert "<span>Inbox</span><b class=badge aria-label='4 to read'>4</b>" in rail
    inbox = _only(page, "inbox")
    # No title or count in sight (Ari, 2026-09-30): the heading is a screen reader's, the All tab says the rail's number.
    assert inbox.count("<h2>") == 1 and "<div class=shead><h2>Inbox</h2><div class=ibf" in inbox
    assert "<label for=ibf-all>All <b>4</b></label>" in inbox
    # One timeline, newest first, each line saying where it is from.
    assert inbox.index("Room change") < inbox.index("Exam hall")
    assert "<b class=src>StudyBuddy</b>" in inbox and "<b class=src>Email</b><span class=sname title='Registrar &lt;r@yu.edu&gt;'>Registrar" in inbox
    assert "Welcome to the Inbox." in inbox and "<form method=post action='/inbox/done' class=mdone>" in inbox
    # Fourteen days of mail in the Inbox; Today keeps three and links here.
    assert "<b>Room change</b>" in inbox and "<b>Exam hall</b>" in inbox
    assert "<details class=mrest data-src=email><summary>1 other email(s)" in inbox and "Meet and greet" in inbox
    assert "name=tab value=inbox" in inbox          # Done from the Inbox comes back to the Inbox
    today = _only(page, "now")
    # Today no longer carries a mail card (Ari, 2026-09-29): the mail is here alone.
    assert "<b>Room change</b>" not in today and "See all in Inbox" not in today
    r = client.post("/mail/done", data={"csrf": _csrf(client), "key": "week", "tab": "inbox"})
    assert r.headers["location"] == "/?tab=inbox#inboxlist"


def test_coasts_notices_move_from_today_to_the_inbox(owner_engine, app_engine, client):
    """Ari, 2026-09-29: the Canvas token warning, the missing syllabus and
    the reason the agent gave for an item it would not do live in the Inbox
    under From StudyBuddy, and Today is the day."""
    sid = _seed(owner_engine, app_engine, client)
    view = dashboard.load(app_engine, sid, NOW)
    view.token_expires = NOW.date() + timedelta(days=3)
    view.courses = [dict(view.courses[0], extract=None, no_syllabus=False)]
    view.items = [{"id": uuid.uuid4(), "title": "PHY-1021: Essay", "kind": "homework", "status": "needs_you", "written_at": None, "canvas_url": None,
                   "needs_you": "the policy forbids AI drafts", "sub_kind": None, "meta": {},
                   "updated_at": datetime(2026, 9, 14, 7, 0, tzinfo=timezone.utc), "created_at": None}]
    page = dashboard.render(view, NOW, "now", "c")
    today, inbox = _only(page, "now"), _only(page, "inbox")
    assert "Canvas token expires in 3 day(s)" in inbox and "Canvas token expires" not in today
    assert "has no syllabus" in inbox and "has no syllabus" not in today
    assert "the policy forbids AI drafts" in inbox and "the policy forbids AI drafts" not in today
    assert "needs you" not in today                   # Agent work left Today (2026-09-29)
    rail = page[page.index("<nav class=rail"):page.index("</nav>")]
    assert "aria-label='3 to read'>3</b>" in rail     # the token, the syllabus and the parked item: each has Done


def test_an_empty_inbox_says_so():
    view = dashboard.View(student={"state": "active", "connected": True, "agents": {"claude"}, "connector_runs_3d": 1},
                          prefs={}, courses=[], events=[], items=[], last_run={"status": "ok", "finished_at": None},
                          token_expires=None)
    page = dashboard.render(view, NOW, "inbox", "c")
    inbox = _only(page, "inbox")
    assert "All clear." in inbox and "Connect Gmail" in inbox
    rail = page[page.index("<nav class=rail"):page.index("</nav>")]
    assert "class=badge" not in rail


def test_send_on_the_command_line(owner_engine, monkeypatch, capsys):
    email = f"cli-{uuid.uuid4().hex[:8]}@y.edu"
    who = _other(owner_engine, email)
    monkeypatch.setattr(messages, "migrate_engine", lambda: owner_engine)
    assert messages.main(["send", "--to", email, "--until", "2099-01-01T09:00", "Hello from the CLI."]) == 0
    assert "sent to 1 student(s)" in capsys.readouterr().out
    with owner_engine.begin() as c:
        row = c.execute(text("SELECT body, expires_at FROM messages WHERE student_id = :s"), {"s": who}).one()
    assert row.body == "Hello from the CLI."
    assert row.expires_at == datetime(2099, 1, 1, 9, 0, tzinfo=dashboard.CAMPUS)   # a bare time is campus time
    assert messages.main(["send", "--to", "nobody-at-all@y.edu", "Hi"]) == 1
    assert messages.main(["send", "--to", email, ""]) == 2


def test_the_app_role_can_only_stamp_done(owner_engine, app_engine, two_students):
    """One-way in the database too (security review, 2026-09-29): the app may
    read its student's messages and stamp Done; writing one is refused."""
    from sqlalchemy.exc import ProgrammingError
    a, _ = two_students
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO messages (student_id, batch, body) VALUES (:s, gen_random_uuid(), 'Hi')"), {"s": a})
    for sql in ("INSERT INTO messages (student_id, batch, body) VALUES (:s, gen_random_uuid(), 'Forged')",
                "UPDATE messages SET body = 'Changed' WHERE student_id = :s",
                "DELETE FROM messages WHERE student_id = :s"):
        with pytest.raises(ProgrammingError, match="permission denied"):
            with student_scope(app_engine, a) as c:
                c.execute(text(sql), {"s": a})
    with student_scope(app_engine, a) as c:
        assert c.execute(text("UPDATE messages SET done_at = now() WHERE student_id = :s"), {"s": a}).rowcount == 1
    # Deleting the account still takes its messages with it (the cascade runs as the owner).
    with student_scope(app_engine, a) as c:
        c.execute(text("DELETE FROM students WHERE id = :s"), {"s": a})
    with owner_engine.begin() as c:
        assert c.execute(text("SELECT count(*) FROM messages WHERE student_id = :s"), {"s": a}).scalar_one() == 0


def test_an_open_tab_reloads_when_a_message_arrives_goes_or_is_done(owner_engine, app_engine, client):
    """Codex, 2026-09-29: an open dashboard polls /stamp, which moved only with
    runs and submissions, so a message sent, expired or marked Done left the
    Inbox and its count stale. The stamp now carries the visible set."""
    sid = _seed(owner_engine, app_engine, client)
    me = f"stamp-{uuid.uuid4().hex[:8]}@y.edu"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET email = :e WHERE id = :s"), {"e": me, "s": sid})
    other = f"stamp-o-{uuid.uuid4().hex[:8]}@y.edu"
    _other(owner_engine, other)
    before = dashboard.stamp(app_engine, sid)
    messages.send(owner_engine, "Someone else's.", to=other)
    assert dashboard.stamp(app_engine, sid) == before              # another student's message moves nothing
    messages.send(owner_engine, "Arrived.", to=me, expires=datetime.now(timezone.utc) + timedelta(hours=1))
    arrived = dashboard.stamp(app_engine, sid)
    assert arrived != before
    assert dashboard.stamp(app_engine, sid) == arrived            # steady while nothing changes
    with owner_engine.begin() as c:                                # it reaches its expiry
        c.execute(text("UPDATE messages SET expires_at = now() WHERE student_id = :s"), {"s": sid})
    expired = dashboard.stamp(app_engine, sid)
    assert expired != arrived and expired == before
    messages.send(owner_engine, "Read me.", to=me)
    shown = dashboard.stamp(app_engine, sid)
    mid = next(m["id"] for m in dashboard.load(app_engine, sid, NOW).messages if m["body"] == "Read me.")
    client.post("/inbox/done", data={"csrf": _csrf(client), "id": str(mid)})
    assert dashboard.stamp(app_engine, sid) != shown


def test_a_new_students_tab_reloads_when_their_last_message_goes(owner_engine, app_engine):
    """In-house review, 2026-09-29: with no run and no submission the stamp's
    time is empty, and studybuddy.js skips an empty stamp, so the last message
    going must still leave something to compare."""
    email = f"new-{uuid.uuid4().hex[:8]}@y.edu"
    sid = _other(owner_engine, email)
    empty = dashboard.stamp(app_engine, sid)
    messages.send(owner_engine, "Welcome.", to=email)
    shown = dashboard.stamp(app_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE messages SET done_at = now() WHERE student_id = :s"), {"s": sid})
    gone = dashboard.stamp(app_engine, sid)
    assert empty and shown and gone and shown != gone == empty


def test_class_announcements_are_lines_from_canvas(owner_engine, app_engine, client):
    """Canvas announcements (Ari approved 2026-09-29): the last two weeks,
    plain text only, with the class. Since 2026-09-30 (one Inbox) each is a
    line labelled Canvas with Done, and each counts until Done."""
    import json
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        cid = c.execute(text("SELECT canvas_course_id FROM enrolments e JOIN courses co ON co.id = e.course_id "
                             "WHERE e.student_id = :s"), {"s": sid}).scalar_one()
        rows = [
            (81, {"title": "Lab moved to B430", "message": "<p>Bring <b>goggles</b>.</p><script>alert(1)</script>",
                  "posted_at": "2026-09-13T14:00:00Z", "read_state": "unread", "user_name": "Prof. Brandt",
                  "html_url": "https://yu.instructure.com/courses/1/discussion_topics/81"}),
            (82, {"title": "Office hours", "message": "Thursday.", "posted_at": "2026-09-13T10:00:00Z",
                  "read_state": "read", "author": {"display_name": "Prof. Brandt"},
                  "html_url": "javascript:alert(1)"}),
            (83, {"title": "<img src=x onerror=alert(1)>", "message": "Old news.", "posted_at": "2026-09-05T10:00:00Z",
                  "read_state": "unread", "html_url": "https://yu.instructure.com/courses/1/discussion_topics/83"}),
        ]
        for aid, payload in rows:
            c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                           "VALUES (:s, 'announcements', :a, :c, :p)"), {"s": sid, "a": aid, "c": cid, "p": json.dumps(payload)})
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "inbox", "c")
    inbox = _only(page, "inbox")
    news = inbox
    assert news.count("<b class=src>Canvas</b>") == 3
    assert news.index("Lab moved to B430") < news.index("Office hours") < news.index("&lt;img src=x")   # newest first
    assert "Bring goggles." in news and "<b>goggles</b>" not in news and "<script>" not in page.split("</head>")[1]
    assert "Physics I" in news and "Prof. Brandt" in news
    assert "href='https://yu.instructure.com/courses/1/discussion_topics/81'" in news and "javascript:" not in news
    rail = page[page.index("<nav class=rail"):page.index("</nav>")]
    assert "aria-label='3 to read'>3</b>" in rail       # read or not in Canvas, each counts until Done here


def test_announcements_are_two_weeks_of_current_classes_in_plain_words(owner_engine, app_engine, client):
    """In-house review, 2026-09-29: rows from a dropped class or older than
    the two weeks the section promises stay out, and the professor's
    entities read as characters, never as code, with script text dropped."""
    import json
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        cid = c.execute(text("SELECT canvas_course_id FROM enrolments e JOIN courses co ON co.id = e.course_id "
                             "WHERE e.student_id = :s"), {"s": sid}).scalar_one()
        for aid, course, payload in (
                (91, cid, {"title": "It&#39;s here", "posted_at": "2026-09-13T14:00:00Z", "read_state": "unread",
                           "message": "<p>Don&rsquo;t forget &quot;Lab&quot; &amp;lt;script&amp;gt;</p>"
                                      "<script>alert(1)</script><style>p{color:red}</style>"}),
                (92, cid, {"title": "Ancient", "message": "x", "posted_at": "2026-08-20T10:00:00Z", "read_state": "unread"}),
                (94, cid, {"title": "No zone", "message": "y", "posted_at": "2026-09-12T10:00:00", "read_state": "read"}),
                (93, 999999991, {"title": "Dropped class", "message": "x", "posted_at": "2026-09-13T10:00:00Z",
                                 "read_state": "unread"})):
            c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                           "VALUES (:s, 'announcements', :a, :c, :p)"), {"s": sid, "a": aid, "c": course, "p": json.dumps(payload)})
    view = dashboard.load(app_engine, sid, NOW)
    # A posted_at without a zone sorts beside the Z ones instead of crashing the page.
    assert [a["title"] for a in view.announcements] == ["It&#39;s here", "No zone"]
    news = _only(dashboard.render(view, NOW, "inbox", "c"), "inbox")
    # The title is Canvas's plain text, shown as sent; the message's entities are decoded once.
    assert "<b>It&amp;#39;s here</b>" in news
    assert "Don’t forget &quot;Lab&quot; &amp;lt;script&amp;gt;" in news
    assert "alert(1)" not in news and "color:red" not in news


def _announce(app_engine, sid, aid: int, title: str, posted: str) -> None:
    import json
    with student_scope(app_engine, sid) as c:
        cid = c.execute(text("SELECT canvas_course_id FROM enrolments e JOIN courses co ON co.id = e.course_id "
                             "WHERE e.student_id = :s"), {"s": sid}).scalar_one()
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'announcements', :a, :c, :p)"),
                  {"s": sid, "a": aid, "c": cid, "p": json.dumps({"title": title, "message": "m", "posted_at": posted})})


def _badge(page: str) -> int:
    rail = page[page.index("<nav class=rail"):page.index("</nav>")]
    m = re.search(r"<b class=badge aria-label='(\d+) to read'>", rail)
    return int(m.group(1)) if m else 0


def test_done_on_an_announcement_stays_done_and_only_takes_a_known_key(owner_engine, app_engine, client):
    """One Inbox (2026-09-30): Done on a Canvas line is StudyBuddy's own, kept
    across loads; Canvas is never written to. A key of another shape is dropped."""
    sid = _seed(owner_engine, app_engine, client)
    _announce(app_engine, sid, 71, "Quiz moved", "2026-09-13T14:00:00Z")
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "inbox", "c")
    assert "Quiz moved" in _only(page, "inbox") and "name=key value='ann:71'" in page and _badge(page) == 1
    r = client.post("/inbox/done", data={"csrf": _csrf(client), "key": "ann:71"})
    assert r.status_code == 303 and r.headers["location"] == "/?tab=inbox#inboxlist"
    client.post("/inbox/done", data={"csrf": _csrf(client), "key": "ann:71"})          # twice is still once
    for bad in ("evil:1", "ann:" + "9" * 70, "ann:1 OR 1=1"):
        client.post("/inbox/done", data={"csrf": _csrf(client), "key": bad})
    assert client.post("/inbox/done", data={"csrf": "wrong", "key": "ann:72"}).status_code == 403
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT key FROM inbox_done")).scalars().all() == ["ann:71"]
    page = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "inbox", "c")
    assert "Quiz moved" not in page and _badge(page) == 0


def test_done_on_a_warning_hides_it_until_it_changes(owner_engine, app_engine, client):
    """Ari, 2026-09-30: the token warning's key is its expiry date, so the
    daily "N day(s)" never brings it back, and a new token's warning shows."""
    sid = _seed(owner_engine, app_engine, client)
    expires = NOW.date() + timedelta(days=3)
    client.post("/inbox/done", data={"csrf": _csrf(client), "key": f"token:{expires.isoformat()}"})
    view = dashboard.load(app_engine, sid, NOW)
    view.token_expires = expires
    assert "Canvas token expires" not in _only(dashboard.render(view, NOW, "inbox", "c"), "inbox")
    view.token_expires = expires + timedelta(days=1)
    later = NOW + timedelta(days=1)
    assert "Canvas token expires in 3 day(s)" in _only(dashboard.render(view, later, "inbox", "c"), "inbox")


def test_done_on_a_no_notes_line_stays_done(owner_engine, app_engine, client):
    """Ari, 2026-10-12: Done on a "No notes yet" line was dropped, the key
    being outside INBOX_KEY, so the line came back on every load. The key
    the page draws is the one Done takes, whatever the course code holds,
    and it names the day, so the next meeting's line still shows."""
    from studybuddy.calendar_sync import CalendarEvent
    sid = _seed(owner_engine, app_engine, client)
    tz = dashboard.load(app_engine, sid, NOW).tz
    codes = ["JTH-1022", "CS 101", "ART&DES-101", "CS/EE-101", "X" * 33]
    met = NOW.replace(tzinfo=None) - timedelta(days=2)

    def page(at):
        view = dashboard.load(app_engine, sid, NOW)
        events = [CalendarEvent(uid=c, summary=f"{c} — Lecture", start=at, end=at + timedelta(minutes=55)) for c in codes]
        view.lecture_gaps = dashboard._lecture_gaps(events, [], NOW, tz)
        assert len(view.lecture_gaps) == len(codes)
        return _only(dashboard.render(view, NOW, "inbox", "c"), "inbox")

    keys = re.findall(r"name=key value='(notes:[^']*)'", page(met))
    assert len(set(keys)) == len(codes) and all(len(k) <= 80 for k in keys)
    for k in keys:
        assert client.post("/inbox/done", data={"csrf": _csrf(client), "key": k}).status_code == 303
    with student_scope(app_engine, sid) as c:
        assert sorted(c.execute(text("SELECT key FROM inbox_done")).scalars().all()) == sorted(keys)
    assert "No notes yet" not in page(met)
    assert page(met + timedelta(days=1)).count("No notes yet") == len(codes)


def test_warnings_sit_on_top_and_the_count_is_the_done_buttons(owner_engine, app_engine, client):
    """Ari, 2026-09-30: StudyBuddy's warnings pinned first, then one timeline;
    the rail's number is exactly the Done buttons on the Inbox."""
    sid = _seed(owner_engine, app_engine, client)
    me = f"pin-{uuid.uuid4().hex[:8]}@y.edu"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET email = :e WHERE id = :s"), {"e": me, "s": sid})
    messages.send(owner_engine, "Fresh from StudyBuddy.", to=me)
    _announce(app_engine, sid, 61, "Old lab note", "2026-09-10T14:00:00Z")
    with student_scope(app_engine, sid) as c:
        c.execute(text(
            "INSERT INTO mail_reports (student_id, message_key, sender, subject, received_at, category, summary) "
            "VALUES (:s, 'a', 'Dean <d@yu.edu>', 'Exam hall', now() - interval '2 days', 'exam', 'Hall B.'), "
            "(:s, 'b', 'Clubs <c@yu.edu>', 'Meet and greet', now() - interval '1 day', 'other', 'Fri.')"), {"s": sid})
    view = dashboard.load(app_engine, sid, NOW)
    view.token_expires = NOW.date() + timedelta(days=2)
    page = dashboard.render(view, NOW, "inbox", "c")
    inbox = _only(page, "inbox")
    assert inbox.index("Canvas token expires") < inbox.index("Fresh from StudyBuddy.")
    assert inbox.index("Exam hall") < inbox.index("Old lab note")
    assert "<b class=src>Canvas</b>" in inbox and "<b class=src>Email</b>" in inbox and "<b class=src>From StudyBuddy</b>" in inbox
    assert _badge(page) == inbox.count(">Done</button>") == 5
    assert "<label for=ibf-all>All <b>5</b></label>" in inbox          # the All tab and the rail agree, routine mail too


def test_the_inbox_is_one_line_rows_under_days_with_a_tab_per_source(owner_engine, app_engine, client):
    """The Inbox is a dense list (Ari, 2026-09-30): All, StudyBuddy, Canvas and
    Email tabs with their counts, the lines under Today, Yesterday and
    Earlier, each with its source, a time and Done."""
    sid = _seed(owner_engine, app_engine, client)
    _announce(app_engine, sid, 51, "Reading posted", "2026-09-10T14:00:00Z")
    view = dashboard.load(app_engine, sid, NOW)
    mail = lambda k, who, subj, at, cat: {"message_key": k, "sender": who, "subject": subj, "received_at": at,  # noqa: E731
                                          "category": cat, "summary": "x", "action": None, "link": None}
    view.mail = [mail("n", "Dean <d@yu.edu>", "Hall B", NOW - timedelta(hours=1), "exam"),   # the load's window is the real clock's
                 mail("y", "Registrar <r@yu.edu>", "Room 210", NOW - timedelta(days=1), "schedule"),
                 mail("o", "Clubs <c@yu.edu>", "Meet and greet", NOW - timedelta(days=1), "other")]
    page = dashboard.render(view, NOW, "inbox", "c")
    inbox = _only(page, "inbox")
    for tab in ("<label for=ibf-all>All <b>4</b></label>", "<label for=ibf-studybuddy>StudyBuddy <b>0</b></label>",
                "<label for=ibf-canvas>Canvas <b>1</b></label>", "<label for=ibf-email>Email <b>3</b></label>"):
        assert tab in inbox
    assert "<input type=radio name=ibf id=ibf-all class=ibfin checked>" in inbox      # works without script
    assert inbox.index("<h3>Today</h3>") < inbox.index("Hall B") < inbox.index("<h3>Yesterday</h3>") < inbox.index("Room 210")
    assert inbox.index("<h3>Earlier</h3>") < inbox.index("Reading posted")
    assert "<div class='row src-canvas' data-src=canvas>" in inbox and "<div class='row src-mail' data-src=email>" in inbox
    assert _badge(page) == inbox.count(">Done</button>") == 4


def test_a_line_opens_to_its_full_text(owner_engine, app_engine, client):
    """A line on the Inbox opens (Ari, 2026-09-30: the message was cut off
    with no way to read it): the one-line row is a summary, and under it is
    the whole announcement, past the 220 characters the line keeps, or the
    whole of the agent's line about an email. Plain text, escaped."""
    import json
    sid = _seed(owner_engine, app_engine, client)
    long = "Bring goggles to the lab. " * 20 + "The <b>last</b> sentence &amp; the end."
    with student_scope(app_engine, sid) as c:
        cid = c.execute(text("SELECT canvas_course_id FROM enrolments e JOIN courses co ON co.id = e.course_id "
                             "WHERE e.student_id = :s"), {"s": sid}).scalar_one()
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'announcements', 71, :c, :p)"),
                  {"s": sid, "c": cid, "p": json.dumps({"title": "Lab rules", "message": f"<p>{long}</p>",
                                                        "posted_at": "2026-09-13T14:00:00Z"})})
    view = dashboard.load(app_engine, sid, NOW)
    said = "The midterm moved to Hall B. " * 12 + "Bring <ID> & a pencil."
    view.mail = [{"message_key": "n", "sender": "Dean <d@yu.edu>", "subject": "Midterm", "received_at": NOW - timedelta(hours=1),
                  "category": "exam", "summary": said, "action": None, "link": None}]
    inbox = _only(dashboard.render(view, NOW, "inbox", "c"), "inbox")
    assert inbox.count("<details class=what>") == 2
    news = inbox[inbox.index("Lab rules"):]
    line, full = news[:news.index("</summary>")], news[news.index("</summary>"):news.index("</details>")]
    assert "…" in line and "the end." not in line                    # the line is still the short one
    assert "The last sentence &amp; the end." in full and "<b>last</b>" not in full
    mail = inbox[inbox.index("<b>Midterm</b>"):]
    assert "Bring &lt;ID&gt; &amp; a pencil." in mail[mail.index("</summary>"):mail.index("</details>")]
    # Today's glance keeps its short row: the Inbox is where a line opens.
    assert "<details class=what>" not in _only(dashboard.render(view, NOW, "now", "c"), "now")
