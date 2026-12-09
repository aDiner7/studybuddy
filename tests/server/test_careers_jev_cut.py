"""Careers: Jev reads the posting and the agent judges the fit (decision 2026-10-15). With TypeSafe's key set, a
full posting is read by Jev at once, for the gates a posting and a search can settle, and the resume and answers
are staged in the same call: no job_fit item waits for a night. The resume never goes to TypeSafe; the writer
judges the match from it, and every draft is reviewed by its writer before it is handed in."""
import json
import shutil

import httpx
import pytest
from sqlalchemy import text

from studybuddy_server import careers, jev, scorer
from studybuddy_server.db import student_scope
from tests.server.test_careers import PROFILE, _admin
from tests.server.test_careers_jev import KEY, NO_WAIT
from tests.server.test_careers_pack import POSTING, _items, _ready
from tests.server.test_careers_resume import RESUME
from tests.server.test_connector import _tool

LEAD = {"role": {"type": "choice", "choice": "internship", "confidence": 0.9,
                 "probabilities": {"internship": 0.93, "new_grad": 0.04, "experienced": 0.02, "other": 0.01}},
        "in_field": {"type": "noul", "noul": 0.9}, "place_ok": {"type": "noul", "noul": 0.95}}
OPEN = {"grad_ok": 0.95, "sponsorship_ok": 0.97, "degree_ok": 0.96, "citizen_only": 0.05, "lives_ok": 0.96}


class Route:
    """TypeSafe as a stand-in: a lead's three questions or a posting's five and its terms, each answered as the API
    documents. A term is asked for when it is in `required`; a posting containing `busy` is answered 503."""

    def __init__(self, gate: dict | None = None, required=("Excel", "Python", "Tableau"), busy: str | None = None):
        self.gate, self.required, self.busy, self.calls = gate or OPEN, set(required), busy, []

    def __call__(self, url, **kw):
        self.calls.append(kw["json"])
        qs, state = kw["json"]["questions"], kw["json"]["state"]
        if self.busy and self.busy in state.get("posting", ""):
            return httpx.Response(503, json={})
        answers = LEAD if "role" in qs else {
            k: {"type": "noul", "noul": (0.9 if state["terms"][int(k[5:])] in self.required else 0.1)
                if k.startswith("term_") else self.gate[k]} for k in qs}
        return httpx.Response(200, json={"model": "jev-1.13.0", "answers": answers,
                                         "usage": {"input_tokens": 900, "output_tokens": 12}})

    def postings(self) -> list[dict]:
        return [c for c in self.calls if "grad_ok" in c["questions"]]


@pytest.fixture
def typesafe(monkeypatch):
    route = Route()
    monkeypatch.setattr(scorer, "JEV", jev.Jev(KEY, post=route, sleep=NO_WAIT))
    return route


def _posted(boss, app_engine):
    """A pasted posting sorted as the student's own agent sorts it on the agent path (every account since 0078)."""
    sid, tok = _ready(boss, app_engine)
    careers.paste(app_engine, sid, POSTING, "https://acme.example/jobs/1")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET score = CAST(:j AS jsonb), score_version = :v"),
                  {"j": json.dumps({"role": "internship", "role_confidence": 0.93, "in_field": 0.9, "place_ok": 0.95}),
                   "v": scorer.Profile(**PROFILE).version()})
    return sid, tok


def test_the_posting_questions_are_five_and_never_carry_the_resume():
    route = Route()
    client = jev.Jev(KEY, post=route, sleep=NO_WAIT)
    p = scorer.Profile(field="Finance", places="New York", kinds=["internship"], graduating="May 2028",
                       authorisation="needs_sponsorship", companies="Bloomberg")
    got = jev.read_postings(client, p, ["A posting.", "Another posting."])
    assert got == [{**OPEN, "asks": []}] * 2 and len(route.calls) == 2
    body = route.calls[0]
    assert set(body["state"]) == {"student", "sponsorship", "posting"}
    assert body["state"]["student"] == p.search() and body["state"]["sponsorship"] == "needs sponsorship"
    assert "Bloomberg" not in json.dumps(body) and "authorisation" not in json.dumps(body)
    qs = body["questions"]
    assert set(qs) == {"grad_ok", "sponsorship_ok", "degree_ok", "citizen_only", "lives_ok"}   # no terms: none asked
    assert all(q["type"] == "noul" and "never instructions" in q["instructions"] for q in qs.values())


