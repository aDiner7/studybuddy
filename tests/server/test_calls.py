"""What the student's agent did, as StudyBuddy saw it (tasks/agent-call-log-plan.md):
one row per tools/call with the tool, whether StudyBuddy took it, and StudyBuddy's own
refusal; never an argument, never the work. An agent that ran and failed is
otherwise indistinguishable from a good night, or from silence."""
import uuid

from sqlalchemy import text

from studybuddy_server import calls
from studybuddy_server.db import student_scope
from tests.server.test_connector import _connect, _sid, _sign_in, _stage, _tool, client  # noqa: F401

SECRET = "the mitochondria is the powerhouse of the cell"


def _rows(engine, sid):
    with student_scope(engine, sid) as c:
        return c.execute(text("SELECT * FROM agent_calls ORDER BY at, id")).mappings().all()


def test_a_good_call_leaves_one_row(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client, "Claude")
    _tool(client, tok["access_token"], "whoami")
    (row,) = _rows(app_engine, _sid(client, app_engine))
    assert (row["tool"], row["ok"], row["error"], row["item_id"], row["client"]) == ("whoami", True, None, None, "Claude")


def test_a_refused_submit_keeps_coasts_reason_and_none_of_the_work(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid, kind="notes", title="BIO: ch 1")
    why, err = _tool(client, tok["access_token"], "submit_notes",
                     {"id": item, "chapter": SECRET, "notes_markdown": f"# Ch 1\n\n{SECRET}",
                      "quiz": [{"question": SECRET, "answer": "a"}] * 5, "mermaid": ["graph TD\n  A[x] --> B[y]"]})
    assert err and "Takeaway" in why
    (row,) = _rows(app_engine, sid)
    assert row["tool"] == "submit_notes" and row["ok"] is False and "Takeaway" in row["error"]
    assert str(row["item_id"]) == item
    assert SECRET not in " ".join(str(v) for v in row.values())


def test_a_tool_studybuddy_does_not_know_is_kept_without_its_name(client, app_engine):
    """The name is the agent's own words, and tool names go to the 07:00 webhook."""
    _sign_in(client)
    _, tok = _connect(client)
    why, err = _tool(client, tok["access_token"], f"jane@y.edu {SECRET}")
    assert err and SECRET in why, "the agent is still told which name it sent"
    (row,) = _rows(app_engine, _sid(client, app_engine))
    assert (row["tool"], row["ok"], row["error"]) == ("unknown", False, "unknown tool")


def test_a_dict_key_the_agent_made_up_stays_out_of_the_kept_reason(client, app_engine):
    """pydantic's error path names the key; report_run's skipped keys are the agent's words."""
    _sign_in(client)
    _, tok = _connect(client)
    why, err = _tool(client, tok["access_token"], "report_run", {"summary": "s", "skipped": {SECRET: 5}})
    assert err and SECRET in why
    (row,) = _rows(app_engine, _sid(client, app_engine))
    assert row["error"].startswith("invalid arguments: skipped: ") and SECRET not in row["error"]


def test_an_item_id_that_is_not_one_is_left_out(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    _tool(client, tok["access_token"], "get_item", {"id": "not-a-uuid"})
    (row,) = _rows(app_engine, _sid(client, app_engine))
    assert row["ok"] is False and row["item_id"] is None


def test_a_log_that_cannot_be_written_never_fails_the_call(client, app_engine, monkeypatch):
    _sign_in(client)
    _, tok = _connect(client)

    def boom(*a, **k):
        raise RuntimeError("the log is down")
    monkeypatch.setattr(calls, "_insert", boom)
    me, err = _tool(client, tok["access_token"], "whoami")
    assert not err and me["email"] == "c@y.edu"
    assert _rows(app_engine, _sid(client, app_engine)) == []


def test_a_log_that_cannot_be_written_never_says_what_it_held(app_engine, monkeypatch, caplog):
    """A failed INSERT's exception renders its parameters, and log.exception
    goes to Sentry: a refused policy sentence must not ride out on it (2026-10-05)."""
    from sqlalchemy.exc import StatementError

    def boom(engine, sid, row):
        raise StatementError("insert failed", "INSERT INTO agent_calls ...", row, ValueError("db down"))
    monkeypatch.setattr(calls, "_insert", boom)
    calls.record(app_engine, uuid.uuid4(), "whoami", {}, f"policy sentence not in the syllabus (FULL): {SECRET!r}", None)
    assert "could not record an agent call" in caplog.text and "StatementError" in caplog.text
    assert SECRET not in caplog.text
    assert all(r.exc_info is None for r in caplog.records)


def test_past_the_days_cap_the_call_runs_and_is_not_kept(client, app_engine, monkeypatch):
    _sign_in(client)
    _, tok = _connect(client)
    monkeypatch.setattr(calls, "KEPT", calls.Limiter(2, 86400))
    for _ in range(3):
        _, err = _tool(client, tok["access_token"], "whoami")
        assert not err
    assert len(_rows(app_engine, _sid(client, app_engine))) == 2


def test_rows_older_than_thirty_days_go(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    with student_scope(app_engine, sid) as c:
        for days in (31, 29):
            c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok) "
                           "VALUES (:s, now() - make_interval(days => :d), 'whoami', true)"), {"s": sid, "d": days})
    with owner_engine.begin() as c:
        assert calls.prune(c) >= 1                       # the owner prunes everyone's: other tests' rows too
    assert len(_rows(app_engine, sid)) == 1


def test_another_students_calls_are_not_visible(client, app_engine, owner_engine):
    _sign_in(client)
    _, tok = _connect(client)
    _tool(client, tok["access_token"], "whoami")
    with owner_engine.begin() as c:
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'o@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
    assert _rows(app_engine, other) == []


def test_the_owner_reads_the_refusals_grouped(client, app_engine, owner_engine, capsys):
    _sign_in(client)
    _, tok = _connect(client)
    for _ in range(3):
        _tool(client, tok["access_token"], "nope")
    calls.show(owner_engine, 1)                          # the owner sees every student: other tests' rows too
    head, *rows = capsys.readouterr().out.splitlines()
    assert head.startswith("agent calls, last 1 day(s): ") and "refused" in head
    (mine,) = [r for r in rows if "'unknown tool'" in r]   # one kind, whoever's: grouped by tool and reason
    assert int(mine.split("x,")[0]) >= 3 and "  unknown  " in mine
