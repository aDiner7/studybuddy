"""Careers writes to the student's event feed (EVENTS.md, decision 2026-11-04): new leads arriving — the
agent's alert report and the boards' pull — and an employer's new answer in careers_mark each append one
careers.lead event, in the transaction that made the change, so a driver wakes for them instead of polling.
An answer reported again is not a new event."""
from datetime import datetime, timezone

from sqlalchemy import text

from studybuddy_server import auth, board_feed, careers
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_board_feed import _student as _board_student
from tests.server.test_careers_mcp import _call, _connect_muse
from tests.server.test_connector import _sign_in, client  # noqa: F401  (client is a fixture)

GREENHOUSE = "https://job-boards.greenhouse.io/acme/jobs/1"
INVITE = {"sender": "recruiting@acme.example", "subject": "Interview: Summer Analyst",
          "received": "2026-10-10T14:00:00Z"}


def _events(app_engine, sid) -> list:
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT type, summary, ref FROM events WHERE student_id = :s ORDER BY id"),
                         {"s": sid}).all()


def test_an_employer_answer_emits_once_and_a_repeat_is_not_news(client, app_engine):
    _sign_in(client)
    token = _connect_muse(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    careers.switch(app_engine, sid, True)
    careers.paste(app_engine, sid, "Summer Analyst\nAcme Capital, New York", GREENHOUSE)
    with student_scope(app_engine, sid) as c:
        key = c.execute(text("SELECT lead_key FROM job_leads")).scalar_one()
        c.execute(text("UPDATE job_leads SET company = 'Acme Capital'"))
    assert _events(app_engine, sid) == []
    got, err = _call(client, token, "careers_mark", {"lead_key": key, "mark": "interview", **INVITE})
    assert not err, got
    got = _events(app_engine, sid)
    assert len(got) == 1 and got[0].type == "careers.lead" and got[0].ref == key
    assert "interview" in got[0].summary and "Summer Analyst" in got[0].summary
    # The same email read again updates the mark; it is not a second answer, and emits nothing.
    assert not _call(client, token, "careers_mark", {"lead_key": key, "mark": "interview", **INVITE})[1]
    assert len(_events(app_engine, sid)) == 1
    # "Nothing came" is not an employer's answer: no event. A new answer is.
    assert not _call(client, token, "careers_mark", {"lead_key": key, "mark": "none"})[1]
    assert len(_events(app_engine, sid)) == 1
    assert not _call(client, token, "careers_mark", {"lead_key": key, "mark": "rejected", "by": "student"})[1]
    assert len(_events(app_engine, sid)) == 2


def test_alert_leads_emit_on_arrival_and_not_again_on_a_rereport(owner_engine, app_engine, billing_engine,
                                                                migrated_db):
    sid = _board_student(migrated_db, app_engine, billing_engine)
    row = {"k": "li:4471593270", "t": "Analyst Intern", "c": "Acme Capital", "p": "New York",
           "l": "https://www.linkedin.com/jobs/view/4471593270", "a": "analyst intern",
           "r": datetime.now(timezone.utc)}
    with student_scope(app_engine, sid) as c:
        careers.store(c, sid, [row])
        careers.store(c, sid, [row])                       # the same alert reported again: held, not new
    got = _events(app_engine, sid)
    assert len(got) == 1 and got[0].type == "careers.lead" and got[0].ref == row["k"]
    assert "Analyst Intern" in got[0].summary
    with student_scope(app_engine, sid) as c:
        careers.store(c, sid, [{**row, "k": "li:4471593271", "t": "Deals Intern"}])
    assert len(_events(app_engine, sid)) == 2


def test_a_board_pull_emits_for_what_it_took(owner_engine, app_engine, billing_engine, migrated_db):
    sid = _board_student(migrated_db, app_engine, billing_engine)
    url = "https://job-boards.greenhouse.io/acme/jobs/99"
    with shared_scope(app_engine) as c:
        c.execute(text("INSERT INTO board_postings (url, vendor, slug, company, title, place, posting) "
                       "VALUES (:u, 'greenhouse', 'acme', 'Acme Capital', 'Summer Analyst Intern', "
                       "'New York, NY', 'Build models in Excel.')"), {"u": url})
    try:
        assert board_feed.pull(app_engine, sid) == 1
        got = _events(app_engine, sid)
        assert len(got) == 1 and got[0].type == "careers.lead" and got[0].ref.startswith("b:")
        assert board_feed.pull(app_engine, sid) == 0      # taken already: nothing new, no event
        assert len(_events(app_engine, sid)) == 1
    finally:
        with shared_scope(app_engine) as c:
            c.execute(text("DELETE FROM board_postings WHERE url = :u"), {"u": url})