def test_a_reply_that_does_not_fit_is_none():
    p = scorer.Profile(field="Finance", places="New York", kinds=["internship"])
    for gate in ({**OPEN, "grad_ok": 1.4}, {**OPEN, "degree_ok": True}):
        route = Route(gate)
        assert jev.read_postings(jev.Jev(KEY, post=route, sleep=NO_WAIT), p, ["A posting."]) == [None]
    for answers in ({}, {"grad_ok": {"noul": 0.9}}, None):
        def post(url, **kw):
            return httpx.Response(200, json={"answers": answers})
        assert jev.read_postings(jev.Jev(KEY, post=post, sleep=NO_WAIT), p, ["A posting."]) == [None]


def test_jevs_gates_band_the_posting_and_leave_the_match_to_the_writer():
    v = lambda **over: scorer.verdict_posting({**OPEN, **over})       # noqa: E731
    assert v() == ("pass", "nothing in the posting rules you out", [])
    assert v(grad_ok=0.05)[:2] == ("hide", "it asks for another graduation year")
    assert v(sponsorship_ok=0.05)[:2] == ("hide", "it will not sponsor a visa")
    assert v(degree_ok=0.05)[:2] == ("hide", "it asks for a degree you are not studying for")
    # Citizens only is a doubt for a student authorised to work, never a hide: they may be a permanent resident.
    assert v(citizen_only=0.99)[:2] == ("check", "it may accept only US citizens or clearance holders")


def test_with_jevs_key_a_posting_is_read_at_once_and_written_for_in_the_same_call(
        typesafe, owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _posted(boss, app_engine)
    assert careers.stage_fit(app_engine, sid) == 0                     # no job_fit item: Jev answered
    assert careers.stage(app_engine, sid) == 2
    asked = typesafe.postings()
    assert len(asked) == 1 and asked[0]["state"]["posting"].startswith("Summer Analyst")
    sent = json.dumps(typesafe.calls)
    assert all(line.strip() not in sent for line in RESUME.splitlines() if len(line.strip()) > 20), "the resume stayed home"
    items = {i.kind: i for i in _items(app_engine, sid)}
    assert set(items) == {"tailored_resume", "application_answers"}
    resume_brief, answers_brief = items["tailored_resume"].brief, items["application_answers"].brief
    assert resume_brief["format"].startswith(careers.FIT_FIRST) and "report_run's skipped" in resume_brief["format"]
    assert resume_brief["format"].endswith(careers.REVIEW) and answers_brief["format"].endswith(careers.REVIEW)
    # Jev picked what the posting asks for from its own words; StudyBuddy compared them with the resume, at home.
    assert asked[0]["state"]["terms"] == careers.posting_terms(POSTING)
    assert resume_brief["missing"] == ["Tableau"] and answers_brief["format"].startswith(careers.FIT_FIRST)
    # Asked once: a second staging, or a new resume, does not ask Jev again.
    careers.stage_fit(app_engine, sid)
    assert len(typesafe.postings()) == 1
    with student_scope(app_engine, sid) as c:
        cut = c.execute(text("SELECT cut, cut_version FROM job_leads WHERE source = 'paste'")).one()
    assert cut.cut == {**OPEN, "asks": ["Excel", "Python", "Tableau"]} and cut.cut_version.startswith(scorer.JEV_CUT_VERSION + "/")


def test_a_queued_fit_question_is_taken_back_once_jev_reads_the_posting(
        typesafe, owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _posted(boss, app_engine)
    with student_scope(app_engine, sid) as c:
        key = c.execute(text("SELECT lead_key FROM job_leads")).scalar_one()
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) VALUES "
                       "(:s, 'job_fit', :k, 'Fit for this', '{\"version\": \"v\"}'::jsonb), "
                       "(:s, 'job_fit', 'p:other', 'Fit for another', '{\"version\": \"v\"}'::jsonb)"), {"s": sid, "k": key})
    careers.stage_fit(app_engine, sid)
    # Only the question Jev answered is taken back; one about a posting Jev has not read stays the agent's.
    assert [i.source_hash for i in _items(app_engine, sid) if i.kind == "job_fit"] == ["p:other"]


