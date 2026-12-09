"""StudyBuddy reads a Greenhouse form's questions before the sitting (plan 2026-10-13, step 13): sorted by words, never
by a model; the student's own choices asked once, before the sitting; the agent told where each answer comes from."""
import json

import pytest
from sqlalchemy import text

from studybuddy_server import answers, boards, careers_form
from studybuddy_server.db import student_scope
from tests.server.test_careers_answers import GOOD as ANSWERS
from tests.server.test_careers_fill import _job
from tests.server.test_connector import _csrf, _tool

URL = "https://job-boards.greenhouse.io/globex/jobs/8123238?gh_jid=8123238"
YESNO = [{"type": "multi_value_single_select", "values": [{"label": "Yes"}, {"label": "No"}]}]
# The shape of a real Greenhouse answer (Robinhood's Business Analyst Intern, read 2026-10-13), in words of our own.
FORM = {"questions": [
    {"label": "First Name", "required": True, "fields": [{"type": "input_text"}]},
    {"label": "Email", "required": True, "fields": [{"type": "input_text"}]},
    {"label": "Phone", "required": True, "fields": [{"type": "input_text"}]},
    {"label": "Resume/CV", "required": True, "fields": [{"type": "input_file"}, {"type": "textarea"}]},
    {"label": "LinkedIn Profile", "required": False, "fields": [{"type": "input_text"}]},
    {"label": "Have you ever worked for Globex as an employee, intern or contractor?", "required": True,
     "fields": [{"type": "multi_value_single_select", "values": [{"label": "I work at Globex now"},
                                                                 {"label": "I worked at Globex before"}]}]},
    {"label": "Are you legally work authorized to work in the US?", "required": True, "fields": YESNO},
    {"label": "Will you now (or in the future) require visa sponsorship in order to work in the US?", "required": True,
     "fields": YESNO},
    {"label": "Do you have: a) any personal or family relationships with current Globex employees, b) any role at a "
              "competitor, or c) any interest in a private company that does business with Globex? A school, a "
              "location or a degree named here does not make this a standard question.", "required": True,
     "fields": YESNO},
    {"label": "If you answered \"Yes\" to the above question, please provide additional information here:",
     "required": False, "fields": [{"type": "input_text"}]},
    {"label": "Why do you want to work at Globex?", "required": True, "fields": [{"type": "textarea"}]},
    {"label": "Pronouns", "required": False, "fields": [{"type": "multi_value_single_select", "values": [{"label": "She/her"}]}]},
]}


def test_the_questions_address_is_built_from_the_slug_and_number_only():
    assert careers_form.api_url(URL) == "https://boards-api.greenhouse.io/v1/boards/globex/jobs/8123238?questions=true"
    assert careers_form.api_url("https://boards.greenhouse.io/globex/jobs/42") == \
        "https://boards-api.greenhouse.io/v1/boards/globex/jobs/42?questions=true"
    for bad in ("http://boards.greenhouse.io/globex/jobs/42", "https://evil.test/globex/jobs/42",
                "https://boards.greenhouse.io/globex/jobs/42abc", "https://boards.greenhouse.io/../jobs/42",
                "https://boards.greenhouse.io/globex/jobs/42?gh_jid=43", "https://jobs.ashbyhq.com/notion/1/application",
                "https://boards.greenhouse.io/Glo_bex/jobs/42", None, ""):
        assert careers_form.api_url(bad) is None, bad


