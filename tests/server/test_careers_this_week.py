"""This week on Careers' Up next (plan 2026-10-24, careers-this-week; redrawn 2026-10-26): the messages written and
waiting are rows of Ready to send, each with one button the page already has; the week's sheet says how far along it is
against the targets, the minutes left, and what comes up next, folded. Opening the page never changes the agent's
week."""
from datetime import date

from sqlalchemy import event, text

from studybuddy_server import careers, careers_mcp, careers_people, inclaude
from studybuddy_server.db import student_scope
from tests.server.test_careers_tabs import _seeded

TODAY = date(2026, 10, 24)                       # a Saturday: the week is Monday 19 Oct to Sunday 25 Oct

WEEK = {
    # Offered only until drafted: the agent has still to write it.
    "interviews": [{"do": "reply_to_schedule", "minutes": 2, "lead_key": "li:9", "title": "SWE Intern", "company": "Clay"}],
    "week": [{"do": "apply", "minutes": 4, "lead_key": "b:imp", "title": "Impiricus Intern", "company": "Impiricus",
              "place": "Remote", "link": "https://job-boards.greenhouse.io/impiricus/jobs/1"}],
    "held": [],
    # The week leaves out a message already drafted, which holds its place: those are `notes` and `emails`.
    "messages": [
        {"do": "follow_up", "follow_up": 2, "send": 2, "minutes": 1, "ref": "p:sam", "name": "Sam Okafor",
         "company": "Ramp", "channel": "email", "email": "sam@ramp.com"},
        {"do": "follow_up_application", "minutes": 1, "ref": "p:pat", "name": "Pat Kim", "company": "Valon",
         "channel": "linkedin", "for_job": {"lead_key": "li:7", "title": "Data Intern", "link": None}},
        {"do": "write", "send": 1, "minutes": 1, "ref": "p:dana", "name": "Dana Ruiz", "company": "Palantir",
         "channel": "linkedin"},
        {"do": "ask", "minutes": 1, "company": "Impiricus", "company_key": "impiricus", "question": "Who do you know?"},
    ],
    "find_people": [{"do": "find_people", "company": "Wikimedia Foundation"}, {"do": "find_people", "company": "NBA"}],
    "minutes": 10, "target": 50, "messages_target": 100, "messages_used": 4, "short_by": 49, "waiting_on_agent": 54,
}
RESULTS = {"week": {"applications": 0, "interviews": 0}, "season": {"interviews": 0, "hours": 0, "interviews_per_hour": None}}
NOTES = [{"ref": "c:c:maya", "name": "Maya <b>Chen</b>", "company": "Google", "send": 1,
          "message": "Hi Maya, a question about the FDE role."},
         {"ref": "c:c:dan", "name": "Dan Rivera", "company": "IBM", "send": 1, "message": "Hi Dan, would you refer me?"},
         {"ref": "c:c:noa", "name": "Noa Levin", "company": "UBS", "send": 1, "message": None}]
EMAILS = [{"ref": "p:lee", "name": "Lee Park", "company": "Figma", "send": 1}]


def _week(week=WEEK, results=RESULTS, notes=NOTES, emails=EMAILS, drafted=()) -> tuple[str, int, str]:
    return careers.week_panel(week, results, notes, emails, "Finn", TODAY, "<input type=hidden name=csrf value=t>",
                              drafted=drafted)


def _panel(**kw) -> str:
    ready, _, sheet = _week(**kw)
    return ready + sheet


def _targets(owner_engine, sid):
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET careers_plan = '{\"applications_week\": 5, \"messages_week\": 10}'::jsonb "
                       "WHERE student_id = :s"), {"s": sid})


def test_the_sheet_says_the_week_its_minutes_and_how_far_along():
    _, _, sheet = _week()
    assert "<section class=cxg id=g-week aria-labelledby=g-week-h><h2 id=g-week-h>This week <span>19 to 25 Oct</span></h2>" in sheet
    assert "About 13 minutes of your time left this week." in sheet    # the week's 10, 2 to paste, 1 email
    assert "<p><b>4 of 100</b><span>messages sent</span></p>" in sheet
    assert "<p><b>0 of 50</b><span>applications sent</span></p>" in sheet
    assert "<p><b>0</b><span>interviews this week</span></p>" in sheet
    assert "49 short of your 50: only 1 job this week is worth applying to." in sheet
    assert "Finn is finding who decides at 2 companies: Wikimedia Foundation, NBA." in sheet
    assert "No interviews yet this season." in sheet


