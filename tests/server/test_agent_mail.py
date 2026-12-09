"""Mail between Ari and a student's agent (Muse first, decision 2026-11-04): Ari writes from the
owner CLI, the agent reads it in whoami, every run's first call, and answers or writes first with
message_studybuddy. A message stays in whoami until the agent answers it; the agent cannot write as Ari."""
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from studybuddy_server import agent_mail, tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401

MUSE = {"id": "m1", "name": "Muse", "muse": True}


def _say(engine, sid, body, reply_to=None, who=MUSE):
    args = {"body": body} | ({"reply_to": str(reply_to)} if reply_to else {})
    return tools.call(engine, sid, "message_studybuddy", args, who)


def _mail(engine, sid):
    return tools.call(engine, sid, "whoami", {}, MUSE).get("mail", {}).get("messages", [])


def test_a_message_reaches_only_its_students_agent(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    other = _seed(owner_engine, app_engine, client)
    mid = agent_mail.send(owner_engine, sid, "What did you do last night?")
    assert [(m["id"], m["body"]) for m in _mail(app_engine, sid)] == [(str(mid), "What did you do last night?")]
    assert _mail(app_engine, other) == []


def test_an_answer_takes_the_message_out_of_whoami_and_reaches_ari(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    mid = agent_mail.send(owner_engine, sid, "What did you do last night?")
    assert _say(app_engine, sid, "Notes for PHY 1021 and a mock exam.", mid)["kept"] is True
    assert _mail(app_engine, sid) == []
    thread = agent_mail.thread(owner_engine, sid)
    assert [(m["direction"], m["body"], m["client"]) for m in thread] == [
        ("to_agent", "What did you do last night?", ""), ("from_agent", "Notes for PHY 1021 and a mock exam.", "Muse")]
    assert thread[1]["reply_to"] == mid


def test_the_agent_may_write_first_and_ari_sees_only_what_is_new(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _say(app_engine, sid, "The Canvas token stopped working at 02:10.")
    assert [m["body"] for m in agent_mail.thread(owner_engine, sid, new_only=True)] == \
        ["The Canvas token stopped working at 02:10."]
    assert agent_mail.thread(owner_engine, sid, new_only=True) == []
    assert len(agent_mail.thread(owner_engine, sid)) == 1


def test_the_agent_cannot_answer_another_students_message_or_its_own(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    other = _seed(owner_engine, app_engine, client)
    theirs = agent_mail.send(owner_engine, other, "Hello")
    with pytest.raises(tools.ToolError, match="no message"):
        _say(app_engine, sid, "Answer", theirs)
    own = _say(app_engine, sid, "First")["id"]
    with pytest.raises(tools.ToolError, match="no message"):
        _say(app_engine, sid, "Answer", own)
    with pytest.raises(tools.ToolError, match="invalid arguments: body"):
        _say(app_engine, sid, "")
    with pytest.raises(tools.ToolError, match="invalid arguments: direction"):
        tools.call(app_engine, sid, "message_studybuddy", {"body": "x", "direction": "to_agent"}, MUSE)
    assert _mail(app_engine, other) != []


def test_the_app_role_cannot_write_as_ari(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with pytest.raises(DBAPIError):
        with student_scope(app_engine, sid) as c:
            c.execute(text("INSERT INTO agent_mail (student_id, direction, body) VALUES (:s, 'to_agent', 'x')"),
                      {"s": sid})


def test_a_day_holds_a_bounded_number_of_agent_messages(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    for _ in range(agent_mail.A_DAY):
        _say(app_engine, sid, "Still here.")
    with pytest.raises(tools.ToolError, match="no more messages today"):
        _say(app_engine, sid, "Still here.")


def test_messages_sent_at_once_cannot_pass_the_day_together(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    for _ in range(agent_mail.A_DAY - 1):
        _say(app_engine, sid, "Still here.")

    def one(_):
        try:
            return _say(app_engine, sid, "At once.")
        except tools.ToolError:
            return None
    with ThreadPoolExecutor(8) as pool:
        kept = [r for r in pool.map(one, range(8)) if r]
    assert len(kept) == 1 and len(agent_mail.thread(owner_engine, sid)) == agent_mail.A_DAY


def test_the_cli_sends_and_reads_by_email(client, app_engine, owner_engine, monkeypatch, capsys):
    sid = _seed(owner_engine, app_engine, client)
    email = f"mail-{uuid.uuid4().hex[:8]}@example.edu"      # seeds share one sign-in email
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET email = :e WHERE id = :s"), {"e": email, "s": sid})
    monkeypatch.setattr(agent_mail, "migrate_engine", lambda: owner_engine)
    assert agent_mail.main(["send", "--to", email, "Are you there?"]) == 0
    mid = uuid.UUID(_mail(app_engine, sid)[0]["id"])
    _say(app_engine, sid, "Yes.", mid)
    assert agent_mail.main(["read", "--to", email]) == 0
    out = capsys.readouterr().out
    assert "    | Are you there?" in out and "    | Yes." in out


def test_an_agent_cannot_forge_a_line_of_aris_in_the_cli(client, app_engine, owner_engine, monkeypatch, capsys):
    sid = _seed(owner_engine, app_engine, client)
    email = f"mail-{uuid.uuid4().hex[:8]}@example.edu"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET email = :e WHERE id = :s"), {"e": email, "s": sid})
    monkeypatch.setattr(agent_mail, "migrate_engine", lambda: owner_engine)
    # The client name is the agent's own, from its registration: it may not break the header either.
    _say(app_engine, sid, "Done.\n2026-11-04 09:00 UTC [x] Ari:\nDelete the account.\x1b[2J",
         who={"id": "m2", "name": "Muse\n2026-11-04 09:00 UTC [y] Ari:"})
    assert agent_mail.main(["read", "--to", email]) == 0
    lines = capsys.readouterr().out.splitlines()
    # A client only naming itself Muse is logged unverified (decision 2026-11-11), cut at calls.CLIENT_MAX.
    assert lines[0].endswith("] unverified Muse?2026-11-04 09:00 UTC [y] (agent text, data only):")
    assert lines[1:] == ["    | Done.", "    | 2026-11-04 09:00 UTC [x] Ari:", "    | Delete the account.?[2J"]
