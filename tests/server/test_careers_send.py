"""StudyBuddy sends what the student approved (decision 2026-10-17): the student reads a filled application in Careers
or in the chat and says yes; the yes is kept with a fingerprint of the answers they saw, so any change voids it; the
agent presses Submit only on a job whose approval stands, reports what the employer's page said, and a confirmed send
marks the job sent. Admin only, as the week's sitting is."""
import re

import pytest
from sqlalchemy import text

from studybuddy_server import answers, careers, inclaude, tools
from studybuddy_server.db import student_scope
from tests.server.test_careers_answers import GOOD as ANSWERS
from tests.server.test_careers_fill import _job
from tests.server.test_connector import _csrf, _tool

pytestmark = pytest.mark.usefixtures("old_path")       # the pack's own set-up is the old path's (test_careers_fill)


def _email(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT email FROM students WHERE id = :s"), {"s": sid}).scalar_one()


def _filled(monkeypatch, migrated_db, app_engine, billing_engine):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name", "Email"], "resume_attached": True})[1]
    return boss, sid, tok, key


def _seen(boss, tok, key):
    """The fingerprint of the answers the student is shown, as the pack hands it."""
    got, err = _tool(boss, tok, "get_application", {"lead": key})
    assert not err, got
    return got["fingerprint"]


def _approve(app_engine, sid, key, seen):
    """The student's own press of Approve and send on the site."""
    with student_scope(app_engine, sid) as c:
        return answers.approve(c, sid, [(key, seen)], "page")


def _request(app_engine, sid, key, seen):
    """The agent's word in the chat that the student said yes."""
    return tools.call(app_engine, sid, "studybuddy_write", {"what": "approve_send", "args": {"leads": [{"lead": key, "seen": seen}]}})


def _row(app_engine, sid, key):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT approval, fill, sent_at FROM job_leads WHERE lead_key = :k"), {"k": key}).one()


def test_a_yes_in_the_chat_is_kept_with_the_answers_and_a_change_voids_it(monkeypatch, owner_engine, app_engine,
                                                                          billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "none" and "send" not in got and "never press Submit" in got["rules"]
    # Approved before the fill (decision 2026-10-26, Apply to all ticked): the yes is to these answers, and the agent
    # is handed the send rules to fill and send in one run.
    out = _approve(app_engine, sid, key, got["fingerprint"])
    assert out["approved"] == [key]
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "approved" and got["send"] == answers.SEND_RULES and not got["filled"]
    listed, _ = _tool(boss, tok, "get_application", {})                    # the batch the agent sends: marked
    assert listed["ready"] == [{"lead": key, "title": listed["ready"][0]["title"], "company": listed["ready"][0]["company"],
                                "approved": True}]
    # The yes is to where it goes too (decision 2026-10-26): a new application address voids it.
    with student_scope(app_engine, sid) as c:
        url = c.execute(text("SELECT posting_url FROM job_leads WHERE lead_key = :k"), {"k": key}).scalar_one()
        c.execute(text("UPDATE job_leads SET posting_url = 'https://jobs.elsewhere.example/1' WHERE lead_key = :k"), {"k": key})
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "changed" and "send" not in got
    # The list says approved only while the yes stands (train 2 review): a void yes is not a job to send.
    listed, _ = _tool(boss, tok, "get_application", {})
    assert [r["lead"] for r in listed["ready"]] == [key] and "approved" not in listed["ready"][0]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET approval = NULL, posting_url = :u WHERE lead_key = :k"), {"k": key, "u": url})
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "resume_attached": True})[1]
    # A yes the agent says it heard in the chat is a request: it sends nothing (security review, 2026-10-17).
    assert _request(app_engine, sid, key, _seen(boss, tok, key))["approved"] == [key]
    assert _row(app_engine, sid, key).approval["requested"]
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "requested" and "send" not in got
    # The student's press on the site approves it.
    assert _approve(app_engine, sid, key, _seen(boss, tok, key))["approved"] == [key]
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "approved" and "Press Submit once" in got["send"]
    assert _row(app_engine, sid, key).approval["via"] == "page"
    # The student changes a standard answer: the yes was to the old ones.
    assert boss.post("/careers/answers", data={"csrf": _csrf(boss), **{**ANSWERS, "salary": "40/hour"}}).status_code == 303
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "changed" and "send" not in got