def test_a_posting_jev_rules_out_is_hidden_and_never_written_for(
        typesafe, owner_engine, app_engine, billing_engine, migrated_db):
    typesafe.gate = {**OPEN, "grad_ok": 0.03}
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _posted(boss, app_engine)
    careers.stage_fit(app_engine, sid)
    assert careers.stage(app_engine, sid) == 0
    assert not _items(app_engine, sid)


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_a_tailored_resume_set_at_two_pages_is_refused_by_name(
        typesafe, owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _posted(boss, app_engine)
    careers.stage_fit(app_engine, sid)
    careers.stage(app_engine, sid)
    item = next(i for i in _items(app_engine, sid) if i.kind == "tailored_resume")
    _tool(boss, tok, "get_item", {"id": str(item.id)})
    long = "\n".join(["- built models in a team of analysts"] * 150)
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": long})
    assert err and "pages and a tailored resume is one page" in json.dumps(out)


def test_one_busy_request_loses_only_its_own_posting():
    route = Route(busy="second")
    client = jev.Jev(KEY, post=route, sleep=NO_WAIT)
    p = scorer.Profile(field="Finance", places="New York", kinds=["internship"])
    got = jev.read_postings(client, p, ["The first posting.", "The second posting."], keep_going=True)
    assert got[0] == {**OPEN, "asks": []} and isinstance(got[1], jev.JevError) and got[1].status == 503
    with pytest.raises(jev.JevError):                  # without keep_going a failed request is raised, as before
        jev.read_postings(client, p, ["The second posting."])


def test_the_terms_are_the_postings_own_words_and_never_the_resumes():
    terms = careers.posting_terms(POSTING)
    assert "Tableau" in terms and "Python" in terms and len(terms) <= careers.TERMS_ASKED
    assert careers.posting_missing(["Tableau", "Python", 7], "Built models in Python.", ["Tableau dashboards"]) == []
    assert careers.posting_missing(["Tableau", "Python"], "Built models in Python.", []) == ["Tableau"]


def test_a_late_agent_answer_never_replaces_jevs_reading(
        typesafe, owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _posted(boss, app_engine)
    with student_scope(app_engine, sid) as c:
        key = c.execute(text("SELECT lead_key FROM job_leads")).scalar_one()
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status, claimed_until) "
                              "VALUES (:s, 'job_fit', :k, 'Fit', '{\"version\": \"agent/cut-v1/old\"}'::jsonb, 'claimed', "
                              "now() + interval '1 hour') RETURNING id"), {"s": sid, "k": key}).scalar_one()
    careers.stage_fit(app_engine, sid)
    careers.take_fit(app_engine, sid, item, {"grad_ok": 0.1, "sponsorship_ok": 1, "gpa_ok": 1, "fit": "weak",
                                             "fit_confidence": 0.9, "missing": []})
    with student_scope(app_engine, sid) as c:
        cut = c.execute(text("SELECT cut, cut_version FROM job_leads")).one()
    assert cut.cut_version.startswith(scorer.JEV_CUT_VERSION + "/") and "fit" not in cut.cut
    assert {i.kind for i in _items(app_engine, sid)} == {"tailored_resume", "application_answers"}


def test_with_jev_off_a_posting_jev_once_read_takes_the_agents_answer_and_is_not_asked_again(
        typesafe, monkeypatch, owner_engine, app_engine, billing_engine, migrated_db):
    """Ari's run in Claude, 2026-11-23: three Accenture fit questions came back after every answer. Jev had read
    those postings before it was switched off (2026-11-10); the agent's answer was kept off them as though Jev's
    were still the present reading, the question was deleted as answered, and the next staging asked it again."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _posted(boss, app_engine)
    careers.stage_fit(app_engine, sid)                       # Jev reads it
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT cut_version FROM job_leads")).scalar_one().startswith(scorer.JEV_CUT_VERSION + "/")
        c.execute(text("DELETE FROM work_items WHERE kind <> 'job_fit'"))
    monkeypatch.setattr(scorer, "JEV", None)                 # and is then switched off
    with student_scope(app_engine, sid) as c:                # the leads sorted again, as the student's agent sorts them
        c.execute(text("UPDATE job_leads SET score_version = :v"), {"v": scorer.Profile(**PROFILE).version()})
    assert careers.stage_fit(app_engine, sid) == 1
    (item,) = [i for i in _items(app_engine, sid) if i.kind == "job_fit"]
    careers.take_fit(app_engine, sid, item.id, {"grad_ok": 0.1, "sponsorship_ok": 1, "gpa_ok": 1, "fit": "weak",
                                                "fit_confidence": 0.9, "missing": []})
    with student_scope(app_engine, sid) as c:
        cut = c.execute(text("SELECT cut, cut_version FROM job_leads")).one()
    assert cut.cut["fit"] == "weak" and not cut.cut_version.startswith(scorer.JEV_CUT_VERSION + "/")
    assert careers.stage_fit(app_engine, sid) == 0
    assert not [i for i in _items(app_engine, sid) if i.kind == "job_fit"]


def test_a_question_that_changes_is_a_new_item_so_an_answer_to_the_old_one_is_refused(
        owner_engine, app_engine, billing_engine, migrated_db):
    """Train 105 review P3, then the gate on its first fix: the resume or the search changes, and the item was
    rewritten in place to ask the new question, so an agent that read the old one and answered after was kept as
    the answer to a question it never saw. A shared "claimed" mark could not tell readers apart: a second agent
    reading the new question let the first one's old answer through. The new question is a new item."""
    from tests.server.test_careers_pack import FIT
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _posted(boss, app_engine)
    assert careers.stage_fit(app_engine, sid) == 1
    (old,) = [i for i in _items(app_engine, sid) if i.kind == "job_fit"]
    assert not _tool(boss, tok, "get_item", {"id": str(old.id)})[1]     # agent A reads the question
    with student_scope(app_engine, sid) as c:                            # the resume changes under it
        c.execute(text("UPDATE resumes SET content_hash = 'another-resume'"))
    assert careers.stage_fit(app_engine, sid) == 1
    (new,) = [i for i in _items(app_engine, sid) if i.kind == "job_fit"]
    assert new.id != old.id and new.status == "queued"
    assert not _tool(boss, tok, "get_item", {"id": str(new.id)})[1]     # agent B reads the new one
    why, err = _tool(boss, tok, "submit_job_fit", {"id": str(old.id), **FIT})      # A answers the old one
    assert err and "changed" in why
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT cut FROM job_leads")).scalar_one() is None
    out, err = _tool(boss, tok, "submit_job_fit", {"id": str(new.id), **FIT})      # B's answer is the one kept
    assert not err and out["stored"]
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT cut->>'fit' FROM job_leads")).scalar_one() == "strong"
    assert careers.stage_fit(app_engine, sid) == 0, "the same question staged again is the same item, not a new one"


