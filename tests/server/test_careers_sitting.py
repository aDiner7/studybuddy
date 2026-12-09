"""Read all, ask once, fill all (decision 2026-10-16): in a sitting the student's agent reads each Ashby or Lever form
first and hands its questions to StudyBuddy, which sorts them as it sorts a Greenhouse form's; the student is asked every
question only they can answer, for every job, in one message; then the agent fills straight through and hands each tab
over as soon as it is ready."""
import json

from sqlalchemy import text

from studybuddy_server import answers
from studybuddy_server.db import student_scope
from tests.server.test_careers_fill_week import _admin, _fillable
from tests.server.test_careers_mcp import _call
from tests.server.test_careers_warm import _job, _student
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)

ASHBY = "https://jobs.ashbyhq.com/acme/5b7eced2-36bd-4265-a2a8-da0f786e47aa"
CLAY = [
    {"label": "Full Name", "type": "text", "required": True},
    {"label": "Email", "type": "text", "required": True},
    {"label": "Phone Number", "type": "text", "required": True},
    {"label": "Are you legally authorized to work in the US?", "type": "yes_no", "required": True},
    {"label": "This role requires you to be in the NYC Office 4~5 days a week. Does that work for you?",
     "type": "yes_no", "required": True},
    {"label": "Are you hoping to join us for spring, or summer 2027?", "type": "multi", "required": True,
     "options": ["Winter (January~April)", "Summer (May~August)", "Summer (June~September)"]},
    {"label": "Why do you want to work here?", "type": "textarea"},
    {"label": "Resume", "type": "file", "required": True},
]


def _ashby(client, app_engine, monkeypatch, key="p:a"):
    token, sid = _student(client, app_engine, apps=4, messages=0)
    _admin(monkeypatch, app_engine, sid)
    _job(app_engine, sid, key, "Software Engineering Intern", "Acme", url=ASHBY)
    _fillable(app_engine, sid, key)
    return token, sid


def test_an_ashby_form_the_agent_read_is_sorted_and_its_questions_reach_the_pack(client, app_engine, monkeypatch):
    token, sid = _ashby(client, app_engine, monkeypatch)
    got, err = _call(client, token, "submit_form", {"lead": "p:a", "questions": CLAY})
    assert not err, got
    asked = [a["label"] for a in got["ask_student"]]
    assert asked == [CLAY[4]["label"], CLAY[5]["label"]], "the NYC office and the term are the student's to say"
    assert got["ask_student"][1]["options"] == CLAY[5]["options"]
    pack, err = _call(client, token, "get_application", {"lead": "p:a"})
    assert not err
    where = {q["label"]: q["from"] for q in pack["questions"]}
    assert where["Full Name"] == "resume" and where["Email"] == "resume"
    assert where["Phone Number"] == "standard.phone"
    assert where[CLAY[5]["label"]] == "the student: leave it"
    assert where["Why do you want to work here?"].startswith("answers")


def test_the_students_choices_are_kept_and_filled_from(client, app_engine, monkeypatch):
    token, sid = _ashby(client, app_engine, monkeypatch)
    got, _ = _call(client, token, "submit_form", {"lead": "p:a", "questions": CLAY})
    qs = {a["label"]: str(a["q"]) for a in got["ask_student"]}
    said, err = _call(client, token, "submit_form", {"lead": "p:a", "answers": {
        qs[CLAY[4]["label"]]: "Yes", qs[CLAY[5]["label"]]: "Summer (May~August)"}})
    assert not err and said["kept"] == 2 and said["still_to_ask"] == 0
    pack, _ = _call(client, token, "get_application", {"lead": "p:a"})
    term = next(q for q in pack["questions"] if q["label"] == CLAY[5]["label"])
    assert term["from"] == "the student, in StudyBuddy" and term["answer"] == "Summer (May~August)"
    # An answer that is not one of the options is refused: the agent never chooses for the student.
    _, err = _call(client, token, "submit_form", {"lead": "p:a", "answers": {qs[CLAY[5]["label"]]: "Fall"}})
    assert err


