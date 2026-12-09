"""Careers' Up next and Info (decision 2026-10-26, Up next, Tracker and Info): a job is one row with its state in
words, opening in place on everything about it; the set-up is Info, its own tab."""
import pytest
import re

from studybuddy_server import careers
from tests.server.test_careers import _admin, _lead, _on
from tests.server.test_careers_fill import _job
from tests.server.test_connector import _connect, _csrf, _sid, _tool


def _at(key: str) -> str:
    return careers.anchor(key)


def test_a_job_to_apply_to_is_a_row_with_its_tick(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    at = _at(key)
    assert re.fullmatch(r"j-[0-9a-f]{12}", at) and key not in at       # a key is not an id: it carries a colon
    page = boss.get("/careers").text
    # Up next in streams (decision 2026-10-26): with no new job to decide, the page opens on Apply, the one with work.
    assert "<a class=cxst href='/careers?s=apply' aria-current=page><b>1</b><span>Apply</span>" in page
    assert "<p class=hi>1 to apply</p>" in page
    # The row opens in place on everything about the job; written and not filled, its tick approves it before the fill.
    assert f"<div class=cjob id={at}><details class=cjd><summary class='cj st-ready'>" in page
    assert "<span class='state st-ready'>Have Finn fill it</span>" in page
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert f"<input type=checkbox form=applyall name=key value='{key}@{got['fingerprint']}'>" in page
    assert "<form id=applyall class=cxall method=post action=/careers/approve>" in page and "Tick all 1" in page
    row = page.split(f"<div class=cjob id={at}>")[1].split("<label class=cxtick>")[0]
    assert re.search(r"<a href='/work/[0-9a-f-]{36}\.pdf'>Tailored resume \(PDF\)</a>", row)     # the resume's file
    for said in ("Checked against your resume", "<p class=cstat>", "<h4>What goes out</h4>", ">Have Finn fill it</a>",
                 "action='/careers/sent'", "<button name=sent value=1>I sent it myself</button>", "The full posting on the company"):
        assert said in row, said
    # Sent, it is Tracker's: Up next says where it went.
    r = boss.post("/careers/sent", data={"csrf": _csrf(boss), "key": key, "sent": "1"})
    assert r.status_code == 303 and r.headers["location"] == f"/careers?s=apply#{at}"
    page = boss.get("/careers?s=apply").text
    assert f"id={at}" not in page and "<p class=cxmore>1 sent: see <a href='/careers/tracker'>Tracker</a>.</p>" in page
    assert f"id={at}>" in boss.get("/careers/tracker").text
    assert " style=" not in page                                # the policy allows no inline style


def test_a_job_being_written_and_one_with_no_search_say_so(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    page = boss.get("/careers?s=apply").text
    assert "<span class='state st-writing'>Finn is writing</span>" in page and "<summary>Being written (1)</summary>" in page
    assert "<p class=cstat>Finn writes the resume and answers on its next run.</p>" in page
    # No search described: a new job comes one at a time, with Apply, Skip and Later, and the page asks for the search.
    other = _admin(migrated_db, app_engine, billing_engine)
    _on(app_engine, _sid(other, app_engine))
    _, tok = _connect(other)
    _tool(other, tok["access_token"], "submit_job_leads", {"items": [_lead()]})
    page = other.get("/careers").text
    assert "<a class=cxst href='/careers?s=new' aria-current=page><b>1</b><span>New jobs</span>" in page
    assert "<section class='cxl cxtri' aria-label='New job'>" in page and "1 new to decide" in page
    for button in ("<button class=cxp name=label value=yes>Apply <kbd>A</kbd></button>",
                   "<button name=label value=no>Skip <kbd>S</kbd></button>",
                   "<button class=cxq name=label value=later>Later <kbd>L</kbd></button>"):
        assert button in page, button
    assert "Describe your search so Finn can sort and write for you: <a href='/careers/info'>Open Info</a>." in page


def test_with_no_jobs_up_next_is_one_line(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    _on(app_engine, _sid(boss, app_engine))
    page = boss.get("/careers").text
    assert "<h2>All caught up</h2>" in page and "class=cjob" not in page
    assert "<p class=hi>No job emails read yet. Finn looks on its next run.</p>" in page


def test_new_jobs_come_one_at_a_time_and_later_puts_one_last(owner_engine, app_engine, billing_engine, migrated_db):
    """Up next in streams (decision 2026-10-26): the next undecided job whole; Apply, Skip or Later and the next
    comes; Later sends a job behind the rest; the list holds them all."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    _, tok = _connect(boss)
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [
        _lead(title="First Intern", link="https://www.linkedin.com/jobs/view/1"),
        _lead(title="Second Intern", link="https://www.linkedin.com/jobs/view/2")]})
    first = boss.get("/careers").text.split("aria-label='New job'>")[1]
    title = re.search(r"<h2>([^<]+)</h2>", first)[1]
    key = re.search(r"name=key value='([^']+)'", first)[1]
    assert "2 new to decide" in boss.get("/careers").text
    r = boss.post("/careers/label", data={"csrf": _csrf(boss), "key": key, "label": "later", "back": "new"})
    assert r.status_code == 303 and r.headers["location"] == "/careers?s=new"
    page = boss.get("/careers?s=new").text
    other = re.search(r"<h2>([^<]+)</h2>", page.split("aria-label='New job'>")[1])[1]
    assert other != title and "2 new to decide" in page                  # put off, it waits behind the other
    other_key = re.search(r"name=key value='([^']+)'", page.split("aria-label='New job'>")[1])[1]
    boss.post("/careers/label", data={"csrf": _csrf(boss), "key": other_key, "label": "no", "back": "new"})
    page = boss.get("/careers?s=new").text
    assert re.search(r"<h2>([^<]+)</h2>", page.split("aria-label='New job'>")[1])[1] == title
    assert "You put this one off." in page and "1 new to decide" in page
    listed = boss.get("/careers?s=new&view=list").text
    assert title in listed and "<input type=hidden name=back value=list>" in listed
    r = boss.post("/careers/label", data={"csrf": _csrf(boss), "key": key, "label": "no", "back": "list"})
    assert r.headers["location"] == f"/careers?s=new&view=list#{_at(key)}"
    assert "<h2>All caught up</h2>" in boss.get("/careers?s=new").text


def test_questions_only_the_student_can_answer_are_answered_once_on_the_page(owner_engine, app_engine, billing_engine,
                                                                           migrated_db):
    import json
    from sqlalchemy import text
    from studybuddy_server.db import student_scope
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET form = CAST(:f AS jsonb) WHERE lead_key = :k"),
                  {"k": key, "f": json.dumps({"questions": [{"label": "Are you a US citizen?", "kind": "student",
                                                             "options": ["Yes", "No"]}]})})
    page = boss.get("/careers?s=questions").text
    assert "<a class=cxst href='/careers?s=questions' aria-current=page><b>1</b><span>Questions</span>" in page
    assert f"<select name='{key}|0'><option value=''>Leave it for now</option><option>Yes</option><option>No</option>" in page
    # Past the page's newest leads, its questions are still asked (Codex, 2026-10-26).
    import pytest as pytest_
    with pytest_.MonkeyPatch.context() as mp:
        mp.setattr(careers, "SHOWN", 1)
        careers.paste(app_engine, sid, "Data Analyst Intern\nNorthwind Capital\nSQL and dashboards.", "")
        assert f"<select name='{key}|0'>" in boss.get("/careers?s=questions").text
    # A field the form does not have, or a job with none, changes nothing of that job; the others are kept.
    boss.post("/careers/questions", data={"csrf": _csrf(boss), f"{key}|0": "Yes", f"{key}|9": "Yes"})
    r = boss.post("/careers/questions", data={"csrf": _csrf(boss), f"{key}|0": "No", "nope|0": "Yes", f"{key}|1": ""})
    assert r.status_code == 303 and r.headers["location"] == "/careers?s=questions"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT form->'said' FROM job_leads WHERE lead_key = :k"), {"k": key}).scalar() == {"0": "No"}
    assert "No questions waiting." in boss.get("/careers?s=questions").text
    assert boss.post("/careers/questions", data={f"{key}|0": "Yes"}).status_code in (400, 403)       # no csrf


def test_a_job_the_student_approved_is_not_asked_about_again(monkeypatch, owner_engine, app_engine, billing_engine,
                                                             migrated_db):
    """Answering a question on an approved job would void the yes unseen (train 2 review): an approved job's questions
    are not on the Questions stream."""
    import json
    from sqlalchemy import text
    from studybuddy_server import answers
    from studybuddy_server.db import student_scope
    from tests.server.test_careers_send import _email, _seen
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET form = CAST(:f AS jsonb) WHERE lead_key = :k"),
                  {"k": key, "f": json.dumps({"questions": [{"label": "Are you a US citizen?", "kind": "student",
                                                             "options": ["Yes", "No"]}]})})
    assert f"<select name='{key}|0'>" in boss.get("/careers?s=questions").text
    with student_scope(app_engine, sid) as c:
        assert answers.approve(c, sid, [(key, _seen(boss, tok, key))], "page")["approved"] == [key]
    page = boss.get("/careers?s=questions").text
    assert f"<select name='{key}|0'>" not in page and "No questions waiting." in page


def test_info_is_its_own_tab_with_the_folds(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    _on(app_engine, _sid(boss, app_engine))
    up = boss.get("/careers").text
    info = boss.get("/careers/info").text
    # Info holds the set-up: with nothing set up yet, the search and the resume are open; Up next holds none of it.
    assert "<details class=cset id=search open><summary><h2>Your search</h2>" in info
    assert "<details class=cset id=resume open><summary><h2>Your resume</h2>" in info
    assert "<details class=cset id=answers><summary><h2>Your standard answers</h2>" in info
    assert "id=alerts" not in info and "Your alerts" not in info            # no search: nothing to advise on
    assert "<p class=cask>Next: Describe your search.</p>" in info
    assert "class=cset" not in up and "csetup" not in up and "Set-up" not in up
    for page, here in ((up, "/careers"), (info, "/careers/info")):
        tabs = page.split("<nav class=ctabs aria-label=Careers>")[1].split("</nav>")[0]
        assert [n for n in ("Up next", "Tracker", "Info") if f">{n}</a>" in tabs] == ["Up next", "Tracker", "Info"]
        assert f"<a href='{here}' aria-current=page>" in tabs
    # A save comes back to Info on its own fold, open.
    form = {"field": "Finance", "roles": "analyst intern", "places": "New York; Remote", "kinds": "internship", "graduating": "May 2028"}
    r = boss.post("/careers/profile", data={**form, "csrf": _csrf(boss)})
    assert r.headers["location"] == "/careers/info?saved=1#search"
    assert "<details class=cset id=search open>" in boss.get("/careers/info?saved=1").text
    from tests.server.test_careers_resume import _upload
    _upload(boss)
    info = boss.get("/careers/info").text
    assert "<details class=cset id=search><summary><h2>Your search</h2><span class=meta>Finance · analyst intern · New York; Remote" in info
    # The alerts' fold says where they stand, its how-to open inside it.
    assert "<details class=cset id=alerts><summary><h2>Your alerts</h2><span class=meta>No alert has sent a job yet.</span>" in info
    assert "<details class=carhow open>" in info
    assert "Save your standard answers so Finn" in boss.get("/careers").text
    assert boss.get("/careers/info?answers=0").text.count("<details class=cset id=answers open>") == 1
    assert " style=" not in info


def test_a_job_says_what_happens_next_and_offers_apply(owner_engine, app_engine, billing_engine, migrated_db):
    # A posting found, a resume held, nothing read yet: the job says it waits to be read, and how many a night.
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    from sqlalchemy import text
    from studybuddy_server.db import student_scope
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM work_items WHERE kind IN ('tailored_resume', 'application_answers')"))
        c.execute(text("UPDATE job_leads SET cut = NULL, cut_version = NULL"))
    page = boss.get("/careers").text
    assert f"Waiting to be read against your resume: StudyBuddy asks Finn for up to {careers.CUTS_A_NIGHT} postings a night" in page
    assert "<button class=cxp name=label value=yes>Apply <kbd>A</kbd></button>" in page and "Right for you" not in page
    # A job whose documents are waiting or written says that, not this.
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    assert "Waiting to be read" not in boss.get("/careers").text


def test_the_resume_fold_and_up_next_say_how_many_edits_wait(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_careers_edits import EDITS, GOOD, _boss
    boss, sid, tok, item = _boss(migrated_db, app_engine, billing_engine)
    info = boss.get("/careers/info").text
    assert "<details class=cset id=resume><summary><h2>Your resume</h2><span class=meta>resume.txt, uploaded " in info
    assert "to decide" not in info
    assert not _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": EDITS})[1]
    info = boss.get("/careers/info").text
    assert f"<b class=cflag>{len(EDITS)} edits to decide</b>" in info and f"Next: {len(EDITS)} edits to decide." in info
    assert f"{len(EDITS)} edits to decide so Finn" in boss.get("/careers").text
    assert "<details class=cset id=resume open>" in boss.get("/careers/info?edits=fill").text


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")


def test_a_job_listed_twice_keeps_the_listing_the_student_can_send():
    """In-house audit, 2026-10-19: one job from two alerts is one row; when one listing is fillable, that one is kept,
    or the page would draw the job twice (the row, then the Outbox's own row for the fillable key)."""
    from datetime import datetime, timezone
    from types import SimpleNamespace
    row = lambda key: SimpleNamespace(lead_key=key, source="alert", title="Analyst", company="Ramp", place="NYC",  # noqa: E731
                                      label=None, received_at=datetime.now(timezone.utc))
    rows = [row("a:new"), row("a:old")]                                  # newest first
    assert [r.lead_key for r, *_ in careers._sorted(rows, None)[0]] == ["a:new"]
    assert [r.lead_key for r, *_ in careers._sorted(rows, None, prefer=frozenset({"a:old"}))[0]] == ["a:old"]


def test_parked_interview_prep_and_offer_review_say_why_on_a_sent_job():
    """Codex P2-3, 2026-10-20: work the agent parked after a job was sent said nothing; the pane said only Sent."""
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo
    row = SimpleNamespace(lead_key="k", sent_at=datetime(2026, 10, 14, tzinfo=timezone.utc), closed_at=None, fill=None,
                          posting_url=None, posting_source=None, company="Acme",
                          pack={"interview_prep": {"status": "needs_you", "why": "No interview date was given."},
                                "offer_review": {"status": "queued"}})
    step = careers._lead_step(row, ZoneInfo("America/New_York"), "", True, True, "Finn", True, None)
    assert "Sent 13 Oct." in step and "Finn left the interview prep: No interview date was given." in step
    assert "Finn writes the offer review on its next run." in step


# --- Up next (decision 2026-10-26): no pipeline bar and no steps; a row leads with the company and its mark ---

def test_up_next_has_no_bar_or_steps_and_rows_lead_with_the_company(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    at = _at(key)
    page = boss.get("/careers?s=apply").text
    assert "class=cfun" not in page and "csteps" not in page and "csplit" not in page
    row = page.split(f"<div class=cjob id={at}>")[1].split("</summary>")[0]
    assert re.search(r"<span class='cmk t[1-8]' aria-hidden=true>[A-Z]</span>", row)
    assert "<span class=meta>" in row
    assert " style=" not in page


def test_a_job_whose_words_look_like_markup_braces_is_drawn_as_written(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    careers.paste(app_engine, sid, "{rest} Analyst <b>Intern</b>\nA posting long enough to be one. " * 8, "")
    page = boss.get("/careers").text
    assert "{rest} Analyst &lt;b&gt;Intern&lt;/b&gt;" in page and "<b>Intern</b>" not in page
    assert boss.get("/careers/info").text.count("class='cabout car'") == 1 and "cabout" not in page


def test_every_info_return_opens_its_fold(owner_engine, app_engine, billing_engine, migrated_db):
    """Every save and removal returns to Info with a marker the page knows (Codex, P5 pass 1: removing the resume
    came back shut)."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    _on(app_engine, _sid(boss, app_engine))
    from tests.server.test_careers_resume import _upload
    _upload(boss)
    r = boss.post("/careers/resume/remove", data={"csrf": _csrf(boss)})
    assert r.headers["location"] == "/careers/info?resume=removed#resume"
    page = boss.get(r.headers["location"]).text
    assert "<details class=cset id=resume open>" in page and "Removed." in page
    r = boss.post("/careers/resume", data={"csrf": _csrf(boss)}, files={"file": ("", b"")})
    assert r.headers["location"] == "/careers/info?resume=none#resume"
    assert "<details class=cset id=resume open>" in boss.get(r.headers["location"]).text


def test_a_job_with_no_company_reads_whole(owner_engine, app_engine, billing_engine, migrated_db):
    """Taste audit, 2026-10-27: a pasted posting names no company, and the pane said "Finn fills ’s form" and
    "Goes to careers, <host>"."""
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    row = boss.get("/careers").text.split(f"<div class=cjob id={_at(key)}>")[1].split("</details></div>")[0]
    assert "fills the employer’s form" in row and " ’s" not in row
    assert "<dt>Goes to</dt><dd>job-boards.greenhouse.io</dd>" in row