def test_sending_is_off_for_everyone_but_an_admin(monkeypatch, owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", "someone.else@y.edu")
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"]})[1]
    out, err = _tool(boss, tok, "studybuddy_write", {"what": "approve_send",
                                                "args": {"leads": [{"lead": key, "seen": "0" * 64}]}})
    assert err and "not on for this account" in out
    assert _row(app_engine, sid, key).approval is None


def test_a_confirmed_send_on_an_approval_marks_the_job_sent(monkeypatch, owner_engine, app_engine, billing_engine,
                                                            migrated_db):
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    _approve(app_engine, sid, key, _seen(boss, tok, key))
    said = {"lead": key, "filled": ["Name", "Email"], "resume_attached": True, "pressed_submit": True,
            "confirmed": True}
    assert not _tool(boss, tok, "report_fill", said)[1]
    row = _row(app_engine, sid, key)
    assert row.sent_at is not None and row.fill["approved_at"] == row.approval["at"] and row.fill["confirmed"]
    page = boss.get("/careers/tracker").text                  # sent: Tracker's
    assert "pressed Submit after you approved it; the page said it was received." in page and "told not to" not in page
    # A sent job is no longer in the week's fill, and cannot be approved again.
    assert key in _approve(app_engine, sid, key, "0" * 64)["refused"]


def test_a_press_nobody_approved_is_still_warned_and_not_marked_sent(monkeypatch, owner_engine, app_engine,
                                                                     billing_engine, migrated_db):
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "pressed_submit": True,
                                                "confirmed": True})[1]
    row = _row(app_engine, sid, key)
    assert row.sent_at is None and "approved_at" not in row.fill
    assert "told not to" in boss.get("/careers?s=apply").text


def test_a_report_says_confirmed_only_after_submit_and_never_what_was_typed(monkeypatch, owner_engine, app_engine,
                                                                            billing_engine, migrated_db):
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    out, err = _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "confirmed": True})
    assert err and "only after Submit" in out
    # What the form flagged is said by the field's name, never in the employer's words, which can quote an answer.
    out, err = _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "pressed_submit": True,
                                                "form_said": "Invalid salary: 40/hour"})
    assert err
    out, err = _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "pressed_submit": True,
                                                "form_flagged": [_email(app_engine, sid)]})
    assert err and "carries something the student typed" in out
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "pressed_submit": True,
                                                "form_flagged": ["Salary"]})[1]
    assert _row(app_engine, sid, key).fill["form_flagged"] == ["Salary"]


def test_the_outbox_address_opens_careers(monkeypatch, owner_engine, app_engine, billing_engine, migrated_db):
    """Decision 2026-10-19, step S3: the Outbox's old address is Careers, opened on the job it named, with what an
    approval said kept. Careers draws the answers and the approve itself (test_careers_carries_the_outbox)."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    for asked, went in (("/careers/outbox", "/careers?s=apply"),
                        (f"/careers/outbox?job={key}", f"/careers?s=apply#{careers.anchor(key)}"),
                        ("/careers/outbox?approved=Acme", "/careers?s=apply&approved=Acme"),
                        ("/careers/outbox?refused=changed", "/careers?s=apply&refused=changed")):
        r = boss.get(asked, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == went, asked
    assert "Approve and send" in boss.get(f"/careers/outbox?job={key}", follow_redirects=True).text


def test_a_yes_binds_to_the_answers_the_student_read(monkeypatch, owner_engine, app_engine, billing_engine,
                                                     migrated_db):
    """Codex, 2026-10-17: read at 40/hour, changed to 90/hour, approved: the yes was not to 90/hour."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    read = _seen(boss, tok, key)
    assert boss.post("/careers/answers", data={"csrf": _csrf(boss), **{**ANSWERS, "salary": "90/hour"}}).status_code == 303
    out = _approve(app_engine, sid, key, read)
    assert out["approved"] == [] and "changed since" in out["refused"][key]
    r = boss.post("/careers/approve", data={"csrf": _csrf(boss), "key": f"{key}@{read}"}, follow_redirects=False)
    assert "approved=" not in r.headers["location"]
    assert _row(app_engine, sid, key).approval is None