def test_each_question_is_sorted_by_its_words():
    kinds = [(q["kind"], q.get("key")) for q in careers_form.sort(FORM)]
    assert kinds == [("resume", None), ("resume", None), ("standard", "phone"), ("resume", None),
                     ("standard", "linkedin"), ("student", None), ("standard", "authorised_to_work_in_the_us"),
                     ("standard", "needs_visa_sponsorship"), ("student", None), ("leave", None), ("draft", None),
                     ("leave", None)]
    worked = careers_form.sort(FORM)[5]
    assert worked["options"] == ["I work at Globex now", "I worked at Globex before"]
    # Even a plain Yes/No "worked here before" is the student's: no standing answer covers it.
    plain = {"questions": [{"label": "Have you ever worked for Globex before?", "required": True, "fields": YESNO}]}
    assert careers_form.sort(plain)[0]["kind"] == "student"      # always theirs (Ari, 2026-10-13)
    # Codex, PR 226: only a question about the hiring company itself takes that answer; a bare word never picks a
    # standard answer; a long statement is never the resume's, even when it names it.
    tricky = {"questions": [
        {"label": "Have you ever worked for a competitor of Globex before?", "required": True, "fields": YESNO},
        {"label": "Have you ever worked for Initech before?", "required": True, "fields": YESNO},
        {"label": "Why do you want to work at LinkedIn?", "required": True, "fields": [{"type": "textarea"}]},
        {"label": "Are you currently enrolled at a university?", "required": True, "fields": YESNO},
        {"label": "I confirm that the resume and everything else I submit is true and complete, and I consent to "
                  "Globex keeping it for the purposes described in the candidate privacy notice for two years.",
         "required": True, "fields": YESNO},
        {"label": "Are you authorized to work in Canada?", "required": True, "fields": YESNO},
        {"label": "Can you work without visa sponsorship?", "required": True, "fields": YESNO},
        {"label": "What type of visa sponsorship do you require?", "required": True, "fields": YESNO},
        {"label": "Have you ever worked for Globex or Initech before?", "required": True, "fields": YESNO},
        {"label": "Have you ever worked for GlobexLabs before?", "required": True, "fields": YESNO},
        {"label": "Are you willing to relocate at your own expense?", "required": True, "fields": YESNO},
        {"label": "Are you authorized to work lawfully in the United States?", "required": True, "fields": YESNO},
        {"label": "Will you now or at any time in the future require sponsorship? (OPT, H1B)", "required": True,
         "fields": [{"type": "multi_value_single_select", "values": [{"label": "OPT"}, {"label": "H1B"}]}]},
        {"label": "Do you now require visa sponsorship?", "required": True, "fields": YESNO},
        {"label": "Will you now or in the future require visa sponsorship?", "required": True, "fields": YESNO},
        {"label": "School", "required": True, "fields": [{"type": "input_text"}]},
        {"label": "Phone", "required": True, "fields": [{"type": "input_file"}]},
    ]}
    assert [(q["kind"], q.get("key")) for q in careers_form.sort(tricky)] == [
        ("student", None), ("student", None), ("draft", None), ("student", None), ("student", None),
        ("student", None), ("student", None), ("student", None), ("student", None), ("student", None),
        ("student", None), ("standard", "authorised_to_work_in_the_us"), ("student", None),
        ("student", None), ("standard", "needs_visa_sponsorship"), ("standard", "school"), ("leave", None)]
    # A website, portfolio or GitHub question is the student's: one link cannot say which it is (pass 6).
    # A degree from a list (BS or BA) is a choice the student did not make (in-house review): theirs.
    listed = {"questions": [{"label": "Degree", "required": True, "fields": [{"type": "multi_value_single_select",
                                                                             "values": [{"label": "BS"}, {"label": "BA"}]}]}]}
    assert careers_form.sort(listed)[0]["kind"] == "student"
    sites = {"questions": [{"label": w, "required": False, "fields": [{"type": "input_text"}]}
                           for w in ("GitHub profile", "Personal website", "Portfolio", "Location", "Current location",
                                     "University", "College")]}
    assert {q["kind"] for q in careers_form.sort(sites)} == {"leave"}
    text_ = {"questions": [{"label": w, "required": True, "fields": [{"type": "input_text"}]}
                           for w in ("Expected compensation", "Legal name", "Desired salary", "First Name",
                                     "Mobile phone number", "How did you hear about us?",
                                     "How did you hear about this job?")]}
    assert [(q["kind"], q.get("key")) for q in careers_form.sort(text_)] == [
        ("leave", None), ("leave", None), ("standard", "salary"), ("resume", None), ("leave", None), ("leave", None),
        ("standard", "how_did_you_hear")]
    assert careers_form.sort({"questions": "nope"}) == [] and careers_form.sort(None) == []


