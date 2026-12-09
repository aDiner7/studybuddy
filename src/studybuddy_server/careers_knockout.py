"""A form is screened for knock-outs before any pack is written (decision 2026-11-08).

A job's form can ask things the student's stored answers already settle
against them: a graduation window they fall outside, work without
sponsorship when they will need it. Until now those questions were met
at fill time, after the fit was judged and the pack written, and nothing
compared them with the student's facts in between. The screen runs when
a form's questions are registered (careers_form.read and take_read) and
again wherever a pack would be written or handed over (submit_job_fit,
_submit for a tailored resume or the application answers, and
get_application), always from the questions and facts as they now stand,
never from the stored record — a screen is cheap, and a stale one would
be a second source of truth.

Three tiers, and the bar for the first is high. A question **blocks**
only where its words state a requirement in one of the narrow shapes
below, the student's fact for it is stored and unambiguous, and the two
clearly conflict: no pack artefact is written for that job while a block
stands. A question the screen can place in a category but cannot settle
— the wording is looser, or no fact is held — **flags**: the pack goes
out with it named in `needs_student_eyes`, quoted, for the student to
read. Everything else is **clear**, and the pack says so, with what was
checked: a screen that ran and found nothing is a result, not an absence.

Facts are read from what StudyBuddy already holds: the student's standard
answers (preferences.careers_answers: authorised, sponsorship, relocate,
city, state, graduation) and their search (preferences.careers_profile:
graduating). Two stores hold no fact and the screen never invents one:
StudyBuddy keeps no citizenship or clearance fact anywhere (the standard
answers hold none by design), so those questions can only flag, never
block; and it keeps school and degree as form answers, not an enrolment
fact, so enrolment questions flag too. Citizenship is never read off
the work-authorisation answer.

Matching is patterns over the question's plain words, in the spirit of
careers_form's sorter and the deadline extractor: a small set of
explicit phrasings per category. A question outside every pattern is
not screened at all. No model is consulted.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import Engine, text

from studybuddy_server.db import student_scope

_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")
_MONTH_NO = {name: i + 1 for i, name in enumerate(_MONTHS)}


def _plain(words: str) -> str:
    """A question's words as the sorter reads them, keeping a year's '+' (\"2029+\")."""
    return " ".join(re.sub(r"[^a-z0-9+]+", " ", (words or "").lower()).split())


def _graduation(raw: Any) -> tuple[int, int | None] | None:
    """A stored graduation (\"May 2029\", as the student wrote it, or a bare year) as (year, month or None)."""
    if not isinstance(raw, str):
        return None
    plain = _plain(raw)
    m = re.search(r"\b(" + "|".join(_MONTHS) + r")\s+(\d{4})\b", plain)
    if m:
        return int(m.group(2)), _MONTH_NO[m.group(1)]
    m = re.search(r"\b(19|20)\d\d\b", plain)
    return (int(m.group(0)), None) if m else None


def _grad_words(g: tuple[int, int | None]) -> str:
    year, month = g
    return f"{_MONTHS[month - 1].title()} {year}" if month else str(year)


def facts(kept: dict | None, profile: dict | None) -> dict:
    """The screened facts, from the student's stored answers and search alone. A yes/no the student left
    blank (\"leave it for me to answer\" is a choice on their answers page) is no fact: it can flag a
    question, never block one. Graduation sits in two stores — the answers' date and the search's — and
    counts as a fact only where they agree on the year; where they disagree it is named as disagreeing,
    so a block never rests on one of two different dates."""
    kept, profile = kept or {}, profile or {}

    def said(name: str) -> str:
        return kept.get(name) if kept.get(name) in ("yes", "no") else ""

    out: dict[str, Any] = {"authorised": said("authorised"), "sponsorship": said("sponsorship"),
                           "relocate": said("relocate"), "city": _plain(kept.get("city") or ""),
                           "state": _plain(kept.get("state") or "")}
    found = [g for g in (_graduation(kept.get("graduation")), _graduation(profile.get("graduating"))) if g]
    years = {g[0] for g in found}
    out["graduation"] = None
    out["graduation_disagrees"] = len(years) > 1
    if len(years) == 1:
        month = next((g[1] for g in found if g[1] is not None), None)
        out["graduation"] = (next(iter(years)), month)
    return out


# --- the patterns, per category -------------------------------------------------------------
# Each is an explicit shape, matched on the question's plain words. Anything looser is at most a flag,
# and only where the category itself is plainly the question's subject.

_CITIZEN = re.compile(r"\b(us|u s|united states) citizen(ship)?\b|\bcitizenship\b|\bcitizen of\b|"
                      r"\bsecurity clearance\b|\bsecret clearance\b|\btop secret\b|\bpublic trust clearance\b")
_SPONSOR_WORD = re.compile(r"\bsponsor")
_SPONSOR_NO = re.compile(r"\b(does not|do not|will not|cannot|can not|unable to) (offer |provide )?sponsor\w*\b|"
                         r"\bno (visa )?sponsorship\b|\bsponsorship (is )?not (available|offered|provided)\b|"
                         r"\bwithout (visa )?sponsorship\b")
_AUTHORISED = re.compile(r"\bauthori[sz]ed to work\b|\bauthori[sz]ation to work\b|\bwork authori[sz]ation\b|"
                         r"\blegally authori[sz]ed\b|\beligible to work\b|\beligibility to work\b")
_OTHER_COUNTRY = re.compile(r"\bcanada\b|\bcanadian\b|\buk\b|\bunited kingdom\b|\baustralia\b|\beurope\b")
_GRAD_BY = re.compile(r"\bgraduat\w* (by|before|no later than|on or before) (?:(" + "|".join(_MONTHS) +
                      r") )?(\d{4})\b")
_GRAD_END_OF = re.compile(r"\bgraduat\w* (by|before) the end of (\d{4})\b")
_CLASS_OF = re.compile(r"\bclass of (\d{4})\b")
_GRADUATED = re.compile(r"\balready graduated\b|\bhave you graduated\b|\bgraduated already\b|"
                        r"\bcompleted (your |the )?degree\b|\bdegree (already )?completed\b")
_YEAR_OPTION = re.compile(r"(?:(spring|summer|fall|autumn|winter) )?(\d{4})(\+)?")
_CLASS_OPTION = re.compile(r"class of (\d{4})")
_GRAD_LABEL = re.compile(r"\bgraduat|\bclass of\b|\bdegree\b|\bschool year\b")
_ENROLLED = re.compile(r"\bcurrently enrolled\b|\benrolled (in|at) (a |an |the )?(university|college|school|program|institution)\b|"
                       r"\benrolled student\b|\bcurrent student\b|\bcurrently a student\b|\bcurrently attending\b|"
                       r"\bpursuing (a |an |your )?(degree|bachelor|master|phd)\b|\bmust be a (current )?student\b|"
                       r"\bstudent status\b")
_RELOCATE_REQUIRED = re.compile(r"\brelocation (is )?required\b|\bmust relocate\b|\brequired to relocate\b|"
                                r"\bmust be willing to relocate\b|\brelocation is a requirement\b")
_PLACE_REQUIRED = re.compile(r"\b(must be|must currently be|required to be|currently) (located|based|living|residing) in "
                             r"([a-z ]+?)( for | to |$)")


def _conflict(q: int, label: str, category: str, requirement: str, fact: str) -> dict:
    return {"q": q, "label": label, "category": category, "requirement": requirement, "fact": fact}


def _flag(q: int, label: str, category: str, reason: str) -> dict:
    return {"q": q, "label": label, "category": category, "reason": reason}


def _evaluate(i: int, q: dict, f: dict, today: date) -> tuple[str | None, dict | None, bool]:
    """One stored question against the facts: (its category or None, a conflict or flag or None, whether
    the finding is a conflict). Categories are tried in an order that puts the most specific words first,
    and a question yields at most one finding."""
    label = q.get("label") or ""
    plain = _plain(label)
    key = q.get("key")

    # Citizenship and clearance: no fact is held anywhere, so these can only ever flag.
    if _CITIZEN.search(plain):
        return "citizenship", _flag(i, label, "citizenship",
                                    "StudyBuddy holds no citizenship or clearance fact for the student — it is never "
                                    "read off the work-authorisation answer — so this question is theirs to read."), False

    # Sponsorship: the question alone does not say whether this employer sponsors. Where its own words
    # say sponsorship is not there (or that the job is worked without it), a student who will need it
    # is ruled out; where they do not, that same fact only flags.
    if key == "needs_visa_sponsorship" or _SPONSOR_WORD.search(plain):
        explicit = bool(_SPONSOR_NO.search(plain))
        need = f["sponsorship"]
        if not need:
            return "sponsorship", _flag(i, label, "sponsorship",
                                        "The student's sponsorship answer is not recorded, so StudyBuddy cannot "
                                        "screen this question."), False
        if need == "yes" and explicit:
            return "sponsorship", _conflict(i, label, "sponsorship",
                                            "to work without sponsorship: this employer does not sponsor",
                                            "will need visa sponsorship"), True
        if need == "yes":
            return "sponsorship", _flag(i, label, "sponsorship",
                                        "The form asks about sponsorship and the student's stored answer is "
                                        "that they will need it; the question does not say whether this "
                                        "employer sponsors, so it is theirs to read."), False
        return "sponsorship", None, False

    # Work authorisation: to be hired in the US at all the answer has to be yes, so the question's
    # existence is the requirement. Another country's question is not this screen's.
    if key == "authorised_to_work_in_the_us" or (_AUTHORISED.search(plain) and not _OTHER_COUNTRY.search(plain)):
        may = f["authorised"]
        if may == "no":
            return "work_authorisation", _conflict(i, label, "work_authorisation",
                                                   "legal authorisation to work in the United States",
                                                   "not authorised to work in the United States"), True
        if not may:
            return "work_authorisation", _flag(i, label, "work_authorisation",
                                               "The student's work-authorisation answer is not recorded, so "
                                               "StudyBuddy cannot screen this question."), False
        return "work_authorisation", None, False

    # Graduation, in the shapes that state a requirement: a date to graduate by, already graduated, a
    # class year named, or a choice whose every option is a graduation year.
    by = _GRAD_BY.search(plain)
    end_of = None if by else _GRAD_END_OF.search(plain)
    deadline = None
    if by:
        deadline = (int(by.group(3)), _MONTH_NO[by.group(2)] if by.group(2) else None)
    elif end_of:
        deadline = (int(end_of.group(2)), 12)
    graduated = bool(_GRADUATED.search(plain))
    class_of = _CLASS_OF.search(plain)
    years = _year_options(q.get("options") or []) if _GRAD_LABEL.search(plain) else None
    if deadline or graduated or class_of or years is not None:
        grad, disagree = f["graduation"], f["graduation_disagrees"]
        if disagree:
            return "graduation", _flag(i, label, "graduation",
                                       "The student's two stored graduation dates disagree, so StudyBuddy will "
                                       "not screen this question against either."), False
        if grad is None:
            return "graduation", _flag(i, label, "graduation",
                                       "The student's graduation date is not recorded, so StudyBuddy cannot "
                                       "screen this question."), False
        words = _grad_words(grad)
        if deadline:
            dy, dm = deadline
            late = grad[0] > dy or (grad[0] == dy and dm is not None and grad[1] is not None and grad[1] > dm)
            if late:
                want = f"graduating by {_grad_words((dy, dm))}" if dm else f"graduating by {dy}"
                return "graduation", _conflict(i, label, "graduation", want, f"graduates {words}"), True
            return "graduation", None, False
        if graduated:
            # Not yet graduated only where that is clear: a future year, or this year with a stored
            # month still to come. A past date, or this year with no month to judge by, does not block.
            not_yet = grad[0] > today.year or (grad[0] == today.year and grad[1] is not None
                                               and grad[1] > today.month)
            if not_yet:
                return "graduation", _conflict(i, label, "graduation", "already graduated",
                                               f"graduates {words}"), True
            return "graduation", None, False
        if class_of:
            if grad[0] != int(class_of.group(1)):
                return "graduation", _flag(i, label, "graduation",
                                           f"The posting names the class of {class_of.group(1)} and the student "
                                           f"graduates {words}; its words do not say whether another class year "
                                           "is accepted, so it is theirs to read."), False
            return "graduation", None, False
        # A choice of graduation years, every option one: the student must be able to answer it truly.
        if years and not any(y == grad[0] or (plus and grad[0] >= y) for y, plus in years):
            listed = ", ".join(str(y) + ("+" if plus else "") for y, plus in years)
            return "graduation", _conflict(i, label, "graduation",
                                           f"a graduation year among {listed}", f"graduates {words}"), True
        return "graduation", None, False

    # Enrolment: school and degree are kept as form answers, not as an enrolment fact with a date, so
    # these flag and never block.
    if _ENROLLED.search(plain):
        return "enrolment", _flag(i, label, "enrolment",
                                  "StudyBuddy holds no enrolment fact for the student — their school and degree "
                                  "are kept as form answers, not as an enrolment fact — so this question is "
                                  "theirs to read."), False

    # Location and relocation: a place is compared only as the student wrote their own, word for word;
    # anything fuzzier flags. The plain relocate question states no requirement by itself.
    place = _PLACE_REQUIRED.search(plain)
    if place or _RELOCATE_REQUIRED.search(plain) or key == "willing_to_relocate" or "relocat" in plain:
        move = f["relocate"]
        if _RELOCATE_REQUIRED.search(plain):
            if move == "no":
                return "location", _conflict(i, label, "location", "relocation to this job's place",
                                             "not willing to relocate"), True
            if not move:
                return "location", _flag(i, label, "location",
                                         "This job requires relocation and the student's relocation answer "
                                         "is not recorded."), False
            return "location", None, False
        if place:
            named = place.group(3).strip()
            mine = {f["city"], f["state"], (f["city"] + " " + f["state"]).strip()} - {""}
            if named in mine:
                return "location", None, False
            if not mine:
                return "location", _flag(i, label, "location",
                                         "This job names where the student must be, and StudyBuddy holds no city "
                                         "or state of theirs to compare it with."), False
            if move == "no":
                return "location", _conflict(i, label, "location", f"to be in {named.title()}",
                                             f"in {f['city'].title() or f['state'].title()}, and not willing "
                                             "to relocate"), True
            if not move:
                return "location", _flag(i, label, "location",
                                         f"This job names {named.title()} and the student's is "
                                         f"{(f['city'] or f['state']).title()}, with no relocation answer "
                                         "recorded."), False
            return "location", None, False
        if not move:
            return "location", _flag(i, label, "location",
                                     "The student's relocation answer is not recorded, so StudyBuddy cannot "
                                     "screen this question."), False
        return "location", None, False

    return None, None, False


def _year_options(options: list) -> list[tuple[int, bool]] | None:
    """A choice's options read as graduation years: [(year, open_ended)], or None when the choice is not
    plainly that — fewer than two options, or any option that is not a year (an \"Other\" among years
    makes the question answerable in a way the screen cannot judge, so it is not screened)."""
    if len(options) < 2:
        return None
    out = []
    for o in options:
        plain = _plain(str(o))
        m = _YEAR_OPTION.fullmatch(plain) or _CLASS_OPTION.fullmatch(plain)
        if not m:
            return None
        year = int(m.group(2)) if m.re is _YEAR_OPTION else int(m.group(1))
        out.append((year, bool(m.group(3)) if m.re is _YEAR_OPTION else False))
    return out


def _overridden(finding: dict, overrides: list) -> bool:
    """Whether an override the student gave covers this conflict: the same question, category, label
    and requirement — a re-read form whose words moved is a new question the student has not seen."""
    return any(o_cf.get("q") == finding["q"] and o_cf.get("category") == finding["category"]
               and o_cf.get("label") == finding["label"] and o_cf.get("requirement") == finding["requirement"]
               for entry in overrides for o_cf in entry.get("conflicts") or [])


def screen(questions: list, f: dict, overrides: list | None = None, today: date | None = None) -> dict:
    """The screen of one form's stored questions against the facts: the pure pass every run makes.
    `overrides` are the student's recorded overrides on this job; a conflict one covers is set aside
    under `overridden`, named, never silently dropped."""
    today = today or date.today()
    conflicts, flags, categories = [], [], set()
    for i, q in enumerate(questions or []):
        category, finding, is_conflict = _evaluate(i, q, f, today)
        if category:
            categories.add(category)
        if finding:
            (conflicts if is_conflict else flags).append(finding)
    live = [cf for cf in conflicts if not _overridden(cf, overrides or [])]
    aside = [cf for cf in conflicts if _overridden(cf, overrides or [])]
    return {"state": "blocked" if live else "flagged" if flags else "clear",
            "at": datetime.now(timezone.utc).isoformat(),
            "checked": {"questions": len(questions or []), "categories": sorted(categories)},
            "conflicts": live, "flags": flags, "overridden": aside}


def public(got: dict) -> dict:
    """The screen as a pack or an answer carries it: what was checked, what conflicts, what needs the
    student's eyes, and what they have already overridden."""
    return {"state": got["state"], "at": got["at"], "checked": got["checked"], "conflicts": got["conflicts"],
            "flags": got["flags"], "overridden": got["overridden"],
            "overrides": [{"at": e.get("at"), "by": e.get("by"), "conflicts": e.get("conflicts") or []}
                          for e in got.get("overrides") or []]}


def report(got: dict) -> str:
    """A block as words an agent can act on: each conflict named with its question, the requirement as
    the form states it, and the stored fact it conflicts with."""
    named = "; ".join(f"\"{cf['label']}\" — the form requires {cf['requirement']}, and the student's stored "
                      f"fact is: {cf['fact']}" for cf in got["conflicts"])
    return (f"This job's form rules the student out before a pack is written: {named}. Nothing is written "
            "for this job while that stands. If the student says the stored fact or the reading of the "
            "form is wrong, they can override the named conflicts, each by its q, with "
            "careers_knockout_override; an override is kept on the job with the conflict it overrode.")


class Blocked(ValueError):
    """A job whose form's conflicts stand: its pack is not written or handed over."""

    def __init__(self, got: dict) -> None:
        super().__init__(report(got))
        self.screen = got


_LOAD = ("SELECT l.form, l.knockout, p.careers_answers, p.careers_profile FROM job_leads l "
         "LEFT JOIN preferences p ON p.student_id = l.student_id WHERE l.student_id = :s AND l.lead_key = :k")


def compute(c: Any, sid: uuid.UUID, key: str, today: date | None = None) -> dict | None:
    """The screen of one job as it now stands, inside the caller's scope: its form's questions against
    the facts as they now are, its recorded overrides honoured. None when StudyBuddy has not read the job's
    form — an unread form cannot knock a student out, and the fill flow reads it in the sitting."""
    row = c.execute(text(_LOAD), {"s": sid, "k": key}).first()
    if row is None or not row.form or row.form.get("questions") is None:
        return None
    got = screen(row.form["questions"], facts(row.careers_answers, row.careers_profile),
                 (row.knockout or {}).get("overrides") or [], today)
    got["overrides"] = (row.knockout or {}).get("overrides") or []
    return got


def refresh(c: Any, sid: uuid.UUID, key: str, today: date | None = None) -> dict | None:
    """Compute the screen and keep it on the job, inside the caller's scope: the run made when a form's
    questions are registered, and again at hand-out, so the record on the job is the latest screen."""
    got = compute(c, sid, key, today)
    if got is not None:
        c.execute(text("UPDATE job_leads SET knockout = CAST(:j AS jsonb) "
                       "WHERE student_id = :s AND lead_key = :k"),
                  {"s": sid, "k": key, "j": json.dumps(got)})
    return got


def check(c: Any, sid: uuid.UUID, key: str, today: date | None = None) -> dict | None:
    """The gate at pack-writing: compute only, keep nothing (a refusal further down the submit must not
    leave a half-kept screen), and raise Blocked while a conflict stands."""
    got = compute(c, sid, key, today)
    if got is not None and got["state"] == "blocked":
        raise Blocked(got)
    return got


def override(engine: Engine, sid: uuid.UUID, key: str, qs: Any) -> dict:
    """The student's override of named conflicts on one job, relayed by their agent on their explicit
    say-so (the careers_form.answer pattern: a student decision the agent carries, validated against
    the closed set StudyBuddy itself computed — here, the conflicts the screen now names — and kept on the
    job with the conflicts it overrode). Only a live conflict can be overridden: a flag is not a block
    and needs the student's eyes, not an override. Raises ValueError, with words the agent can act on."""
    if (not isinstance(qs, list) or not qs or len(qs) > 20
            or any(not isinstance(q, int) or isinstance(q, bool) for q in qs)):
        raise ValueError("questions is a list of the conflicts' q to override, as the knock-out screen named them")
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT form, knockout FROM job_leads WHERE student_id = :s AND lead_key = :k "
                             "FOR UPDATE"), {"s": sid, "k": key}).first()
        if row is None:
            raise ValueError("there is no such job: give the lead from get_application")
        if not row.form or row.form.get("questions") is None:
            raise ValueError("StudyBuddy has not read this job's form, so there is no knock-out screen to override")
        pref = c.execute(text("SELECT careers_answers, careers_profile FROM preferences WHERE student_id = :s"),
                         {"s": sid}).first()
        overrides = (row.knockout or {}).get("overrides") or []
        got = screen(row.form["questions"], facts(pref.careers_answers if pref else None,
                                                  pref.careers_profile if pref else None), overrides)
        live = {cf["q"]: cf for cf in got["conflicts"]}
        for q in qs:
            if q not in live:
                raise ValueError(f"q {q} is not one of this job's knock-out conflicts as the screen now "
                                 "stands: override only a conflict the screen named, by its q")
        entry = {"at": datetime.now(timezone.utc).isoformat(), "by": "student",
                 "via": "their agent, on their explicit say-so",
                 "conflicts": [live[q] for q in dict.fromkeys(qs)]}
        overrides = [*overrides, entry]
        got = screen(row.form["questions"], facts(pref.careers_answers if pref else None,
                                                  pref.careers_profile if pref else None), overrides)
        got["overrides"] = overrides
        c.execute(text("UPDATE job_leads SET knockout = CAST(:j AS jsonb) "
                       "WHERE student_id = :s AND lead_key = :k"),
                  {"s": sid, "k": key, "j": json.dumps(got)})
    return {"lead_key": key, "overridden": [cf["label"] for cf in entry["conflicts"]], "prescan": public(got)}