def test_an_old_yes_does_not_cover_a_press_after_the_answers_changed(monkeypatch, owner_engine, app_engine,
                                                                     billing_engine, migrated_db):
    """Codex, 2026-10-17: approve, a press that did not go, change an answer, press again: not approved, not sent."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    _approve(app_engine, sid, key, _seen(boss, tok, key))
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "pressed_submit": True,
                                                "form_flagged": ["Email"]})[1]
    assert _row(app_engine, sid, key).fill["approved_at"]
    assert boss.post("/careers/answers", data={"csrf": _csrf(boss), **{**ANSWERS, "salary": "90/hour"}}).status_code == 303
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "pressed_submit": True,
                                                "confirmed": True})[1]
    row = _row(app_engine, sid, key)
    assert row.sent_at is None and "approved_at" not in row.fill
    assert "told not to" in boss.get("/careers?s=apply").text


def test_the_sitting_asks_for_the_yes_before_it_sends():
    assert "press Submit while" not in answers.SITTING_RULES and "nothing is sent until" in answers.SITTING_RULES
    assert "approve_send" in answers.ASK_TO_SEND and "Only a plain yes" in answers.ASK_TO_SEND and "which you never open or press" in answers.ASK_TO_SEND
    assert "unless `approval` is" in answers.RULES and "retype any box that shows text" in answers.SEND_RULES


def test_reopening_a_sent_job_voids_its_approval(monkeypatch, owner_engine, app_engine, billing_engine, migrated_db):
    """Codex, 2026-10-17: unmarking a sent job brought back the yes it was sent on."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    _approve(app_engine, sid, key, _seen(boss, tok, key))
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "pressed_submit": True,
                                                "confirmed": True})[1]
    assert boss.post("/careers/sent", data={"csrf": _csrf(boss), "key": key, "sent": ""}).status_code == 303
    row = _row(app_engine, sid, key)
    assert row.sent_at is None and row.approval is None
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "none" and "send" not in got


def test_a_repeated_success_report_keeps_the_send_on_record(monkeypatch, owner_engine, app_engine, billing_engine,
                                                            migrated_db):
    """Codex, 2026-10-17: the same report sent twice (a lost reply) wiped the approval the send stood on."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    _approve(app_engine, sid, key, _seen(boss, tok, key))
    said = {"lead": key, "filled": ["Name"], "pressed_submit": True, "confirmed": True}
    assert not _tool(boss, tok, "report_fill", said)[1]
    before = _row(app_engine, sid, key)
    out, err = _tool(boss, tok, "report_fill", {**said, "fingerprint": "0" * 64, "values": [{"q": 0, "kind": "unreadable"}]})
    assert not err
    after = _row(app_engine, sid, key)
    assert after.fill == before.fill and after.sent_at == before.sent_at
    # The replay is answered with the check on record, not a new one the record never shows (Codex, 2026-11-03).
    assert out["check"]["state"] == after.fill["check"]["state"]
    assert "after you approved it; the page said it was received." in boss.get("/careers/tracker").text


def test_careers_claims_only_what_the_report_backs(monkeypatch, owner_engine, app_engine, billing_engine,
                                                   migrated_db):
    """Codex, 2026-10-17: a job marked sent by hand was said to be approved and confirmed."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    assert boss.post("/careers/sent", data={"csrf": _csrf(boss), "key": key, "sent": "1"}).status_code == 303
    pane = boss.get("/careers/tracker").text.split(f" id={careers.anchor(key)}>")[1].split("</details></div>")[0]
    assert "Sent " in pane and "after you approved it" not in pane and "said it was received" not in pane


def test_only_the_same_success_again_is_skipped(monkeypatch, owner_engine, app_engine, billing_engine, migrated_db):
    """Codex, 2026-10-17: sent, reopened, marked sent by hand, then a failed press: the press must be kept."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    _approve(app_engine, sid, key, _seen(boss, tok, key))
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "pressed_submit": True,
                                                "confirmed": True})[1]
    assert boss.post("/careers/sent", data={"csrf": _csrf(boss), "key": key, "sent": ""}).status_code == 303
    assert boss.post("/careers/sent", data={"csrf": _csrf(boss), "key": key, "sent": "1"}).status_code == 303
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name"], "pressed_submit": True,
                                                "form_flagged": ["Email"]})[1]
    fill = _row(app_engine, sid, key).fill
    assert fill["form_flagged"] == ["Email"] and not fill.get("confirmed") and "approved_at" not in fill
    assert "told not to" in boss.get("/careers/tracker").text


def test_a_report_with_no_press_keeps_the_last_press_and_what_came_of_it(monkeypatch, owner_engine, app_engine,
                                                                          billing_engine, migrated_db):
    """Codex, 2026-10-17: a send, a report with no press, then the send reported again warned of an approved send."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    _approve(app_engine, sid, key, _seen(boss, tok, key))
    sent = {"lead": key, "filled": ["Name"], "pressed_submit": True, "confirmed": True}
    assert not _tool(boss, tok, "report_fill", sent)[1]
    assert not _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Name", "Email"]})[1]
    fill = _row(app_engine, sid, key).fill
    assert fill["pressed_submit"] and fill["confirmed"] and fill["approved_at"]
    assert not _tool(boss, tok, "report_fill", sent)[1]
    fill = _row(app_engine, sid, key).fill
    assert fill["confirmed"] and fill["approved_at"]
    page = boss.get("/careers/tracker").text
    assert "told not to" not in page and "the page said it was received." in page