def _read(app_engine, sid, body):
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_url = :u, company = 'Globex', form = NULL"), {"u": URL})
    asked = []

    def get(url):
        asked.append(url)
        if isinstance(body, Exception):
            raise body
        return body
    return careers_form.read(app_engine, sid, get), asked


def test_the_night_reads_a_form_once_and_the_pack_says_where_each_answer_comes_from(owner_engine, app_engine,
                                                                                     billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    assert _read(app_engine, sid, boards.Unreachable("busy"))[0] == 0          # tried again tomorrow
    kept, asked = _read(app_engine, sid, json.dumps(FORM).encode())
    assert kept == 1 and asked == ["https://boards-api.greenhouse.io/v1/boards/globex/jobs/8123238?questions=true"]
    assert careers_form.read(app_engine, sid, lambda url: pytest.fail("read twice")) == 0
    got, err = _tool(boss, tok, "get_application", {"lead": key})
    assert not err, got
    by = {q["label"]: q for q in got["questions"]}
    assert by["Phone"]["from"] == "standard.phone" and by["Email"]["from"] == "resume"
    assert by["Why do you want to work at Globex?"]["from"].startswith("answers, where they answer this question")
    worked = by["Have you ever worked for Globex as an employee, intern or contractor?"]
    assert worked["from"] == "the student: leave it" and "answer" not in worked
    assert "left when there is none, even if `standard` holds a general answer" in got["rules"]
    # A gone posting is read as having no questions, so it is not asked for every night; the pack is as before.
    assert _read(app_engine, sid, None)[0] == 1
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert "questions" not in got


def test_the_student_answers_the_jobs_own_questions_once_before_the_sitting(owner_engine, app_engine, billing_engine,
                                                                          migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    _read(app_engine, sid, json.dumps(FORM).encode())
    asks = careers_form.asks(_form(app_engine, sid))
    assert [a["q"] for a in asks] == [5, 8] and asks[1]["options"] == ["Yes", "No"]
    for bad in ({"5": "Maybe"}, {"6": "Yes"}, {"99": "Yes"}, {"x": "Yes"}, {}):
        out, err = _careers(app_engine, sid, {"lead_key": key, "answers": bad})
        assert err, bad
    # The week asks them with the job, before the sitting.
    _careers_call(app_engine, sid, "careers_setup", {"plan": {"applications_week": 3}})
    week, _ = _careers_call(app_engine, sid, "careers_read", {"what": "week"})
    job = next(w for w in week["week"] if w["lead_key"] == key)
    assert [a["q"] for a in job["ask_student"]] == [5, 8]
    out, err = _careers(app_engine, sid, {"lead_key": key, "answers": {"8": "No"}})
    assert not err and out["still_to_ask"] == 1, out
    week, _ = _careers_call(app_engine, sid, "careers_read", {"what": "week"})
    assert [a["q"] for a in next(w for w in week["week"] if w["lead_key"] == key)["ask_student"]] == [5]
    assert [a["q"] for a in careers_form.asks(_form(app_engine, sid))] == [5]
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    q = next(q for q in got["questions"] if q["label"].startswith("Do you have"))
    assert (q["from"], q["answer"]) == ("the student, in StudyBuddy", "No")
    out, err = _careers(app_engine, sid, {"lead_key": "no-such-job", "answers": {"8": "No"}})
    assert err and "has not read" in out


def test_an_approved_jobs_answers_are_not_changed_by_the_agent(monkeypatch, owner_engine, app_engine, billing_engine,
                                                               migrated_db):
    # An answer saved in the chat would void the student's yes unseen (train 3 review): the week does not ask about an
    # approved job, and an answer to one is refused, saying why.
    from tests.server.test_careers_send import _email, _seen
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    _read(app_engine, sid, json.dumps(FORM).encode())
    _careers_call(app_engine, sid, "careers_setup", {"plan": {"applications_week": 3}})
    with student_scope(app_engine, sid) as c:
        assert answers.approve(c, sid, [(key, _seen(boss, tok, key))], "page")["approved"] == [key]
    week, _ = _careers_call(app_engine, sid, "careers_read", {"what": "week"})
    assert "ask_student" not in next(w for w in week["week"] if w["lead_key"] == key)
    out, err = _careers(app_engine, sid, {"lead_key": key, "answers": {"8": "No"}})
    assert err and "approved" in out, out
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "approved"                              # the yes stands


def test_a_void_yes_does_not_hide_the_jobs_questions_from_the_week(monkeypatch, owner_engine, app_engine,
                                                                    billing_engine, migrated_db):
    # Keyed on whether the yes stands, not on the site flag (train 4 review): a yes a changed answer voided hides
    # nothing, and the week asks the job's questions again.
    from tests.server.test_careers_send import _email, _seen
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    _read(app_engine, sid, json.dumps(FORM).encode())
    _careers_call(app_engine, sid, "careers_setup", {"plan": {"applications_week": 3}})
    with student_scope(app_engine, sid) as c:
        assert answers.approve(c, sid, [(key, _seen(boss, tok, key))], "page")["approved"] == [key]
    boss.post("/careers/answers", data={"csrf": _csrf(boss), **ANSWERS, "phone": "+1 (212) 555-0199"})
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "changed"
    week, _ = _careers_call(app_engine, sid, "careers_read", {"what": "week"})
    assert [a["q"] for a in next(w for w in week["week"] if w["lead_key"] == key)["ask_student"]] == [5, 8]


def test_reading_an_approved_jobs_form_does_not_void_the_yes(monkeypatch, owner_engine, app_engine, billing_engine,
                                                             migrated_db):
    # Approved before any form was read: the agent's read would add questions and void the yes unseen (train 4
    # review), so it is refused, and its answers with it.
    from tests.server.test_careers_send import _email, _seen
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    with student_scope(app_engine, sid) as c:
        assert answers.approve(c, sid, [(key, _seen(boss, tok, key))], "page")["approved"] == [key]
    out, err = _careers_call(app_engine, sid, "submit_form", {
        "lead": key, "questions": [{"label": "Are you able to work in our New York office?", "type": "yes_no",
                                    "required": True}], "answers": {"0": "Yes"}})
    assert err and "approved" in out, out
    assert _form(app_engine, sid) is None
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "approved"


def test_the_night_does_not_read_an_approved_jobs_form(monkeypatch, owner_engine, app_engine, billing_engine,
                                                       migrated_db):
    # StudyBuddy's own nightly read would add questions and void the yes unseen (train 5 review): a site-approved job is
    # left for the agent, whose read refuses while the yes stands.
    from tests.server.test_careers_send import _email, _seen
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_url = :u, company = 'Globex'"), {"u": URL})
        assert answers.approve(c, sid, [(key, _seen(boss, tok, key))], "page")["approved"] == [key]
    kept, asked = _read(app_engine, sid, json.dumps(FORM).encode())
    assert kept == 0 and asked == [] and _form(app_engine, sid) is None
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "approved"


def test_the_week_still_reads_with_careers_off_and_an_approved_job(monkeypatch, owner_engine, app_engine,
                                                                   billing_engine, migrated_db):
    # The week's read of standing yeses raised when Careers was off (train 5 review): it fails closed instead, and the
    # questions are asked.
    from tests.server.test_careers_send import _email, _seen
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    _read(app_engine, sid, json.dumps(FORM).encode())
    _careers_call(app_engine, sid, "careers_setup", {"plan": {"applications_week": 3}})
    with student_scope(app_engine, sid) as c:
        assert answers.approve(c, sid, [(key, _seen(boss, tok, key))], "page")["approved"] == [key]
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET careers_on = false WHERE student_id = :s"), {"s": sid})
    week, err = _careers_call(app_engine, sid, "careers_read", {"what": "week"})
    assert not err, week
    # With Careers off the yes cannot be checked, so it is kept (train 6 review): its questions are not asked, and an
    # answer to one is refused, so turning Careers back on finds the yes standing.
    assert all("ask_student" not in w for w in week["week"] if w.get("lead_key") == key)
    out, err = _careers(app_engine, sid, {"lead_key": key, "answers": {"8": "No"}})
    assert err and "approved" in out, out
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET careers_on = true WHERE student_id = :s"), {"s": sid})
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    assert got["approval"] == "approved"


def test_the_night_reads_a_form_whose_yes_a_changed_answer_voided(monkeypatch, owner_engine, app_engine,
                                                                   billing_engine, migrated_db):
    # A site approval already void holds nothing to protect (train 6 review): the night reads its form as any other.
    from tests.server.test_careers_send import _email, _seen
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_url = :u, company = 'Globex'"), {"u": URL})
        assert answers.approve(c, sid, [(key, _seen(boss, tok, key))], "page")["approved"] == [key]
    boss.post("/careers/answers", data={"csrf": _csrf(boss), **ANSWERS, "phone": "+1 (212) 555-0199"})
    assert _tool(boss, tok, "get_application", {"lead": key})[0]["approval"] == "changed"
    kept, asked = _read(app_engine, sid, json.dumps(FORM).encode())
    assert kept == 1 and len(asked) == 1 and _form(app_engine, sid)["questions"]


def test_newer_standing_and_closed_approvals_do_not_starve_a_voided_job(monkeypatch, owner_engine, app_engine,
                                                                       billing_engine, migrated_db):
    # Train 7 review: the night's slots for site-approved jobs went to the newest, whether or not their yes was void.
    from tests.server.test_careers_fill import _clone
    from tests.server.test_careers_send import _email, _seen
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_url = :u, company = 'Globex'"), {"u": URL})
        assert answers.approve(c, sid, [(key, _seen(boss, tok, key))], "page")["approved"] == [key]
    boss.post("/careers/answers", data={"csrf": _csrf(boss), **ANSWERS, "phone": "+1 (212) 555-0199"})
    newer = [f"{key}-{n}" for n in range(careers_form.PER_NIGHT)]
    for k in newer:
        _clone(owner_engine, sid, key, k)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET received_at = now() + interval '1 day' WHERE lead_key <> :k"), {"k": key})
        c.execute(text("UPDATE job_leads SET closed_at = now() WHERE lead_key = ANY(:c)"), {"c": newer[::2]})
        for k in newer[1::2]:        # approved again after the change: these yeses stand
            assert answers.approve(c, sid, [(k, _seen(boss, tok, k))], "page")["approved"] == [k]
    kept, _ = _read(app_engine, sid, json.dumps(FORM).encode())
    with student_scope(app_engine, sid) as c:
        read = set(c.execute(text("SELECT lead_key FROM job_leads WHERE form IS NOT NULL")).scalars())
    assert read == {key} and kept == 1


def test_the_night_loads_about_a_page_of_standing_yeses(monkeypatch, owner_engine, app_engine, billing_engine, migrated_db):
    # Train 9 and 10 reviews: a student whose yeses all stand had every pack loaded, up to 1000, every night.
    from tests.server.test_careers_fill import _clone
    from tests.server.test_careers_send import _email, _seen
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    monkeypatch.setattr(careers_form, "HELD_PAGE", 4)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_url = :u, company = 'Globex'"), {"u": URL})
    for n in range(19):
        _clone(owner_engine, sid, key, f"{key}-{n}")
    with student_scope(app_engine, sid) as c:
        keys = list(c.execute(text("SELECT lead_key FROM job_leads")).scalars())
        for k in keys:
            assert answers.approve(c, sid, [(k, _seen(boss, tok, k))], "page")["approved"] == [k]
    packs, loaded = answers.packs, []
    monkeypatch.setattr(answers, "packs", lambda c, s, k, q: loaded.append(k) or packs(c, s, k, q))
    for night in range(careers_form.turns(len(keys))):
        assert careers_form.read(app_engine, sid, lambda url: pytest.fail("a yes that stands is not read"), night=night) == 0
    assert sorted(k for page in loaded for k in page) == sorted(keys)


def test_a_held_job_is_looked_at_within_the_longest_turn_however_the_count_moves():
    # Train 11 review: redrawing the buckets when the count crossed a page left a job waiting 16 nights.
    assert [careers_form.turns(n) for n in (0, 1, 50, 51, 100, 101, 200, 201, 1000)] == [1, 1, 1, 2, 2, 4, 4, 8, 32]
    counts = [90, 110, 205, 95, 180, 210, 60, 150, 205, 120, 99, 201] * 3
    for job in range(64):
        looked = [night for night, count in enumerate(counts)
                  if job % careers_form.turns(count) == night % careers_form.turns(count)]
        assert max(b - a for a, b in zip([-1, *looked], looked)) <= max(map(careers_form.turns, counts))


def test_a_voided_job_past_the_first_page_is_still_found(monkeypatch, owner_engine, app_engine, billing_engine,
                                                         migrated_db):
    from tests.server.test_careers_fill import _clone
    from tests.server.test_careers_send import _email, _seen
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", _email(app_engine, sid))
    monkeypatch.setattr(careers_form, "HELD_PAGE", 2)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET posting_url = :u, company = 'Globex'"), {"u": URL})
        assert answers.approve(c, sid, [(key, _seen(boss, tok, key))], "page")["approved"] == [key]
    boss.post("/careers/answers", data={"csrf": _csrf(boss), **ANSWERS, "phone": "+1 (212) 555-0199"})
    newer = [f"{key}-{n}" for n in range(3)]
    for k in newer:
        _clone(owner_engine, sid, key, k)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET received_at = now() + interval '1 day' WHERE lead_key <> :k"), {"k": key})
        for k in newer:              # approved again after the change: these yeses stand
            assert answers.approve(c, sid, [(k, _seen(boss, tok, k))], "page")["approved"] == [k]
    kept = sum(careers_form.read(app_engine, sid, lambda url: json.dumps(FORM).encode(), night=night)
               for night in range(2))
    with student_scope(app_engine, sid) as c:
        read = set(c.execute(text("SELECT lead_key FROM job_leads WHERE form IS NOT NULL")).scalars())
    assert read == {key} and kept == 1


def _careers_call(app_engine, sid, name, args):
    """A tool on the Careers connector, as the student's agent calls it."""
    from studybuddy_server import careers_mcp
    res = careers_mcp.handle(app_engine, sid, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                               "params": {"name": name, "arguments": args}})["result"]
    said = res["content"][0]["text"]
    return (json.loads(said) if not res.get("isError") else said), bool(res.get("isError"))


def _careers(app_engine, sid, args):
    return _careers_call(app_engine, sid, "careers_form_answer", args)


def _form(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT form FROM job_leads")).scalar_one()


def test_the_drafted_answers_are_briefed_with_the_forms_own_questions(owner_engine, app_engine, billing_engine,
                                                                     migrated_db):
    from studybuddy_server import careers
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    _read(app_engine, sid, json.dumps(FORM).encode())
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM work_items WHERE kind IN ('tailored_resume', 'application_answers')"))
    careers.stage(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        brief = c.execute(text("SELECT brief FROM work_items WHERE kind = 'application_answers'")).scalar_one()
    assert brief["form_questions"] == ["Why do you want to work at Globex?"]
    assert "State nothing about the student" in brief["rule"]
    # Staged before the form could be read (a busy board): the questions reach the brief when it is read, while
    # the answers are still unwritten (Codex, PR 226).
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM work_items WHERE kind IN ('tailored_resume', 'application_answers')"))
        c.execute(text("UPDATE job_leads SET form = NULL"))
    careers.stage(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        assert "form_questions" not in c.execute(text("SELECT brief FROM work_items WHERE kind = 'application_answers'")).scalar_one()
    _read(app_engine, sid, json.dumps(FORM).encode())
    with student_scope(app_engine, sid) as c:
        brief = c.execute(text("SELECT brief FROM work_items WHERE kind = 'application_answers'")).scalar_one()
    assert brief["form_questions"] == ["Why do you want to work at Globex?"] and "State nothing" in brief["rule"]


pytestmark = pytest.mark.usefixtures("old_path")
