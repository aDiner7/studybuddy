"""What Careers draws of the applications the agent can fill (decision 2026-10-17, StudyBuddy sends what the student
approved; decision 2026-10-19, Careers and the Outbox are one page): each fillable job with its pack and the state it
waits on, and the questions only the student can answer. Admin only, as the week's sitting is."""
from __future__ import annotations

import uuid
from html import escape as esc
from typing import Any

from sqlalchemy import text

from studybuddy_server import answers

ASK = "Send my approved applications."

# What each state is called on the page, the group it sits in, and its dot.
STATES = {
    "retry": ("Didn’t go", "needs", "err"),
    "changed": ("An answer changed: approve again", "needs", "needs"),
    "needs": ("Needs your answer", "needs", "needs"),
    "ready": ("Ready: read it and tick it", "ready", "ready"),
    "requested": ("You said yes in the chat: tick it and press Send", "ready", "ready"),
    "approved": ("Approved: {agent} sends it next", "approved", "ready"),
    "unfilled": ("Not filled yet", "waiting", "quiet"),
    "sent": ("Sent", "sent", "quiet"),
}
TICKABLE = ("ready", "requested", "changed", "retry")


def _state(got: dict, fill: dict | None) -> str:
    fill = fill or {}
    if fill.get("pressed_submit") and fill.get("approved_at") and not fill.get("confirmed"):
        return "retry"
    if got["approval"] == "approved":              # approved before the fill too (decision 2026-10-26)
        return "approved"
    if got["filled"] and got["approval"] == "changed":
        return "changed"
    if got["filled"] and got["approval"] == "requested":
        return "requested"
    # A question only the student can answer comes before the fill: the agent leaves it empty without one.
    if any(q.get("required") and q.get("from") == "the student: leave it" for q in got.get("questions") or []):
        return "needs"
    return "ready" if got["filled"] else "unfilled"


def fillable(c: Any, sid: uuid.UUID, base: str, checked: bool = False) -> list[dict]:
    """Each job the agent may fill, with its pack, its fill and its state, inside the student's scope, for Careers
    (decision 2026-10-19, one page). The fills are one read, not one a job. `checked` as ready's."""
    jobs = []
    ready = answers.ready(c, sid, checked)
    fills = dict(c.execute(text("SELECT lead_key, fill FROM job_leads WHERE student_id = :s AND lead_key = ANY(:k)"),
                           {"s": sid, "k": [r["lead"] for r in ready]}).all()) if ready else {}
    got_all = answers.packs(c, sid, [r["lead"] for r in ready], base) if ready else {}
    for r in ready:
        got = got_all[r["lead"]]
        if isinstance(got, answers.Refused):
            continue
        fill = fills.get(r["lead"])
        jobs.append({"key": r["lead"], "company": r["company"], "title": r["title"], "pack": got, "fill": fill,
                     "state": _state(got, fill)})
    return jobs


LABELS = {"linkedin": "LinkedIn", "authorised_to_work_in_the_us": "Authorised to work in the US",
          "needs_visa_sponsorship": "Needs visa sponsorship", "voluntary_demographic_questions": "Voluntary demographic "
          "questions", "how_did_you_hear": "How you heard of the job", "graduation_date": "Graduation date",
          "earliest_start_date": "Earliest start date"}


def _words(key: str) -> str:
    return LABELS.get(key) or key.replace("_", " ").capitalize()


def _row(q: str, a: str) -> str:
    """One answer: the question and what StudyBuddy gave the agent."""
    return (f"<div class=obx-f><span class=obx-q>{esc(q)}</span><span class=obx-a>{esc(a)}</span>"
            "<span class=obx-act></span></div>")


def _asks(jobs: list[dict]) -> list[tuple[str, str]]:
    """Every required question only the student can answer, across the jobs: (company, question)."""
    return [(j["company"], q["label"]) for j in jobs if j["pack"]
            for q in j["pack"].get("questions") or [] if q.get("required") and q.get("from") == "the student: leave it"]


def _note_pane(m: dict, agent: str, hidden: str, _inside: bool = False) -> str:
    """One LinkedIn message to paste, in a Careers pane (decision 2026-10-19): who, the text with Copy, Open LinkedIn
    when the profile link is known, and I sent it, its own small form (the page has no outer form)."""
    link = (f"<a class=btn href='{esc(m['linkedin_url'])}' target=_blank rel='noopener noreferrer'>Open LinkedIn</a>"
            if m["linkedin_url"] else "<span class=dim>No profile link: find them on LinkedIn by name.</span>")
    text_ = (f"<div class='obx-f long'><span class=obx-q>{esc(agent)} wrote</span><span class=obx-a>{esc(m['message'])}"
             f"</span><span class=cgo><code hidden>{esc(m['message'])}</code><button type=button data-copy>Copy</button>"
             "</span></div>" if m["message"] else
             f"<p class=obx-note>{esc(agent)} recorded this message but gave no text. Ask {esc(agent)} in the chat "
             f"to write it again for {esc(m['name'])}.</p>")
    return (f"<h3>{esc(m['name'])}</h3><p class=cco>{esc(m['title'])} · {esc(m['company'])}</p>"
            f"<p class=dim>Send it on LinkedIn yourself; {esc(agent)} never opens LinkedIn.</p>{text_}"
            f"<p class=obx-note>{link}</p>"
            f"<form method=post action=/careers/outreach-sent class=obx-note>{hidden}"
            f"<button class=btn name=sent value='{esc(m['ref'])}|{m['send']}'>I sent it</button></form>")