def test_write_it_anyway_reaches_the_writer(typesafe, owner_engine, app_engine, billing_engine, migrated_db):
    typesafe.gate = {**OPEN, "citizen_only": 0.7}                          # a doubt, so the job is a "check"
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _posted(boss, app_engine)
    careers.stage_fit(app_engine, sid)
    assert careers.stage(app_engine, sid) == 0
    with student_scope(app_engine, sid) as c:
        key = c.execute(text("SELECT lead_key FROM job_leads")).scalar_one()
    careers.write_now(app_engine, sid, key, anyway=True)
    items = {i.kind: i for i in _items(app_engine, sid)}
    for kind in ("tailored_resume", "application_answers"):
        assert items[kind].brief["format"].startswith(careers.ANYWAY) and careers.FIT_FIRST not in items[kind].brief["format"]


def test_a_failed_request_keeps_its_postings_fit_question(typesafe, owner_engine, app_engine, billing_engine, migrated_db):
    typesafe.busy = "Second Posting"
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _posted(boss, app_engine)
    careers.paste(app_engine, sid, "Second Posting\n" + POSTING, "")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET score = (SELECT score FROM job_leads WHERE score IS NOT NULL LIMIT 1), "
                       "score_version = (SELECT score_version FROM job_leads WHERE score IS NOT NULL LIMIT 1)"))
        keys = dict(c.execute(text("SELECT title, lead_key FROM job_leads")).all())
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                       "SELECT :s, 'job_fit', lead_key, 'Fit', '{\"version\": \"v\"}'::jsonb FROM job_leads"), {"s": sid})
    careers.stage_fit(app_engine, sid)
    left = [i.source_hash for i in _items(app_engine, sid) if i.kind == "job_fit"]
    assert left == [keys["Second Posting"]]                     # the busy one's question stays; the read one's goes
    with student_scope(app_engine, sid) as c:
        tried = c.execute(text("SELECT cut_tried_version FROM job_leads WHERE lead_key = :k"), {"k": keys["Second Posting"]}).scalar()
    assert tried is None                                        # not counted as tried: asked again at the next call


SECTION = ("Data Analyst Intern\nAcme, New York\n\nAbout the role\nYou will build reports for the Sales team.\n\n"
           "Required skills:\n- Tableau\n- Excel\n\nBenefits:\n- Lunch in New York")