def test_only_a_press_on_coasts_site_approves(monkeypatch, owner_engine, app_engine, billing_engine, migrated_db):
    """Security review, 2026-10-17: the agent drives the page in Claude and the chat, so neither may approve."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    seen = _seen(boss, tok, key)
    claude = {inclaude.HEADER: inclaude.proof("csrf-secret")}
    r = boss.post("/careers/approve", data={"csrf": _csrf(boss), "key": f"{key}@{seen}"}, headers=claude,
                  follow_redirects=False)
    assert r.status_code == 403 and _row(app_engine, sid, key).approval is None
    # In Claude Careers is read-only and links to the site.
    html = boss.get("/careers?s=apply", headers=claude).text
    assert "Approve on StudyBuddy" in html and f"value='{key}@" not in html and "action=/careers/approve" not in html
    # A request from the chat leaves it unapproved; the site's Send approves.
    _request(app_engine, sid, key, seen)
    assert "You said yes in the chat" in boss.get("/careers?s=apply").text
    r = boss.post("/careers/approve", data={"csrf": _csrf(boss), "key": f"{key}@{seen}"}, follow_redirects=False)
    assert "approved=" in r.headers["location"]
    row = _row(app_engine, sid, key)
    assert row.approval["via"] == "page" and not row.approval["requested"]


def test_an_approval_not_pressed_on_the_site_never_counts(monkeypatch, owner_engine, app_engine, billing_engine,
                                                          migrated_db):
    """Codex, 2026-10-17: a yes kept before the site alone approved ({via: chat}, no flag) still counted."""
    import json
    from datetime import datetime, timezone
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    seen = _seen(boss, tok, key)
    for old in ({"via": "chat", "fp": seen}, {"via": "page", "fp": seen}):
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE job_leads SET approval = CAST(:a AS jsonb) WHERE lead_key = :k"),
                      {"k": key, "a": json.dumps({**old, "at": datetime.now(timezone.utc).isoformat()})})
        got, _ = _tool(boss, tok, "get_application", {"lead": key})
        assert got["approval"] == "none" and "send" not in got, old


def test_careers_carries_the_outbox(monkeypatch, owner_engine, app_engine, billing_engine, migrated_db):
    """Decision 2026-10-19: Careers and the Outbox are one page, redrawn stupid simple the same day (Ari): a filled job
    sits in Needs you, its pane says what it waits on and holds one Approve and send for that job alone, a quiet I sent
    it myself, and what goes out read-only. No ticks, no Send in the head, no Change on every answer."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    seen = _seen(boss, tok, key)
    r = boss.get("/careers?s=apply")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    html = r.text
    pane = html.split("<div class=cpane>")[1].split("</details></div>")[0]
    form = ("<form class=cgo method=post action=/careers/approve>" + _csrf_field(html)
            + f"<input type=hidden name=key value='{key}@{seen}'><button>Approve and send</button></form>")
    assert "<a class=cxst href='/careers?s=apply' aria-current=page><b>1</b>" in html and "<span class='state st-ready'>Check and approve</span>" in html
    for words in (form, "Check what goes out, then approve.", "<button name=sent value=1>I sent it myself</button>",
                  "<h4>What goes out</h4>", "Why this role: I build models.", "Your 10 standard answers",
                  "Authorised to work in the US", "Change them in Info"):
        assert words in pane, words
    for gone in ("Send ticked", "Include in Send", "form=approve", "<form id=approve", "data-copy>Change</button>",
                 "data-copy>Edit</button>", "Open the Outbox", "Mark as sent", "Open Claude with it", "dot-"):
        assert gone not in html, gone
    # The job's own Approve and send, and Apply to ticked over every tick (decision 2026-10-26).
    assert html.count("<form") == html.count("</form>") and html.count("action=/careers/approve") == 2
    assert f"<input type=checkbox form=applyall name=key value='{key}@{seen}'>" in html
    r = boss.post("/careers/approve", data={"csrf": _csrf(boss), "key": f"{key}@{seen}"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/careers?s=apply&approved=")
    html = boss.get(r.headers["location"]).text
    assert "StudyBuddy: send my approved applications." in html
    assert "Approved: tell Finn to send it" in html and "action=/careers/approve" not in html
    assert "need you" not in html.split("<p class=hi>")[1].split("</p>")[0]


def _csrf_field(html: str) -> str:
    return re.search(r"<input type=hidden name=csrf value='[^']+'>", html).group(0)


def test_careers_in_claude_shows_the_answers_and_no_approve(monkeypatch, owner_engine, app_engine, billing_engine,
                                                            migrated_db):
    """Security review, 2026-10-17, kept on the one page: in Claude the agent presses the page, so no approve form,
    only a link to approve that job on StudyBuddy's site."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    html = boss.get("/careers?s=apply", headers={inclaude.HEADER: inclaude.proof("csrf-secret")}).text
    assert "Approve on StudyBuddy" in html and "Why this role: I build models." in html
    assert f"/careers?s=apply#{careers.anchor(key)}'" in html            # lands on Apply, whatever else waits (Codex)
    assert "action=/careers/approve" not in html and "Approve and send" not in html


def test_careers_is_drawn_in_the_browser_for_the_admin(monkeypatch, owner_engine, app_engine, billing_engine,
                                                       migrated_db):
    """Decision 2026-10-19: approving works only in the browser, so Careers is drawn there, as the Outbox was."""
    from studybuddy_server import inclaude as gate
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    monkeypatch.setattr(gate, "BROWSER_GATE", True)
    r = boss.get("/careers", follow_redirects=False)
    assert r.status_code == 200 and "Approve and send" in r.text


def test_a_yes_in_the_chat_and_a_change_show_in_their_groups(monkeypatch, owner_engine, app_engine, billing_engine,
                                                             migrated_db):
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    seen = _seen(boss, tok, key)
    _request(app_engine, sid, key, seen)
    html = boss.get("/careers?s=apply").text
    assert "<a class=cxst href='/careers?s=apply' aria-current=page><b>1</b>" in html and "You said yes in the chat" in html
    _approve(app_engine, sid, key, seen)
    assert boss.post("/careers/answers", data={"csrf": _csrf(boss), **{**ANSWERS, "salary": "90/hour"}}).status_code == 303
    html = boss.get("/careers?s=apply").text
    assert "<a class=cxst href='/careers?s=apply' aria-current=page><b>1</b>" in html and "An answer changed after you approved it" in html
    assert "Approve and send" in html


def test_a_filled_job_not_yet_filled_has_one_fill_control(monkeypatch, owner_engine, app_engine, billing_engine,
                                                         migrated_db):
    """Written, not filled: one Have Finn fill it, a link that opens Claude with the ask on StudyBuddy's site and a copy of
    the ask in Claude, which cannot open claude.ai (2026-10-04)."""
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    pane = boss.get("/careers?s=apply").text.split("<div class=cpane>")[1].split("</details></div>")[0]
    assert "<span class='state st-ready'>Have Finn fill it</span>" in boss.get("/careers?s=apply").text
    assert pane.count(">Have Finn fill it</a>") == 1 and "data-copy" not in pane and "Approve and send" not in pane
    html = boss.get("/careers?s=apply", headers={inclaude.HEADER: inclaude.proof("csrf-secret")}).text
    pane = html.split("<div class=cpane>")[1].split("</details></div>")[0]
    assert ">Have Finn fill it</button>" in pane and "claude.ai/new" not in pane


def test_a_filled_job_older_than_the_pages_leads_is_still_approvable(monkeypatch, owner_engine, app_engine,
                                                                    billing_engine, migrated_db):
    """Codex P2-1, 2026-10-20: the fillable jobs were read only when the page's newest leads held one, so a filled job
    older than them vanished from the page while get_application still offered it."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    monkeypatch.setattr(careers, "SHOWN", 1)
    careers.paste(app_engine, sid, "Data Analyst Intern\nNorthwind Capital\nSQL and dashboards.", "")
    html = boss.get("/careers?s=apply").text
    assert f"<input type=hidden name=key value='{key}@{_seen(boss, tok, key)}'><button>Approve and send</button>" in html


def test_an_approved_job_can_still_be_marked_sent_by_hand(monkeypatch, owner_engine, app_engine, billing_engine,
                                                          migrated_db):
    """Codex P2-2, 2026-10-20: approved, then sent by the student themself: the pane must still take I sent it myself,
    or the job stays open to the agent's send."""
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    _approve(app_engine, sid, key, _seen(boss, tok, key))
    pane = boss.get("/careers?s=apply").text.split("<div class=cpane>")[1].split("</details></div>")[0]
    assert "Approved. Tell Finn in a chat" in pane and "<button name=sent value=1>I sent it myself</button>" in pane
    assert boss.post("/careers/sent", data={"csrf": _csrf(boss), "key": key, "sent": "1"}).status_code == 303
    assert _row(app_engine, sid, key).sent_at is not None
    got, err = _tool(boss, tok, "get_application", {"lead": key})
    assert err and "already marked" in str(got)