def test_the_messages_written_are_rows_to_send_each_with_one_button():
    ready, n, sheet = _week()
    assert n == 4                                                       # Maya, Dan, Noa (no text yet), and Lee's email
    order = [ready.index(x) for x in ("Maya", "Dan Rivera", "Noa Levin", "Lee Park")]
    assert order == sorted(order)
    # Only the email already drafted points at Gmail's drafts; the interview reply is not drafted yet.
    assert ready.count("href='https://mail.google.com/mail/u/0/#drafts'") == 1 and "#drafts" not in sheet
    # A LinkedIn message written: Copy, its text in the page for the copy, and I sent it. None written: ask again.
    assert "<code hidden>Hi Maya, a question about the FDE role.</code><button type=button data-copy>" in ready
    assert "action=/careers/outreach-sent" in ready and "value='c:c:maya|1'>I sent it</button>" in ready
    assert ready.count(">I sent it</button>") == 2
    assert "No text: ask Finn to write it again" in ready
    # Still to write (the interview reply, the follow-up, the note, the new message) and the question: the sheet's,
    # folded, nothing to press. The week's applications are Up next's own rows, not repeated here.
    coming = sheet.split("<details class=cwmore><summary>5 coming up</summary>")[1]
    order = [coming.index(x) for x in ("Reply to the interview invite", "Follow-up to Sam Okafor",
                                       "Note on Data Intern to Pat Kim", "Message to Dana Ruiz", "Who do you know at Impiricus?")]
    assert order == sorted(order) and coming.count("Finn writes it next") == 4
    assert "Impiricus Intern" not in ready + sheet and "Apply:" not in ready + sheet


def test_names_are_escaped():
    html = _panel()
    assert "Maya &lt;b&gt;Chen&lt;/b&gt;" in html and "<b>Chen</b>" not in html


def test_more_than_three_messages_fold_under_one_line():
    ready, _, _ = _week()
    assert "<details class=cwmore><summary>1 more message</summary>" in ready
    fold = ready.index("<details class=cwmore>")
    assert ready.index("Maya") < ready.index("Noa Levin") < fold < ready.index("Lee Park")


def test_the_season_says_its_interviews_and_hours_never_the_ratio_alone():
    html = _panel(results={**RESULTS, "season": {"interviews": 2, "hours": 3.5, "interviews_per_hour": 0.57}})
    assert "2 interviews this season, from 3.5 hours of your time." in html and "0.57" not in html
    # Under an hour, in minutes: "0.42 hours" reads as a made-up figure.
    html = _panel(results={**RESULTS, "season": {"interviews": 1, "hours": 0.42, "interviews_per_hour": 2.38}})
    assert "1 interview this season, from 25 minutes of your time." in html and "0.42" not in html
    # Interviews, but none of the student's minutes counted: the count alone.
    html = _panel(results={**RESULTS, "season": {"interviews": 1, "hours": 0, "interviews_per_hour": None}})
    assert "1 interview this season." in html and "No interviews yet" not in html


def test_no_job_ready_is_said_plainly():
    html = _panel(week={**WEEK, "week": [], "short_by": 50})
    assert "50 short of your 50: no job this week is worth applying to yet." in html


def test_one_minute_is_one_minute():
    html = _panel(week={**WEEK, "interviews": [], "week": [], "messages": [], "minutes": 1}, notes=[], emails=[])
    assert "About 1 minute of your time left this week." in html


def test_short_by_and_minutes_need_targets():
    bare = {k: v for k, v in WEEK.items() if k not in ("minutes", "target", "messages_target", "messages_used",
                                                       "short_by")}
    html = _panel(week={**bare, "week": []})
    assert "short of your" not in html and "of your time left" not in html and "class=cxweek" not in html
    assert "Tell Finn in a chat how many applications and messages you want a week" in html


def test_a_week_with_nothing_to_do_has_no_rows():
    empty = {**WEEK, "interviews": [], "week": [], "messages": [], "find_people": [], "minutes": 0, "short_by": 0}
    ready, n, sheet = _week(week=empty, notes=[], emails=[])
    assert ready == "" and n == 0 and "cwmore" not in sheet and "of your time left" not in sheet