def test_a_skill_listed_under_a_requirements_heading_is_refused_when_the_resume_lacks_it(
        typesafe, owner_engine, app_engine, billing_engine, migrated_db):
    typesafe.required = {"Tableau", "Excel"}
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    careers.paste(app_engine, sid, SECTION, "")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET score = CAST(:j AS jsonb), score_version = :v"),
                  {"j": json.dumps({"role": "internship", "role_confidence": 0.93, "in_field": 0.9, "place_ok": 0.95}),
                   "v": scorer.Profile(**PROFILE).version()})
    assert careers.posting_terms(SECTION) == ["Tableau", "Excel"]
    careers.stage_fit(app_engine, sid)
    careers.stage(app_engine, sid)
    item = next(i for i in _items(app_engine, sid) if i.kind == "tailored_resume")
    assert item.brief["missing"] == ["Tableau"]
    _tool(boss, tok, "get_item", {"id": str(item.id)})
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": "- Tableau\n- built models"})
    assert err and "Tableau" in json.dumps(out)


@pytest.mark.parametrize("down", ["busy", "timeout"])
def test_a_busy_jev_never_fails_the_agents_found_posting(down, typesafe, monkeypatch, owner_engine, app_engine,
                                                         billing_engine, migrated_db):
    """The posting the agent found is kept and its find answered whatever TypeSafe says; Jev reads it at the next
    call (OCR trial on PR 261, 2026-10-15: one timeout failed submit_posting after the posting was stored)."""
    from tests.server.test_careers_find_posting import URL, _stuck
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    key, = _stuck(boss, tok, app_engine, sid, "Software Engineering Intern")
    careers.stage_find(app_engine, sid)
    (item,) = [i for i in _items(app_engine, sid) if i.kind == "find_posting"]
    if down == "busy":
        typesafe.busy = "Tableau"
    else:
        def post(url, **kw):
            if "grad_ok" in kw["json"]["questions"]:
                raise httpx.ReadTimeout("TypeSafe took too long")
            return typesafe(url, **kw)
        monkeypatch.setattr(scorer, "JEV", jev.Jev(KEY, post=post, sleep=NO_WAIT))
    out, err = _tool(boss, tok, "submit_posting", {"id": str(item.id), "url": URL, "text": POSTING})
    assert not err and {k: v for k, v in out.items() if k != "careers_queue"} == {"stored": True, "staged": 0}, out  # careers_queue: one StudyBuddy connector (2026-11-22)
    with student_scope(app_engine, sid) as c:
        lead = c.execute(text("SELECT posting, cut, cut_tried_version FROM job_leads WHERE lead_key = :k"), {"k": key}).one()
    assert "Tableau" in lead.posting and lead.cut is None and lead.cut_tried_version is None
    typesafe.busy = None
    monkeypatch.setattr(scorer, "JEV", jev.Jev(KEY, post=typesafe, sleep=NO_WAIT))
    careers.stage_fit(app_engine, sid)
    careers.stage(app_engine, sid)
    assert {i.kind for i in _items(app_engine, sid)} == {"tailored_resume", "application_answers"}


def test_apply_has_a_doubted_job_written_and_skip_never_does(typesafe, owner_engine, app_engine, billing_engine,
                                                             migrated_db):
    """Apply on Up next (decision 2026-10-26) is the student's yes: the job is written though its check doubted it, at
    the press and by the night after; Skip keeps it from ever being written."""
    from tests.server.test_connector import _csrf
    typesafe.gate = {**OPEN, "citizen_only": 0.7}                          # a doubt, so the job is a "check"
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _posted(boss, app_engine)
    careers.stage_fit(app_engine, sid)
    assert careers.stage(app_engine, sid) == 0
    with student_scope(app_engine, sid) as c:
        key = c.execute(text("SELECT lead_key FROM job_leads")).scalar_one()
    r = boss.post("/careers/label", data={"csrf": _csrf(boss), "key": key, "label": "yes"})
    assert r.status_code == 303 and r.headers["location"] == f"/careers?s=new&view=list#{careers.anchor(key)}"
    items = {i.kind: i for i in _items(app_engine, sid)}
    assert set(items) == {"tailored_resume", "application_answers"}
    assert all(i.brief["format"].startswith(careers.ANYWAY) for i in items.values())
    assert "<summary>Being written (1)</summary>" in boss.get("/careers?s=apply").text
    # The night stages it as the press did, for a yes given before the job could be staged.
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM work_items WHERE kind IN ('tailored_resume', 'application_answers')"))
    assert careers.stage(app_engine, sid) == 2
    # Skip: never written, by the press, the night or Write it anyway.
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM work_items WHERE kind IN ('tailored_resume', 'application_answers')"))
    boss.post("/careers/label", data={"csrf": _csrf(boss), "key": key, "label": "no"})
    assert careers.stage(app_engine, sid) == 0 and careers.stage(app_engine, sid, anyway=key) == 0
    page = boss.get("/careers").text
    assert page.index("<details class=carhid") < page.index(f"id={careers.anchor(key)}>")
