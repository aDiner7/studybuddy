"""One StudyBuddy connector (decision 2026-11-22): `/mcp` serves the school tools and StudyBuddy Careers' own, so a student
sees one StudyBuddy in their chat. `/careers/mcp` keeps working for the installs that have it, and tells the student once
to remove it, until it is retired."""
import json
import uuid

from sqlalchemy import text

from studybuddy_server import auth, careers, careers_mcp, mcp, tools
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call as _careers_call, _connect_muse
from tests.server.test_connector import _connect, _rpc, _sign_in, _tool, client  # noqa: F401


def _token(client, access: str = "full") -> str:
    _sign_in(client)
    return _connect(client, access=access)[1]["access_token"]


def test_the_studybuddy_connector_lists_every_school_and_careers_tool_once(client):
    names = [t["name"] for t in _rpc(client, _token(client), "tools/list").json()["result"]["tools"]]
    assert len(names) == len(set(names)), "a tool listed twice"
    assert {t["name"] for t in tools.describe()} <= set(names)
    assert {t["name"] for t in careers_mcp.TOOLS} <= set(names)
    assert "show_test_page" not in names            # Muse's T0 page stays on the old connector


def test_careers_tools_answer_on_the_studybuddy_connector_and_are_not_logged_as_school_calls(client, app_engine):
    token = _token(client)
    got, err = _tool(client, token, "careers_setup", {"plan": {"applications_week": 3}})
    assert not err, got
    who, err = _tool(client, token, "careers_whoami")
    assert not err and who["rules"] == careers_mcp.RULES and "move" not in who
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        logged = c.execute(text("SELECT count(*) FROM agent_calls WHERE student_id = :s AND tool LIKE 'careers%'"),
                           {"s": sid}).scalar_one()
    assert logged == 0, "a Careers call would move the school's last-called reads (Codex, 2026-11-09)"


def test_a_careers_tool_on_the_studybuddy_connector_needs_the_careers_scope(client):
    msg, err = _tool(client, _token(client, access="read"), "careers_whoami")
    assert err and msg.startswith("scope_denied: careers")


def test_the_gate_refuses_careers_tools_and_leaves_school_ones(client, monkeypatch):
    monkeypatch.setattr(careers, "GATE", True)
    token = _token(client)
    msg, err = _tool(client, token, "careers_whoami")
    assert err and msg == careers.NOT_INVITED
    _, err = _tool(client, token, "whoami")
    assert not err


def test_careers_work_on_the_studybuddy_connector_answers_with_careers_queue(client, app_engine):
    token = _token(client)
    _tool(client, token, "careers_setup", {"plan": {"applications_week": 1}})           # turns Careers on
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        ids = {k: str(c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                                     "VALUES (:s, :k, :h, :t, CAST(:b AS jsonb)) RETURNING id"),
                                {"s": sid, "k": k, "h": uuid.uuid4().hex, "t": t,
                                 "b": json.dumps({"careers": True, "format": "Write it."})}).scalar_one())
               for k, t in (("homework", "PHY: HW 1"), ("application_answers", "Answers for Acme"))}
    work, err = _tool(client, token, "list_work", {"kind": "application_answers"})
    assert not err and [w["id"] for w in work] == [ids["application_answers"]]
    _tool(client, token, "get_item", {"id": ids["application_answers"]})
    out, err = _tool(client, token, "submit_draft", {"id": ids["application_answers"], "kind": "doc",
                                                     "content": "Why Acme: I build models."})
    assert not err, out
    assert "queue" in out, "a night run on this connector still follows the school's queue"
    assert out["careers_queue"]["left"] == 0 and "report_run" not in json.dumps(out["careers_queue"])


def test_careers_whoami_on_the_studybuddy_connector_says_to_follow_careers_queue(client):
    who, _ = _tool(client, _token(client), "careers_whoami")
    assert "careers_queue" in who["queue_rule"]


def test_whoami_points_a_careers_student_at_careers_whoami():
    assert "careers_whoami" in mcp.instructions(True)
    assert "careers_whoami" not in mcp.instructions(False)


def test_the_weekday_check_names_the_one_connector():
    assert "StudyBuddy Careers connector" not in careers_mcp.CAREERS_TASK
    assert "the StudyBuddy connector" in careers_mcp.CAREERS_TASK


def test_the_fixed_muse_client_is_served_on_the_studybuddy_connector(client):
    _sign_in(client)
    token = _connect_muse(client)
    r = _rpc(client, token, "tools/list")
    assert r.status_code == 200 and "careers_whoami" in {t["name"] for t in r.json()["result"]["tools"]}