def test_up_next_draws_the_messages_to_send_and_the_week(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    _targets(owner_engine, sid)
    page = boss.get("/careers?s=messages").text
    needs = page.split("<div id=jobs>")[1].split("<section class=cxg id=g-week ")[0]
    assert "Message Ana Lee" in needs and "Copy for LinkedIn" in needs
    assert "<a class=cxst href='/careers?s=messages' aria-current=page><b>1</b><span>Messages</span>" in page
    week = careers_mcp.week_view(app_engine, sid, store=False)
    assert f"<b>{week['messages_used']} of {week['messages_target']}</b><span>messages sent</span>" in page
    assert f" of {week['target']}</b><span>applications sent</span>" in page


def test_opening_the_page_never_changes_the_agents_week(owner_engine, app_engine, billing_engine, migrated_db):
    """The agent's read stores the pairs whose hold starts at the first read, and the follow-up notes it offered; the
    page reads without storing, so opening it starts no clock the agent has not seen (in-house review, P2)."""
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    _targets(owner_engine, sid)
    writes: list[str] = []

    def seen(conn, cursor, statement, *a):
        if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) or "advisory" in statement:
            writes.append(statement[:120])
    event.listen(app_engine, "before_cursor_execute", seen)
    try:
        assert boss.get("/careers").status_code == 200
    finally:
        event.remove(app_engine, "before_cursor_execute", seen)
    assert not [w for w in writes if "warm_pairs" in w or "app_followups" in w or "advisory" in w], writes


def test_the_page_and_the_agent_read_the_same_week(owner_engine, app_engine, billing_engine, migrated_db):
    """store False changes what is kept, never what is offered: on a week the agent already stored, both reads agree."""
    _, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    _targets(owner_engine, sid)
    careers_mcp.week_view(app_engine, sid)                           # the agent's first read stores its pairs
    assert careers_mcp.week_view(app_engine, sid, store=False) == careers_mcp.week_view(app_engine, sid)


def test_the_week_counts_the_messages_used_as_the_room_is(owner_engine, app_engine, billing_engine, migrated_db):
    _, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    _targets(owner_engine, sid)
    with student_scope(app_engine, sid) as c:
        used = careers_people.due(c, sid)[1]     # sends this week, and drafts this week holding their place
        c.execute(text("INSERT INTO broker_asks (student_id, company_key, asked_at) VALUES (:s, 'figma', now())"),
                  {"s": sid})
    assert used >= 1                             # Ana's draft, written today
    assert careers_mcp.week_view(app_engine, sid, store=False)["messages_used"] == used + 1    # and the question asked


def test_the_week_is_drawn_in_claude_too_and_not_when_careers_is_off(owner_engine, app_engine, billing_engine,
                                                                    migrated_db):
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    _targets(owner_engine, sid)
    claude = boss.get("/careers?s=messages", headers={inclaude.HEADER: inclaude.proof("csrf-secret")}).text
    # The page in Claude matches the site's (2026-10-26): the tabs, the week, the messages to send.
    assert "<nav class=ctabs aria-label=Careers>" in claude and "id=g-week" in claude and "Message Ana Lee" in claude
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET careers_on = false WHERE student_id = :s"), {"s": sid})
    assert "id=g-week" not in boss.get("/careers").text


DRAFTED = [{"lead_key": "li:2", "title": "Frontend Intern", "company": "Ramp", "name": "Sam Okafor",
            "email": "sam@ramp.com"},
           {"lead_key": "li:5", "title": "Data <i>Intern</i>", "company": "Valon", "name": "Pat Kim", "email": None}]


def test_a_drafted_note_on_a_quiet_application_waits_to_be_sent():
    """In-house review of This week: a note the agent drafted (app_followups.drafted_at, not sent) left the week while
    it still waited on the student. It is a row to send, with Gmail's drafts when it is an email, and its minute is
    counted."""
    ready, n, sheet = _week(drafted=DRAFTED)
    assert "Note on Frontend Intern to Sam Okafor" in ready and "Note on Data &lt;i&gt;Intern&lt;/i&gt; to Pat Kim" in ready
    assert ready.count("href='https://mail.google.com/mail/u/0/#drafts'") == 2      # Lee's email and Sam's note
    assert "Valon · LinkedIn, written" in ready and "Written: waiting for you to send it" in ready
    assert "About 15 minutes of your time left this week." in sheet and n == 6     # 13 and the two notes
    # First, before the LinkedIn messages to paste.
    assert ready.index("Note on Frontend Intern") < ready.index("Maya")


def test_the_page_lists_a_drafted_note_and_still_never_writes(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    _targets(owner_engine, sid)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO app_followups (student_id, lead_key, ref, drafted_at) VALUES (:s, 'li:2', 'p:sam', "
                       "now())"), {"s": sid})
    writes: list[str] = []

    def seen(conn, cursor, statement, *a):
        if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) or "advisory" in statement:
            writes.append(statement[:120])
    event.listen(app_engine, "before_cursor_execute", seen)
    try:
        page = boss.get("/careers?s=messages").text
    finally:
        event.remove(app_engine, "before_cursor_execute", seen)
    assert not [w for w in writes if "warm_pairs" in w or "app_followups" in w or "advisory" in w], writes
    panel = page.split("<div id=jobs>")[1].split("<section class=cxg id=g-week ")[0]
    assert "Note on Frontend Intern to Sam Okafor" in panel and "Open Gmail drafts" in panel
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE app_followups SET sent_at = now() WHERE student_id = :s"), {"s": sid})
    assert "Note on Frontend Intern" not in boss.get("/careers").text


