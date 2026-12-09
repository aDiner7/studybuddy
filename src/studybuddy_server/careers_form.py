"""StudyBuddy reads a Greenhouse application form's questions before the sitting (plan 2026-10-13, step 13).

Greenhouse publishes each job's questions on its public job-board API
(`?questions=true`), the same host the board feed reads. Ashby and Lever do
not, so the student's agent reads their forms on the page at the start of the
sitting and hands the questions over (`take_read`, decision 2026-10-16, read all,
ask once, fill all). Each
question is sorted by its words, never by a model: one a standard answer
covers, one the resume carries, free text the drafted answers should answer,
a choice only the student can make, or one left on the form.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import date, datetime, timezone
from math import ceil, log2
from typing import Any
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import Engine, text

from studybuddy_server import boards, careers_knockout
from studybuddy_server.db import student_scope

log = logging.getLogger(__name__)

POSTING_HOSTS = {"boards.greenhouse.io", "job-boards.greenhouse.io"}
PER_NIGHT = 20            # forms read for one student in one night; the rest are read the nights after
HELD_PAGE = 50            # site-approved jobs looked at a night, for a voided yes to fill the night's slots
LABEL_CAP = 300
OPTIONS_CAP = 30
CHOICE = {"multi_value_single_select", "multi_value_multi_select"}
STANDARD_CHARS = 150      # longer, a label is a statement, not a standard question

# Each standard answer by the whole question, as forms word it, with punctuation gone (Codex, PR 226, two passes: a
# word inside a longer question, "authorized to work in Canada" or "work without sponsorship", is another question).
# A yes/no answer also needs the form's own options to be Yes and No. First match wins; anything else is not one.
TEXT, YES_NO = {"input_text", "textarea"}, {"input_text", "multi_value_single_select", "boolean"}
_YES_NO_KEYS = {"authorised_to_work_in_the_us", "needs_visa_sponsorship", "willing_to_relocate"}
_STANDARD = tuple((re.compile(p), key, kinds) for p, key, kinds in (
    # The student gave a phone, not a mobile: a mobile question is theirs (Codex, PR 226 pass 5).
    (r"phone( number)?", "phone", TEXT),
    (r"linkedin( profile)?( url| link)?", "linkedin", TEXT),
    # No website, portfolio or GitHub question: the student gave one "GitHub or portfolio" link, which cannot say
    # which of those it is (Codex, PR 226 pass 6). Those are left for the student.
    (r"(are you )?(legally )?(work )?(eligible|authori[sz]ed) to work( lawfully)? in the (us|u s|united states)"
     r"( of america)?", "authorised_to_work_in_the_us", YES_NO),
    # "Now or in the future", as the student was asked: a now-only question is another one (Codex, PR 226 pass 3).
    (r"(will|do) you (now or in the future|now or at any time in the future) require (visa )?sponsorship"
     r"( to work| in order to work)?( in the (us|u s|united states))?", "needs_visa_sponsorship", YES_NO),
    # Salary only: total compensation (bonus, equity) is another question (Codex, PR 226 pass 4).
    (r"(desired |expected )?salary( expectations?)?", "salary", TEXT),
    # "School", as the student was asked: a university or college question names a kind they did not say (pass 7).
    (r"school( name)?", "school", TEXT),
    # Text only: the student said "Bachelor's", and a list offering BS and BA would make the agent choose (in-house
    # review, 2026-10-13).
    (r"degree( type)?", "degree", TEXT),
    (r"major|discipline|field of study", "major", TEXT),
    (r"(expected )?graduation date|when do you (expect to )?graduate", "graduation_date", TEXT),
    (r"earliest start date|when (can|could) you start|(date )?available to start", "earliest_start_date", TEXT),
    (r"(are you )?(willing|open) to relocate( for this (role|position|job))?", "willing_to_relocate", YES_NO),
    # How they heard of the job, not of the company ("about us"): a friend may have named the company (pass 5).
    (r"how did you (hear|find out|learn) (about|of) this (job|role|position|opportunity)", "how_did_you_hear", TEXT),
    # A city, as asked: a bare "location" may want a state or country too (Codex, PR 226 pass 7).
    (r"(current )?city|location city", "city", TEXT),
))
# A legal name is not the resume's to give: it may be a shortened or preferred one (Codex, PR 226 pass 4).
_RESUME = re.compile(r"(first|last|full) name|e ?mail( address)?|resume( cv)?|cv")
_WORKED = re.compile(r"\b(worked|employed|work)\b.*\b(for|at|by)\b.*\b(before|previously|ever|currently)\b|"
                     r"\bever (worked|been employed)\b")
_DRAFT = ("why", "describe", "tell us", "what interests", "what excites", "cover letter")


def api_url(posting_url: str | None) -> str | None:
    """The public questions address for a Greenhouse posting, built from its slug and job number only, or None."""
    if not posting_url:
        return None
    parts = urlsplit(posting_url)
    if parts.scheme != "https" or parts.hostname not in POSTING_HOSTS:
        return None
    path = [p for p in parts.path.split("/") if p]
    if len(path) != 3 or path[1] != "jobs":
        return None
    slug, job = path[0].lower(), path[2]
    if not boards.SLUG.fullmatch(slug) or len(slug) > boards.SLUG_CHARS or not job.isdigit() or len(job) > 20:
        return None
    jid = parse_qs(parts.query).get("gh_jid")
    if jid and jid[0] != job:
        return None
    return f"https://{boards.HOSTS['greenhouse']}/v1/boards/{slug}/jobs/{job}?questions=true"


def _plain(words: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", words.lower()).split())


def _kind(label: str, types: list[str], options: list[str], required: bool) -> tuple[str, str | None]:
    low = _plain(label)
    choice = bool(CHOICE & set(types)) or "boolean" in types
    yes_no = not options or {o.lower() for o in options} <= {"yes", "no"}
    # A long label is the employer's own statement (a disclosure, a consent): never matched to anything StudyBuddy holds,
    # the resume included (Codex, PR 226). A choice there is the student's.
    if len(low) > STANDARD_CHARS:
        return ("student", None) if choice and required else ("leave", None)
    if _RESUME.fullmatch(low) and "multi_value_single_select" not in types:
        return "resume", None
    # "Have you worked here before?" is always the student's (Ari, 2026-10-13: no match of names proves they did not).
    if _WORKED.search(low):
        return ("student", None) if choice else ("leave", None)
    for pattern, key, kinds in _STANDARD:
        if pattern.fullmatch(low) and set(types) & kinds and (key not in _YES_NO_KEYS or yes_no):
            return "standard", key
    if "input_file" in types:
        return "leave", None
    if choice:
        return ("student", None) if required else ("leave", None)
    if "textarea" in types or any(w in low for w in _DRAFT):
        return "draft", None
    return "leave", None


def sort(data: Any) -> list[dict]:
    """The form's questions as StudyBuddy keeps them: label, required, kind, the standard key, and a choice's options."""
    out = []
    for q in (data.get("questions") if isinstance(data, dict) else None) or []:
        if not isinstance(q, dict) or not isinstance(q.get("label"), str) or not q["label"].strip():
            continue
        fields = [f for f in q.get("fields") or [] if isinstance(f, dict)]
        types = [f.get("type") for f in fields if isinstance(f.get("type"), str)]
        options = [v["label"].strip()[:LABEL_CAP] for f in fields for v in f.get("values") or []
                   if isinstance(v, dict) and isinstance(v.get("label"), str) and v["label"].strip()][:OPTIONS_CAP]
        label = " ".join(q["label"].split())[:LABEL_CAP]
        required = q.get("required") is True
        kind, key = _kind(label, types, options, required)
        item = {"label": label, "required": required, "kind": kind}
        if key:
            item["key"] = key
        if kind == "student":
            item["options"] = options
        out.append(item)
    return out


# A job the student approved on StudyBuddy's site: its form is not read by the night, whose questions would void the yes
# unseen (train 5 review). The agent's read (take_read) refuses while the yes stands and reads it once it is void.
NOT_APPROVED = "AND (approval->>'site') IS DISTINCT FROM 'true' "


def turns(count: int) -> int:
    """Nights a student's held jobs take to be looked at, at most a page a night. A power of two, so the turns nest:
    however the count moves, a job is looked at within the longest turn the count reached (train 11 review). The
    rounding can nearly double a wait: 101 held jobs take 4 nights and load about 25 packs a night."""
    return 2 ** ceil(log2(max(1, count / HELD_PAGE)))


def read(engine: Engine, sid: uuid.UUID, get: boards.Get | None = None, night: int | None = None) -> int:
    """Read the questions of this student's Greenhouse jobs not yet read, PER_NIGHT at most: how many were kept.
    Run by the night before staging, never on a request. A board that cannot be reached is tried again tomorrow."""
    get = get or boards.getter()
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            "SELECT lead_key, posting_url FROM job_leads WHERE student_id = :s AND posting_source = 'board' "
            "AND form IS NULL AND sent_at IS NULL AND posting_url LIKE 'https://%greenhouse.io/%' " + NOT_APPROVED +
            "ORDER BY received_at DESC NULLS LAST LIMIT :n"), {"s": sid, "n": PER_NIGHT}).all()
        # In the slots left, a site-approved job whose yes is already void (train 6 review): the pack says which, and
        # the write below holds only while the approval is the one read here. Only the pack can tell, so a student's
        # held jobs take turns, at most a page a night (train 9 and 10 reviews): newer jobs whose yes stands cannot take
        # the slots every night (train 7 review), and hundreds of them do not have every pack loaded every night.
        voided: list = []
        if len(rows) < PER_NIGHT:
            from studybuddy_server import answers        # answers imports this module
            jobs = ("job_leads WHERE student_id = :s AND posting_source = 'board' AND form IS NULL AND sent_at IS NULL "
                    "AND closed_at IS NULL AND posting_url LIKE 'https://%greenhouse.io/%' AND (approval->>'site') = 'true' ")
            taking = turns(c.execute(text("SELECT count(*) FROM " + jobs), {"s": sid}).scalar())
            held = c.execute(text(
                "SELECT lead_key, posting_url, approval FROM " + jobs + "AND mod(abs(hashtext(lead_key)::bigint), :t) = :d "
                "ORDER BY received_at DESC NULLS LAST, lead_key DESC LIMIT :n"),
                {"s": sid, "t": taking, "d": (date.today().toordinal() if night is None else night) % taking,
                 "n": 2 * HELD_PAGE}).all()
            try:
                got = answers.packs(c, sid, [h.lead_key for h in held], "") if held else {}
            except answers.Refused:
                got = {}
            voided = [h for h in held if h.lead_key in got and not isinstance(got[h.lead_key], answers.Refused)
                      and got[h.lead_key]["approval"] != "approved"][:PER_NIGHT - len(rows)]
    kept = 0
    for r in [*rows, *voided]:
        url = api_url(r.posting_url)
        if url is None:
            continue
        try:
            body = get(url)
        except (boards.Unreachable, ValueError):
            log.info("careers: a form's questions could not be read tonight")
            continue
        try:
            data = json.loads(body) if body is not None else None
        except ValueError:
            continue
        # A posting gone (404) is kept as read with no questions, so it is not asked for every night.
        form = {"read_at": datetime.now(timezone.utc).isoformat(), "questions": sort(data) if data else []}
        with student_scope(engine, sid) as c:
            # Approved (again) since the pick: left as it is, as the pick would have left it.
            still = "AND approval = CAST(:a AS jsonb) " if getattr(r, "approval", None) else NOT_APPROVED
            if not c.execute(text("UPDATE job_leads SET form = CAST(:f AS jsonb) WHERE student_id = :s AND lead_key = :k "
                                  "AND form IS NULL " + still + "RETURNING 1"),
                             {"s": sid, "k": r.lead_key, "f": json.dumps(form),
                              "a": json.dumps(getattr(r, "approval", None))}).first():
                continue
            _brief_drafts(c, sid, r.lead_key, form)
            # Registered, the questions are screened against the student's facts at once (decision
            # 2026-11-08): the record is on the job before any pack work is staged for it.
            careers_knockout.refresh(c, sid, r.lead_key)
        kept += 1
    return kept


def _brief_drafts(c: Any, sid: uuid.UUID, key: str, form: dict) -> None:
    """Answers staged before the form was read (a busy board, the night's cap) are briefed with its questions now, if
    the agent has not written them yet (Codex, PR 226)."""
    if drafts(form):
        c.execute(text("UPDATE work_items w SET brief = w.brief || CAST(:b AS jsonb) WHERE w.student_id = :s "
                       "AND w.kind = 'application_answers' AND w.source_hash = :k AND NOT EXISTS "
                       "(SELECT 1 FROM submissions x WHERE x.item_id = w.id)"),
                  {"s": sid, "k": key, "b": json.dumps({"form_questions": drafts(form)})})


# What the agent reads off an Ashby or Lever form, as the Greenhouse API's field types, so one sorter reads both.
TYPES = {"text": "input_text", "textarea": "textarea", "single": "multi_value_single_select",
         "multi": "multi_value_multi_select", "yes_no": "boolean", "file": "input_file"}
QUESTIONS_CAP = 80


def take_read(engine: Engine, sid: uuid.UUID, key: str, questions: list[dict]) -> dict:
    """The questions the student's agent read on one job's form (decision 2026-10-16, read all, ask once, fill all),
    sorted as a Greenhouse form's are and kept, so the student is asked theirs once before any form is filled. Only
    for a job StudyBuddy hands over to fill, on the employer's own board and not yet sent. A form StudyBuddy already read is
    kept as it is: its questions came from the employer's own API. Returns what the student is still to answer.
    Raises ValueError, with words the agent can act on."""
    from studybuddy_server import answers        # answers imports this module
    if not isinstance(questions, list) or not questions or len(questions) > QUESTIONS_CAP:
        raise ValueError(f"questions is a list of the form's questions, 1 to {QUESTIONS_CAP}")
    shaped = []
    for q in questions:
        if not isinstance(q, dict) or q.get("type") not in TYPES or not isinstance(q.get("label"), str):
            raise ValueError("each question has a `label` and a `type`, one of " + ", ".join(TYPES))
        # Sorted whole or not at all (Codex, 2026-10-16): a label cut to LABEL_CAP could lose the words ("without
        # needing sponsorship") that make it the student's, and be answered from `standard`.
        if not " ".join(q["label"].split()) or len(" ".join(q["label"].split())) > LABEL_CAP:
            raise ValueError(f"a question's `label` is its words as the form shows them, 1 to {LABEL_CAP} characters")
        options = q.get("options") or []
        if not isinstance(options, list) or not all(isinstance(o, str) for o in options):
            raise ValueError("a question's `options` are the words of each choice, as the form shows them")
        if q["type"] == "yes_no" and not options:
            options = ["Yes", "No"]
        shaped.append({"label": q["label"].replace("\x00", ""), "required": q.get("required") is True,
                       "fields": [{"type": TYPES[q["type"]], "values": [{"label": o.replace("\x00", "")} for o in options]}]})
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT posting_url, posting_source, sent_at, form, approval FROM job_leads "
                             "WHERE student_id = :s AND lead_key = :k FOR UPDATE"), {"s": sid, "k": key}).first()
        if row is None:
            raise ValueError("there is no such job: give the lead from get_application")
        if not answers._employers(row.posting_url, row.posting_source) or row.sent_at is not None:
            raise ValueError("this job is not one StudyBuddy hands over to fill: read only the forms get_application gave you")
        form = row.form
        if not (form and form.get("questions")):
            # A form read now adds its questions to an approved job's answers and would void the yes unseen (train 4
            # review): refused, so the student's yes holds.
            if _yes_stands(c, sid, key, row.approval):
                raise ValueError(APPROVED)
            form = {"read_at": datetime.now(timezone.utc).isoformat(), "by": "agent", "questions": sort({"questions": shaped}),
                    "said": (form or {}).get("said") or {}}
            c.execute(text("UPDATE job_leads SET form = CAST(:f AS jsonb) WHERE student_id = :s AND lead_key = :k"),
                      {"s": sid, "k": key, "f": json.dumps(form)})
            _brief_drafts(c, sid, key, form)
            careers_knockout.refresh(c, sid, key)        # screened as they are registered (decision 2026-11-08)
    return {"lead_key": key, "questions": len(form.get("questions") or []), "ask_student": asks(form)}


def asks(form: dict | None) -> list[dict]:
    """The questions on this form only the student can answer and has not: their place in the form, label, options."""
    said = (form or {}).get("said") or {}
    return [{"q": i, "label": q["label"], "options": q.get("options") or []}
            for i, q in enumerate((form or {}).get("questions") or [])
            if q.get("kind") == "student" and str(i) not in said]


def drafts(form: dict | None) -> list[str]:
    """The form's free-text questions, for the drafted answers to answer."""
    return [q["label"] for q in (form or {}).get("questions") or [] if q.get("kind") == "draft"]


APPROVED = ("the student approved this application with its answers as they are, on StudyBuddy's site: its form and "
            "answers are not changed now, or the yes would no longer hold")


def _yes_stands(c: Any, sid: uuid.UUID, key: str, approval: dict | None) -> bool:
    """Whether the student's yes on StudyBuddy's site still holds for this job's answers, under the caller's row lock. Builds
    the pack only for a site approval, so other jobs cost no query."""
    from studybuddy_server import answers        # answers imports this module
    if (approval or {}).get("site") is not True:
        return False
    try:
        return answers.pack(c, sid, key, "")["approval"] == "approved"
    except answers.Refused as exc:
        # Careers off: the yes cannot be checked, so it is kept (train 6 review). Any other refusal holds no yes.
        return exc.logged == "careers off"


def answer(engine: Engine, sid: uuid.UUID, key: str, given: dict) -> dict:
    """Keep the student's answers to their job's own questions, each one of the question's options. Raises ValueError."""
    if not isinstance(given, dict) or not given or len(given) > OPTIONS_CAP:
        raise ValueError("answers is an object of a question's `q` to the option the student chose")
    from studybuddy_server import answers        # answers imports this module
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT form, posting_url, posting_source, sent_at, approval FROM job_leads "
                             "WHERE student_id = :s AND lead_key = :k FOR UPDATE"), {"s": sid, "k": key}).first()
        # Only a job StudyBuddy still hands over to fill, checked under the row lock the write holds (Codex, 2026-10-16).
        if row is not None and (not answers._employers(row.posting_url, row.posting_source) or row.sent_at is not None):
            raise ValueError("this job is not one StudyBuddy hands over to fill, or it was already sent")
        # Not a job the student approved with these answers: a changed one would void the yes unseen (train 3 review).
        if row is not None and _yes_stands(c, sid, key, row.approval):
            raise ValueError(APPROVED)
        form = row.form if row is not None else None
        if not form:
            raise ValueError("StudyBuddy has not read this job's form")
        questions = form.get("questions") or []
        said = dict(form.get("said") or {})
        for q, option in given.items():
            i = int(q) if isinstance(q, str) and q.isdigit() else -1
            if not 0 <= i < len(questions) or questions[i].get("kind") != "student":
                raise ValueError(f"{q} is not one of this form's questions for the student")
            if option not in (questions[i].get("options") or []):
                raise ValueError(f"the answer to {q} is one of its options, as the student chose it")
            said[str(i)] = option
        c.execute(text("UPDATE job_leads SET form = form || CAST(:f AS jsonb) WHERE student_id = :s AND lead_key = :k"),
                  {"s": sid, "k": key, "f": json.dumps({"said": said})})
    return {"lead_key": key, "kept": len(given), "still_to_ask": len(asks({**form, "said": said}))}


def for_pack(form: dict | None, standard: dict) -> list[dict] | None:
    """Each question with where its answer comes from, for the agent; None when the form was not read ahead."""
    if not form or not form.get("questions"):
        return None
    said = form.get("said") or {}
    out = []
    for i, q in enumerate(form["questions"]):
        item = {"label": q["label"], "required": q.get("required", False)}
        kind = q.get("kind")
        if kind == "standard" and q.get("key") in standard:
            item["from"] = f"standard.{q['key']}"
        elif kind == "resume":
            item["from"] = "resume"
        elif kind == "draft":
            # Answers written before the form was read may not answer it (Codex, PR 226).
            item["from"] = "answers, where they answer this question; else leave it"
        elif kind == "student" and str(i) in said:
            item["from"], item["answer"] = "the student, in StudyBuddy", said[str(i)]
        elif kind == "student":
            item["from"] = "the student: leave it"
            # Its place and choices, so a sitting can ask it and send the answer by `q` (Codex, 2026-10-16).
            item["q"], item["options"] = i, q.get("options") or []
        else:
            item["from"] = "leave it"
        out.append(item)
    return out
