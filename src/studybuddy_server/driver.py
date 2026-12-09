"""The driver kit (harness spec 2026-11-04, item 3): the versioned protocol
an agent drives StudyBuddy by, served by StudyBuddy itself.

Everything that makes an external agent drive StudyBuddy correctly used to live
in one-off skills and runbooks on one machine. The kit is that knowledge as
one versioned spec, shipped with the server: `studybuddy_read` what "driver"
(and `careers_read` what "driver") returns the spec
text (driver.md, beside this module, as the Careers playbook is served),
its version, and a manifest a host can preflight with — each tool's scope
from the permissions spec, the claim's meaning, idempotency, and the error
taxonomy.

Any call on either connector may carry `driver_spec` beside its own
arguments: the version of this spec the driver follows. It is a protocol
field, never a tool argument, so `call` takes it off before the tool's own
model sees the arguments. A write that declares a version below
MIN_WRITE_SPEC is refused (`stale_driver_spec:`), so a driver on a stale
protocol learns it at the first write, not from a half-done run; reads are
never refused for it. `report_run` keeps the declared version in the run's
record, as it keeps the client, so StudyBuddy can see which protocol produced a
run.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

DRIVER_SPEC = 1          # the version of the spec StudyBuddy serves now
MIN_WRITE_SPEC = 1       # the oldest version StudyBuddy still takes writes from
DOC = Path(__file__).with_name("driver.md")


@functools.cache
def text() -> str:
    return DOC.read_text(encoding="utf-8")


# Each tool's scope (the permissions spec, harness 2026-11-04 item 4): what a
# host must hold to call it. `whoami`'s `tools` is the live list of what this
# server serves; a scope named here for a tool StudyBuddy does not serve yet
# (get_events, report_apps) is the kit's contract for it,
# and a preflight intersects the two.
SCOPES = {
    "list_work": "read", "get_courses": "read", "get_calendar": "read", "get_grades": "read",
    "get_today": "read", "notes_brief": "read", "get_cards": "read", "studybuddy_read": "read",
    "whoami": "read", "message_studybuddy": "read",
    "get_item": "draft", "submit_notes": "draft", "submit_draft": "draft",
    "submit_mock_exam": "draft", "submit_timetable": "draft", "submit_prior_gpa": "draft",
    "submit_mail_report": "draft", "submit_handed_notes": "draft", "grade_card": "draft",
    "report_run": "draft",
    "submit_job_leads": "careers", "submit_resume_edits": "careers", "submit_job_fit": "careers",
    "submit_posting": "careers", "get_application": "careers", "report_fill": "careers",
    "report_apps": "careers",
    "submit_form": "careers.fill",
    "get_events": "events",
    "studybuddy_write": "admin",
}

# The contracts, machine-readable: the scopes a driver must hold and the
# tools the contract runs on, so a host can answer "can I run this?" first.
CONTRACTS = {
    "A": {"name": "nightly", "scopes": ["read", "draft"],
          "tools": ["whoami", "list_work", "get_item", "submit_notes", "submit_draft",
                    "submit_mock_exam", "submit_mail_report", "report_run"]},
    "B": {"name": "careers", "scopes": ["read", "careers"],
          "tools": ["careers_whoami", "careers_read", "list_work", "get_item", "submit_job_fit",
                    "submit_posting", "submit_draft", "submit_job_leads", "get_application",
                    "submit_form", "report_fill", "report_apps"]},
    "D": {"name": "events", "scopes": ["read", "events"],
          "tools": ["get_events"]},
}

MANIFEST = {
    "contracts": CONTRACTS,
    "scopes": SCOPES,
    "claim": {"tool": "get_item", "holds_for": "six hours (one hour for ChatGPT)",
              "meaning": "the claim is the lock: a second driver treats a claimed item as "
                         "owned and skips it; an item submitted frees the next at once"},
    "idempotency": "submits are idempotent on the item and the content hash: the same content "
                   "for the same item again changes nothing. On a submit error, re-check with "
                   "list_work before retrying — a timed-out submit may have landed",
    "errors": {
        "stale_driver_spec": "a write declared a driver_spec below min_write_spec; read the "
                             "current spec, follow it, and declare its version",
        "refusal": "any other refusal is an error whose text says why and what to do instead; "
                   "correct the call if it says how, otherwise go on — never end a run over one",
        "unknown": "an unknown tool, or a `what` a door does not have, is refused with what "
                   "StudyBuddy has instead; whoami's `can` and `tools` are the live lists",
        "rate_limit": "sixty calls a minute, six hundred an hour, per student",
    },
}


def served() -> dict:
    """The `driver` read's answer: the spec, its version, and the manifest.
    No student's data, so the read runs no query."""
    return {"driver_spec": DRIVER_SPEC, "min_write_spec": MIN_WRITE_SPEC,
            "text": text(), "manifest": MANIFEST}


def take(arguments: Any) -> tuple[Any, int | None]:
    """A call's arguments without the protocol field, and the driver spec it
    declares (None when it declares none). A declaration that is not a whole
    number in range raises ValueError with the refusal's text."""
    if not isinstance(arguments, dict) or "driver_spec" not in arguments:
        return arguments, None
    arguments = {**arguments}
    declared = arguments.pop("driver_spec")
    if isinstance(declared, bool) or not isinstance(declared, int) or not 0 <= declared <= 9999:
        raise ValueError("driver_spec is a whole number: the version of the driver spec you "
                         "follow, as studybuddy_read what \"driver\" gives it")
    return arguments, declared


def stale_message(declared: int) -> str:
    """The stale write's refusal, structured as the permissions spec's
    refusals are (`scope_denied:` there): the kind first, then both versions
    and the way back."""
    return (f"stale_driver_spec: this call declares driver spec {declared}, and StudyBuddy's is "
            f"{DRIVER_SPEC}, with writes taken from {MIN_WRITE_SPEC} up. Read studybuddy_read what "
            "\"driver\" (or careers_read what \"driver\"), follow the "
            "version it names, and declare it as driver_spec on your calls.")