def test_a_drafted_note_to_someone_stopped_or_gone_is_not_listed(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex on PR 361: a note drafted before the student stopped writing to its person, or before their page stopped
    naming them, stayed in the panel as one to send; _nudges never writes to them, and neither does the panel."""
    _, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO people (student_id, person_key, name, title, company, company_key, archetype, "
                       "source_url, email, email_basis) VALUES (:s, 'p:bo', 'Bo Kim', 'Engineer', 'Figma', 'figma', "
                       "'peer', 'https://figma.com/team', 'bo@figma.com', 'published')"), {"s": sid})
        c.execute(text("UPDATE job_leads SET sent_at = now() - interval '9 days' WHERE student_id = :s AND lead_key = 'li:3'"),
                  {"s": sid})
        c.execute(text("INSERT INTO app_followups (student_id, lead_key, ref, drafted_at) VALUES "
                       "(:s, 'li:2', 'p:sam', now()), (:s, 'li:3', 'p:bo', now())"), {"s": sid})
        assert {d["name"] for d in careers_people.note_drafts(c, sid)} == {"Sam Okafor", "Bo Kim"}
        c.execute(text("UPDATE outreach SET status = 'stopped' WHERE student_id = :s AND ref = 'p:sam'"), {"s": sid})
        c.execute(text("UPDATE people SET gone_at = now() WHERE student_id = :s AND person_key = 'p:bo'"), {"s": sid})
        assert careers_people.note_drafts(c, sid) == []


def test_notes_to_people_gone_never_crowd_out_one_still_to_send(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex on PR 361, pass 2: the cut to the first LINKEDIN_SHOWN came before the notes to people gone were dropped,
    so as many newer ones hid an older note still to send, from the rows and from the counts."""
    _, sid = _seeded(owner_engine, app_engine, billing_engine, migrated_db)
    n = careers_people.LINKEDIN_SHOWN + 1
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO app_followups (student_id, lead_key, ref, drafted_at) VALUES "
                       "(:s, 'li:2', 'p:sam', now() - interval '1 day')"), {"s": sid})
        for i in range(n):
            c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at, sent_at) "
                           "VALUES (:s, :k, 'Intern', 'Gone Co', 'alert', now(), now() - interval '9 days')"),
                      {"s": sid, "k": f"g:{i}"})
            c.execute(text("INSERT INTO people (student_id, person_key, name, title, company, company_key, archetype, "
                           "source_url, gone_at) VALUES (:s, :p, 'Gone Person', 'Engineer', 'Gone Co', 'goneco', 'peer', "
                           "'https://gone.example.com/team', now())"), {"s": sid, "p": f"p:g{i}"})
            c.execute(text("INSERT INTO app_followups (student_id, lead_key, ref, drafted_at) VALUES (:s, :k, :p, now())"),
                      {"s": sid, "k": f"g:{i}", "p": f"p:g{i}"})
        assert [d["name"] for d in careers_people.note_drafts(c, sid)] == ["Sam Okafor"]


def test_questions_wait_in_the_fold_and_applications_are_up_nexts_own():
    """On a real week the questions and the applications buried the messages (live check, 2026-10-25: 8 questions and
    17 applications in the sheet): the questions wait with what comes up, folded, and the applications are Up next's
    own rows, so the week lists none."""
    asks = [{"do": "ask", "minutes": 1, "company": c, "company_key": c.lower(), "question": "?"}
            for c in ("Impiricus", "Wikimedia Foundation", "NBA")]
    jobs = [{"do": "apply", "minutes": 4, "lead_key": f"b:{n}", "title": f"Intern {n}", "company": f"Co {n}", "place": ""}
            for n in range(5)]
    ready, _, sheet = _week(week={**WEEK, "messages": WEEK["messages"][:3] + asks, "week": jobs})
    coming = sheet.split("<details class=cwmore><summary>7 coming up</summary>")[1]
    assert all(f"Who do you know at {c}?" in coming for c in ("Impiricus", "Wikimedia Foundation", "NBA"))
    assert "Intern 0" not in ready + sheet and "4 short of" not in sheet