def test_a_form_studybuddy_already_read_is_kept_and_only_the_students_own_jobs_are_read(client, app_engine, monkeypatch):
    token, sid = _ashby(client, app_engine, monkeypatch)
    kept = {"read_at": "2026-10-15T02:00:00+00:00", "questions": [{"label": "From the API", "required": True,
                                                                  "kind": "student", "options": ["A", "B"]}]}
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET form = CAST(:f AS jsonb) WHERE lead_key = 'p:a'"), {"f": json.dumps(kept)})
    got, err = _call(client, token, "submit_form", {"lead": "p:a", "questions": CLAY})
    assert not err and [a["label"] for a in got["ask_student"]] == ["From the API"]
    for lead in ("p:nope",):
        assert _call(client, token, "submit_form", {"lead": lead, "questions": CLAY})[1]
    _job(app_engine, sid, "p:li", "Analyst", "Beta", url="https://www.linkedin.com/jobs/view/1")
    assert _call(client, token, "submit_form", {"lead": "p:li", "questions": CLAY})[1], "not on an employer's board"


def test_a_malformed_or_oversized_form_is_refused(client, app_engine, monkeypatch):
    token, sid = _ashby(client, app_engine, monkeypatch)
    for bad in ({"lead": "p:a"},
                {"lead": "p:a", "questions": [{"label": "Q", "type": "dropdown"}]},
                {"lead": "p:a", "questions": [{"label": "", "type": "text"}]},
                {"lead": "p:a", "questions": [{"label": "Q", "type": "text"}] * 81},
                {"lead": "p:a", "questions": [{"label": "Q", "type": "text", "secret": 1}]}):
        assert _call(client, token, "submit_form", bad)[1], bad
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT form FROM job_leads WHERE lead_key = 'p:a'")).scalar() is None


def test_the_sitting_reads_all_asks_once_and_hands_each_tab_over_as_it_is_ready():
    rules = answers.SITTING_RULES
    assert rules.index("submit_form") < rules.index("in one message") < rules.index("fill the tabs in order")
    assert "As soon as you stop on a tab, call report_fill and tell the student that tab is ready" in rules
    assert "while you fill the next" in rules
    # Sending is the fourth step now, on the student's yes for each job (decision 2026-10-17).
    assert "press Submit themselves" not in rules and "approve_send" in answers.ASK_TO_SEND


def test_a_label_that_would_be_cut_or_is_blank_is_refused_never_sorted_short(client, app_engine, monkeypatch):
    token, sid = _ashby(client, app_engine, monkeypatch)
    long = "Are you authorized to work in the US? " + "." * 300 + " without needing visa sponsorship?"
    for label in (long, "   "):
        _, err = _call(client, token, "submit_form", {"lead": "p:a", "questions": [{"label": label, "type": "yes_no"}]})
        assert err, label
    from studybuddy_server import careers_form
    import pytest
    with pytest.raises(ValueError):                  # and the store refuses it whatever reaches it
        careers_form.take_read(app_engine, sid, "p:a", [{"label": long[:299] + "x" * 10, "type": "yes_no"}])


def test_a_read_forms_own_question_carries_its_place_and_choices_in_the_pack(client, app_engine, monkeypatch):
    token, sid = _ashby(client, app_engine, monkeypatch)
    kept = {"read_at": "2026-10-15T02:00:00+00:00", "questions": [
        {"label": "Have you worked for Acme before?", "required": True, "kind": "student", "options": ["Yes", "No"]}]}
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET form = CAST(:f AS jsonb) WHERE lead_key = 'p:a'"), {"f": json.dumps(kept)})
    out, err = _call(client, token, "get_application", {"week": True})
    assert not err
    q = out["packs"][0]["questions"][0]
    assert q["q"] == 0 and q["options"] == ["Yes", "No"] and q["from"] == "the student: leave it"
    assert not _call(client, token, "submit_form", {"lead": "p:a", "answers": {"0": "No"}})[1]


def test_no_answer_is_written_to_a_job_already_sent(client, app_engine, monkeypatch):
    token, sid = _ashby(client, app_engine, monkeypatch)
    got, _ = _call(client, token, "submit_form", {"lead": "p:a", "questions": CLAY})
    q = str(got["ask_student"][0]["q"])
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET sent_at = now() WHERE lead_key = 'p:a'"))
    assert _call(client, token, "submit_form", {"lead": "p:a", "answers": {q: "Yes"}})[1]
    with student_scope(app_engine, sid) as c:
        assert not (c.execute(text("SELECT form FROM job_leads WHERE lead_key = 'p:a'")).scalar().get("said"))