def test_the_old_careers_connector_asks_the_student_to_remove_it_once(client):
    _sign_in(client)
    token = _connect_muse(client)
    who, err = _careers_call(client, token, "careers_whoami")
    assert not err and "StudyBuddy Careers" in who["move"] and careers_mcp.CAREERS_TASK in who["move"]
    names = [t["name"] for t in client.post("/careers/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                            headers={"Authorization": f"Bearer {token}"}).json()["result"]["tools"]]
    assert "careers_whoami" in names                # still works until it is retired


def test_only_whoami_says_to_call_it_first_on_the_one_connector():
    (desc,) = [t["description"] for t in careers_mcp.TOOLS if t["name"] == "careers_whoami"]
    assert not desc.startswith("Call it first") and "before any other Careers tool" in desc


def test_careers_queue_counts_every_careers_item_whatever_the_school_batch_holds(client, app_engine):
    """Codex pass 1 P1: careers_queue was counted inside the school call, through the chat path's first batch, which
    holds school work only, so a second Careers item read as nothing left."""
    from tests.server.test_connector import _stage
    from tests.server.test_muse_first_batch import TAUGHT, _student
    sid, tok = _student(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO preferences (student_id, careers_on) VALUES (:s, true) "
                       "ON CONFLICT (student_id) DO UPDATE SET careers_on = true"), {"s": sid})
    _stage(app_engine, sid, kind="notes", title="chapter 1 day ago", brief=TAUGHT(-1))
    first, second = (_stage(app_engine, sid, kind="application_answers", title=t, brief={"careers": True})
                     for t in ("Answers for Acme", "Answers for Globex"))
    _tool(client, tok, "get_item", {"id": first})
    out, err = _tool(client, tok, "submit_draft", {"id": first, "kind": "doc", "content": "Why Acme: I build models."})
    assert not err, out
    assert out["careers_queue"]["left"] == 1 and out["careers_queue"]["next"]["id"] == second


def test_careers_whoami_on_the_studybuddy_connector_keeps_a_failed_staging(client, monkeypatch):
    """Codex pass 1 P2: a staging step that failed read as nothing left to write."""
    monkeypatch.setattr(careers_mcp, "_stage", lambda e, s: False)
    monkeypatch.setattr(careers_mcp, "_missing", lambda st: [])
    who, err = _tool(client, _token(client), "careers_whoami")
    assert not err and who["careers_queue"]["left"] is None


def test_the_gate_refuses_a_careers_list_work_on_the_studybuddy_connector(client, app_engine, monkeypatch):
    """Codex pass 2 P1: list_work with a Careers kind opened Careers' queue to an account without access."""
    token = _token(client)
    _tool(client, token, "careers_setup", {"plan": {"applications_week": 1}})           # turns Careers on
    monkeypatch.setattr(careers, "GATE", True)
    msg, err = _tool(client, token, "list_work", {"kind": "application_answers"})
    assert err and msg == careers.NOT_INVITED
    _, err = _tool(client, token, "list_work", {"kind": "homework"})
    assert not err


def test_every_careers_answer_on_the_studybuddy_connector_continues_with_careers_queue(client, app_engine):
    """Codex pass 2 P2: Careers' own answers kept `queue`, the key queue_rule says not to follow, and the shared
    submit_job_fit gave no continuation at all."""
    from tests.server.test_careers import PROFILE
    from tests.server.test_careers_pack import FIT, POSTING
    from tests.server.test_careers_resume import RESUME
    token = _token(client)
    got, _ = _tool(client, token, "careers_setup", {"resume_text": RESUME, "search": PROFILE,
                                                    "plan": {"applications_week": 2, "messages_week": 0}})
    res, _ = _tool(client, token, "careers_read", {"what": "resume"})
    pick = [line for line in res["claims"] if "14 portfolio" in line or "June 2026" in line or "May 2028" in line]
    got, err = _tool(client, token, "careers_setup", {"confirm": {"digest": res["digest"], "lines": pick}})
    assert not err and "queue" not in got and "careers_queue" in got, got
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    careers.paste(app_engine, sid, POSTING, "https://boards.greenhouse.io/acme/jobs/1")
    leads, _ = _tool(client, token, "careers_read", {"what": "leads"})
    (lead,) = leads["leads"]
    got, err = _tool(client, token, "careers_sort", {"answers": [{"key": lead["key"], "role": "internship",
                     "role_confidence": 0.95, "in_field": 0.95, "place_ok": 0.95}]})
    assert not err and "queue" not in got and got["careers_queue"]["next"]["kind"] == "job_fit", got
    got, err = _tool(client, token, "submit_job_fit", {"id": got["careers_queue"]["next"]["id"], **FIT})
    assert not err and got["careers_queue"]["left"] == 2, got


def test_chatgpt_lists_careers_work_whatever_school_work_comes_first(client, app_engine):
    """Codex pass 2 P2: ChatGPT's share of three was taken by school items before the Careers kind was applied."""
    from tests.server.test_connector import CHATGPT, _stage
    _sign_in(client)
    token = _connect(client, "ChatGPT", CHATGPT)[1]["access_token"]
    _tool(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    for n in range(3):
        _stage(app_engine, sid, kind="homework", title=f"PHY: HW {n}")
    want = _stage(app_engine, sid, kind="application_answers", title="Answers for Acme", brief={"careers": True})
    work, err = _tool(client, token, "list_work", {"kind": "application_answers"})
    assert not err and [w["id"] for w in work] == [want]


def test_list_work_takes_every_careers_kind(client):
    """Codex pass 2 P2: find_posting is a Careers kind the shared list_work refused."""
    token = _token(client)
    _tool(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    for kind in careers_mcp.KINDS:
        got, err = _tool(client, token, "list_work", {"kind": kind})
        assert not err, (kind, got)


def test_whoami_tells_every_client_where_careers_starts(client):
    """Codex pass 2 P2: only Muse's whoami carried instructions, so Claude and ChatGPT, initialized before Careers was
    on, never heard of careers_whoami."""
    token = _token(client)
    who, _ = _tool(client, token, "whoami")
    assert "next" not in who["careers"]
    _tool(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    who, _ = _tool(client, token, "whoami")
    assert who["careers"]["on"] and who["careers"]["next"] == mcp.CAREERS_DOOR


def test_the_gate_refuses_every_careers_kind_on_list_work(client, monkeypatch):
    """Codex pass 3 P1: the resume kinds, taken on the Careers page, are Careers work for the gate too."""
    token = _token(client)
    _tool(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    monkeypatch.setattr(careers, "GATE", True)
    for kind in ("resume_rewrite", "resume_critique"):
        msg, err = _tool(client, token, "list_work", {"kind": kind})
        assert err and msg == careers.NOT_INVITED, kind


def test_careers_kinds_are_split_once_between_the_connector_and_the_page():
    """Codex pass 3 P2: which Careers kinds the connector hands out, and which the page takes, said in one place."""
    assert not set(careers_mcp.KINDS) & set(careers_mcp.PAGE_KINDS)
    assert set(careers_mcp.KINDS) | set(careers_mcp.PAGE_KINDS) == set(careers.KINDS)


def test_chatgpt_careers_share_counts_claims_of_every_kind(client, app_engine):
    """Codex pass 3 P2: filtering before the share forgot three live claims of another kind, so list_work offered
    work get_item would refuse."""
    from tests.server.test_connector import CHATGPT, _stage
    _sign_in(client)
    token = _connect(client, "ChatGPT", CHATGPT)[1]["access_token"]
    _tool(client, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    held = [_stage(app_engine, sid, kind="job_fit", title=f"Fit {n}", brief={"careers": True}) for n in range(3)]
    _stage(app_engine, sid, kind="application_answers", title="Answers for Acme", brief={"careers": True})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'claimed', claimed_until = now() + interval '1 hour' "
                       "WHERE id = ANY(CAST(:i AS uuid[]))"), {"i": held})
    work, err = _tool(client, token, "list_work", {"kind": "application_answers"})
    assert not err and work == []


def test_a_careers_only_account_is_free_indefinitely_on_the_studybuddy_connector(app_engine, billing_engine, migrated_db):
    """Train 99 review P1: /careers/mcp never started the school's free week, and on /mcp a Careers-only student (no
    Canvas) started it with their first call and was locked out on day 8. Ari, 2026-11-22: "its free indefinetly".
    With billing on, an account with no Canvas opens no week and is never refused for one."""
    from datetime import date
    from studybuddy_server import billing
    from tests.server.test_studybuddy_is_paid import _client
    from tests.server.test_connector import _stage
    paid = _client(app_engine, billing_engine, migrated_db, link=True)
    token = _token(paid)
    # A student moving from /careers/mcp: Careers already on, no Canvas, and whoami first as the instructions say.
    _tool(paid, token, "careers_setup", {"plan": {"applications_week": 1}})
    _, err = _tool(paid, token, "whoami")
    assert not err
    sid = auth.resolve(app_engine, paid.cookies.get(auth.COOKIE))
    item = _stage(app_engine, sid, kind="application_answers", title="Answers for Acme", brief={"careers": True})
    work, err = _tool(paid, token, "list_work", {"kind": "application_answers"})
    assert not err and [w["id"] for w in work] == [item], work
    got, err = _tool(paid, token, "get_item", {"id": item})
    assert not err, got
    out, err = _tool(paid, token, "submit_draft", {"id": item, "kind": "doc", "content": "Why Acme: I build models."})
    assert not err and out["careers_queue"]["left"] == 0, out
    assert billing.open_week(billing_engine, sid, date.today()) is True, "the free week had already been opened"


def test_the_move_note_has_the_student_add_studybuddy_before_removing_careers(client):
    """Train 99 review P2: a Careers-only student has no StudyBuddy connector, so removing StudyBuddy Careers first left them
    with none."""
    _sign_in(client)
    who, _ = _careers_call(client, _connect_muse(client), "careers_whoami")
    assert "http://testserver/mcp" in who["move"] and who["move"].index("add") < who["move"].index("remove")


def test_chatgpt_sees_careers_tools_as_studybuddy_writes_not_destructive_or_open_world(client):
    """Train 99 review P2: with no hints ChatGPT treats a tool as destructive and open-world, which is what its safety
    checks blocked in scheduled runs (2026-10-22)."""
    from tests.server.test_connector import CHATGPT
    _sign_in(client)
    token = _connect(client, "ChatGPT", CHATGPT)[1]["access_token"]
    listed = {t["name"]: t["annotations"] for t in _rpc(client, token, "tools/list").json()["result"]["tools"]}
    for name in careers_mcp.OWN:
        forget = name.startswith("careers_forget")
        assert listed[name]["destructiveHint"] is forget and listed[name]["openWorldHint"] is False, name


def test_a_careers_only_account_drafts_only_careers_work_for_free(app_engine, billing_engine, migrated_db):
    """Security review of 8131d12: the exemption made a Careers-only account active for every drafting call, so school
    work (a notes item, an unfiltered list_work) went past the paywall too. Only Careers work is free indefinitely."""
    from tests.server.test_studybuddy_is_paid import _client
    from tests.server.test_connector import _stage
    paid = _client(app_engine, billing_engine, migrated_db, link=True)
    token = _token(paid)
    _tool(paid, token, "careers_setup", {"plan": {"applications_week": 1}})
    sid = auth.resolve(app_engine, paid.cookies.get(auth.COOKIE))
    notes = _stage(app_engine, sid, kind="notes", title="chapter 1")
    answers = _stage(app_engine, sid, kind="application_answers", title="Answers for Acme", brief={"careers": True})
    for name, args in (("get_item", {"id": notes}), ("list_work", {"kind": "notes"})):
        msg, err = _tool(paid, token, name, args)
        # Told the way in, Canvas, not a week that never opens for them (train 99 review pass 2).
        assert err and "Canvas" in msg and "first call" not in msg, (name, msg)
    # The whole queue, asked for with no kind (test_careers_pack), is its Careers part, read through the Careers door
    # so the school's first batch, which never holds Careers work, cannot empty it (train 99 review pass 2).
    for args in ({}, {"kind": "application_answers"}):
        work, err = _tool(paid, token, "list_work", args)
        assert not err and [w["id"] for w in work] == [answers], (args, work)


def test_a_careers_only_account_that_turns_careers_off_still_opens_no_week(app_engine, billing_engine, migrated_db):
    """Train 99 review pass 2 P1: the exemption read the Careers switch, so a Careers-only student who switched it off
    for exams opened the week at their next whoami and was locked out on day 8. Having had Careers is what counts."""
    from datetime import date
    from studybuddy_server import billing
    from tests.server.test_studybuddy_is_paid import _client
    paid = _client(app_engine, billing_engine, migrated_db, link=True)
    token = _token(paid)
    _tool(paid, token, "careers_setup", {"plan": {"applications_week": 1}})
    got, err = _tool(paid, token, "studybuddy_write", {"what": "careers", "args": {"on": False}})
    assert not err, got
    _, err = _tool(paid, token, "whoami")
    assert not err
    sid = auth.resolve(app_engine, paid.cookies.get(auth.COOKIE))
    assert billing.open_week(billing_engine, sid, date.today()) is True, "the free week had already been opened"
